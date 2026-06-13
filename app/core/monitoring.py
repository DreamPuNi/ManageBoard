import platform
import socket
import time
from dataclasses import dataclass

import psutil


_START_TIME = time.time()


@dataclass(frozen=True)
class Metric:
    label: str
    value: str
    detail: str
    percent: float | None = None


def _bytes_to_gib(value: int | float) -> str:
    return f"{value / 1024 / 1024 / 1024:.1f} GiB"


def _uptime() -> str:
    boot_time = psutil.boot_time() if hasattr(psutil, "boot_time") else _START_TIME
    seconds = max(0, int(time.time() - boot_time))
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, _ = divmod(remainder, 60)
    if days:
        return f"{days}d {hours}h"
    return f"{hours}h {minutes}m"


def get_system_snapshot() -> dict:
    cpu_percent = psutil.cpu_percent(interval=0.05)
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    load = psutil.getloadavg() if hasattr(psutil, "getloadavg") else (0.0, 0.0, 0.0)

    metrics = [
        Metric("CPU", f"{cpu_percent:.0f}%", f"{psutil.cpu_count(logical=True) or 0} threads", cpu_percent),
        Metric("内存", f"{memory.percent:.0f}%", f"{_bytes_to_gib(memory.used)} / {_bytes_to_gib(memory.total)}", memory.percent),
        Metric("磁盘", f"{disk.percent:.0f}%", f"{_bytes_to_gib(disk.used)} / {_bytes_to_gib(disk.total)}", disk.percent),
        Metric("网络", _bytes_to_gib(net.bytes_sent + net.bytes_recv), "累计收发流量", None),
    ]

    return {
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "uptime": _uptime(),
        "load": " / ".join(f"{item:.2f}" for item in load),
        "metrics": metrics,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
