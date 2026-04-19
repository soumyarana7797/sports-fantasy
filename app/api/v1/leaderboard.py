"""
Leaderboard endpoints.

GET  /leaderboard/{contest_id}          — snapshot (HTTP)
GET  /leaderboard/{contest_id}/live     — real-time SSE stream
"""

import asyncio
import json
from uuid import UUID

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis_client import get_redis
from app.database import get_session
from app.schemas.leaderboard import LeaderboardResponse
from app.services.leaderboard import get_live_leaderboard

router = APIRouter(prefix="/leaderboard", tags=["Leaderboard"])


@router.get("/{contest_id}", response_model=LeaderboardResponse)
async def snapshot_leaderboard(
    contest_id: UUID,
    session: AsyncSession = Depends(get_session),
):
    """HTTP snapshot — useful for initial page load."""
    entries = await get_live_leaderboard(contest_id, session)
    return LeaderboardResponse(contest_id=contest_id, entries=entries)


@router.get("/{contest_id}/live")
async def live_leaderboard_sse(
    contest_id: UUID,
    request: Request,
    redis: aioredis.Redis = Depends(get_redis),
    session: AsyncSession = Depends(get_session),
):
    """
    Server-Sent Events stream for live leaderboard.

    Protocol:
      - On connect: immediately sends the current snapshot.
      - On each match event: sends updated leaderboard JSON.
      - Heartbeat every 15 s to keep the connection alive.

    Flutter client connects with EventSource equivalent and listens
    for 'message' events containing JSON array of LeaderboardEntry.

    Reconnect: client re-sends Last-Event-ID header;
    server replays the current snapshot on reconnect.
    """

    async def event_generator():
        # Send initial snapshot immediately so the client isn't blank
        initial = await get_live_leaderboard(contest_id, session)
        serialised = _serialise(initial)
        yield f"data: {json.dumps(serialised)}\n\n"

        pubsub = redis.pubsub()
        channel = f"contest:{contest_id}:leaderboard"
        await pubsub.subscribe(channel)

        try:
            heartbeat_counter = 0
            while True:
                if await request.is_disconnected():
                    break

                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0,
                )
                if message and message.get("data"):
                    yield f"data: {message['data']}\n\n"

                # Heartbeat every ~15 s (15 × 1-second timeouts)
                heartbeat_counter += 1
                if heartbeat_counter >= 15:
                    yield ": heartbeat\n\n"
                    heartbeat_counter = 0

                await asyncio.sleep(0.1)
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # disable nginx buffering
        },
    )


def _serialise(entries: list[dict]) -> list[dict]:
    return [
        {
            "rank": e["rank"],
            "user_id": str(e["user_id"]),
            "username": e["username"],
            "total_points": float(e["total_points"]),
            "potential_prize": float(e["potential_prize"]),
        }
        for e in entries
    ]
