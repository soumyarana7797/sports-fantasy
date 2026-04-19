"""
Event Processor — the scoring pipeline.

Called after every MatchEvent is written to the DB.
Steps:
  1. Calculate fantasy points for the event.
  2. Upsert PlayerMatchStat (accumulate raw stats + points).
  3. Update all UserContest.total_points for users who picked this player
     (applying captain/vice-captain multipliers).
  4. Mark event as processed.
  5. Publish updated leaderboard to Redis for SSE consumers.
"""

from datetime import datetime
from uuid import UUID

import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.contest import Contest, ContestStatus, UserTeam
from app.models.event import MatchEvent
from app.models.match import PlayerMatchStat
from app.services.leaderboard import publish_leaderboard
from app.services.scoring import apply_role_multiplier, calculate_event_points


async def process_event(event: MatchEvent, session: AsyncSession, redis: aioredis.Redis):
    points = calculate_event_points(event.event_type, event.event_data)

    # 1. Upsert PlayerMatchStat
    await _update_player_stat(event, points, session)

    # 2. Update UserContest totals for all teams that contain this player
    await _update_user_contest_points(event.match_id, event.player_id, points, session)

    # 3. Mark event processed
    event.processed = True
    session.add(event)
    await session.commit()

    # 4. Publish leaderboard update to every contest for this match
    await _broadcast_all_contests(event.match_id, session, redis)


async def _update_player_stat(event: MatchEvent, points: float, session: AsyncSession):
    result = await session.execute(
        select(PlayerMatchStat).where(
            PlayerMatchStat.match_id == event.match_id,
            PlayerMatchStat.player_id == event.player_id,
        )
    )
    stat = result.scalar_one_or_none()

    if stat is None:
        stat = PlayerMatchStat(
            match_id=event.match_id,
            player_id=event.player_id,
            fantasy_points=0.0,
            stats={},
        )

    stat.fantasy_points += points
    stat.stats = _accumulate_stats(stat.stats, event.event_type, event.event_data)
    stat.updated_at = datetime.utcnow()
    session.add(stat)
    # don't commit yet — caller commits after marking event processed


def _accumulate_stats(current: dict, event_type: str, event_data: dict) -> dict:
    """Merge raw event data into the running stats JSONB blob."""
    stats = dict(current)

    if event_type == "RUNS_SCORED":
        stats["runs"] = stats.get("runs", 0) + event_data.get("runs", 0)
        if event_data.get("is_boundary"):
            stats["fours"] = stats.get("fours", 0) + 1
        if event_data.get("is_six"):
            stats["sixes"] = stats.get("sixes", 0) + 1

    elif event_type == "WICKET_TAKEN":
        stats["wickets"] = stats.get("wickets", 0) + 1

    elif event_type == "CATCH_TAKEN":
        stats["catches"] = stats.get("catches", 0) + 1

    elif event_type == "STUMPING":
        stats["stumpings"] = stats.get("stumpings", 0) + 1

    elif event_type == "RUN_OUT":
        stats["run_outs"] = stats.get("run_outs", 0) + 1

    elif event_type == "MAIDEN_OVER":
        stats["maiden_overs"] = stats.get("maiden_overs", 0) + 1

    return stats


async def _update_user_contest_points(
    match_id: UUID,
    player_id: UUID,
    base_points: float,
    session: AsyncSession,
):
    """
    Bulk-update UserContest.total_points for every user who picked this player.
    Uses a single UPDATE with a CASE for captain/vice-captain multipliers.

    SQL pattern:
        UPDATE user_contests
        SET total_points = total_points + CASE WHEN ... THEN ... END
        WHERE ...
    """
    query = text("""
        UPDATE user_contests uc
        SET total_points = uc.total_points + (
            CASE
                WHEN ut.is_captain      THEN :points * 2.0
                WHEN ut.is_vice_captain THEN :points * 1.5
                ELSE                         :points
            END
        )
        FROM user_teams ut
        JOIN contests c ON c.id = uc.contest_id
        WHERE ut.user_contest_id = uc.id
          AND ut.player_id       = :player_id
          AND c.match_id         = :match_id
    """)
    await session.execute(
        query,
        {
            "points": base_points,
            "player_id": str(player_id),
            "match_id": str(match_id),
        },
    )


async def _broadcast_all_contests(
    match_id: UUID,
    session: AsyncSession,
    redis: aioredis.Redis,
):
    """Publish leaderboard updates for every LIVE contest tied to this match."""
    result = await session.execute(
        select(Contest).where(
            Contest.match_id == match_id,
            Contest.status == ContestStatus.LIVE,
        )
    )
    contests = result.scalars().all()

    for contest in contests:
        await publish_leaderboard(contest.id, session, redis)
