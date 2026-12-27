import json
import logging
from pathlib import Path

from core.logging_config import (
    ConsoleNoiseFilter,
    HumanConsoleFormatter,
    configure_logging,
    redact_secrets,
)


def test_secret_redaction_masks_tokens_and_api_keys() -> None:
    message = "Bearer abc123 token=my-token api_key=super-secret"
    cleaned = redact_secrets(message)
    assert "abc123" not in cleaned
    assert "my-token" not in cleaned
    assert "super-secret" not in cleaned
    assert cleaned.count("***") == 3


def test_structured_log_is_json_and_rotates(tmp_path: Path) -> None:
    root = logging.getLogger()
    try:
        log_path = configure_logging(tmp_path, max_bytes=1024, backup_count=2)
        logger = logging.getLogger("hoolo.test")
        logger.info("başladı token=private-value")
        for index in range(80):
            logger.info("rotation-line-%s-%s", index, "x" * 80)
        for handler in root.handlers:
            handler.flush()

        lines = log_path.read_text(encoding="utf-8").splitlines()
        payload = json.loads(lines[-1])
        assert set(payload) >= {"timestamp", "level", "logger", "message"}
        assert payload["logger"] == "hoolo.test"
        assert list(tmp_path.glob("hoolo.jsonl.*"))
    finally:
        for handler in list(root.handlers):
            if getattr(handler, "_hoolo_managed", False):
                root.removeHandler(handler)
                handler.close()


def test_human_console_formatter_is_readable_and_redacts_secrets() -> None:
    record = logging.LogRecord(
        "core.session",
        logging.INFO,
        __file__,
        1,
        "Kullanıcı mesajı kaydedildi token=private",
        (),
        None,
    )
    rendered = HumanConsoleFormatter().format(record)
    assert "[BİLGİ" in rendered
    assert "Kullanıcı mesajı kaydedildi" in rendered
    assert "private" not in rendered


def test_console_filter_hides_framework_noise_but_keeps_activity() -> None:
    noise_filter = ConsoleNoiseFilter()
    access = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "GET /health", (), None)
    activity = logging.LogRecord("core.agent", logging.INFO, __file__, 1, "Oturum açıldı", (), None)
    assert noise_filter.filter(access) is False
    assert noise_filter.filter(activity) is True
