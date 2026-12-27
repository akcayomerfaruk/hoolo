"""Privacy-conscious audit records for tool execution decisions."""

from __future__ import annotations

import json

from memory.db import get_db


def record_tool_audit(
    *,
    execution_id: str,
    approval_request_id: str | None,
    session_id: int,
    tool_call_id: str,
    tool_name: str,
    risk: str,
    outcome: str,
    argument_keys: list[str],
    duration_ms: int = 0,
) -> None:
    """Record metadata only; argument values and tool output are intentionally excluded."""
    db = get_db()
    db.execute(
        """
        INSERT INTO tool_audit (
            execution_id, approval_request_id, session_id, tool_call_id,
            tool_name, risk, outcome, argument_keys, duration_ms
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            execution_id,
            approval_request_id,
            session_id,
            tool_call_id,
            tool_name,
            risk,
            outcome,
            json.dumps(sorted(argument_keys), ensure_ascii=False),
            max(0, int(duration_ms)),
        ),
    )
    db.commit()
