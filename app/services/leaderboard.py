"""
Leaderboard service.
Uses PostgreSQL window functions (RANK OVER) for live ranking.
Publishes updates to Redis pub/sub for SSE consumers.
"""

import json
from uuid import UUID

import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def get_live_leaderboard(contest_id: UUID, session: AsyncSession) -> list[dict]:
    """
    Returns ranked leaderboard for a contest using window functions.

    Query highlights:
      - RANK() OVER (ORDER BY total_points DESC) — window function ranking
      - CTE (WITH ranked AS ...) to compute rank before joining prize slabs
      - LEFT JOIN prize_slabs to show potential prize per rank
    """
    query = text("""
        WITH ranked AS (
            SELECT
                uc.id              AS user_contest_id,
                uc.user_id,
                u.username,
                uc.total_points,
                RANK() OVER (ORDER BY uc.total_points DESC) AS rank
            FROM user_contests uc
            JOIN users u ON u.id = uc.user_id
            WHERE uc.contest_id = :contest_id
        )
        SELECT
            r.rank,
            r.user_id,
            r.username,
            r.total_points,
            COALESCE(ps.prize_amount, 0) AS potential_prize
        FROM ranked r
        LEFT JOIN prize_slabs ps
            ON  ps.contest_id = :contest_id
            AND r.rank BETWEEN ps.rank_from AND ps.rank_to
        ORDER BY r.rank
    """)

    result = await session.execute(query, {"contest_id": str(contest_id)})
    rows = result.mappings().all()
    return [dict(row) for row in rows]


async def publish_leaderboard(contest_id: UUID, session: AsyncSession, redis: aioredis.Redis):
    """Fetch fresh leaderboard and publish to Redis channel for SSE consumers."""
    entries = await get_live_leaderboard(contest_id, session)

    # Convert UUIDs/Decimals to JSON-serialisable types
    serialised = []
    for entry in entries:
        serialised.append({
            "rank": entry["rank"],
            "user_id": str(entry["user_id"]),
            "username": entry["username"],
            "total_points": float(entry["total_points"]),
            "potential_prize": float(entry["potential_prize"]),
        })

    channel = f"contest:{contest_id}:leaderboard"
    await redis.publish(channel, json.dumps(serialised))
