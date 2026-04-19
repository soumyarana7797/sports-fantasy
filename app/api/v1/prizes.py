from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.auth import get_current_user
from app.database import get_session
from app.models.contest import PrizeSlab
from app.models.user import User
from app.schemas.contest import PrizeSlabRead
from app.services.prize import distribute_prizes

router = APIRouter(prefix="/prizes", tags=["Prizes"])


@router.get("/{contest_id}/slabs", response_model=list[PrizeSlabRead])
async def get_prize_slabs(contest_id: UUID, session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(PrizeSlab)
        .where(PrizeSlab.contest_id == contest_id)
        .order_by(PrizeSlab.rank_from)
    )
    return result.scalars().all()


@router.post("/{contest_id}/distribute")
async def trigger_prize_distribution(
    contest_id: UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    """
    Trigger prize distribution for a completed contest.
    Idempotent — safe to call multiple times.
    """
    return await distribute_prizes(contest_id, session)
