from types import SimpleNamespace
from unittest.mock import patch

from api.system_metrics import NetworkSampler, battery_snapshot


def test_battery_snapshot_handles_available_and_missing_battery() -> None:
    psutil_module = SimpleNamespace(
        sensors_battery=lambda: SimpleNamespace(percent=73.6, power_plugged=True, secsleft=3600),
        POWER_TIME_UNKNOWN=-1,
        POWER_TIME_UNLIMITED=-2,
    )

    assert battery_snapshot(psutil_module) == {
        "battery_percent": 73.6,
        "battery_plugged": True,
        "battery_seconds_left": 3600,
    }

    psutil_module.sensors_battery = lambda: None
    assert battery_snapshot(psutil_module) == {
        "battery_percent": None,
        "battery_plugged": None,
        "battery_seconds_left": None,
    }


def test_network_snapshot_calculates_rate_without_generating_traffic() -> None:
    counters = iter(
        [
            SimpleNamespace(bytes_recv=1024, bytes_sent=2048),
            SimpleNamespace(bytes_recv=5120, bytes_sent=4096),
        ]
    )
    psutil_module = SimpleNamespace(net_io_counters=lambda: next(counters))

    sampler = NetworkSampler()
    with patch("api.system_metrics.time.monotonic", side_effect=[10.0, 12.0]):
        first = sampler.sample(psutil_module)
        second = sampler.sample(psutil_module)

    assert first == {"network_download_kbps": 0.0, "network_upload_kbps": 0.0}
    assert second == {"network_download_kbps": 2.0, "network_upload_kbps": 1.0}
