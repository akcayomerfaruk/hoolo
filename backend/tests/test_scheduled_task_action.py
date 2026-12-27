import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from actions.scheduled_tasks import scheduled_task_control, update_scheduled_task
from memory.jobs import list_jobs


def test_create_reminder_persists_only_when_windows_sync_succeeds(isolated_db) -> None:
    run_at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    with patch("actions.scheduled_tasks.sync_job") as sync:
        result = asyncio.run(
            scheduled_task_control(
                "create",
                kind="reminder",
                title="Sabah alarmı",
                message="Uyanma zamanı",
                run_at=run_at,
            )
        )

    assert "reminder oluşturuldu" in result
    assert len(list_jobs(statuses=["scheduled"])) == 1
    sync.assert_called_once()


def test_create_reminder_is_cancelled_when_windows_sync_fails(isolated_db) -> None:
    run_at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    with patch("actions.scheduled_tasks.sync_job", side_effect=OSError("izin yok")):
        result = asyncio.run(
            scheduled_task_control(
                "create",
                kind="reminder",
                title="Sabah alarmı",
                run_at=run_at,
            )
        )

    assert result.startswith("Hata:")
    assert list_jobs(statuses=["scheduled"]) == []


def test_update_restores_local_reminder_when_windows_sync_fails(isolated_db) -> None:
    original_run_at = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    next_run_at = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    with patch("actions.scheduled_tasks.sync_job"):
        asyncio.run(
            scheduled_task_control(
                "create",
                kind="reminder",
                title="İlk başlık",
                run_at=original_run_at,
            )
        )
    original = list_jobs(statuses=["scheduled"])[0]

    with patch("actions.scheduled_tasks.sync_job", side_effect=OSError("izin yok")):
        try:
            asyncio.run(
                update_scheduled_task(
                    original["id"],
                    title="Yeni başlık",
                    run_at=next_run_at,
                )
            )
        except OSError:
            pass
        else:
            raise AssertionError("Windows sync failure must be reported")

    restored = list_jobs(statuses=["scheduled"])[0]
    assert restored["title"] == original["title"]
    assert restored["run_at_utc"] == original["run_at_utc"]
