import subprocess
import unittest
from unittest.mock import patch

from core.windows_scheduler import remove_job, sync_job


class WindowsSchedulerAdapterTests(unittest.TestCase):
    def test_sync_uses_argument_array_without_shell(self) -> None:
        job = {
            "id": "11111111-1111-1111-1111-111111111111",
            "status": "scheduled",
            "run_at_utc": "2030-01-01T08:00:00Z",
        }
        completed = subprocess.CompletedProcess([], 0, "", "")
        with (
            patch("core.windows_scheduler.os.name", "nt"),
            patch("core.windows_scheduler.subprocess.run", return_value=completed) as run,
        ):
            sync_job(job)

        command = run.call_args.args[0]
        self.assertEqual(command[0], "powershell.exe")
        self.assertIn("upsert", command)
        self.assertIn(job["id"], command)
        self.assertFalse(run.call_args.kwargs.get("shell", False))

    def test_remove_rejects_untrusted_job_id(self) -> None:
        with self.assertRaises(ValueError):
            remove_job("job; Remove-Item C:\\")

    def test_sync_surfaces_powershell_failure(self) -> None:
        job = {
            "id": "22222222-2222-2222-2222-222222222222",
            "status": "scheduled",
            "run_at_utc": "2030-01-01T08:00:00Z",
        }
        failed = subprocess.CompletedProcess([], 1, "", "erişim reddedildi")
        with (
            patch("core.windows_scheduler.os.name", "nt"),
            patch("core.windows_scheduler.subprocess.run", return_value=failed),
        ):
            with self.assertRaisesRegex(OSError, "erişim reddedildi"):
                sync_job(job)
