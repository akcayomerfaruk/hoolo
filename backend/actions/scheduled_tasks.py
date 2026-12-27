"""Alarm and reminder tools backed by the persistent scheduler store."""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from actions import ToolRisk, tool
from core.windows_scheduler import remove_job, sync_job
from memory.jobs import (
    cancel_job,
    create_job,
    get_job,
    list_jobs,
    restore_scheduled_job,
    update_job,
)


def _risk(args: dict[str, Any]) -> ToolRisk:
    action = args.get("action")
    if action == "list":
        return "read"
    if action == "cancel":
        return "delete"
    return "write"


def _summary(args: dict[str, Any]) -> str:
    action = args.get("action", "create")
    if action == "create":
        return f"{args.get('kind', 'hatırlatıcı')} oluşturulacak: {args.get('title', '')} — {args.get('run_at', '')}"
    if action == "update":
        return f"Zamanlanmış görev güncellenecek: {args.get('job_id', '')}"
    if action == "cancel":
        return f"Zamanlanmış görev iptal edilecek: {args.get('job_id', '')}"
    return "Zamanlanmış görevler listelenecek."


@tool(
    description=(
        "Bilgisayarda kalıcı alarm veya hatırlatıcı oluşturur, listeler, günceller ya da iptal eder. "
        "Tarih belirsizse kullanıcıya soru sor; run_at alanına saat dilimli ISO-8601 gönder."
    ),
    parameters={
        "action": {"type": "STRING", "enum": ["create", "list", "update", "cancel"]},
        "kind": {"type": "STRING", "enum": ["reminder"]},
        "title": {"type": "STRING"},
        "message": {"type": "STRING"},
        "run_at": {"type": "STRING", "description": "Saat dilimli ISO-8601 tarih"},
        "timezone": {"type": "STRING", "description": "Varsayılan Europe/Istanbul"},
        "job_id": {"type": "STRING"},
    },
    risk=_risk,
    declared_risks=["read", "write", "delete"],
    approval_summary=_summary,
)
async def scheduled_task_control(
    action: str,
    kind: str = "reminder",
    title: str = "",
    message: str = "",
    run_at: str = "",
    timezone: str = "Europe/Istanbul",
    job_id: str = "",
) -> str:
    if action == "list":
        jobs = list_jobs(statuses=["scheduled", "running"], limit=50)
        if not jobs:
            return "Aktif alarm veya hatırlatıcı yok."
        return "\n".join(
            f"{item['id']} | {item['kind']} | {item['title']} | {item['run_at_utc']} | {item['status']}"
            for item in jobs
        )
    if action == "create":
        if kind != "reminder":
            return "Hata: Alarm için Windows Saat aracını kullan; bu zamanlayıcı yalnız hatırlatıcı içindir."
        job = create_job(
            kind=kind,
            title=title,
            payload={"message": message or title},
            run_at=run_at,
            timezone_name=timezone,
        )
        try:
            await asyncio.to_thread(sync_job, job)
        except (OSError, ValueError) as exc:
            cancel_job(job["id"])
            return f"Hata: Windows zamanlayıcı kaydı oluşturulamadı; görev etkinleştirilmedi. {exc}"
        return f"{kind} oluşturuldu. Kimlik: {job['id']}. Zaman: {job['run_at_utc']}."
    if action == "update":
        try:
            updated = await update_scheduled_task(
                job_id,
                title=title or None,
                payload={"message": message} if message else None,
                run_at=run_at or None,
                timezone_name=timezone or None,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            return f"Hata: Görev güncellenemedi. {exc}"
        return (
            "Hata: Güncellenebilir görev bulunamadı."
            if updated is None
            else f"Görev güncellendi: {updated['id']} — {updated['run_at_utc']}."
        )
    if action == "cancel":
        cancelled = await cancel_scheduled_task(job_id)
        if cancelled is None:
            return "Hata: İptal edilebilir görev bulunamadı."
        return f"Görev iptal edildi: {cancelled['id']}."
    return "Hata: Bilinmeyen zamanlanmış görev eylemi."


async def update_scheduled_task(
    job_id: str,
    *,
    title: str | None = None,
    payload: dict[str, Any] | None = None,
    run_at: str | None = None,
    timezone_name: str | None = None,
) -> dict[str, Any] | None:
    """Update SQLite and the Windows trigger as one recoverable operation."""
    previous = get_job(job_id)
    job = update_job(
        job_id,
        title=title,
        payload=payload,
        run_at=run_at,
        timezone_name=timezone_name,
    )
    if job is None or job["kind"] not in {"alarm", "reminder"}:
        return job
    try:
        await asyncio.to_thread(sync_job, job)
    except (OSError, ValueError):
        if previous is not None:
            restore_scheduled_job(previous)
        raise
    return job


async def cancel_scheduled_task(job_id: str) -> dict[str, Any] | None:
    """Cancel a local job and remove its Windows trigger when applicable."""
    previous = get_job(job_id)
    job = cancel_job(job_id)
    if job is not None and previous is not None and previous["kind"] in {"alarm", "reminder"}:
        # A cancelled local job is authoritative. Reconciliation/Task
        # Scheduler execution cannot make it runnable again.
        with contextlib.suppress(OSError, ValueError):
            await asyncio.to_thread(remove_job, job["id"])
    return job
