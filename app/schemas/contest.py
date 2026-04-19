from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel

from app.models.contest import ContestStatus


class PrizeSlabCreate(BaseModel):
    rank_from: int
    rank_to: int
    prize_amount: Decimal


class PrizeSlabRead(BaseModel):
    id: UUID
    rank_from: int
    rank_to: int
    prize_amount: Decimal

    class Config:
        from_attributes = True


class ContestCreate(BaseModel):
    match_id: UUID
    title: str
    entry_fee: Decimal
    total_slots: int
    prize_pool: Decimal
    prize_slabs: List[PrizeSlabCreate]


class ContestRead(BaseModel):
    id: UUID
    match_id: UUID
    title: str
    entry_fee: Decimal
    total_slots: int
    filled_slots: int
    prize_pool: Decimal
    status: ContestStatus
    created_at: datetime
    prize_slabs: List[PrizeSlabRead] = []

    class Config:
        from_attributes = True


class TeamPlayer(BaseModel):
    player_id: UUID
    is_captain: bool = False
    is_vice_captain: bool = False


class TeamSubmit(BaseModel):
    """Exactly 11 players, one captain, one vice-captain."""
    players: List[TeamPlayer]


class UserContestRead(BaseModel):
    id: UUID
    contest_id: UUID
    total_points: float
    rank: Optional[int]
    prize_won: Optional[Decimal]
    created_at: datetime

    class Config:
        from_attributes = True
