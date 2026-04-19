import enum
from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Column, Numeric, UniqueConstraint
from sqlmodel import Field, SQLModel


class ContestStatus(str, enum.Enum):
    OPEN = "OPEN"
    FULL = "FULL"
    LIVE = "LIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class Contest(SQLModel, table=True):
    __tablename__ = "contests"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    match_id: UUID = Field(foreign_key="matches.id", index=True)
    title: str
    entry_fee: Decimal = Field(sa_column=Column(Numeric(10, 2), nullable=False))
    total_slots: int
    filled_slots: int = Field(default=0)
    prize_pool: Decimal = Field(sa_column=Column(Numeric(12, 2), nullable=False))
    status: ContestStatus = Field(default=ContestStatus.OPEN)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class PrizeSlab(SQLModel, table=True):
    """Defines prize for a rank range within a contest.
    Example: rank 1-1 gets 500, rank 2-5 gets 100 each.
    """

    __tablename__ = "prize_slabs"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    contest_id: UUID = Field(foreign_key="contests.id", index=True)
    rank_from: int
    rank_to: int
    prize_amount: Decimal = Field(sa_column=Column(Numeric(10, 2), nullable=False))


class UserContest(SQLModel, table=True):
    """A user's entry into a contest. Holds live score + prize info."""

    __tablename__ = "user_contests"
    __table_args__ = (UniqueConstraint("user_id", "contest_id", name="uq_user_contest"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", index=True)
    contest_id: UUID = Field(foreign_key="contests.id", index=True)
    total_points: float = Field(default=0.0)
    rank: Optional[int] = Field(default=None)
    prize_won: Optional[Decimal] = Field(default=None, sa_column=Column(Numeric(10, 2), nullable=True))
    is_prize_distributed: bool = Field(default=False)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class UserTeam(SQLModel, table=True):
    """11 players selected by a user for a contest."""

    __tablename__ = "user_teams"
    __table_args__ = (UniqueConstraint("user_contest_id", "player_id", name="uq_user_team_player"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_contest_id: UUID = Field(foreign_key="user_contests.id", index=True)
    player_id: UUID = Field(foreign_key="players.id")
    is_captain: bool = Field(default=False)       # 2x points
    is_vice_captain: bool = Field(default=False)  # 1.5x points
