import sqlite3
import unittest
from unittest.mock import patch

from memory.db import MIGRATION_1, MIGRATION_4
from memory.sessions import (
    delete_completed_sessions,
    delete_session,
    end_session,
    get_session,
    get_session_messages,
    list_sessions,
    recover_open_sessions,
)


class SessionRecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(MIGRATION_1)
        self.db.executescript(MIGRATION_4)
        self.get_db_patch = patch("memory.sessions.get_db", return_value=self.db)
        self.get_db_patch.start()

    def tearDown(self) -> None:
        self.get_db_patch.stop()
        self.db.close()

    def test_recovers_only_open_sessions_and_counts_messages(self) -> None:
        open_id = self.db.execute("INSERT INTO sessions (provider_used) VALUES ('gemini_flash')").lastrowid
        closed_id = self.db.execute(
            """
            INSERT INTO sessions (provider_used, ended_at, summary, message_count)
            VALUES ('ollama', CURRENT_TIMESTAMP, 'korunacak özet', 7)
            """
        ).lastrowid
        self.db.executemany(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            [
                (open_id, "user", "merhaba"),
                (open_id, "assistant", "selam"),
            ],
        )
        self.db.commit()

        recovered = recover_open_sessions()

        self.assertEqual(recovered, 1)
        open_row = self.db.execute(
            "SELECT ended_at, summary, message_count FROM sessions WHERE id = ?",
            (open_id,),
        ).fetchone()
        self.assertIsNotNone(open_row["ended_at"])
        self.assertEqual(open_row["summary"], "")
        self.assertEqual(open_row["message_count"], 2)

        closed_row = self.db.execute(
            "SELECT summary, message_count FROM sessions WHERE id = ?",
            (closed_id,),
        ).fetchone()
        self.assertEqual(closed_row["summary"], "korunacak özet")
        self.assertEqual(closed_row["message_count"], 7)

    def test_end_session_persists_summary_and_message_count(self) -> None:
        session_id = self.db.execute("INSERT INTO sessions (provider_used) VALUES ('gemini_flash')").lastrowid
        self.db.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, 'user', 'test')",
            (session_id,),
        )
        self.db.commit()

        end_session(session_id, "tamamlandı")

        row = self.db.execute(
            "SELECT ended_at, summary, message_count FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        self.assertIsNotNone(row["ended_at"])
        self.assertEqual(row["summary"], "tamamlandı")
        self.assertEqual(row["message_count"], 1)

    def test_end_session_discards_empty_conversations(self) -> None:
        session_id = self.db.execute("INSERT INTO sessions (provider_used) VALUES ('gemini_flash')").lastrowid
        self.db.commit()

        end_session(session_id)

        self.assertIsNone(get_session(session_id))

    def test_recovery_removes_empty_legacy_sessions(self) -> None:
        empty_closed_id = self.db.execute(
            "INSERT INTO sessions (provider_used, ended_at) VALUES ('ollama', CURRENT_TIMESTAMP)"
        ).lastrowid
        empty_open_id = self.db.execute("INSERT INTO sessions (provider_used) VALUES ('ollama')").lastrowid
        self.db.commit()

        recover_open_sessions()

        self.assertIsNone(get_session(empty_closed_id))
        self.assertIsNone(get_session(empty_open_id))

    def test_lists_sessions_with_first_user_message_and_live_count(self) -> None:
        older_id = self.db.execute(
            "INSERT INTO sessions (provider_used, ended_at) VALUES ('ollama', CURRENT_TIMESTAMP)"
        ).lastrowid
        active_id = self.db.execute("INSERT INTO sessions (provider_used) VALUES ('gemini_flash')").lastrowid
        self.db.executemany(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            [
                (older_id, "user", "Eski konuşmanın başlığı"),
                (active_id, "user", "Yeni konuşmanın ilk sorusu"),
                (active_id, "assistant", "Yanıt"),
            ],
        )
        self.db.commit()

        sessions = list_sessions()

        self.assertEqual([item["id"] for item in sessions], [active_id, older_id])
        self.assertEqual(sessions[0]["title"], "Yeni konuşmanın ilk sorusu")
        self.assertEqual(sessions[0]["message_count"], 2)
        self.assertEqual(get_session(active_id)["provider_used"], "gemini_flash")
        self.assertIsNone(get_session(9999))

    def test_session_messages_include_ids_and_tool_metadata(self) -> None:
        session_id = self.db.execute("INSERT INTO sessions (provider_used) VALUES ('gemini_flash')").lastrowid
        message_id = self.db.execute(
            """
            INSERT INTO messages (session_id, role, content, tool_calls)
            VALUES (?, 'assistant', '', '[{"name":"weather"}]')
            """,
            (session_id,),
        ).lastrowid
        self.db.commit()

        messages = get_session_messages(session_id)

        self.assertEqual(messages[0]["id"], message_id)
        self.assertEqual(messages[0]["tool_calls"], [{"name": "weather"}])

    def test_delete_session_removes_its_messages(self) -> None:
        session_id = self.db.execute(
            "INSERT INTO sessions (provider_used, ended_at) VALUES ('ollama', CURRENT_TIMESTAMP)"
        ).lastrowid
        self.db.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, 'user', 'silinecek')",
            (session_id,),
        )
        self.db.commit()

        self.assertTrue(delete_session(session_id))
        self.assertIsNone(get_session(session_id))
        self.assertEqual(get_session_messages(session_id), [])
        self.assertFalse(delete_session(session_id))

    def test_delete_completed_sessions_preserves_open_session(self) -> None:
        closed_id = self.db.execute(
            "INSERT INTO sessions (provider_used, ended_at) VALUES ('ollama', CURRENT_TIMESTAMP)"
        ).lastrowid
        open_id = self.db.execute("INSERT INTO sessions (provider_used) VALUES ('ollama')").lastrowid
        self.db.executemany(
            "INSERT INTO messages (session_id, role, content) VALUES (?, 'user', ?)",
            [(closed_id, "eski"), (open_id, "aktif")],
        )
        self.db.commit()

        self.assertEqual(delete_completed_sessions(), 1)
        self.assertIsNone(get_session(closed_id))
        self.assertEqual(get_session_messages(open_id)[0]["content"], "aktif")


if __name__ == "__main__":
    unittest.main()
