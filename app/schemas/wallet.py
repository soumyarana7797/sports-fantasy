from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, condecimal


class WalletRead(BaseModel):
    id: UUID
    user_id: UUID
    balance: Decimal

    class Config:
        from_attributes = True


class AddFundsRequest(BaseModel):
    amount: Decimal

    class Config:
        json_schema_extra = {"example": {"amount": "500.00"}}


class TransactionRead(BaseModel):
    id: UUID
    amount: Decimal
    transaction_type: str
    description: str
    created_at: datetime

    class Config:
        from_attributes = True
