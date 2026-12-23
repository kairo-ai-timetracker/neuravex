"""
A copy of everything the bot has learned, for the backup on the user's laptop
(scripts/backup_neuravex.ps1 fetches it at logon). Read-only.

Protected by NEURAVEX_EXPORT_TOKEN (Railway variable), sent as the
X-Export-Token header. Without that variable the endpoint is off.
"""
from __future__ import annotations

import hmac
import os
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.portfolios import market_of
from backend.app.db.session import ensure_learning_tables, get_db
from backend.app.models import models as m

router = APIRouter(prefix="/api/export", tags=["export"])


def _iso(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


@router.get("")
def export_learning(x_export_token: str = Header(default=""), db: Session = Depends(get_db)) -> dict:
    expected = os.getenv("NEURAVEX_EXPORT_TOKEN", "")
    if not expected or not hmac.compare_digest(x_export_token.encode(), expected.encode()):
        raise HTTPException(status_code=404, detail="Not found")
    ensure_learning_tables()
    accounts = []
    for account in db.query(m.Account).order_by(m.Account.created_at).all():
        account_id = str(account.id)
        settings = db.query(m.AccountSettings).filter_by(account_id=account_id).first()
        learned = db.get(m.LearnedSettings, account_id)
        accounts.append({
            "account_id": account_id,
            "market": market_of(account),
            "simulation": {
                "enabled": bool(settings and settings.paper_trading_enabled),
                "starting_balance": settings.paper_starting_balance if settings else None,
                "balances": settings.paper_balances if settings else None,
                "positions": settings.paper_positions if settings else None,
                "symbols": settings.symbols if settings else None,
            },
            "learned": None if learned is None else {
                "params": learned.params, "model": learned.model, "model_threshold": learned.model_threshold,
                "next_parameter": learned.next_parameter, "updated_at": _iso(learned.updated_at),
            },
            "learning_events": [
                {"created_at": _iso(e.created_at), "kind": e.kind, "message": e.message, "details": e.details}
                for e in db.query(m.LearningEvent).filter_by(account_id=account_id).order_by(m.LearningEvent.created_at)
            ],
            "closed_trades": [
                {"created_at": _iso(r.created_at), "context": r.context}
                for r in db.query(m.RiskEvent).filter(
                    m.RiskEvent.account_id == account_id, m.RiskEvent.event_type == "closed_trade_sim",
                ).order_by(m.RiskEvent.created_at)
            ],
        })
    return {"exported_at": datetime.utcnow().isoformat(), "accounts": accounts}
