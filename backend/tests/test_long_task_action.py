from __future__ import annotations

import asyncio
import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import actions
from actions.long_tasks import codex_readonly_analysis, codex_workspace_task, long_task_control
from config.settings import Settings
from memory.long_jobs import ask_long_job_question, claim_next_long_job, create_long_job


def create_job():
    return create_long_job(
        kind="analysis",
        title="Proje analizi",
        objective="Projeyi incele",
        steps=[],
    )


def initialize_git_repo(directory: str) -> None:
    root = Path(directory)
    subprocess.run(["git", "init", str(root)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "hoolo@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Hoolo Tests"], check=True)
    (root / "README.md").write_text("test\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-m", "initial"], check=True, capture_output=True)


def test_long_task_tool_has_bounded_risk_contract(isolated_db) -> None:
    actions.initialize_tools()
    definition = actions.get_tool("long_task_control")
    assert definition is not None
    assert definition.resolve_risk({"action": "list"}) == "read"
    assert definition.resolve_risk({"action": "get"}) == "read"
    assert definition.resolve_risk({"action": "answer"}) == "write"
    assert definition.resolve_risk({"action": "cancel"}) == "delete"


def test_codex_analysis_tool_is_read_only_and_requires_explicit_config(isolated_db) -> None:
    actions.initialize_tools(Settings())
    definition = actions.get_tool("codex_readonly_analysis")
    assert definition is not None
    assert definition.resolve_risk({}) == "read"
    assert definition.enabled is False
    assert "codex_enabled" in definition.disabled_reason


def test_codex_analysis_creates_bounded_persistent_job(isolated_db) -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        settings = Settings(codex_enabled=True, codex_allowed_roots=temp_dir)
        with (
            patch("actions.long_tasks.Settings.load", return_value=settings),
            patch("actions.long_tasks.bus.emit") as emit,
        ):
            result = asyncio.run(codex_readonly_analysis("Bağımlılıkları analiz et"))

    job_id = result.rsplit(": ", 1)[-1]
    detail = json.loads(asyncio.run(long_task_control("get", job_id=job_id)))
    assert detail["kind"] == "codex_readonly_analysis"
    assert detail["permissions"] == ["read_workspace"]
    assert detail["scope"]["write_access"] is False
    assert detail["resource_budget"]["billing_fallback"] is False
    assert len(detail["steps"]) == 3
    assert emit.call_args_list[0].args == ("long_tasks.queued",)


def test_codex_analysis_rejects_directory_outside_allowlist(isolated_db) -> None:
    with tempfile.TemporaryDirectory() as allowed, tempfile.TemporaryDirectory() as denied:
        settings = Settings(codex_enabled=True, codex_allowed_roots=allowed)
        with patch("actions.long_tasks.Settings.load", return_value=settings):
            result = asyncio.run(codex_readonly_analysis("Analiz et", working_directory=denied))
    assert result.startswith("Hata:")


def test_codex_workspace_tool_requires_write_approval_and_creates_bounded_job(isolated_db) -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        initialize_git_repo(temp_dir)
        settings = Settings(codex_enabled=True, codex_allowed_roots=temp_dir)
        actions.initialize_tools(settings)
        definition = actions.get_tool("codex_workspace_task")
        assert definition is not None
        assert definition.resolve_risk({}) == "write"
        assert "Dosyayı düzenle" in definition.summarize({"objective": "Dosyayı düzenle"})

        with (
            patch("actions.long_tasks.Settings.load", return_value=settings),
            patch("actions.long_tasks.bus.emit"),
        ):
            result = asyncio.run(codex_workspace_task("README dosyasına başlık ekle"))

    job_id = result.rsplit(": ", 1)[-1]
    detail = json.loads(asyncio.run(long_task_control("get", job_id=job_id)))
    assert detail["kind"] == "codex_workspace_write"
    assert detail["permissions"] == ["read_workspace", "write_workspace"]
    assert detail["scope"]["network_access"] is False
    assert detail["scope"]["commit_push"] is False
    assert detail["resource_budget"]["billing_fallback"] is False
    assert len(detail["steps"]) == 4


def test_long_task_tool_lists_gets_and_cancels(isolated_db) -> None:
    job = create_job()
    assert job["id"] in asyncio.run(long_task_control("list"))
    detail = json.loads(asyncio.run(long_task_control("get", job_id=job["id"])))
    assert detail["objective"] == "Projeyi incele"
    assert asyncio.run(long_task_control("cancel", job_id=job["id"])) == "Uzun görev iptal edildi."


def test_long_task_answer_requires_exact_pending_question(isolated_db) -> None:
    job = create_job()
    claim_next_long_job("worker-1")
    ask_long_job_question(job["id"], "worker-1", "Hangi klasör?", question_id="q-1")
    assert "Hata:" in asyncio.run(long_task_control("answer", job_id=job["id"], question_id="wrong", answer="Hoolo"))
    assert (
        asyncio.run(long_task_control("answer", job_id=job["id"], question_id="q-1", answer="Hoolo"))
        == "Yanıt kaydedildi; görev yeniden kuyruğa alındı."
    )
