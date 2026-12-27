"""Read and control persistent long-running jobs.

Creating jobs remains intentionally unavailable to the LLM until a bounded
worker and an explicit execution policy exist.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from actions import ToolRisk, tool
from config.settings import Settings
from core.bus import bus
from core.codex_policy import CodexPolicyError, authorize_codex_readonly, configured_codex_roots
from core.codex_workspace import WorkspaceInspectionError, capture_workspace_snapshot
from core.messages import text
from memory.long_jobs import (
    answer_long_job_question,
    create_long_job,
    get_long_job,
    list_long_jobs,
    request_long_job_cancel,
)


def _risk(args: dict[str, Any]) -> ToolRisk:
    action = args.get("action")
    if action == "cancel":
        return "delete"
    if action == "answer":
        return "write"
    return "read"


def _summary(args: dict[str, Any]) -> str:
    action = args.get("action", "list")
    job_id = str(args.get("job_id", ""))[:100]
    if action == "cancel":
        return text(f"Uzun görev iptal edilecek: {job_id}", f"Cancel the long task: {job_id}")
    if action == "answer":
        return text(f"Uzun görevin sorusu yanıtlanacak: {job_id}", f"Answer the question of the long task: {job_id}")
    return text("Uzun görev durumu okunacak.", "Read the state of the long task.")


@tool(
    description=(
        "Uzun süren Hoolo görevlerini listeler, ayrıntısını okur, iptal eder veya "
        "bekleyen kesin bir soruyu yanıtlar. Yeni görev oluşturmaz."
    ),
    parameters={
        "action": {"type": "STRING", "enum": ["list", "get", "cancel", "answer"]},
        "job_id": {"type": "STRING"},
        "question_id": {"type": "STRING"},
        "answer": {"type": "STRING"},
    },
    risk=_risk,
    declared_risks=["read", "write", "delete"],
    approval_summary=_summary,
)
async def long_task_control(
    action: str,
    job_id: str = "",
    question_id: str = "",
    answer: str = "",
) -> str:
    if action == "list":
        jobs = list_long_jobs(limit=50)
        if not jobs:
            return "Uzun görev yok."
        return "\n".join(f"{item['id']} | {item['status']} | {item['title']}" for item in jobs)
    if action == "get":
        job = get_long_job(job_id, include_details=True)
        return "Hata: Uzun görev bulunamadı." if job is None else json.dumps(job, ensure_ascii=False)
    if action == "cancel":
        job = request_long_job_cancel(job_id)
        if job is None:
            return "Hata: İptal edilebilir uzun görev bulunamadı."
        if job["status"] == "running":
            return "İptal sinyali gönderildi; çalışan dış işlem hemen durmayabilir."
        return "Uzun görev iptal edildi."
    if action == "answer":
        job = answer_long_job_question(job_id, question_id, answer)
        if job is None:
            return "Hata: Eşleşen bekleyen görev sorusu bulunamadı."
        bus.emit("long_tasks.queued", job_id=job["id"])
        bus.emit("long_task.updated", job=job)
        return "Yanıt kaydedildi; görev yeniden kuyruğa alındı."
    return "Hata: Bilinmeyen uzun görev eylemi."


@tool(
    description=(
        "İzin verilen bir proje klasöründe kalıcı, salt-okunur Codex kod analizi başlatır. "
        "Dosya değiştirmez; commit, push veya dış mesaj göndermez. Sonuç Uzun Görevler paneline gelir."
    ),
    parameters={
        "objective": {"type": "STRING", "description": "Açık ve sınırlı analiz veya planlama hedefi"},
        "working_directory": {
            "type": "STRING",
            "description": "İzin verilen mutlak proje klasörü; tek kök varsa boş bırakılabilir",
        },
        "title": {"type": "STRING", "description": "Panelde gösterilecek kısa görev başlığı"},
    },
    requires_config=["codex_enabled", "codex_allowed_roots"],
    risk="read",
    timeout_seconds=15,
)
async def codex_readonly_analysis(
    objective: str,
    working_directory: str = "",
    title: str = "Codex proje analizi",
) -> str:
    settings = Settings.load()
    roots = configured_codex_roots(settings)
    selected_directory = working_directory.strip()
    if not selected_directory and len(roots) == 1:
        selected_directory = str(roots[0])
    try:
        scope = authorize_codex_readonly(settings, selected_directory)
    except CodexPolicyError as exc:
        return f"Hata: {exc}"

    clean_objective = " ".join(objective.split())
    clean_title = " ".join(title.split()) or "Codex proje analizi"
    if not clean_objective:
        return "Hata: Codex analiz hedefi boş olamaz."
    if len(clean_objective) > 8_000 or len(clean_title) > 200:
        return "Hata: Codex görev hedefi veya başlığı çok uzun."

    job = create_long_job(
        kind="codex_readonly_analysis",
        title=clean_title,
        objective=clean_objective,
        steps=[
            {"title": "ChatGPT oturumunu ve proje iznini doğrula", "measurable": True},
            {"title": "Salt-okunur Codex analizini çalıştır", "measurable": True},
            {"title": "Doğrulanmış sonucu kaydet", "measurable": True},
        ],
        scope={
            "mode": "analysis_only",
            "allowed_root": str(scope.working_directory),
            "write_access": False,
        },
        permissions=["read_workspace"],
        working_directory=str(scope.working_directory),
        resource_budget={"billing_fallback": False, "max_output_chars": 12_000},
    )
    bus.emit("long_tasks.queued", job_id=job["id"])
    bus.emit("long_task.updated", job=job)
    return f"Codex salt-okunur analizi kuyruğa alındı. Görev kimliği: {job['id']}"


def _workspace_approval(args: dict[str, Any]) -> str:
    title = " ".join(str(args.get("title", "Codex geliştirme görevi")).split())[:160]
    directory = str(args.get("working_directory", "izinli varsayılan proje"))[:260]
    objective = " ".join(str(args.get("objective", "")).split())[:320]
    return text(
        f"Codex bu proje içinde dosya değiştirebilecek. Görev: {title}. Klasör: {directory}. Hedef: {objective}",
        f"Codex may change files in this project. Task: {title}. Folder: {directory}. Goal: {objective}",
    )


@tool(
    description=(
        "Kullanıcı onayından sonra izinli Git projesinde kontrollü Codex geliştirme görevi başlatır. "
        "Önce salt-okunur kapsam kontrolü yapar; sonra yalnızca proje içinde yazabilir. Ağ, commit, "
        "push, branch ve destructive komutlar yasaktır."
    ),
    parameters={
        "objective": {"type": "STRING", "description": "Açık geliştirme hedefi ve kabul ölçütleri"},
        "working_directory": {
            "type": "STRING",
            "description": "İzin verilen mutlak Git proje kökü; tek kök varsa boş bırakılabilir",
        },
        "title": {"type": "STRING", "description": "Onay penceresi ve panel için kısa başlık"},
    },
    requires_config=["codex_enabled", "codex_allowed_roots"],
    risk="write",
    approval_summary=_workspace_approval,
    timeout_seconds=15,
)
async def codex_workspace_task(
    objective: str,
    working_directory: str = "",
    title: str = "Codex geliştirme görevi",
) -> str:
    settings = Settings.load()
    roots = configured_codex_roots(settings)
    selected_directory = working_directory.strip()
    if not selected_directory and len(roots) == 1:
        selected_directory = str(roots[0])
    try:
        scope = authorize_codex_readonly(settings, selected_directory)
        await asyncio.to_thread(capture_workspace_snapshot, scope.working_directory)
    except (CodexPolicyError, WorkspaceInspectionError) as exc:
        return f"Hata: {exc}"

    clean_objective = " ".join(objective.split())
    clean_title = " ".join(title.split()) or "Codex geliştirme görevi"
    if not clean_objective:
        return "Hata: Codex geliştirme hedefi boş olamaz."
    if len(clean_objective) > 8_000 or len(clean_title) > 200:
        return "Hata: Codex görev hedefi veya başlığı çok uzun."

    job = create_long_job(
        kind="codex_workspace_write",
        title=clean_title,
        objective=clean_objective,
        steps=[
            {"title": "ChatGPT oturumunu ve proje iznini doğrula", "measurable": True},
            {"title": "Salt-okunur kapsam ve karar kontrolü yap", "measurable": True},
            {"title": "Onaylı workspace değişikliklerini uygula", "measurable": True},
            {"title": "Değişiklik ve doğrulama özetini kaydet", "measurable": True},
        ],
        scope={
            "mode": "workspace_write",
            "allowed_root": str(scope.working_directory),
            "network_access": False,
            "commit_push": False,
            "destructive_commands": False,
        },
        permissions=["read_workspace", "write_workspace"],
        working_directory=str(scope.working_directory),
        resource_budget={"billing_fallback": False, "max_output_chars": 12_000, "max_questions": 3},
    )
    bus.emit("long_tasks.queued", job_id=job["id"])
    bus.emit("long_task.updated", job=job)
    return f"Onaylı Codex geliştirme görevi kuyruğa alındı. Görev kimliği: {job['id']}"
