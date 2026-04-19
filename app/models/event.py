import enum
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Column, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


class EventType(str, enum.Enum):
    RUNS_SCORED = "RUNS_SCORED"       # batsman scored runs
    WICKET_TAKEN = "WICKET_TAKEN"     # bowler took wicket
    CATCH_TAKEN = "CATCH_TAKEN"       # fielder took catch
    STUMPING = "STUMPING"             # wicket keeper stumped
    RUN_OUT = "RUN_OUT"               # fielder ran someone out
    MAIDEN_OVER = "MAIDEN_OVER"       # bowler bowled maiden over


class MatchEvent(SQLModel, table=True):
    """
    Event-sourcing table. Every match event is written here first,
    then processed async by the scoring engine.

    event_data JSONB schema per event type:
      RUNS_SCORED:  {runs: int, is_boundary: bool, is_six: bool, total_runs: int, is_duck: bool}
      WICKET_TAKEN: {wicket_type: "bowled|lbw|caught|other", bowler_id: str}
      CATCH_TAKEN:  {batter_id: str}
      STUMPING:     {batter_id: str}
      RUN_OUT:      {batter_id: str}
      MAIDEN_OVER:  {}
    """

    __tablename__ = "match_events"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    match_id: UUID = Field(foreign_key="matches.id", index=True)
    player_id: UUID = Field(foreign_key="players.id")  # primary actor
    event_type: EventType
    event_data: dict = Field(
        default_factory=dict,
        sa_column=Column(JSONB, nullable=False, default={}),
    )
    processed: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
