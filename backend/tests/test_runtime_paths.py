from pathlib import Path
from unittest.mock import patch

from core.runtime_paths import data_root, log_root, resource_root, source_root


def test_development_paths_remain_inside_checkout() -> None:
    with patch.dict("os.environ", {"HOOLO_DATA_DIR": "", "HOOLO_LOG_DIR": "", "HOOLO_RESOURCE_DIR": ""}):
        assert data_root() == source_root() / "backend" / "config"
        assert log_root() == source_root() / "logs"


def test_production_paths_are_explicit_and_separate(tmp_path: Path) -> None:
    data = tmp_path / "data"
    logs = tmp_path / "logs"
    resources = tmp_path / "resources"
    with patch.dict(
        "os.environ",
        {
            "HOOLO_DATA_DIR": str(data),
            "HOOLO_LOG_DIR": str(logs),
            "HOOLO_RESOURCE_DIR": str(resources),
        },
    ):
        assert data_root() == data.resolve()
        assert log_root() == logs.resolve()
        assert resource_root() == resources.resolve()
