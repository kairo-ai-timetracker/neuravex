"""
The learning journal, written by the server itself (December 2026): after the
nightly learning, what was learned and where each simulation stands is
appended to learning_journal/YYYY-MM.md on GitHub. Until then a scheduled task
on the user's laptop did this, so nothing was written while the laptop was off.

Needs NEURAVEX_JOURNAL_TOKEN on Railway: a GitHub token that may only write
the contents of this repository. Without it the entry is only logged.
Only ever appends: never rewrites or deletes earlier entries.
"""
from __future__ import annotations

import base64
import logging
import os
from datetime import datetime, timedelta

import httpx

logger = logging.getLogger(__name__)

_API = "https://api.github.com"
MONTHS = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september",
          "oktober", "november", "december"]


def journal_entry(session, now: datetime, status_lines, market_of) -> str:
    """What the last night's learning did, and the status, per simulation."""
    from backend.app.models import models as m

    lines = [f"## {now:%Y-%m-%d} — nachtelijke leerronde (automatisch geschreven door de server)"]
    since = now - timedelta(hours=20)
    for account in session.query(m.Account).order_by(m.Account.created_at).all():
        status = status_lines(session, account, now)
        if not status:
            continue  # not a simulation
        market = market_of(account)
        events = (
            session.query(m.LearningEvent)
            .filter(m.LearningEvent.account_id == str(account.id), m.LearningEvent.created_at >= since)
            .order_by(m.LearningEvent.created_at).all()
        )
        for event in events:
            lines.append(f"- [{market}] {event.kind}: {event.message}")
        if not events:
            lines.append(f"- [{market}] geen leerresultaat vannacht")
        for line in status[:3]:
            lines.append(f"  - stand {line}")
    return "\n".join(lines)


def append_to_github(entry: str, now: datetime, *, token: str | None = None, repo: str | None = None,
                     client: httpx.Client | None = None) -> bool:
    token = token if token is not None else os.getenv("NEURAVEX_JOURNAL_TOKEN", "")
    repo = repo or os.getenv("NEURAVEX_JOURNAL_REPO", "kairo-ai-timetracker/neuravex")
    if not token:
        logger.info("JOURNAL (not pushed, NEURAVEX_JOURNAL_TOKEN is not set):\n%s", entry)
        return False
    path = f"learning_journal/{now:%Y-%m}.md"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        for _ in range(3):  # a push in between changes the file's sha: read again and retry
            r = client.get(f"{_API}/repos/{repo}/contents/{path}", headers=headers, params={"ref": "main"})
            if r.status_code == 404:
                old, sha = f"# {MONTHS[now.month - 1].capitalize()} {now.year}\n", None
            else:
                r.raise_for_status()
                body = r.json()
                old, sha = base64.b64decode(body["content"]).decode("utf-8"), body["sha"]
            new = old.rstrip("\n") + "\n\n" + entry.rstrip("\n") + "\n"
            payload = {
                "message": f"Leerdagboek {now:%Y-%m-%d} (automatisch)", "branch": "main",
                "content": base64.b64encode(new.encode("utf-8")).decode("ascii"),
            }
            if sha:
                payload["sha"] = sha
            put = client.put(f"{_API}/repos/{repo}/contents/{path}", headers=headers, json=payload)
            if put.status_code in (409, 422) and sha:
                continue
            put.raise_for_status()
            logger.info("JOURNAL pushed to %s/%s", repo, path)
            return True
        logger.warning("JOURNAL could not be pushed after 3 tries")
        return False
    finally:
        if own:
            client.close()
