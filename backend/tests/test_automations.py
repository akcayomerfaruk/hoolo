from __future__ import annotations

import asyncio
import datetime as dt
import json
import sqlite3
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from pydantic import ValidationError

import memory.db as database
from actions.automations import create_automation, manage_automations
from automations import store
from automations.engine import GRACE_SECONDS, AutomationEngine
from automations.model import AutomationDraft, ScheduleTrigger, describe, explain_validation
from automations.schedule import next_run
from automations.sensors import program_is_open
from automations.steps import StepFailed, StepRunner
from config.settings import Settings
from core.bus import bus
from core.messages import set_language


def draft(trigger: dict[str, Any], *steps: dict[str, Any], **extra: Any) -> AutomationDraft:
    steps = steps or ({"kind": "say", "text": "merhaba"},)
    return AutomationDraft.model_validate({"title": "Deneme", "trigger": trigger, "steps": list(steps), **extra})


class FakeSensors:
    def __init__(self) -> None:
        self.programs: list[tuple[str, str]] = []
        self.folder: dict[str, tuple[int, float]] = {}
        self.charge: tuple[int, bool] | None = (80, False)

    def battery(self) -> tuple[int, bool] | None:
        return self.charge

    def open_programs(self) -> list[tuple[str, str]]:
        return self.programs

    def files(self, _folder: str) -> dict[str, tuple[int, float]]:
        return dict(self.folder)


class FakeRunner:
    def __init__(self) -> None:
        self.done: list[tuple[str, dict[str, str]]] = []
        self.fail: set[str] = set()
        self.block: asyncio.Event | None = None

    async def run(self, step: Any, values: dict[str, str]) -> str:
        if self.block is not None:
            await self.block.wait()
        if step.kind in self.fail:
            raise StepFailed("olmadı")
        self.done.append((step.kind, values))
        return "tamam"


def make_engine() -> tuple[AutomationEngine, FakeRunner, FakeSensors]:
    runner, sensors = FakeRunner(), FakeSensors()
    return AutomationEngine(runner, sensors=sensors), runner, sensors  # type: ignore[arg-type]


async def settle(engine: AutomationEngine) -> None:
    await asyncio.gather(*engine._runs.values(), return_exceptions=True)


# ── Model ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("trigger", "steps"),
    [
        ({"kind": "schedule", "time": "24:00", "days": [0]}, None),
        ({"kind": "schedule", "time": "09:00", "days": []}, None),
        ({"kind": "interval", "minutes": 1}, None),
        ({"kind": "shell", "command": "whoami"}, None),
        ({"kind": "manual"}, [{"kind": "shell", "command": "whoami"}]),
        ({"kind": "manual"}, [{"kind": "open_url", "url": "file:///C:/Windows"}]),
        ({"kind": "manual"}, [{"kind": "open_url", "url": "http://192.168.1.1"}]),
        ({"kind": "manual"}, [{"kind": "say", "text": "x", "extra": 1}]),
        ({"kind": "manual"}, [{"kind": "power", "action": "shutdown"}, {"kind": "say", "text": "x"}]),
        ({"kind": "manual"}, []),
    ],
)
def test_unsafe_or_incomplete_automations_are_rejected(trigger: dict[str, Any], steps: Any) -> None:
    with pytest.raises(ValidationError) as caught:
        AutomationDraft.model_validate(
            {"title": "x", "trigger": trigger, "steps": [{"kind": "say", "text": "x"}] if steps is None else steps}
        )
    assert explain_validation(caught.value)


def test_description_is_readable_in_both_languages() -> None:
    item = draft(
        {"kind": "schedule", "time": "09:00", "days": [4, 0, 1, 2, 3]},
        {"kind": "open_app", "name": "Outlook"},
        {"kind": "power", "action": "shutdown"},
    )
    assert "Hafta içi her gün 09:00" in describe(item)
    assert "60 saniye önce uyarır" in describe(item)
    set_language("en")
    try:
        assert "Weekdays at 09:00" in describe(item)
        assert "Open Outlook" in describe(item)
    finally:
        set_language("tr")


# ── Schedule ──────────────────────────────────────────────────────────────


def test_schedule_finds_the_next_chosen_weekday_in_local_time() -> None:
    trigger = ScheduleTrigger(kind="schedule", time="09:00", days=[0, 1, 2, 3, 4])
    friday = dt.datetime(2026, 12, 25, 9, 0).astimezone()
    following = next_run(trigger, friday.astimezone(dt.UTC))
    assert following is not None
    assert following.astimezone().replace(tzinfo=None) == dt.datetime(2026, 12, 28, 9, 0)
    earlier = next_run(trigger, friday - dt.timedelta(minutes=1))
    assert earlier == friday


def test_once_runs_a_single_time_and_the_past_is_refused(isolated_db: Path) -> None:
    now = dt.datetime.now(dt.UTC)
    saved = store.save(draft({"kind": "once", "at": (now + dt.timedelta(minutes=5)).isoformat()}))
    due = store.claim_due(now + dt.timedelta(minutes=6))
    assert [item.id for item, _late in due] == [saved.id]
    assert store.claim_due(now + dt.timedelta(hours=1)) == []
    assert store.get(saved.id).draft.enabled is False
    with pytest.raises(ValueError, match="geçmişte"):
        store.save(draft({"kind": "once", "at": "2020-01-01T10:00"}))


# ── Engine ────────────────────────────────────────────────────────────────


def make_due(automation: store.Automation, minutes_ago: float) -> None:
    moment = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=minutes_ago)
    database.get_db().execute(
        "UPDATE automations SET next_run_at = ? WHERE id = ?", (moment.isoformat(timespec="seconds"), automation.id)
    )
    database.get_db().commit()


def test_due_automation_runs_once_and_records_every_step(isolated_db: Path) -> None:
    async def scenario() -> None:
        engine, runner, _sensors = make_engine()
        runner.fail = {"open_app"}
        saved = store.save(
            draft(
                {"kind": "interval", "minutes": 30},
                {"kind": "open_app", "name": "Yok"},
                {"kind": "say", "text": "yine de devam"},
            )
        )
        make_due(saved, 1)
        await engine.check(1)
        await engine.check(1)
        await settle(engine)
        runs = store.list_runs()
        assert [(run["status"], run["reason"]) for run in runs] == [("completed", "interval")]
        assert [item["ok"] for item in runs[0]["results"]] == [False, True]
        assert runs[0]["results"][0]["message"] == "olmadı"

    asyncio.run(scenario())


def test_a_long_overdue_run_is_reported_instead_of_started(isolated_db: Path) -> None:
    async def scenario() -> None:
        engine, runner, _sensors = make_engine()
        make_due(store.save(draft({"kind": "interval", "minutes": 30})), GRACE_SECONDS / 60 + 5)
        await engine.check(1)
        await settle(engine)
        assert runner.done == []
        assert [run["status"] for run in store.list_runs()] == ["missed"]

    asyncio.run(scenario())


def test_opening_a_program_triggers_once_per_opening(isolated_db: Path) -> None:
    async def scenario() -> None:
        engine, runner, sensors = make_engine()
        store.save(draft({"kind": "app", "name": "Spotify"}))
        sensors.programs = [("Spotify", "Spotify")]
        await engine.check(3)  # Already open when Hoolo started looking.
        for programs in ([], [("Spotify", "Spotify")], [("Spotify", "Spotify")], [], [("Spotify", "Spotify")]):
            sensors.programs = programs
            await engine.check(3)
            await settle(engine)
        assert len(runner.done) == 2

    asyncio.run(scenario())


def test_only_finished_new_files_trigger(isolated_db: Path) -> None:
    async def scenario() -> None:
        engine, runner, sensors = make_engine()
        store.save(draft({"kind": "folder", "path": "İndirilenler", "extensions": ["pdf"]}))
        sensors.folder = {"eski.pdf": (10, 1.0)}
        await engine.check(5)
        growing = {"eski.pdf": (10, 1.0), "yeni.pdf": (50, 2.0), "resim.png": (5, 2.0)}
        for size in (50, 90, 90, 90):
            sensors.folder = growing | {"yeni.pdf": (size, 2.0)}
            await engine.check(5)
            await settle(engine)
        assert runner.done == [("say", {"dosya": "yeni.pdf", "file": "yeni.pdf"})]

    asyncio.run(scenario())


def test_low_battery_triggers_again_only_after_charging(isolated_db: Path) -> None:
    async def scenario() -> None:
        engine, runner, sensors = make_engine()
        store.save(draft({"kind": "battery", "below": 20}))
        for charge in ((50, False), (19, False), (18, False), (21, False), (19, False), (30, True), (15, False)):
            sensors.charge = charge
            await engine.check(30)
            await settle(engine)
        assert len(runner.done) == 2

    asyncio.run(scenario())


def test_startup_and_alarm_triggers(isolated_db: Path) -> None:
    async def scenario() -> None:
        engine, runner, _sensors = make_engine()
        store.save(draft({"kind": "startup"}))
        store.save(draft({"kind": "startup"}, enabled=False))
        store.save(draft({"kind": "alarm"}))
        await engine.start()
        await settle(engine)
        assert len(runner.done) == 1
        await engine.alarm_dismissed()
        await settle(engine)
        await engine.stop()
        assert len(runner.done) == 2

    asyncio.run(scenario())


def test_running_automation_can_be_cancelled_and_not_started_twice(isolated_db: Path) -> None:
    async def scenario() -> None:
        engine, runner, _sensors = make_engine()
        runner.block = asyncio.Event()
        saved = store.save(draft({"kind": "manual"}))
        await engine.run_now(saved.id)
        with pytest.raises(ValueError, match="zaten"):
            await engine.run_now(saved.id)
        await asyncio.sleep(0)
        assert engine.cancel(saved.id)
        await settle(engine)
        assert store.list_runs()[0]["status"] == "cancelled"

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("name", "programs", "expected"),
    [
        ("Visual Studio Code", [("Code", "app.py - hoolo - Visual Studio Code")], True),
        ("chrome", [("chrome", "Haberler - Google Chrome")], True),
        ("Spotify", [("chrome", "Spotify nasıl kullanılır - Google Chrome")], False),
        ("Hesap Makinesi", [("ApplicationFrameHost", "Hesap Makinesi")], True),
    ],
)
def test_program_names_match_real_windows(name: str, programs: list[tuple[str, str]], expected: bool) -> None:
    assert program_is_open(name, programs) is expected


# ── Steps ─────────────────────────────────────────────────────────────────


def runner_with(spoken: list[str]) -> StepRunner:
    async def speak(words: str) -> None:
        spoken.append(words)

    async def ask(prompt: str) -> str:
        return f"yanıt: {prompt}"

    return StepRunner(Settings(default_location="İzmir"), speak=speak, ask=ask)


def test_steps_use_the_computer_through_one_boundary(isolated_db: Path) -> None:
    spoken: list[str] = []
    runner = runner_with(spoken)
    item = draft(
        {"kind": "manual"},
        {"kind": "volume", "level": 30},
        {"kind": "say", "text": "Geldi: {dosya}"},
        {"kind": "ask", "prompt": "özetle"},
        {"kind": "layout", "name": "yok"},
        {"kind": "power", "action": "shutdown"},
    )

    async def scenario() -> list[str]:
        results = []
        for step in item.steps:
            try:
                results.append(await runner.run(step, {"dosya": "a.pdf"}))
            except StepFailed as exc:
                results.append(f"! {exc}")
        return results

    with (
        patch("automations.steps.system.set_volume") as volume,
        patch("automations.steps.power.power", return_value="kapanacak") as power,
    ):
        results = asyncio.run(scenario())
    volume.assert_called_once_with(30)
    power.assert_called_once_with("shutdown", 60)
    assert spoken == ["Geldi: a.pdf", "yanıt: özetle"]
    assert results[3].startswith("! 'yok'")


def test_briefing_keeps_going_when_one_source_is_missing(isolated_db: Path) -> None:
    spoken: list[str] = []
    step = draft({"kind": "manual"}, {"kind": "briefing", "items": ["greeting", "calendar", "todos"]}).steps[0]
    result = asyncio.run(runner_with(spoken).run(step, {}))
    assert "yapılacak iş yok" in spoken[0]
    assert "Google hesabı bağlı değil" in result and "Google" not in spoken[0]


# ── Assistant tools ───────────────────────────────────────────────────────


def test_assistant_can_create_run_and_delete(isolated_db: Path) -> None:
    started: list[str] = []
    bus.on("automation.run", lambda automation_id: started.append(automation_id))
    steps = [{"kind": "open_app", "name": "Spotify"}]
    created = asyncio.run(create_automation("Müzik zamanı", {"kind": "schedule", "time": "18:00", "days": [4]}, steps))
    assert "Cum 18:00" in created
    assert "Hata" in asyncio.run(create_automation("x", {"kind": "schedule", "time": "99:00", "days": [4]}, steps))
    asyncio.run(manage_automations("run", "müzik"))
    assert started == [store.list_all()[-1].id] or started[0] in {item.id for item in store.list_all()}
    asyncio.run(manage_automations("delete", "Müzik zamanı"))
    assert "Müzik" not in asyncio.run(manage_automations("list"))


# ── Migration ─────────────────────────────────────────────────────────────


def test_the_old_morning_routine_becomes_an_automation(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    connection = sqlite3.connect(path)
    with patch.object(database, "MIGRATIONS", database.MIGRATIONS[:10]):
        database._apply_migrations(connection)
    connection.executescript(
        """
        UPDATE routines SET enabled = 1;
        UPDATE routine_steps SET enabled = 0 WHERE kind = 'weather';
        INSERT INTO routine_runs VALUES ('run-1', 'morning-routine', 'alarm_dismissed', 'job', 'completed',
                                         '2026-08-01T07:00:00Z', '2026-08-01T07:00:05Z', 'Günaydın "Ömer"', '');
        INSERT INTO sessions(id) VALUES (1);
        INSERT INTO messages(session_id, role, content) VALUES (1, 'user', 'Şirketteki toplantı');
        """
    )
    database._apply_migrations(connection)
    connection.row_factory = sqlite3.Row
    row = connection.execute("SELECT * FROM automations").fetchone()
    assert (row["title"], row["enabled"]) == ("Sabah rutini", 1)
    moved = AutomationDraft.model_validate(
        {"title": row["title"], "trigger": json.loads(row["trigger_json"]), "steps": json.loads(row["steps_json"])}
    )
    assert moved.trigger.kind == "alarm"
    assert moved.steps[0].items == ["greeting", "time"]  # type: ignore[union-attr]
    run = connection.execute("SELECT * FROM automation_runs").fetchone()
    assert json.loads(run["results_json"])[0]["message"] == 'Günaydın "Ömer"'
    found = connection.execute("SELECT rowid FROM messages_fts WHERE messages_fts MATCH 'sirketteki'").fetchall()
    assert len(found) == 1
    connection.close()


def test_data_from_a_newer_version_is_left_alone(tmp_path: Path) -> None:
    connection = sqlite3.connect(tmp_path / "newer.db")
    connection.executescript("CREATE TABLE schema_version(version INTEGER); INSERT INTO schema_version VALUES (999);")
    with pytest.raises(RuntimeError, match="daha yeni"):
        database._apply_migrations(connection)
    connection.close()
