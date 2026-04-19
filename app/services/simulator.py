"""
Match event simulator.

Simulates a T20 cricket match (20 overs per side = 120 balls per innings, 2 innings).
Runs as a FastAPI BackgroundTask — fires events into match_events table,
which the event_processor picks up and scores.

Typical usage:
    background_tasks.add_task(simulate_match, match_id, session_factory, redis)
"""

import asyncio
import random
from uuid import UUID

import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlmodel import select

from app.models.event import EventType, MatchEvent
from app.models.match import Match, MatchPlayer, MatchStatus, Player, PlayerRole
from app.worker.event_processor import process_event

# Probability weights for random event generation per ball
_BALL_EVENTS = [
    ("dot",        20),
    ("single",     30),
    ("double",     15),
    ("triple",      3),
    ("boundary",   10),
    ("six",         7),
    ("wicket",      8),
    ("wide",        5),
    ("no_ball",     2),
]
_EVENTS, _WEIGHTS = zip(*_BALL_EVENTS)


async def simulate_match(
    match_id: UUID,
    session_factory: sessionmaker,
    redis: aioredis.Redis,
):
    async with session_factory() as session:
        # Set match to LIVE
        result = await session.execute(select(Match).where(Match.id == match_id))
        match: Match | None = result.scalar_one_or_none()
        if not match or match.status != MatchStatus.UPCOMING:
            return
        match.status = MatchStatus.LIVE
        session.add(match)
        await session.commit()

        # Load squads split by team
        mp_result = await session.execute(
            select(MatchPlayer).where(MatchPlayer.match_id == match_id, MatchPlayer.is_playing == True)
        )
        match_players = mp_result.scalars().all()
        player_ids = [mp.player_id for mp in match_players]

        p_result = await session.execute(select(Player).where(Player.id.in_(player_ids)))
        all_players = p_result.scalars().all()

        team_a_players = [p for p in all_players if p.team == match.team_a]
        team_b_players = [p for p in all_players if p.team == match.team_b]

    # Simulate 2 innings (team_a bats first)
    for batting_team, bowling_team in [
        (team_a_players, team_b_players),
        (team_b_players, team_a_players),
    ]:
        batsmen = [p for p in batting_team if p.role in (
            PlayerRole.BATSMAN, PlayerRole.ALL_ROUNDER, PlayerRole.WICKET_KEEPER
        )]
        bowlers = [p for p in bowling_team if p.role in (
            PlayerRole.BOWLER, PlayerRole.ALL_ROUNDER
        )]

        if not batsmen or not bowlers:
            continue

        # Track per-match run totals for milestone detection
        player_runs: dict[UUID, int] = {}
        wickets_fallen = 0

        for over in range(20):
            bowler = random.choice(bowlers)
            maiden_candidate = True
            over_runs = 0

            for ball in range(6):
                if wickets_fallen >= 10:
                    break

                batter = random.choice(batsmen)
                outcome = random.choices(_EVENTS, weights=_WEIGHTS, k=1)[0]

                event_type, event_data = _build_event(
                    outcome, batter, bowler, batting_team, player_runs
                )
                if event_type is None:
                    continue  # wide / no-ball — no fantasy points, skip

                if outcome == "wicket":
                    wickets_fallen += 1
                    maiden_candidate = False
                elif outcome in ("single", "double", "triple", "boundary", "six"):
                    over_runs += event_data.get("runs", 0)
                    maiden_candidate = False

                async with session_factory() as session:
                    event = MatchEvent(
                        match_id=match_id,
                        player_id=event_data.pop("actor_id"),
                        event_type=event_type,
                        event_data=event_data,
                    )
                    session.add(event)
                    await session.commit()
                    await session.refresh(event)
                    await process_event(event, session, redis)

                await asyncio.sleep(0.3)  # ~0.3 s per ball  (speed up/down as needed)

            # Maiden over
            if maiden_candidate and over_runs == 0 and bowler:
                async with session_factory() as session:
                    event = MatchEvent(
                        match_id=match_id,
                        player_id=bowler.id,
                        event_type=EventType.MAIDEN_OVER,
                        event_data={},
                    )
                    session.add(event)
                    await session.commit()
                    await session.refresh(event)
                    await process_event(event, session, redis)

    # Mark match completed
    async with session_factory() as session:
        result = await session.execute(select(Match).where(Match.id == match_id))
        match = result.scalar_one_or_none()
        if match:
            match.status = MatchStatus.COMPLETED
            session.add(match)
            await session.commit()


def _build_event(
    outcome: str,
    batter: Player,
    bowler: Player,
    batting_team: list[Player],
    player_runs: dict[UUID, int],
) -> tuple[EventType | None, dict]:
    """Convert a random outcome into a typed event."""

    if outcome in ("wide", "no_ball"):
        return None, {}

    if outcome == "dot":
        player_runs.setdefault(batter.id, 0)
        return EventType.RUNS_SCORED, {
            "actor_id": batter.id,
            "runs": 0,
            "is_boundary": False,
            "is_six": False,
            "total_runs": player_runs[batter.id],
            "is_duck": False,
        }

    if outcome in ("single", "double", "triple"):
        runs = {"single": 1, "double": 2, "triple": 3}[outcome]
        player_runs[batter.id] = player_runs.get(batter.id, 0) + runs
        return EventType.RUNS_SCORED, {
            "actor_id": batter.id,
            "runs": runs,
            "is_boundary": False,
            "is_six": False,
            "total_runs": player_runs[batter.id],
            "is_duck": False,
        }

    if outcome == "boundary":
        player_runs[batter.id] = player_runs.get(batter.id, 0) + 4
        return EventType.RUNS_SCORED, {
            "actor_id": batter.id,
            "runs": 4,
            "is_boundary": True,
            "is_six": False,
            "total_runs": player_runs[batter.id],
            "is_duck": False,
        }

    if outcome == "six":
        player_runs[batter.id] = player_runs.get(batter.id, 0) + 6
        return EventType.RUNS_SCORED, {
            "actor_id": batter.id,
            "runs": 6,
            "is_boundary": False,
            "is_six": True,
            "total_runs": player_runs[batter.id],
            "is_duck": False,
        }

    if outcome == "wicket":
        wicket_type = random.choice(["bowled", "lbw", "caught", "caught", "run_out"])
        is_duck = player_runs.get(batter.id, 0) == 0

        if wicket_type == "run_out":
            fielder = random.choice(batting_team)
            return EventType.RUN_OUT, {
                "actor_id": fielder.id,
                "batter_id": str(batter.id),
            }

        if wicket_type == "caught":
            # First emit CATCH_TAKEN for fielder, then WICKET_TAKEN for bowler
            # We return WICKET_TAKEN here; catch is fired separately in a real system
            # For simplicity: credit bowler for the wicket
            if is_duck:
                _duck_event = {
                    "actor_id": batter.id,
                    "runs": 0,
                    "is_boundary": False,
                    "is_six": False,
                    "total_runs": 0,
                    "is_duck": True,
                }
            return EventType.WICKET_TAKEN, {
                "actor_id": bowler.id,
                "wicket_type": "caught",
                "batter_id": str(batter.id),
            }

        return EventType.WICKET_TAKEN, {
            "actor_id": bowler.id,
            "wicket_type": wicket_type,
            "batter_id": str(batter.id),
        }

    return None, {}
