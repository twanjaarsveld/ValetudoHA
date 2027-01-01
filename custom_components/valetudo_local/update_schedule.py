"""Schedule safe, check-only requests to the robot's updater."""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from .updater import CURRENT, ERROR, IDLE

CONF_UPDATE_INTERVAL = "update_check_interval"
DEFAULT_UPDATE_INTERVAL = "weekly"
INTERVALS = {"weekly": 604800, "daily": 86400, "hourly": 3600, "off": 0}
RETRY_SECONDS = 1800


def interval_choice(value) -> str:
    return value if isinstance(value, str) and value in INTERVALS else DEFAULT_UPDATE_INTERVAL


def eligible_for_check(data: dict | None) -> bool:
    """Do not interrupt cleaning, a pending release, or an active updater."""
    if not data or data.get("status") != "docked":
        return False
    updater = data.get("updater") or {}
    return updater.get("state") in (IDLE, ERROR, CURRENT) and not updater.get("busy")


@dataclass
class UpdateCheckSchedule:
    last_checked: float | None = None
    retry_at: float = 0

    def restore(self, data):
        value = data.get("last_checked") if isinstance(data, dict) else None
        if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value >= 0:
            self.last_checked = value

    def due(self, choice: str, now: float, updater_state: str | None = None) -> bool:
        interval = INTERVALS[interval_choice(choice)]
        if interval == 0 or now < self.retry_at:
            return False
        # Valetudo resets its updater to IDLE after a reboot, reconfiguration or
        # expired download. A saved check time is then no longer proof that the
        # robot knows the available version. Recheck after a short cooldown
        # instead of waiting up to a week. Manual-only mode remains respected.
        if (updater_state == IDLE and self.last_checked is not None
                and now - self.last_checked >= RETRY_SECONDS):
            return True
        return (self.last_checked is None or now < self.last_checked
                or now - self.last_checked >= interval)

    def succeeded(self, now: float):
        self.last_checked = now
        self.retry_at = 0

    def failed(self, now: float):
        self.retry_at = now + RETRY_SECONDS
