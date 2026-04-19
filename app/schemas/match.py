from datetime import datetime
from typing import List
from uuid import UUID

from pydantic import BaseModel

from app.models.match import MatchStatus, PlayerRole


class PlayerCreate(BaseModel):
    name: str
    team: str
    role: PlayerRole
    credit_value: float = 8.0


class PlayerRead(BaseModel):
    id: UUID
    name: str
    team: str
    role: PlayerRole
    credit_value: float

    class Config:
        from_attributes = True


class MatchCreate(BaseModel):
    title: str
    team_a: str
    team_b: str
    start_time: datetime


class MatchRead(BaseModel):
    id: UUID
    title: str
    team_a: str
    team_b: str
    status: MatchStatus
    start_time: datetime
    created_at: datetime

    class Config:
        from_attributes = True


class AddPlayersToMatch(BaseModel):
    player_ids: List[UUID]


class PlayerStatRead(BaseModel):
    player_id: UUID
    player_name: str
    fantasy_points: float
    stats: dict

    class Config:
        from_attributes = True
