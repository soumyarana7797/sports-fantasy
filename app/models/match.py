import enum
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


class PlayerRole(str, enum.Enum):
    BATSMAN = "BATSMAN"
    BOWLER = "BOWLER"
    ALL_ROUNDER = "ALL_ROUNDER"
    WICKET_KEEPER = "WICKET_KEEPER"


class MatchStatus(str, enum.Enum):
    UPCOMING = "UPCOMING"
    LIVE = "LIVE"
    COMPLETED = "COMPLETED"


class Player(SQLModel, table=True):
    __tablename__ = "players"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    name: str = Field(index=True)
    team: str
    role: PlayerRole
    credit_value: float = Field(default=8.0)  # max 100 credits for 11 players


class Match(SQLModel, table=True):
    __tablename__ = "matches"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    title: str
    team_a: str
    team_b: str
    status: MatchStatus = Field(default=MatchStatus.UPCOMING)
    start_time: datetime
    created_at: datetime = Field(default_factory=datetime.utcnow)


class MatchPlayer(SQLModel, table=True):
    """Players announced for a specific match."""

    __tablename__ = "match_players"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    match_id: UUID = Field(foreign_key="matches.id", index=True)
    player_id: UUID = Field(foreign_key="players.id")
    is_playing: bool = Field(default=True)


class PlayerMatchStat(SQLModel, table=True):
    """Live aggregated stats per player per match, updated after each event."""

    __tablename__ = "player_match_stats"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    match_id: UUID = Field(foreign_key="matches.id", index=True)
    player_id: UUID = Field(foreign_key="players.id", index=True)
    fantasy_points: float = Field(default=0.0)
    # JSONB: stores raw counts — runs, wickets, catches, etc.
    stats: dict = Field(default_factory=dict, sa_column=Column(JSONB, nullable=False, default={}))
    updated_at: datetime = Field(default_factory=datetime.utcnow)
