import json
import unittest
from unittest.mock import AsyncMock, patch

from api.handlers.live import live_sessions
from api.runtime import state
from core.messages import msg
from tests.support.requests import dispatch


def sent(websocket: AsyncMock) -> list[dict]:
    return [json.loads(call.args[0]) for call in websocket.send_text.await_args_list]


class WebSocketProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_memory_crud_is_correlated(self) -> None:
        websocket = AsyncMock()
        fact = {"id": 7, "category": "preference", "key": "kahve", "value": "şekersiz", "priority": 4}
        with (
            patch("api.handlers.memory.list_facts", return_value=[fact]) as list_items,
            patch("api.handlers.memory.update_fact", return_value=fact) as update,
            patch("api.handlers.memory.delete_fact_by_id", return_value=True) as delete,
            patch("api.connection.manager.send", new=AsyncMock()) as send,
            patch("api.connection.manager.broadcast", new=AsyncMock()) as broadcast,
        ):
            await dispatch(websocket, {"type": "memory.list", "payload": {"request_id": "memory-list-1"}})
            await dispatch(
                websocket,
                {
                    "type": "memory.update",
                    "payload": {
                        "request_id": "memory-update-1",
                        "fact_id": 7,
                        "category": "preference",
                        "key": "kahve",
                        "value": "şekersiz",
                        "priority": 4,
                    },
                },
            )
            await dispatch(
                websocket, {"type": "memory.delete", "payload": {"request_id": "memory-delete-1", "fact_id": 7}}
            )

        list_items.assert_called_once_with(limit=500)
        update.assert_called_once_with(7, category="preference", key="kahve", value="şekersiz", priority=4)
        delete.assert_called_once_with(7)
        self.assertEqual(
            [call.args[1]["type"] for call in send.await_args_list],
            [
                "memory.list.result",
                "memory.update.result",
                "memory.delete.result",
            ],
        )
        self.assertEqual(broadcast.await_count, 2)

    async def test_research_preferences_are_correlated(self) -> None:
        websocket = AsyncMock()
        preferences = {"interests": ["technology"], "excluded_topics": []}
        with (
            patch("api.handlers.memory.get_research_preferences", return_value=preferences),
            patch("api.handlers.memory.update_research_preferences", return_value=preferences) as update,
            patch("api.connection.manager.send", new=AsyncMock()) as send,
        ):
            await dispatch(websocket, {"type": "research.preferences.get", "payload": {"request_id": "research-1"}})
            await dispatch(
                websocket,
                {
                    "type": "research.preferences.update",
                    "payload": {"request_id": "research-2", "interests": ["technology"], "excluded_topics": []},
                },
            )
        update.assert_called_once_with(interests=["technology"], excluded_topics=[])
        self.assertEqual(
            [call.args[1]["type"] for call in send.await_args_list],
            ["research.preferences.result", "research.preferences.update.result"],
        )

    async def test_alarm_preferences_are_validated_and_returned(self) -> None:
        websocket = AsyncMock()
        settings = object()
        snapshot = {"alarm": {"sound_enabled": False, "snooze_minutes": 15}}
        with (
            patch("config.settings.Settings.update_alarm_preferences", return_value=settings) as update,
            patch("api.runtime.build_provider_settings_snapshot", new=AsyncMock(return_value=snapshot)),
            patch("api.connection.manager.send", new=AsyncMock()) as send,
        ):
            await dispatch(
                websocket,
                {
                    "type": "settings.alarm.update",
                    "payload": {
                        "request_id": "alarm-settings-1",
                        "sound_enabled": False,
                        "snooze_minutes": 15,
                    },
                },
            )

        update.assert_called_once_with(sound_enabled=False, snooze_minutes=15)
        send.assert_awaited_once_with(
            websocket,
            {
                "type": "settings.alarm.updated",
                "payload": {"request_id": "alarm-settings-1", **snapshot},
            },
        )

    async def test_alarm_response_is_validated_and_forwarded_to_agent_loop(self) -> None:
        websocket = AsyncMock()
        with patch("core.bus.bus.emit") as emit:
            await dispatch(
                websocket,
                {
                    "type": "alarm.respond",
                    "payload": {
                        "request_id": "alarm-response-1",
                        "job_id": "alarm-1",
                        "action": "snooze",
                        "snooze_minutes": 10,
                    },
                },
            )

        emit.assert_called_once_with(
            "alarm.response",
            request_id="alarm-response-1",
            job_id="alarm-1",
            action="snooze",
            snooze_minutes=10,
        )

    async def test_jobs_create_validates_and_returns_correlated_job(self) -> None:
        websocket = AsyncMock()
        created = {
            "id": "job-1",
            "kind": "notification",
            "title": "Hatırlat",
            "payload": {"message": "Su iç"},
            "run_at_utc": "2030-01-01T08:00:00Z",
            "timezone": "Europe/Istanbul",
            "status": "scheduled",
        }
        with (
            patch("api.handlers.jobs.create_job", return_value=created) as create,
            patch("api.connection.manager.send", new=AsyncMock()) as send,
            patch("api.connection.manager.broadcast", new=AsyncMock()) as broadcast,
        ):
            await dispatch(
                websocket,
                {
                    "type": "jobs.create",
                    "payload": {
                        "request_id": "jobs-create-1",
                        "kind": "notification",
                        "title": "Hatırlat",
                        "job_payload": {"message": "Su iç"},
                        "run_at_utc": "2030-01-01T08:00:00Z",
                        "timezone": "Europe/Istanbul",
                    },
                },
            )

        create.assert_called_once()
        send.assert_awaited_once_with(
            websocket,
            {
                "type": "jobs.create.result",
                "payload": {"request_id": "jobs-create-1", "job": created},
            },
        )
        broadcast.assert_awaited_once_with({"type": "job.created", "payload": {"job": created}})

    async def test_jobs_create_rejects_unknown_kind(self) -> None:
        websocket = AsyncMock()
        with patch("api.connection.manager.send", new=AsyncMock()) as send:
            await dispatch(
                websocket,
                {
                    "type": "jobs.create",
                    "payload": {
                        "request_id": "jobs-create-2",
                        "kind": "arbitrary_code",
                        "title": "Çalıştır",
                        "job_payload": {},
                        "run_at_utc": "2030-01-01T08:00:00Z",
                        "timezone": "UTC",
                    },
                },
            )

        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[1]["type"], "jobs.error")

    async def test_jobs_list_and_cancel_are_correlated(self) -> None:
        websocket = AsyncMock()
        scheduled = {"id": "job-1", "status": "scheduled"}
        cancelled = {"id": "job-1", "status": "cancelled"}
        with (
            patch("api.handlers.jobs.list_jobs", return_value=[scheduled]) as list_items,
            patch("api.handlers.jobs.cancel_scheduled_task", new=AsyncMock(return_value=cancelled)) as cancel,
            patch("api.connection.manager.send", new=AsyncMock()) as send,
            patch("api.connection.manager.broadcast", new=AsyncMock()),
        ):
            await dispatch(
                websocket,
                {
                    "type": "jobs.list",
                    "payload": {"request_id": "jobs-list-1", "statuses": ["scheduled"], "limit": 20},
                },
            )
            await dispatch(
                websocket,
                {
                    "type": "jobs.cancel",
                    "payload": {"request_id": "jobs-cancel-1", "job_id": "job-1"},
                },
            )

        list_items.assert_called_once_with(statuses=["scheduled"], limit=20)
        cancel.assert_awaited_once_with("job-1")
        self.assertEqual(
            [call.args[1]["type"] for call in send.await_args_list],
            ["jobs.list.result", "jobs.cancel.result"],
        )

    async def test_spotify_authorization_returns_only_external_authorization_url(self) -> None:
        websocket = AsyncMock()
        with (
            patch("config.settings.Settings.load", return_value=object()),
            patch(
                "api.handlers.settings.begin_spotify_authorization",
                return_value="https://accounts.spotify.com/authorize?state=safe",
            ) as begin,
            patch("api.connection.manager.send", new=AsyncMock()) as send,
        ):
            await dispatch(
                websocket,
                {
                    "type": "spotify.auth.start",
                    "payload": {"request_id": "spotify-1", "force_dialog": True},
                },
            )

        begin.assert_called_once_with(unittest.mock.ANY, show_dialog=True)
        send.assert_awaited_once_with(
            websocket,
            {
                "type": "spotify.auth.url",
                "payload": {"request_id": "spotify-1", "url": "https://accounts.spotify.com/authorize?state=safe"},
            },
        )

    async def test_live_session_token_is_minted_server_side_and_correlated(self) -> None:
        websocket = AsyncMock()
        provision = {
            "token": "ephemeral-only",
            "model": "gemini-3.1-flash-live-preview",
            "label": "Gemini 3 Flash Live",
            "expires_at": "2030-01-01T00:00:00+00:00",
            "config": {"responseModalities": ["AUDIO"]},
        }
        with (
            patch("config.settings.Settings.load", return_value=object()),
            patch("api.handlers.live.create_ephemeral_live_session", return_value=provision) as create,
            patch("api.connection.manager.send", new=AsyncMock()) as send,
        ):
            await dispatch(
                websocket,
                {
                    "type": "live.session.token",
                    "payload": {"request_id": "live-1", "model": "gemini-3.1-flash-live-preview"},
                },
            )

        create.assert_called_once()
        send.assert_awaited_once_with(
            websocket,
            {
                "type": "live.session.token.result",
                "payload": {"request_id": "live-1", **provision},
            },
        )

    async def test_live_transcript_is_persisted_and_broadcast(self) -> None:
        websocket = AsyncMock()
        with (
            patch.object(state, "active_session_id", 44),
            patch("memory.sessions.add_message", return_value=901) as add_message,
            patch("memory.sessions.set_title_from_first_user_message") as set_title,
            patch("api.connection.manager.broadcast", new=AsyncMock()) as broadcast,
        ):
            await dispatch(
                websocket,
                {
                    "type": "live.transcript.append",
                    "payload": {
                        "live_session_id": "conversation-live-1",
                        "utterance_id": "utterance-1",
                        "role": "user",
                        "content": "Spotify'da bir şarkı aç",
                        "interrupted": False,
                    },
                },
            )

        add_message.assert_called_once_with(44, "user", "Spotify'da bir şarkı aç", None)
        set_title.assert_called_once_with(44, "Spotify'da bir şarkı aç")
        broadcast.assert_awaited_once()
        payload = broadcast.await_args.args[0]
        self.assertEqual(payload["type"], "message.user")
        self.assertEqual(payload["payload"]["source"], "live")
        self.assertEqual(payload["payload"]["message_id"], 901)

    async def test_disconnect_cleans_tracked_live_session_state(self) -> None:
        websocket = AsyncMock()
        live_session_id = "conversation-live-cleanup"
        live_sessions.by_connection[id(websocket)] = {live_session_id}
        live_sessions.utterances[live_session_id] = {"utterance-1"}

        live_sessions.close_connection(websocket)

        self.assertNotIn(id(websocket), live_sessions.by_connection)
        self.assertNotIn(live_session_id, live_sessions.utterances)

    async def test_conversation_new_emits_correlated_request(self) -> None:
        websocket = AsyncMock()

        with patch("core.bus.bus.emit") as emit:
            await dispatch(
                websocket,
                {
                    "type": "conversation.new",
                    "payload": {"request_id": "request-123"},
                },
            )

        emit.assert_called_once_with("conversation.new", request_id="request-123")
        self.assertEqual(sent(websocket), [])

    async def test_conversation_new_rejects_missing_request_id(self) -> None:
        websocket = AsyncMock()

        with patch("core.bus.bus.emit") as emit:
            await dispatch(
                websocket,
                {"type": "conversation.new", "payload": {}},
            )

        emit.assert_not_called()
        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "protocol.error",
                    "payload": {
                        "message": "conversation.new requires a valid request_id",
                    },
                }
            ],
        )

    async def test_history_list_returns_sessions_and_active_id(self) -> None:
        websocket = AsyncMock()
        sessions = [{"id": 8, "title": "Merhaba"}]

        with (
            patch.object(state, "active_session_id", 8),
            patch("memory.sessions.list_sessions", return_value=sessions),
        ):
            await dispatch(
                websocket,
                {
                    "type": "conversation.history.list",
                    "payload": {"request_id": "list-1", "limit": 20},
                },
            )

        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "conversation.history.list.result",
                    "payload": {
                        "request_id": "list-1",
                        "active_session_id": 8,
                        "sessions": [{"id": 8, "title": "Merhaba", "is_active": True}],
                    },
                }
            ],
        )

    async def test_history_get_rejects_unknown_session(self) -> None:
        websocket = AsyncMock()

        with patch("memory.sessions.get_session", return_value=None):
            await dispatch(
                websocket,
                {
                    "type": "conversation.history.get",
                    "payload": {"request_id": "get-1", "session_id": 404},
                },
            )

        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "conversation.history.error",
                    "payload": {
                        "request_id": "get-1",
                        "message": msg("conversation.not_found"),
                    },
                }
            ],
        )

    async def test_history_delete_removes_completed_session(self) -> None:
        websocket = AsyncMock()

        with (
            patch.object(state, "active_session_id", 8),
            patch("memory.sessions.delete_session", return_value=True) as delete,
        ):
            await dispatch(
                websocket,
                {
                    "type": "conversation.history.delete",
                    "payload": {"request_id": "delete-1", "session_id": 7},
                },
            )

        delete.assert_called_once_with(7)
        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "conversation.history.delete.result",
                    "payload": {"request_id": "delete-1", "session_id": 7},
                }
            ],
        )

    async def test_history_delete_rejects_active_session(self) -> None:
        websocket = AsyncMock()

        with patch.object(state, "active_session_id", 8):
            await dispatch(
                websocket,
                {
                    "type": "conversation.history.delete",
                    "payload": {"request_id": "delete-1", "session_id": 8},
                },
            )

        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "conversation.history.error",
                    "payload": {"request_id": "delete-1", "message": msg("conversation.active")},
                }
            ],
        )

    async def test_history_clear_removes_completed_sessions_only(self) -> None:
        websocket = AsyncMock()

        with patch("memory.sessions.delete_completed_sessions", return_value=3) as clear:
            await dispatch(
                websocket,
                {
                    "type": "conversation.history.clear",
                    "payload": {"request_id": "clear-1"},
                },
            )

        clear.assert_called_once_with()
        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "conversation.history.clear.result",
                    "payload": {"request_id": "clear-1", "deleted_count": 3},
                }
            ],
        )

    async def test_voice_reply_command_requires_boolean_setting(self) -> None:
        websocket = AsyncMock()

        with patch("core.bus.bus.emit") as emit:
            await dispatch(
                websocket,
                {
                    "type": "agent.command",
                    "payload": {"command": "voice_reply", "enabled": False},
                },
            )

        emit.assert_called_once_with(
            "agent.command",
            command="voice_reply",
            enabled=False,
        )

    async def test_finish_dictation_command_is_forwarded(self) -> None:
        websocket = AsyncMock()

        with patch("core.bus.bus.emit") as emit:
            await dispatch(
                websocket,
                {
                    "type": "agent.command",
                    "payload": {"command": "finish_dictation"},
                },
            )

        emit.assert_called_once_with("agent.command", command="finish_dictation")

    async def test_provider_settings_get_returns_correlated_snapshot(self) -> None:
        websocket = AsyncMock()
        snapshot = {
            "configured": {"llm": "gemini_flash", "stt": "gemini", "tts": "edge_tts"},
            "active": {"llm": "gemini_flash", "stt": "gemini", "tts": "edge_tts"},
            "restart_required": False,
            "credentials": {},
            "groups": {},
        }

        with patch(
            "api.runtime.build_provider_settings_snapshot",
            new=AsyncMock(return_value=snapshot),
        ):
            await dispatch(
                websocket,
                {
                    "type": "settings.providers.get",
                    "payload": {"request_id": "providers-1"},
                },
            )

        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "settings.providers.result",
                    "payload": {"request_id": "providers-1", **snapshot},
                }
            ],
        )

    async def test_provider_settings_update_persists_only_valid_complete_selection(self) -> None:
        websocket = AsyncMock()
        settings = object()
        snapshot = {"restart_required": True, "groups": {}}
        current_snapshot = {
            "configured": {"llm": "gemini_flash", "stt": "gemini", "tts": "edge_tts"},
            "groups": {
                "llm": [{"id": "ollama", "can_select": True}],
                "stt": [{"id": "vosk", "can_select": True}],
                "tts": [{"id": "windows", "can_select": True}],
            },
        }

        with (
            patch("config.settings.Settings.update_provider_preferences", return_value=settings) as update,
            patch(
                "api.runtime.build_provider_settings_snapshot",
                new=AsyncMock(side_effect=[current_snapshot, snapshot]),
            ),
        ):
            await dispatch(
                websocket,
                {
                    "type": "settings.providers.update",
                    "payload": {
                        "request_id": "providers-2",
                        "selections": {"llm": "ollama", "stt": "vosk", "tts": "windows"},
                    },
                },
            )

        update.assert_called_once_with(
            {
                "llm_provider": "ollama",
                "stt_provider": "vosk",
                "tts_provider": "windows",
            }
        )
        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "settings.providers.updated",
                    "payload": {"request_id": "providers-2", **snapshot},
                }
            ],
        )

    async def test_security_settings_get_exposes_policy_and_tool_catalog(self) -> None:
        websocket = AsyncMock()
        catalog = [{"name": "get_weather", "risks": ["read"]}]
        with (
            patch("config.settings.Settings.load", return_value=type("S", (), {"screen_capture_policy": "ask"})()),
            patch("actions.get_tool_catalog", return_value=catalog),
        ):
            await dispatch(
                websocket,
                {"type": "settings.security.get", "payload": {"request_id": "security-1"}},
            )

        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "settings.security.result",
                    "payload": {
                        "request_id": "security-1",
                        "screen_capture_policy": "ask",
                        "approval_required_for": [
                            "delete",
                            "external_read",
                            "external_send",
                            "screen_capture",
                            "write",
                        ],
                        "tools": catalog,
                    },
                }
            ],
        )

    async def test_tool_approval_response_is_correlated_and_single_use(self) -> None:
        websocket = AsyncMock()
        with patch("core.tool_permissions.tool_permission_manager.resolve", return_value=True) as resolve:
            await dispatch(
                websocket,
                {
                    "type": "tool.approval.respond",
                    "payload": {"request_id": "approval-1", "approved": False},
                },
            )

        resolve.assert_called_once_with("approval-1", False)
        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "tool.approval.response.accepted",
                    "payload": {"request_id": "approval-1", "approved": False},
                }
            ],
        )

    async def test_stale_tool_approval_is_rejected(self) -> None:
        websocket = AsyncMock()
        with patch("core.tool_permissions.tool_permission_manager.resolve", return_value=False):
            await dispatch(
                websocket,
                {
                    "type": "tool.approval.respond",
                    "payload": {"request_id": "expired", "approved": True},
                },
            )

        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "tool.approval.error",
                    "payload": {
                        "request_id": "expired",
                        "message": "Onay isteği artık beklemede değil.",
                    },
                }
            ],
        )

    async def test_running_tool_cancel_is_correlated(self) -> None:
        websocket = AsyncMock()
        with patch("core.tool_permissions.tool_execution_manager.cancel", return_value=True) as cancel:
            await dispatch(
                websocket,
                {
                    "type": "tool.execution.cancel",
                    "payload": {"execution_id": "exec-1"},
                },
            )

        cancel.assert_called_once_with("exec-1")
        self.assertEqual(
            sent(websocket),
            [
                {
                    "type": "tool.execution.cancel.accepted",
                    "payload": {"execution_id": "exec-1"},
                }
            ],
        )

    async def test_unexpected_failure_only_fails_its_own_request(self) -> None:
        websocket = AsyncMock()
        with patch("api.handlers.memory.list_facts", side_effect=RuntimeError("disk")):
            await dispatch(websocket, {"type": "memory.list", "payload": {"request_id": "m-1"}})
        with patch("api.handlers.memory.list_facts", return_value=[]):
            await dispatch(websocket, {"type": "memory.list", "payload": {"request_id": "m-2"}})

        self.assertEqual(
            sent(websocket),
            [
                {"type": "memory.error", "payload": {"request_id": "m-1", "message": msg("request.failed")}},
                {"type": "memory.list.result", "payload": {"request_id": "m-2", "facts": []}},
            ],
        )

    async def test_unknown_types_and_wrong_field_types_are_rejected(self) -> None:
        websocket = AsyncMock()
        await dispatch(websocket, {"type": "files.format_disk", "payload": {}})
        await dispatch(websocket, {"type": "memory.delete", "payload": {"request_id": "m-3", "fact_id": "7"}})
        await dispatch(websocket, {"type": "memory.delete", "payload": {"request_id": "m-4", "fact_id": True}})

        self.assertEqual([item["type"] for item in sent(websocket)], ["protocol.error", "memory.error", "memory.error"])


if __name__ == "__main__":
    unittest.main()
