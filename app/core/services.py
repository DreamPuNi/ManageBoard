import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


CONFIG_PATH = Path("config/services.yml")
SETTINGS_PATH = Path("var/service-settings.yml")
ALLOWED_ACTIONS = {"start", "stop", "restart"}


@dataclass(frozen=True)
class ConfigField:
    name: str
    label: str
    type: str
    placeholder: str
    help: str


@dataclass(frozen=True)
class ServiceConfig:
    id: str
    name: str
    description: str
    category: str
    systemd_unit: str
    enabled_actions: tuple[str, ...]
    log_lines: int
    config_url: str | None
    config_fields: tuple[ConfigField, ...]

    @property
    def can_configure(self) -> bool:
        return bool(self.config_url or self.config_fields)


@dataclass(frozen=True)
class ServiceStatus:
    id: str
    name: str
    description: str
    category: str
    systemd_unit: str
    enabled_actions: tuple[str, ...]
    config_url: str | None
    config_fields: tuple[ConfigField, ...]
    active_state: str
    enabled_state: str
    available: bool

    @property
    def is_active(self) -> bool:
        return self.active_state == "active"

    @property
    def can_configure(self) -> bool:
        return bool(self.config_url or self.config_fields)


def load_services(path: Path = CONFIG_PATH) -> list[ServiceConfig]:
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    services = []
    for item in data.get("services", []):
        actions = tuple(action for action in item.get("enabled_actions", []) if action in ALLOWED_ACTIONS)
        fields = tuple(
            ConfigField(
                name=str(field["name"]),
                label=str(field.get("label", field["name"])),
                type=str(field.get("type", "text")),
                placeholder=str(field.get("placeholder", "")),
                help=str(field.get("help", "")),
            )
            for field in item.get("config_fields", [])
        )
        services.append(
            ServiceConfig(
                id=str(item["id"]),
                name=str(item["name"]),
                description=str(item.get("description", "")),
                category=str(item.get("category", "其他")),
                systemd_unit=str(item["systemd_unit"]),
                enabled_actions=actions,
                log_lines=int(item.get("log_lines", 100)),
                config_url=str(item["config_url"]) if item.get("config_url") else None,
                config_fields=fields,
            )
        )
    return services


def get_service(service_id: str) -> ServiceConfig | None:
    for service in load_services():
        if service.id == service_id:
            return service
    return None


def _has_systemd() -> bool:
    return platform.system().lower() == "linux" and Path("/bin/systemctl").exists()


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=12, check=False)


def _systemctl(*args: str) -> subprocess.CompletedProcess[str]:
    command = ["systemctl", *args]
    if platform.system().lower() == "linux":
        command.insert(0, "sudo")
    return _run(command)


def _status_for(service: ServiceConfig) -> ServiceStatus:
    if not _has_systemd():
        return ServiceStatus(
            id=service.id,
            name=service.name,
            description=service.description,
            category=service.category,
            systemd_unit=service.systemd_unit,
            enabled_actions=service.enabled_actions,
            config_url=service.config_url,
            config_fields=service.config_fields,
            active_state="unavailable",
            enabled_state="unavailable",
            available=False,
        )

    active = _systemctl("is-active", service.systemd_unit)
    enabled = _systemctl("is-enabled", service.systemd_unit)
    return ServiceStatus(
        id=service.id,
        name=service.name,
        description=service.description,
        category=service.category,
        systemd_unit=service.systemd_unit,
        enabled_actions=service.enabled_actions,
        config_url=service.config_url,
        config_fields=service.config_fields,
        active_state=(active.stdout or active.stderr).strip() or "unknown",
        enabled_state=(enabled.stdout or enabled.stderr).strip() or "unknown",
        available=True,
    )


def list_service_statuses() -> list[ServiceStatus]:
    return [_status_for(service) for service in load_services()]


def get_service_status(service_id: str) -> ServiceStatus | None:
    service = get_service(service_id)
    if not service:
        return None
    return _status_for(service)


def run_service_action(service_id: str, action: str) -> tuple[bool, str]:
    service = get_service(service_id)
    if not service:
        return False, "Service not found."
    if action not in service.enabled_actions:
        return False, "Action is not allowed for this service."
    if action not in ALLOWED_ACTIONS:
        return False, "Action is invalid."
    if not _has_systemd():
        return False, "systemd is unavailable in this environment."

    result = _systemctl(action, service.systemd_unit)
    output = (result.stdout or result.stderr).strip()
    return result.returncode == 0, output or f"{action} {service.systemd_unit}"


def get_service_logs(service_id: str) -> str | None:
    service = get_service(service_id)
    if not service:
        return None
    if not _has_systemd():
        return "journalctl is unavailable in this environment. Deploy on Ubuntu/Debian to read service logs."

    lines = str(max(10, min(service.log_lines, 500)))
    result = _run(["sudo", "journalctl", "-u", service.systemd_unit, "-n", lines, "--no-pager", "--output", "short-iso"])
    return (result.stdout or result.stderr).strip()


def _read_settings() -> dict[str, dict[str, str]]:
    if not SETTINGS_PATH.exists():
        return {}
    data = yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def _write_settings(data: dict[str, dict[str, str]]) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=True), encoding="utf-8")


def get_service_settings(service_id: str) -> dict[str, str] | None:
    service = get_service(service_id)
    if not service:
        return None
    return _read_settings().get(service_id, {})


def save_service_settings(service_id: str, values: dict[str, Any]) -> tuple[bool, str]:
    service = get_service(service_id)
    if not service:
        return False, "Service not found."
    if not service.config_fields:
        return False, "This service has no editable panel settings."

    allowed = {field.name: field for field in service.config_fields}
    current = _read_settings()
    service_settings = dict(current.get(service_id, {}))
    for name, field in allowed.items():
        raw_value = str(values.get(name, "")).strip()
        if field.type == "password" and not raw_value:
            continue
        service_settings[name] = raw_value

    current[service_id] = service_settings
    _write_settings(current)
    return True, "Configuration saved."


def summarize_services(statuses: list[ServiceStatus]) -> dict:
    running = sum(1 for service in statuses if service.is_active)
    unavailable = sum(1 for service in statuses if not service.available)
    abnormal = sum(1 for service in statuses if service.available and not service.is_active)
    return {
        "total": len(statuses),
        "running": running,
        "abnormal": abnormal,
        "unavailable": unavailable,
    }
