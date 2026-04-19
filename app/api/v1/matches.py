from typing import List
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.auth import get_current_user
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.redis_client import get_redis
from app.database import AsyncSessionLocal, get_session
from app.models.contest import Contest, ContestStatus
from app.models.match import Match, MatchPlayer, MatchStatus, Player, PlayerMatchStat
from app.models.user import User
from app.schemas.match import (
    AddPlayersToMatch,
    MatchCreate,
    MatchRead,
    PlayerCreate,
    PlayerRead,
    PlayerStatRead,
)
from app.services.simulator import simulate_match

router = APIRouter(prefix="/matches", tags=["Matches"])


# ── Players ────────────────────────────────────────────────────────────────────

@router.post("/players", response_model=PlayerRead, status_code=201)
async def create_player(
    payload: PlayerCreate,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    player = Player(**payload.model_dump())
    session.add(player)
    await session.commit()
    await session.refresh(player)
    return player


@router.get("/players", response_model=List[PlayerRead])
async def list_players(
    team: str | None = None,
    session: AsyncSession = Depends(get_session),
):
    q = select(Player)
    if team:
        q = q.where(Player.team == team)
    result = await session.execute(q)
    return result.scalars().all()


# ── Matches ────────────────────────────────────────────────────────────────────

@router.post("", response_model=MatchRead, status_code=201)
async def create_match(
    payload: MatchCreate,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    match = Match(**payload.model_dump())
    session.add(match)
    await session.commit()
    await session.refresh(match)
    return match


@router.get("", response_model=List[MatchRead])
async def list_matches(session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(Match).order_by(Match.start_time.desc()))
    return result.scalars().all()


@router.get("/{match_id}", response_model=MatchRead)
async def get_match(match_id: UUID, session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise NotFoundError("Match not found")
    return match


@router.post("/{match_id}/players", status_code=201)
async def add_players_to_match(
    match_id: UUID,
    payload: AddPlayersToMatch,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    """Announce playing XI or full squad for a match."""
    result = await session.execute(select(Match).where(Match.id == match_id))
    if not result.scalar_one_or_none():
        raise NotFoundError("Match not found")

    for pid in payload.player_ids:
        session.add(MatchPlayer(match_id=match_id, player_id=pid))

    await session.commit()
    return {"message": f"{len(payload.player_ids)} players added to match"}


@router.get("/{match_id}/players", response_model=List[PlayerRead])
async def get_match_players(match_id: UUID, session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(Player)
        .join(MatchPlayer, MatchPlayer.player_id == Player.id)
        .where(MatchPlayer.match_id == match_id, MatchPlayer.is_playing == True)
    )
    return result.scalars().all()


@router.get("/{match_id}/stats", response_model=List[PlayerStatRead])
async def get_match_stats(match_id: UUID, session: AsyncSession = Depends(get_session)):
    """Live stats for all players in a match."""
    result = await session.execute(
        select(PlayerMatchStat, Player)
        .join(Player, Player.id == PlayerMatchStat.player_id)
        .where(PlayerMatchStat.match_id == match_id)
        .order_by(PlayerMatchStat.fantasy_points.desc())
    )
    rows = result.all()
    return [
        PlayerStatRead(
            player_id=stat.player_id,
            player_name=player.name,
            fantasy_points=stat.fantasy_points,
            stats=stat.stats,
        )
        for stat, player in rows
    ]


# ── Simulation ─────────────────────────────────────────────────────────────────

@router.post("/{match_id}/simulate", status_code=202)
async def start_simulation(
    match_id: UUID,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    """
    Starts a background T20 match simulation.
    Sets all related OPEN contests to LIVE first.
    Returns immediately — events stream in via SSE.
    """
    result = await session.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise NotFoundError("Match not found")
    if match.status != MatchStatus.UPCOMING:
        raise BadRequestError(f"Match is already {match.status}")

    # Move contests to LIVE
    c_result = await session.execute(
        select(Contest).where(Contest.match_id == match_id, Contest.status != ContestStatus.CANCELLED)
    )
    for contest in c_result.scalars().all():
        contest.status = ContestStatus.LIVE
        session.add(contest)
    await session.commit()

    redis = get_redis()
    background_tasks.add_task(simulate_match, match_id, AsyncSessionLocal, redis)

    return {"message": "Match simulation started", "match_id": str(match_id)}
