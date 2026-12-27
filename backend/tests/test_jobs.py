from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from core.scheduler import SchedulerService
from memory.db import MIGRATIONS, get_db
from memory.jobs import (
    cancel_job,
    claim_due_jobs,
    create_job,
    finish_job_run,
    get_job,
    list_jobs,
    recover_interrupted_jobs,
    update_job,
)


def utc_at(second: int = 0) -> datetime:
    return datetime(2030, 1, 1, 8, 0, second, tzinfo=UTC)


def test_migration_creates_job_tables(isolated_db) -> None:
    conn = get_db()
    version = conn.execute("SELECT version FROM schema_version").fetchone()[0]
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}

    assert version == len(MIGRATIONS)
    assert {
        "scheduled_jobs",
        "job_runs",
        "automations",
        "automation_runs",
        "notes",
        "long_running_jobs",
        "long_job_steps",
        "long_job_events",
    }.issubset(tables)


def test_job_lifecycle_is_persistent_and_claim_is_atomic(isolated_db) -> None:
    now = utc_at()
    job = create_job(
        kind="notification",
        title="Sabah özeti",
        payload={"message": "Günaydın"},
        run_at=now + timedelta(seconds=5),
        timezone_name="Europe/Istanbul",
        now=now,
    )

    assert get_job(job["id"])["payload"] == {"message": "Günaydın"}
    assert list_jobs(statuses=["scheduled"])[0]["id"] == job["id"]
    assert claim_due_jobs(now=now + timedelta(seconds=4)) == []

    claimed = claim_due_jobs(now=now + timedelta(seconds=5))
    assert len(claimed) == 1
    assert claimed[0]["status"] == "running"
    assert claim_due_jobs(now=now + timedelta(seconds=6)) == []

    finished = finish_job_run(
        job["id"],
        claimed[0]["run_id"],
        outcome="completed",
        result_summary="gösterildi",
        now=now + timedelta(seconds=7),
    )
    assert finished["status"] == "completed"
    assert get_db().execute("SELECT COUNT(*) FROM job_runs").fetchone()[0] == 1


def test_job_update_cancel_and_validation(isolated_db) -> None:
    now = utc_at()
    job = create_job(
        kind="notification",
        title="İlk başlık",
        payload={},
        run_at=now + timedelta(hours=1),
        timezone_name="Europe/Istanbul",
        now=now,
    )
    updated = update_job(
        job["id"],
        title="Yeni başlık",
        run_at=now + timedelta(hours=2),
        now=now,
    )
    assert updated["title"] == "Yeni başlık"
    assert updated["run_at_utc"] == "2030-01-01T10:00:00Z"

    cancelled = cancel_job(job["id"], now=now)
    assert cancelled["status"] == "cancelled"
    assert claim_due_jobs(now=now + timedelta(days=1)) == []
    assert cancel_job(job["id"], now=now) is None

    with pytest.raises(ValueError, match="gelecekte"):
        create_job(
            kind="notification",
            title="Geçmiş",
            payload={},
            run_at=now,
            timezone_name="Europe/Istanbul",
            now=now,
        )
    with pytest.raises(ValueError, match="Saat dilimi"):
        create_job(
            kind="notification",
            title="Yanlış timezone",
            payload={},
            run_at=now + timedelta(hours=1),
            timezone_name="Mars/Olympus",
            now=now,
        )


def test_offset_aware_time_is_normalized_to_utc(isolated_db) -> None:
    job = create_job(
        kind="notification",
        title="İstanbul saati",
        payload={},
        run_at="2030-01-01T11:01:00+03:00",
        timezone_name="Europe/Istanbul",
        now=utc_at(),
    )

    assert job["run_at_utc"] == "2030-01-01T08:01:00Z"


def test_interrupted_job_is_requeued_with_run_history(isolated_db) -> None:
    now = utc_at()
    job = create_job(
        kind="notification",
        title="Yarım kalan",
        payload={},
        run_at=now + timedelta(seconds=1),
        timezone_name="UTC",
        now=now,
    )
    claimed = claim_due_jobs(now=now + timedelta(seconds=2))
    assert claimed[0]["id"] == job["id"]

    assert recover_interrupted_jobs(now=now + timedelta(seconds=3)) == 1
    recovered = get_job(job["id"])
    assert recovered["status"] == "scheduled"
    assert "yeniden planlandı" in recovered["last_error"]
    run = get_db().execute("SELECT outcome FROM job_runs").fetchone()
    assert run["outcome"] == "interrupted"


class SchedulerServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_executes_registered_handler_and_emits_completion(self) -> None:
        now = utc_at()
        job = create_job(
            kind="notification",
            title="Çalıştır",
            payload={"message": "hazır"},
            run_at=now + timedelta(seconds=1),
            timezone_name="UTC",
            now=now,
        )
        claimed = claim_due_jobs(now=now + timedelta(seconds=1))
        handled: list[str] = []
        service = SchedulerService(poll_interval=0.01)

        async def handler(item):
            handled.append(item["id"])
            return "tamam"

        service.register_handler("notification", handler)
        with patch("core.scheduler.bus.emit") as emit:
            await service._execute(claimed[0])

        self.assertEqual(handled, [job["id"]])
        self.assertEqual(get_job(job["id"])["status"], "completed")
        self.assertTrue(any(call.args[0] == "job.completed" for call in emit.call_args_list))
