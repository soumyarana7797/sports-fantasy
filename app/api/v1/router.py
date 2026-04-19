from fastapi import APIRouter

from app.api.v1 import contests, leaderboard, matches, prizes, users, wallet

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(users.router)
api_router.include_router(wallet.router)
api_router.include_router(matches.router)
api_router.include_router(contests.router)
api_router.include_router(leaderboard.router)
api_router.include_router(prizes.router)
