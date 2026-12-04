"""What the nightly learning did, for the app's "What the bot learned" card."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.api.auth import require_account_owner
from backend.app.api.portfolios import market_of
from backend.app.db.session import ensure_learning_tables, get_db
from backend.app.models import models as m
from trading_engine.learning.tuner import STARTING_RULES, describe

router = APIRouter(prefix="/api/learning", tags=["learning"])


class LearningEventOut(BaseModel):
    created_at: str
    kind: str
    message: str


class LearningOut(BaseModel):
    rules: str
    learned: bool
    model_on: bool
    events: list[LearningEventOut]


@router.get("/{account_id}", response_model=LearningOut)
def get_learning(
    account_id: str, limit: int = 20, account: m.Account = Depends(require_account_owner),
    db: Session = Depends(get_db),
) -> LearningOut:
    ensure_learning_tables()
    learned = db.get(m.LearnedSettings, str(account.id))
    params = (learned.params if learned else None) or STARTING_RULES.get(market_of(account), STARTING_RULES["crypto"])
    events = (
        db.query(m.LearningEvent).filter_by(account_id=str(account.id))
        .order_by(m.LearningEvent.created_at.desc()).limit(min(limit, 100)).all()
    )
    return LearningOut(
        rules=describe(params), learned=learned is not None, model_on=bool(learned and learned.model),
        events=[LearningEventOut(created_at=e.created_at.isoformat(), kind=e.kind, message=e.message) for e in events],
    )
