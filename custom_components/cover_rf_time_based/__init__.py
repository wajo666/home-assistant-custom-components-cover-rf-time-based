"""Cover RF Time Based integration for Home Assistant.

Time based covers with optional tilt support, driven by scripts or by wrapping
an existing cover entity. Covers can be configured in the UI (config entries)
or in YAML (``cover:`` platform ``cover_rf_time_based``).
"""
from __future__ import annotations

import logging

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN

try:  # moved from homeassistant.helpers to homeassistant.config
    from homeassistant.config import config_per_platform
except ImportError:  # pragma: no cover - older Home Assistant
    from homeassistant.helpers import config_per_platform

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.COVER]

# Covers are configured in the UI or as `cover:` platform entries, never under the domain key
CONFIG_SCHEMA = cv.platform_only_config_schema(DOMAIN)

# Marker entries without a cover of their own
_YAML_PLACEHOLDER = "yaml_config"
_MIGRATION_MARKER = "migration_completed"  # created by versions < 2.3.0


def _is_marker(entry: ConfigEntry) -> bool:
    return bool(entry.data.get(_YAML_PLACEHOLDER) or entry.data.get(_MIGRATION_MARKER))


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the integration (YAML detection, cleanup of marker entries)."""
    hass.data.setdefault(DOMAIN, {})

    yaml_configs = [conf for platform, conf in config_per_platform(config, "cover") if platform == DOMAIN]
    hass.data[DOMAIN]["yaml_configs"] = yaml_configs

    for entry in hass.config_entries.async_entries(DOMAIN):
        # "Migration Complete" entries (old versions) and a YAML placeholder that
        # is no longer needed only show up as empty covers / clutter
        if entry.data.get(_MIGRATION_MARKER) or (entry.data.get(_YAML_PLACEHOLDER) and not yaml_configs):
            _LOGGER.info("Removing obsolete config entry '%s'", entry.title)
            await hass.config_entries.async_remove(entry.entry_id)

    if not yaml_configs:
        return True

    entries = hass.config_entries.async_entries(DOMAIN)
    if not any(entry.data.get(_YAML_PLACEHOLDER) for entry in entries):
        # Makes the integration (and the migration option) visible in the UI
        hass.async_create_task(
            hass.config_entries.flow.async_init(DOMAIN, context={"source": "import"}, data={_YAML_PLACEHOLDER: True})
        )

    total_yaml_devices = sum(len(cfg.get("devices", {})) for cfg in yaml_configs)
    ui_covers = [entry for entry in entries if not _is_marker(entry)]
    if total_yaml_devices > len(ui_covers):
        persistent_notification.async_create(
            hass,
            f"**Cover Time Based**: {total_yaml_devices} cover(s) are configured in YAML.\n\n"
            "They keep working, but they can be migrated to the UI: "
            "**Settings** → **Devices & Services** → **Cover Time Based** → **Add entry** → **Migrate**.",
            title="Cover Time Based - migration available",
            notification_id=f"{DOMAIN}_migration_available",
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a cover from a config entry."""
    if _is_marker(entry):
        return True
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if _is_marker(entry):
        return True
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload a config entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)
