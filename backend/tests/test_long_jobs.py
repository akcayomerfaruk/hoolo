from __future__ import annotations

from datetime import UTC, datetime, timedelta

import memory.db as db_module
from memory.long_jobs import (
    answer_long_job_question,
    append_long_job_event,
    ask_long_job_question,
    calculate_long_job_progress,
    claim_next_long_job,
    create_long_job,
    finish_long_job,
    get_long_job,
    heartbeat_long_job,
    recover_stale_long_jobs,
    request_long_job_cancel,
    update_long_job_step,
)


def utc_at(second: int = 0) -> datetime:
    return datetime(2030, 1, 1, 8, 0, second, tzinfo=UTC)


def create_sample_job(*, now: datetime, measurable: bool = True):
    return create_long_job(
        kind="analysis",
        title="Hoolo analizi",
        objective="Projeyi güvenli biçimde incele",
        scope={"project": "hoolo"},
        permissions=["read_workspace"],
        resource_budget={"max_minutes": 30},
        steps=[
            {"title": "Dosyaları incele", "measurable": measurable},
            {"title": "Sonucu raporla", "measurable": True},
        ],
        now=now,
    )


def test_long_job_persists_scope_steps_events_and_real_progress(isolated_db) -> None:
    now = utc_at()
    job = create_sample_job(now=now)
    assert job["status"] == "queued"
    assert job["scope"] == {"project": "hoolo"}
    assert job["permissions"] == ["read_workspace"]
    assert len(job["steps"]) == 2
    assert job["events"][0]["kind"] == "created"
    assert job["progress"] == {"measurable": True, "completed": 0, "total": 2, "percent": 0}

    claimed = claim_next_long_job("worker-1", now=now + timedelta(seconds=1))
    step = claimed["steps"][0]
    assert (
        update_long_job_step(job["id"], step["id"], "worker-1", status="running", now=now + timedelta(seconds=2))
        is not None
    )
    updated = update_long_job_step(
        job["id"], step["id"], "worker-1", status="completed", summary="ok", now=now + timedelta(seconds=3)
    )
    assert updated["progress"]["percent"] == 50


def test_unmeasurable_step_never_produces_fake_percentage(isolated_db) -> None:
    job = create_sample_job(now=utc_at(), measurable=False)
    assert calculate_long_job_progress(job["id"]) == {
        "measurable": False,
        "completed": 0,
        "total": 2,
        "percent": None,
    }


def test_claim_is_exclusive_and_heartbeat_requires_owner(isolated_db) -> None:
    now = utc_at()
    job = create_sample_job(now=now)
    first = claim_next_long_job("worker-1", now=now + timedelta(seconds=1))
    second = claim_next_long_job("worker-2", now=now + timedelta(seconds=1))
    assert first["id"] == job["id"]
    assert second is None
    assert heartbeat_long_job(job["id"], "worker-2", now=now + timedelta(seconds=2)) is False
    assert heartbeat_long_job(job["id"], "worker-1", now=now + timedelta(seconds=2)) is True


def test_stale_worker_is_recovered_without_completing_job(isolated_db) -> None:
    now = utc_at()
    job = create_sample_job(now=now)
    claim_next_long_job("worker-lost", now=now + timedelta(seconds=1))
    assert recover_stale_long_jobs(stale_after=timedelta(seconds=30), now=now + timedelta(seconds=32)) == 1
    recovered = get_long_job(job["id"], include_details=True)
    assert recovered["status"] == "queued"
    assert recovered["finished_at"] is None
    assert any(event["kind"] == "worker_lost" for event in recovered["events"])


def test_question_answer_is_correlated_to_exact_job_and_question(isolated_db) -> None:
    now = utc_at()
    first = create_sample_job(now=now)
    second = create_long_job(
        kind="analysis",
        title="İkinci görev",
        objective="İkinci hedef",
        steps=[],
        now=now + timedelta(seconds=1),
    )
    claim_next_long_job("worker-1", now=now + timedelta(seconds=2))
    waiting = ask_long_job_question(
        first["id"], "worker-1", "Hangi klasör?", question_id="question-1", now=now + timedelta(seconds=3)
    )
    assert waiting["status"] == "waiting_for_user"
    assert answer_long_job_question(second["id"], "question-1", "Yanlış cevap", now=now + timedelta(seconds=4)) is None
    assert (
        answer_long_job_question(first["id"], "wrong-question", "Yanlış cevap", now=now + timedelta(seconds=4)) is None
    )
    answered = answer_long_job_question(first["id"], "question-1", "Hoolo klasörü", now=now + timedelta(seconds=5))
    assert answered["status"] == "queued"
    assert answered["pending_question_id"] is None


def test_cancel_signal_is_honest_for_running_external_work(isolated_db) -> None:
    now = utc_at()
    job = create_sample_job(now=now)
    claim_next_long_job("worker-1", now=now + timedelta(seconds=1))
    cancellation = request_long_job_cancel(job["id"], now=now + timedelta(seconds=2))
    assert cancellation["status"] == "running"
    assert cancellation["cancel_requested"] is True
    assert "hemen durmayabilir" in cancellation["events"][-1]["message"]
    finished = finish_long_job(
        job["id"], "worker-1", outcome="completed", summary="Dış çağrı döndü", now=now + timedelta(seconds=3)
    )
    assert finished["status"] == "cancelled"
    assert all(step["status"] == "cancelled" for step in finished["steps"])


def test_terminal_job_cannot_be_claimed_or_finished_twice(isolated_db) -> None:
    now = utc_at()
    job = create_sample_job(now=now)
    claimed = claim_next_long_job("worker-1", now=now + timedelta(seconds=1))
    for offset, step in enumerate(claimed["steps"], start=2):
        assert (
            update_long_job_step(
                job["id"], step["id"], "worker-1", status="completed", now=now + timedelta(seconds=offset)
            )
            is not None
        )
    finished = finish_long_job(
        job["id"], "worker-1", outcome="completed", summary="Bitti", now=now + timedelta(seconds=4)
    )
    assert finished["status"] == "completed"
    assert finish_long_job(job["id"], "worker-1", outcome="completed", now=now + timedelta(seconds=5)) is None
    assert claim_next_long_job("worker-2", now=now + timedelta(seconds=6)) is None


def test_job_cannot_report_completed_while_steps_are_unfinished(isolated_db) -> None:
    now = utc_at()
    job = create_sample_job(now=now)
    claim_next_long_job("worker-1", now=now + timedelta(seconds=1))

    assert (
        finish_long_job(
            job["id"], "worker-1", outcome="completed", summary="Erken sonuç", now=now + timedelta(seconds=2)
        )
        is None
    )
    current = get_long_job(job["id"], include_details=True)
    assert current["status"] == "running"
    assert current["finished_at"] is None


def test_events_with_same_timestamp_keep_insertion_order(isolated_db) -> None:
    now = utc_at()
    job = create_sample_job(now=now)
    claim_next_long_job("worker-1", now=now)
    assert append_long_job_event(job["id"], "worker-1", "first", "İlk olay", now=now)
    assert append_long_job_event(job["id"], "worker-1", "second", "İkinci olay", now=now)
    detail = get_long_job(job["id"], include_details=True)
    kinds = [event["kind"] for event in detail["events"]]
    assert kinds[-2:] == ["first", "second"]


def test_queued_job_survives_database_reopen(isolated_db) -> None:
    job = create_sample_job(now=utc_at())
    connection = db_module._local.conn
    connection.close()
    delattr(db_module._local, "conn")
    db_module.init_db(isolated_db)

    restored = get_long_job(job["id"], include_details=True)
    assert restored is not None
    assert restored["status"] == "queued"
    assert [step["title"] for step in restored["steps"]] == ["Dosyaları incele", "Sonucu raporla"]
