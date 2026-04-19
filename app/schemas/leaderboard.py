from decimal import Decimal
from typing import List
from uuid import UUID

from pydantic import BaseModel


class LeaderboardEntry(BaseModel):
    rank: int
    user_id: UUID
    username: str
    total_points: float
    potential_prize: Decimal

    class Config:
        from_attributes = True


class LeaderboardResponse(BaseModel):
    contest_id: UUID
    entries: List[LeaderboardEntry]
