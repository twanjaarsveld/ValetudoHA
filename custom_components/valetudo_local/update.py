"""Native Home Assistant software update for each Valetudo robot."""
from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.exceptions import HomeAssistantError

from .entity import RobotEntity
from .updater import READY, DOWNLOADING, APPLY, DISABLED, CURRENT


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    added = False

    def add_updater():
        nonlocal added
        if not added and c.data.get("updater") and c.data["updater"]["state"] != DISABLED:
            added = True
            async_add_entities([ValetudoUpdate(c)])
    add_updater()
    entry.async_on_unload(c.async_add_listener(add_updater))


class ValetudoUpdate(RobotEntity, UpdateEntity):
    _attr_name = "Valetudo update"
    _attr_title = "Valetudo"
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS | UpdateEntityFeature.RELEASE_NOTES
    )
    _attr_release_url = "https://github.com/Hypfer/Valetudo/releases"

    def __init__(self, coordinator):
        super().__init__(coordinator, "software_update")
        self._install_active = False
        self._progress = None

    @property
    def updater(self):
        return self.coordinator.data.get("updater") or {}

    @property
    def available(self):
        return (super().available and bool(self.updater)
                and self.updater.get("state") != DISABLED) or self._install_active

    @property
    def installed_version(self):
        return self.coordinator.data.get("installed_version")

    @property
    def latest_version(self):
        if self.updater.get("state") in (READY, DOWNLOADING, APPLY):
            return self.updater.get("version")
        if self.updater.get("state") == CURRENT:
            return self.installed_version
        return None

    @property
    def in_progress(self):
        return self._install_active or self.updater.get("state") == DOWNLOADING or (
            self.updater.get("state") == APPLY and self.updater.get("busy") is True)

    @property
    def update_percentage(self):
        return self._progress if self._install_active else self.updater.get("progress")

    @property
    def extra_state_attributes(self):
        return {"updater_status": self.updater.get("state"), "updater_error": self.updater.get("error"),
                "updater_message": self.updater.get("message"),
                "automatic_check_interval": self.coordinator.check_interval,
                "last_checked": self.coordinator.last_checked}

    def version_is_newer(self, latest_version, installed_version):
        # The robot's updater decides compatibility, including nightly commit ids.
        return latest_version != installed_version

    async def async_release_notes(self):
        notes = self.updater.get("changelog")
        return "Keep the robot on its charging dock. Do not interrupt power while updating.\n\n" + (
            notes if isinstance(notes, str) else "See the Valetudo release page for details.")

    async def async_install(self, version, backup, **kwargs):
        if backup:
            raise HomeAssistantError("This integration does not create robot backups")
        target = self.latest_version
        if not target or (version is not None and version != target) or self.updater.get("state") not in (READY, APPLY):
            raise HomeAssistantError("Check for updates first; only the robot's offered version can be installed")
        self._install_active = True
        self._progress = None
        self.async_write_ha_state()

        def report(state):
            self._progress = state.get("progress") if state.get("state") == DOWNLOADING else None
            self.async_write_ha_state()

        try:
            await self.coordinator.install_update(target, report)
        finally:
            self._install_active = False
            self._progress = None
            self.async_write_ha_state()
