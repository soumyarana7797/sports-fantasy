"""
Prize distribution service.

Flow:
  1. Rank all participants using window functions.
  2. Match each rank to the correct prize slab.
  3. Credit winner wallets inside a single transaction.
  4. Mark user_contest.is_prize_distributed = True for idempotency.
     Re-running distribute_prizes for the same contest is safe.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models.contest import Contest, ContestStatus, UserContest
from app.models.wallet import Wallet, WalletTransaction
from app.core.exceptions import BadRequestError


async def distribute_prizes(contest_id: UUID, session: AsyncSession) -> dict:
    # 1. Verify contest is completed and not already distributed
    result = await session.execute(select(Contest).where(Contest.id == contest_id))
    contest: Contest | None = result.scalar_one_or_none()

    if not contest:
        raise BadRequestError("Contest not found")
    if contest.status != ContestStatus.COMPLETED:
        raise BadRequestError("Contest must be COMPLETED before prize distribution")

    # 2. Get ranked participants with prize amounts using window function + CTE
    query = text("""
        WITH ranked AS (
            SELECT
                uc.id         AS user_contest_id,
                uc.user_id,
                uc.is_prize_distributed,
                RANK() OVER (ORDER BY uc.total_points DESC) AS final_rank
            FROM user_contests uc
            WHERE uc.contest_id = :contest_id
        )
        SELECT
            r.user_contest_id,
            r.user_id,
            r.final_rank,
            r.is_prize_distributed,
            COALESCE(ps.prize_amount, 0) AS prize_amount
        FROM ranked r
        LEFT JOIN prize_slabs ps
            ON  ps.contest_id = :contest_id
            AND r.final_rank BETWEEN ps.rank_from AND ps.rank_to
        WHERE COALESCE(ps.prize_amount, 0) > 0
          AND r.is_prize_distributed = false
    """)

    rows = (await session.execute(query, {"contest_id": str(contest_id)})).mappings().all()

    if not rows:
        return {"message": "No pending prizes to distribute", "distributed": 0}

    distributed = 0
    for row in rows:
        prize_amount = Decimal(str(row["prize_amount"]))

        # Credit wallet
        wallet_result = await session.execute(
            select(Wallet).where(Wallet.user_id == row["user_id"]).with_for_update()
        )
        wallet = wallet_result.scalar_one_or_none()
        if wallet:
            wallet.balance += prize_amount
            session.add(wallet)

            session.add(WalletTransaction(
                wallet_id=wallet.id,
                amount=prize_amount,
                transaction_type="CREDIT",
                description=f"Prize for rank {row['final_rank']} in contest {contest_id}",
            ))

        # Mark as distributed (idempotency guard)
        uc_result = await session.execute(
            select(UserContest).where(UserContest.id == row["user_contest_id"]).with_for_update()
        )
        uc = uc_result.scalar_one_or_none()
        if uc:
            uc.rank = row["final_rank"]
            uc.prize_won = prize_amount
            uc.is_prize_distributed = True
            session.add(uc)

        distributed += 1

    await session.commit()
    return {"message": "Prizes distributed successfully", "distributed": distributed}
