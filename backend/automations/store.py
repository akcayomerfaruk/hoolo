"""Automations and their runs in the local database."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from automations.model import AutomationDraft, OnceTrigger, describe_step, describe_trigger
from automations.schedule import next_run
from core.folding import fold
from core.messages import text
from memory.db import get_db

KEPT_RUNS = 200


@dataclass(frozen=True)
class Automation:
    id: str
    draft: AutomationDraft
    next_run_at: str | None
    last_run_at: str | None

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            **self.draft.model_dump(),
            "trigger_text": describe_trigger(self.draft.trigger),
            "step_texts": [describe_step(step) for step in self.draft.steps],
            "next_run_at": self.next_run_at,
            "last_run_at": self.last_run_at,
        }


def _utc(moment: dt.datetime | None = None) -> str:
    return (moment or dt.datetime.now(dt.UTC)).astimezone(dt.UTC).isoformat(timespec="seconds")


def _next(draft: AutomationDraft, now: dt.datetime | None = None) -> str | None:
    moment = next_run(draft.trigger, now or dt.datetime.now(dt.UTC)) if draft.enabled else None
    return _utc(moment) if moment else None


def _from_row(row: sqlite3.Row) -> Automation:
    draft = AutomationDraft.model_validate(
        {
            "title": row["title"],
            "enabled": bool(row["enabled"]),
            "trigger": json.loads(row["trigger_json"]),
            "steps": json.loads(row["steps_json"]),
        }
    )
    return Automation(row["id"], draft, row["next_run_at"], row["last_run_at"])


def _reject_past(draft: AutomationDraft, now: dt.datetime | None = None) -> None:
    if draft.enabled and isinstance(draft.trigger, OnceTrigger) and _next(draft, now) is None:
        raise ValueError(text("Seçilen zaman geçmişte kalmış.", "The chosen time is in the past."))


def save(draft: AutomationDraft, automation_id: str | None = None) -> Automation:
    """Create an automation, or replace the one with this id."""
    _reject_past(draft)
    identifier = automation_id or str(uuid.uuid4())
    data = draft.model_dump()
    values = (draft.title, int(draft.enabled), json.dumps(data["trigger"]), json.dumps(data["steps"]), _next(draft))
    db = get_db()
    if automation_id:
        cursor = db.execute(
            "UPDATE automations SET title = ?, enabled = ?, trigger_json = ?, steps_json = ?, next_run_at = ?, "
            "updated_at = ? WHERE id = ?",
            (*values, _utc(), identifier),
        )
        if cursor.rowcount != 1:
            db.rollback()
            raise LookupError(identifier)
    else:
        db.execute(
            "INSERT INTO automations"
            "(title, enabled, trigger_json, steps_json, next_run_at, id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (*values, identifier, _utc(), _utc()),
        )
    db.commit()
    return get(identifier)


def get(automation_id: str) -> Automation:
    row = get_db().execute("SELECT * FROM automations WHERE id = ?", (automation_id,)).fetchone()
    if row is None:
        raise LookupError(automation_id)
    return _from_row(row)


def list_all(*, enabled_only: bool = False) -> list[Automation]:
    rows = get_db().execute(
        "SELECT * FROM automations WHERE enabled >= ? ORDER BY title COLLATE NOCASE", (int(enabled_only),)
    )
    return [_from_row(row) for row in rows]


def find(name: str) -> Automation:
    """By id or by title, for requests in plain words."""
    wanted = fold(name).strip()
    automations = list_all()
    for matches in (
        [item for item in automations if item.id == name or fold(item.draft.title) == wanted],
        [item for item in automations if wanted and wanted in fold(item.draft.title)],
    ):
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise ValueError("Birden fazla otomasyon eşleşti: " + ", ".join(item.draft.title for item in matches))
    raise LookupError(name)


def set_enabled(automation_id: str, enabled: bool) -> Automation:
    current = get(automation_id)
    return save(current.draft.model_copy(update={"enabled": enabled}), automation_id)


def delete(automation_id: str) -> bool:
    db = get_db()
    cursor = db.execute("DELETE FROM automations WHERE id = ?", (automation_id,))
    db.commit()
    return cursor.rowcount > 0


def claim_due(now: dt.datetime | None = None) -> list[tuple[Automation, float]]:
    """Return due automations with their delay in seconds, and plan their next run.

    Planning before running means a crash can skip a run but never repeat one.
    """
    moment = now or dt.datetime.now(dt.UTC)
    db = get_db()
    rows = db.execute(
        "SELECT * FROM automations WHERE enabled = 1 AND next_run_at IS NOT NULL AND next_run_at <= ?", (_utc(moment),)
    ).fetchall()
    due = []
    for row in rows:
        automation = _from_row(row)
        once = isinstance(automation.draft.trigger, OnceTrigger)
        db.execute(
            "UPDATE automations SET next_run_at = ?, enabled = ? WHERE id = ?",
            (None if once else _next(automation.draft, moment), int(not once), automation.id),
        )
        late = (moment - dt.datetime.fromisoformat(row["next_run_at"])).total_seconds()
        due.append((automation, late))
    if rows:
        db.commit()
    return due


def start_run(automation_id: str, reason: str) -> str:
    run_id = str(uuid.uuid4())
    db = get_db()
    db.execute(
        "INSERT INTO automation_runs(id, automation_id, reason, status, started_at) VALUES (?, ?, ?, 'running', ?)",
        (run_id, automation_id, reason, _utc()),
    )
    db.execute("UPDATE automations SET last_run_at = ? WHERE id = ?", (_utc(), automation_id))
    db.execute(
        "DELETE FROM automation_runs WHERE id NOT IN "
        "(SELECT id FROM automation_runs ORDER BY started_at DESC, rowid DESC LIMIT ?)",
        (KEPT_RUNS,),
    )
    db.commit()
    return run_id


def finish_run(run_id: str, status: str, results: list[dict[str, Any]]) -> None:
    db = get_db()
    db.execute(
        "UPDATE automation_runs SET status = ?, finished_at = ?, results_json = ? WHERE id = ? AND status = 'running'",
        (status, _utc(), json.dumps(results, ensure_ascii=False), run_id),
    )
    db.commit()


def recover_interrupted() -> int:
    db = get_db()
    cursor = db.execute(
        "UPDATE automation_runs SET status = 'interrupted', finished_at = ? WHERE status = 'running'", (_utc(),)
    )
    db.commit()
    return cursor.rowcount


def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    rows = get_db().execute(
        """
        SELECT r.id, r.automation_id, r.reason, r.status, r.started_at, r.finished_at, r.results_json, a.title
        FROM automation_runs r JOIN automations a ON a.id = r.automation_id
        ORDER BY r.started_at DESC, r.rowid DESC LIMIT ?
        """,
        (max(1, min(limit, KEPT_RUNS)),),
    )
    runs = [dict(row) for row in rows]
    for run in runs:
        run["results"] = json.loads(run.pop("results_json"))
    return runs
