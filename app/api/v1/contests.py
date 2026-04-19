from decimal import Decimal
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.auth import get_current_user
from app.core.exceptions import BadRequestError, ConflictError, InsufficientFundsError, NotFoundError
from app.database import get_session
from app.models.contest import Contest, ContestStatus, PrizeSlab, UserContest, UserTeam
from app.models.match import Match, MatchPlayer, MatchStatus
from app.models.user import User
from app.models.wallet import Wallet, WalletTransaction
from app.schemas.contest import ContestCreate, ContestRead, TeamSubmit, UserContestRead

router = APIRouter(prefix="/contests", tags=["Contests"])


# !! Must be defined BEFORE /{contest_id} or FastAPI will match "my" as a UUID
@router.get("/my/entries", response_model=List[UserContestRead])
async def my_contest_entries(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    result = await session.execute(
        select(UserContest)
        .where(UserContest.user_id == current_user.id)
        .order_by(UserContest.created_at.desc())
    )
    return result.scalars().all()


@router.post("", response_model=ContestRead, status_code=201)
async def create_contest(
    payload: ContestCreate,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    # Validate match exists
    result = await session.execute(select(Match).where(Match.id == payload.match_id))
    if not result.scalar_one_or_none():
        raise NotFoundError("Match not found")

    contest = Contest(
        match_id=payload.match_id,
        title=payload.title,
        entry_fee=payload.entry_fee,
        total_slots=payload.total_slots,
        prize_pool=payload.prize_pool,
    )
    session.add(contest)
    await session.flush()

    slabs = []
    for slab in payload.prize_slabs:
        ps = PrizeSlab(contest_id=contest.id, **slab.model_dump())
        session.add(ps)
        slabs.append(ps)

    await session.commit()
    await session.refresh(contest)

    return ContestRead(
        **contest.model_dump(),
        prize_slabs=[s for s in slabs],
    )


@router.get("", response_model=List[ContestRead])
async def list_contests(
    match_id: UUID | None = None,
    session: AsyncSession = Depends(get_session),
):
    q = select(Contest)
    if match_id:
        q = q.where(Contest.match_id == match_id)
    result = await session.execute(q.order_by(Contest.created_at.desc()))
    contests = result.scalars().all()

    out = []
    for c in contests:
        slabs_result = await session.execute(
            select(PrizeSlab).where(PrizeSlab.contest_id == c.id)
        )
        out.append(ContestRead(**c.model_dump(), prize_slabs=slabs_result.scalars().all()))
    return out


@router.get("/{contest_id}", response_model=ContestRead)
async def get_contest(contest_id: UUID, session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(Contest).where(Contest.id == contest_id))
    contest = result.scalar_one_or_none()
    if not contest:
        raise NotFoundError("Contest not found")

    slabs_result = await session.execute(
        select(PrizeSlab).where(PrizeSlab.contest_id == contest_id)
    )
    return ContestRead(**contest.model_dump(), prize_slabs=slabs_result.scalars().all())


@router.post("/{contest_id}/join", response_model=UserContestRead, status_code=201)
async def join_contest(
    contest_id: UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Join a contest with race-condition safety:
      - SELECT FOR UPDATE on contest row (prevents double-join / oversell)
      - SELECT FOR UPDATE on wallet row (prevents double-spend)
      - Single transaction — either both succeed or both roll back
    """
    # Lock contest row
    c_result = await session.execute(
        select(Contest).where(Contest.id == contest_id).with_for_update()
    )
    contest: Contest | None = c_result.scalar_one_or_none()
    if not contest:
        raise NotFoundError("Contest not found")
    if contest.status != ContestStatus.OPEN:
        raise BadRequestError(f"Contest is {contest.status}, cannot join")

    # Duplicate check
    existing = await session.execute(
        select(UserContest).where(
            UserContest.user_id == current_user.id,
            UserContest.contest_id == contest_id,
        )
    )
    if existing.scalar_one_or_none():
        raise ConflictError("You have already joined this contest")

    # Lock wallet
    w_result = await session.execute(
        select(Wallet).where(Wallet.user_id == current_user.id).with_for_update()
    )
    wallet: Wallet | None = w_result.scalar_one_or_none()
    if not wallet or wallet.balance < contest.entry_fee:
        raise InsufficientFundsError()

    # Debit wallet
    wallet.balance -= contest.entry_fee
    session.add(wallet)
    session.add(WalletTransaction(
        wallet_id=wallet.id,
        amount=contest.entry_fee,
        transaction_type="DEBIT",
        description=f"Contest entry: {contest.title}",
    ))

    # Increment slots
    contest.filled_slots += 1
    if contest.filled_slots >= contest.total_slots:
        contest.status = ContestStatus.FULL
    session.add(contest)

    # Create entry
    user_contest = UserContest(user_id=current_user.id, contest_id=contest_id)
    session.add(user_contest)

    await session.commit()
    await session.refresh(user_contest)
    return user_contest


@router.post("/{contest_id}/team", status_code=201)
async def submit_team(
    contest_id: UUID,
    payload: TeamSubmit,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Submit/replace your 11-player team for a contest.

    Validations:
      - Exactly 11 players
      - Exactly 1 captain, exactly 1 vice-captain
      - All players must be in the match squad
      - Team can only be changed while match is UPCOMING
    """
    # 1. Validate contest + user entry
    c_result = await session.execute(select(Contest).where(Contest.id == contest_id))
    contest = c_result.scalar_one_or_none()
    if not contest:
        raise NotFoundError("Contest not found")

    match_result = await session.execute(select(Match).where(Match.id == contest.match_id))
    match = match_result.scalar_one_or_none()
    if match.status != MatchStatus.UPCOMING:
        raise BadRequestError("Team can only be submitted before the match starts")

    uc_result = await session.execute(
        select(UserContest).where(
            UserContest.user_id == current_user.id,
            UserContest.contest_id == contest_id,
        )
    )
    user_contest = uc_result.scalar_one_or_none()
    if not user_contest:
        raise BadRequestError("You must join the contest before submitting a team")

    # 2. Validate team rules
    players = payload.players
    if len(players) != 11:
        raise BadRequestError("Team must have exactly 11 players")

    captains = [p for p in players if p.is_captain]
    vice_captains = [p for p in players if p.is_vice_captain]
    if len(captains) != 1:
        raise BadRequestError("Team must have exactly 1 captain")
    if len(vice_captains) != 1:
        raise BadRequestError("Team must have exactly 1 vice-captain")
    if captains[0].player_id == vice_captains[0].player_id:
        raise BadRequestError("Captain and vice-captain must be different players")

    player_ids = [p.player_id for p in players]
    if len(set(player_ids)) != 11:
        raise BadRequestError("Duplicate players in team")

    # 3. Validate all players are in the match squad
    mp_result = await session.execute(
        select(MatchPlayer.player_id).where(
            MatchPlayer.match_id == contest.match_id,
            MatchPlayer.is_playing == True,
        )
    )
    valid_player_ids = set(mp_result.scalars().all())
    invalid = set(player_ids) - valid_player_ids
    if invalid:
        raise BadRequestError(f"Players not in match squad: {[str(p) for p in invalid]}")

    # 4. Replace existing team
    existing_team = await session.execute(
        select(UserTeam).where(UserTeam.user_contest_id == user_contest.id)
    )
    for ut in existing_team.scalars().all():
        await session.delete(ut)

    for p in players:
        session.add(UserTeam(
            user_contest_id=user_contest.id,
            player_id=p.player_id,
            is_captain=p.is_captain,
            is_vice_captain=p.is_vice_captain,
        ))

    await session.commit()
    return {"message": "Team submitted successfully", "contest_id": str(contest_id)}
