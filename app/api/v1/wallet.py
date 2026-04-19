from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.core.auth import get_current_user
from app.core.exceptions import BadRequestError, NotFoundError
from app.database import get_session
from app.models.user import User
from app.models.wallet import Wallet, WalletTransaction
from app.schemas.wallet import AddFundsRequest, TransactionRead, WalletRead

router = APIRouter(prefix="/wallet", tags=["Wallet"])


async def _get_wallet(user_id, session: AsyncSession) -> Wallet:
    result = await session.execute(select(Wallet).where(Wallet.user_id == user_id))
    wallet = result.scalar_one_or_none()
    if not wallet:
        raise NotFoundError("Wallet not found")
    return wallet


@router.get("", response_model=WalletRead)
async def get_wallet(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    return await _get_wallet(current_user.id, session)


@router.post("/add-funds", response_model=WalletRead)
async def add_funds(
    payload: AddFundsRequest,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    if payload.amount <= 0:
        raise BadRequestError("Amount must be positive")

    # Row-level lock to prevent race conditions
    result = await session.execute(
        select(Wallet).where(Wallet.user_id == current_user.id).with_for_update()
    )
    wallet = result.scalar_one_or_none()
    if not wallet:
        raise NotFoundError("Wallet not found")

    wallet.balance += payload.amount
    session.add(wallet)

    session.add(WalletTransaction(
        wallet_id=wallet.id,
        amount=payload.amount,
        transaction_type="CREDIT",
        description="Funds added by user",
    ))

    await session.commit()
    await session.refresh(wallet)
    return wallet


@router.get("/transactions", response_model=List[TransactionRead])
async def get_transactions(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    wallet = await _get_wallet(current_user.id, session)
    result = await session.execute(
        select(WalletTransaction)
        .where(WalletTransaction.wallet_id == wallet.id)
        .order_by(WalletTransaction.created_at.desc())
        .limit(50)
    )
    return result.scalars().all()
