"""Time based cover entity."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.cover import (
    ATTR_CURRENT_POSITION,
    ATTR_CURRENT_TILT_POSITION,
    ATTR_POSITION,
    ATTR_TILT_POSITION,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.const import (
    ATTR_SUPPORTED_FEATURES,
    SERVICE_CLOSE_COVER,
    SERVICE_CLOSE_COVER_TILT,
    SERVICE_OPEN_COVER,
    SERVICE_OPEN_COVER_TILT,
    SERVICE_SET_COVER_POSITION,
    SERVICE_SET_COVER_TILT_POSITION,
    SERVICE_STOP_COVER,
    SERVICE_STOP_COVER_TILT,
)
from homeassistant.core import Event, callback
from homeassistant.helpers.event import (
    TrackTemplate,
    async_track_state_change_event,
    async_track_template_result,
    async_track_time_interval,
)
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    ATTR_ACTION,
    ATTR_CONFIDENT,
    ATTR_DEVICE_ID,
    ATTR_POSITION_TYPE_CURRENT,
    ATTR_POSITION_TYPE_TARGET,
    ATTR_UNCONFIRMED_STATE,
    CONF_BLOCK_TILT_IF_OPEN,
    CONF_COMMAND_DELAY,
    CONF_DISCRETE_TILT,
    CONF_POSITION_VIA_WRAPPER,
    CONF_TILT_ONLY_WHEN_CLOSED,
    CONF_TILT_STOP_SCRIPT_ENTITY_ID,
    CONF_TILTING_TIME_DOWN,
    CONF_TILTING_TIME_UP,
    CONF_TRAVELLING_TIME_DOWN,
    CONF_TRAVELLING_TIME_UP,
    TILT_BLOCKED_LOG,
    TRAVEL_TIME_INTERVAL,
)
from .models import DeviceConfig, ScriptsConfig, WrapperConfig
from .travelcalculator import TravelCalculator, TravelStatus

_LOGGER = logging.getLogger(__name__)

# Feature the wrapped cover needs for a forwarded command
_REQUIRED_FEATURE = {
    SERVICE_OPEN_COVER: CoverEntityFeature.OPEN,
    SERVICE_CLOSE_COVER: CoverEntityFeature.CLOSE,
    SERVICE_STOP_COVER: CoverEntityFeature.STOP,
    SERVICE_SET_COVER_POSITION: CoverEntityFeature.SET_POSITION,
    SERVICE_OPEN_COVER_TILT: CoverEntityFeature.OPEN_TILT,
    SERVICE_CLOSE_COVER_TILT: CoverEntityFeature.CLOSE_TILT,
    SERVICE_STOP_COVER_TILT: CoverEntityFeature.STOP_TILT,
    SERVICE_SET_COVER_TILT_POSITION: CoverEntityFeature.SET_TILT_POSITION,
}

_ENDS = (0, 100)


def _as_int(value: Any) -> int | None:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


class CoverTimeBased(CoverEntity, RestoreEntity):
    """Cover whose position is calculated from travel time."""

    _attr_should_poll = False

    def __init__(self, device_id: str, config: DeviceConfig, scripts: ScriptsConfig, wrapper: WrapperConfig):
        self._device_id = device_id
        self._config = config
        self._attr_name = config.name
        self._attr_unique_id = f"cover_rf_timebased_uuid_{device_id}"
        self._attr_device_class = config.device_class
        self._send_stop_at_ends = config.send_stop_at_ends
        self._always_confident = config.always_confident
        self._tilt_only_when_closed = config.tilt_only_when_closed
        self._block_tilt_if_open = config.block_tilt_if_open
        self._discrete_tilt = config.discrete_tilt
        # Send intermediate positions to the wrapped cover (only if it really supports them)
        self._position_via_wrapper = config.position_via_wrapper
        self._assume_uncertain_position = not self._always_confident
        self._stopping = False
        # True while the wrapped cover moves to a position by itself (no STOP needed)
        self._delegated_position = False
        self._cover_entity_id = wrapper.cover_entity_id
        self._availability_template = config.availability_template
        self._open_script_entity_id = scripts.open_script
        self._close_script_entity_id = scripts.close_script
        self._stop_script_entity_id = scripts.stop_script
        self._tilt_open_script_entity_id = scripts.tilt_open_script
        self._tilt_close_script_entity_id = scripts.tilt_close_script
        self._tilt_stop_script_entity_id = scripts.tilt_stop_script
        self._has_tilt = any([
            self._tilt_open_script_entity_id,
            self._tilt_close_script_entity_id,
            self._tilt_stop_script_entity_id,
        ])
        # Tilt is moved by the wrapped cover itself (no tilt open/close scripts)
        self._tilt_via_wrapper = bool(
            self._cover_entity_id
            and not self._tilt_open_script_entity_id
            and not self._tilt_close_script_entity_id
        )
        self.tc = TravelCalculator(config.travel_time_down, config.travel_time_up, config.command_delay)
        self.tilt_tc = TravelCalculator(config.tilting_time_down, config.tilting_time_up, config.command_delay)
        self._unsubscribe_auto_update = None

    # ------------------------------------------------------------------ state
    @property
    def supported_features(self) -> CoverEntityFeature:
        feats = (
            CoverEntityFeature.OPEN
            | CoverEntityFeature.CLOSE
            | CoverEntityFeature.SET_POSITION
            | CoverEntityFeature.STOP
        )
        if self._has_tilt:
            feats |= CoverEntityFeature.OPEN_TILT | CoverEntityFeature.CLOSE_TILT | CoverEntityFeature.STOP_TILT
            if not self._discrete_tilt:
                feats |= CoverEntityFeature.SET_TILT_POSITION
        return feats

    @property
    def is_closed(self) -> bool:
        return self.tc.is_closed()

    @property
    def current_cover_position(self) -> int:
        return self.tc.current_position()

    @property
    def current_cover_tilt_position(self) -> int | None:
        if not self._has_tilt:
            return None
        return self.tilt_tc.current_position()

    @property
    def assumed_state(self) -> bool:
        return self._assume_uncertain_position

    @property
    def available(self) -> bool:
        if self._availability_template is None:
            return True
        try:
            return bool(self._availability_template.async_render())
        except Exception:  # noqa: BLE001 - a broken template must not hide the cover
            return True

    @property
    def is_opening(self) -> bool:
        return self.tc.is_traveling() and self.tc.travel_direction == TravelStatus.DIRECTION_UP

    @property
    def is_closing(self) -> bool:
        return self.tc.is_traveling() and self.tc.travel_direction == TravelStatus.DIRECTION_DOWN

    @property
    def is_tilting(self) -> bool:
        return self._has_tilt and self.tilt_tc.is_traveling()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attr: dict[str, Any] = {
            ATTR_UNCONFIRMED_STATE: str(self._assume_uncertain_position),
            ATTR_CONFIDENT: not self._assume_uncertain_position,
            ATTR_DEVICE_ID: self._device_id,
            "tilt_is_allowed": not self._should_block_tilt(),
        }
        if self._has_tilt:
            attr[CONF_TILTING_TIME_DOWN] = self._config.tilting_time_down
            attr[CONF_TILTING_TIME_UP] = self._config.tilting_time_up
            attr[CONF_TILT_STOP_SCRIPT_ENTITY_ID] = self._tilt_stop_script_entity_id
            attr[CONF_TILT_ONLY_WHEN_CLOSED] = self._tilt_only_when_closed
            attr[CONF_DISCRETE_TILT] = self._discrete_tilt
        attr[CONF_TRAVELLING_TIME_DOWN] = self._config.travel_time_down
        attr[CONF_TRAVELLING_TIME_UP] = self._config.travel_time_up
        attr[CONF_BLOCK_TILT_IF_OPEN] = self._block_tilt_if_open
        attr[CONF_COMMAND_DELAY] = self._config.command_delay
        if self._cover_entity_id:
            attr[CONF_POSITION_VIA_WRAPPER] = self._position_via_wrapper
        return attr

    # ------------------------------------------------------------------ lifecycle
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self._restore_state()
        self._setup_availability()
        self._setup_wrapper_state_listener()
        self.async_on_remove(self.stop_auto_updater)

    async def _restore_state(self) -> None:
        old = await self.async_get_last_state()
        if not old:
            return
        pos = _as_int(old.attributes.get(ATTR_CURRENT_POSITION))
        if pos is not None:
            self.tc.set_position(max(0, min(100, pos)))
        if self._has_tilt:
            tilt = _as_int(old.attributes.get(ATTR_CURRENT_TILT_POSITION))
            if tilt is not None:
                self.tilt_tc.set_position(max(0, min(100, tilt)))
        unconfirmed = old.attributes.get(ATTR_UNCONFIRMED_STATE)
        if unconfirmed is not None and not self._always_confident:
            self._assume_uncertain_position = (
                unconfirmed if isinstance(unconfirmed, bool) else str(unconfirmed).lower() == "true"
            )

    def _setup_availability(self) -> None:
        tpl = self._availability_template
        if tpl is None:
            return
        tpl.hass = self.hass

        @callback
        def _template_updated(event, updates) -> None:
            self.async_write_ha_state()

        try:
            info = async_track_template_result(self.hass, [TrackTemplate(tpl, None)], _template_updated)
            self.async_on_remove(info.async_remove)
        except Exception as ex:  # noqa: BLE001
            _LOGGER.error("%s: availability template setup failed: %s", self.name, ex)

    def _setup_wrapper_state_listener(self) -> None:
        if self._cover_entity_id is None:
            return
        self.async_on_remove(
            async_track_state_change_event(self.hass, self._cover_entity_id, self._wrapper_state_changed)
        )

    @callback
    def _wrapper_state_changed(self, event: Event) -> None:
        """Follow position changes reported by the wrapped cover.

        Main position and tilt are followed independently: an update is only
        ignored while that part is travelling under our own control. (A tilt
        command that moves the whole cover, e.g. discrete slats, still updates
        the main position.)
        """
        new_state = event.data.get("new_state")
        if new_state is None:
            return
        changed = False
        if not self.tc.is_traveling():
            pos = _as_int(new_state.attributes.get(ATTR_CURRENT_POSITION))
            if pos is not None and pos != self.tc.current_position():
                _LOGGER.debug("%s: position %d from %s", self.name, pos, self._cover_entity_id)
                self.tc.set_position(pos)
                changed = True
        if self._has_tilt and self._tilt_via_wrapper and not self.tilt_tc.is_traveling():
            tilt = _as_int(new_state.attributes.get(ATTR_CURRENT_TILT_POSITION))
            if tilt is not None and tilt != self.tilt_tc.current_position():
                _LOGGER.debug("%s: tilt %d from %s", self.name, tilt, self._cover_entity_id)
                self.tilt_tc.set_position(tilt)
                changed = True
        if changed:
            self.async_write_ha_state()

    # ------------------------------------------------------------------ travel loop
    def start_auto_updater(self) -> None:
        if self._unsubscribe_auto_update is None:
            self._unsubscribe_auto_update = async_track_time_interval(
                self.hass, self._update_cover_position, TRAVEL_TIME_INTERVAL
            )

    @callback
    def stop_auto_updater(self) -> None:
        if self._unsubscribe_auto_update is not None:
            self._unsubscribe_auto_update()
            self._unsubscribe_auto_update = None

    @callback
    def _update_cover_position(self, _now=None) -> None:
        moving = self.tc.is_traveling() or self.is_tilting
        main_done = self.tc.position_reached()
        tilt_done = self._has_tilt and self.tilt_tc.position_reached()
        # Stop the calculators synchronously so the next tick cannot fire twice
        send_main = self._finish_main_travel() if main_done else False
        send_tilt = self._finish_tilt_travel(send_main) if tilt_done else False
        if not self.tc.is_traveling() and not self.is_tilting:
            self.stop_auto_updater()
        if moving:
            self.async_write_ha_state()
        if send_main or send_tilt:
            self.hass.async_create_task(self._async_send_stops(send_main, send_tilt))

    def _finish_main_travel(self) -> bool:
        """Target reached: stop calculating; return True if STOP must be sent."""
        target = self.tc.travel_to_position
        self.tc.stop()
        if self._delegated_position:
            self._delegated_position = False
            return False
        return target not in _ENDS or self._send_stop_at_ends

    def _finish_tilt_travel(self, main_stop_sent: bool) -> bool:
        """Tilt target reached: stop calculating; return True if tilt STOP must be sent."""
        target = self.tilt_tc.travel_to_position
        self.tilt_tc.stop()
        separate = self._tilt_stop_script_entity_id is not None
        return target not in _ENDS or self._send_stop_at_ends or (separate and not main_stop_sent)

    async def _async_send_stops(self, send_main: bool, send_tilt: bool) -> None:
        if send_main:
            await self._handle_command(SERVICE_STOP_COVER)
        if send_tilt:
            await self._handle_command(SERVICE_STOP_COVER_TILT)

    # ------------------------------------------------------------------ tilt guard
    def _should_block_tilt(self) -> bool:
        pos = self.tc.current_position()
        return (self._tilt_only_when_closed and pos > 0) or (self._block_tilt_if_open and pos >= 100)

    def _tilt_blocked(self) -> bool:
        if self._should_block_tilt():
            _LOGGER.warning(TILT_BLOCKED_LOG, self.name, self.tc.current_position())
            return True
        return False

    # ------------------------------------------------------------------ cover commands
    def _reset_tilt_on_opening(self) -> None:
        """With tilt_only_when_closed, slats count as closed once the cover opens."""
        if self._has_tilt and self._tilt_only_when_closed:
            self.tilt_tc.set_position(0)

    async def async_open_cover(self, **kwargs: Any) -> None:
        self._delegated_position = False
        self._assume_uncertain_position = not self._always_confident
        self._reset_tilt_on_opening()
        self.tc.start_travel_up()
        self.start_auto_updater()
        self.async_write_ha_state()
        await self._handle_command(SERVICE_OPEN_COVER)

    async def async_close_cover(self, **kwargs: Any) -> None:
        self._delegated_position = False
        self._assume_uncertain_position = not self._always_confident
        self.tc.start_travel_down()
        self.start_auto_updater()
        self.async_write_ha_state()
        await self._handle_command(SERVICE_CLOSE_COVER)

    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Always send STOP: the cover may move without us knowing (remote, wall switch)."""
        if self._stopping:
            return
        self._stopping = True
        try:
            self._delegated_position = False
            self.tc.stop()
            self.async_write_ha_state()
            await self._handle_command(SERVICE_STOP_COVER)
        finally:
            self._stopping = False

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        position = int(kwargs[ATTR_POSITION])
        current = self.tc.current_position()
        if position == current:
            if self.tc.is_traveling():
                await self.async_stop_cover()
            else:
                self.async_write_ha_state()
            return
        self._assume_uncertain_position = not self._always_confident
        if position > current:
            self._reset_tilt_on_opening()
        self.tc.start_travel(position)
        self.start_auto_updater()
        self.async_write_ha_state()
        if (
            position not in _ENDS
            and self._position_via_wrapper
            and self._wrapped_supports(CoverEntityFeature.SET_POSITION)
        ):
            # The wrapped cover moves to the position itself: exact, no STOP needed
            self._delegated_position = True
            await self._call_wrapped(SERVICE_SET_COVER_POSITION, {ATTR_POSITION: position})
            return
        self._delegated_position = False
        await self._handle_command(SERVICE_OPEN_COVER if position > current else SERVICE_CLOSE_COVER)

    async def async_open_cover_tilt(self, **kwargs: Any) -> None:
        if not self._has_tilt or self._tilt_blocked():
            return
        self._assume_uncertain_position = not self._always_confident
        self.tilt_tc.start_travel_up()
        self.start_auto_updater()
        self.async_write_ha_state()
        await self._handle_command(SERVICE_OPEN_COVER_TILT)

    async def async_close_cover_tilt(self, **kwargs: Any) -> None:
        if not self._has_tilt or self._tilt_blocked():
            return
        self._assume_uncertain_position = not self._always_confident
        self.tilt_tc.start_travel_down()
        self.start_auto_updater()
        self.async_write_ha_state()
        await self._handle_command(SERVICE_CLOSE_COVER_TILT)

    async def async_stop_cover_tilt(self, **kwargs: Any) -> None:
        """Always send tilt STOP (same reason as async_stop_cover)."""
        if not self._has_tilt:
            return
        self.tilt_tc.stop()
        self.async_write_ha_state()
        await self._handle_command(SERVICE_STOP_COVER_TILT)

    async def async_set_cover_tilt_position(self, **kwargs: Any) -> None:
        if not self._has_tilt:
            _LOGGER.warning("%s: tilt is not configured", self.name)
            return
        if self._tilt_blocked():
            return
        tilt = int(kwargs[ATTR_TILT_POSITION])
        current = self.tilt_tc.current_position()
        if tilt == current:
            if self.tilt_tc.is_traveling():
                await self.async_stop_cover_tilt()
            else:
                self.async_write_ha_state()
            return
        self._assume_uncertain_position = not self._always_confident
        self.tilt_tc.start_travel(tilt)
        self.start_auto_updater()
        self.async_write_ha_state()
        if self._tilt_via_wrapper and self._wrapped_supports(CoverEntityFeature.SET_TILT_POSITION):
            await self._call_wrapped(SERVICE_SET_COVER_TILT_POSITION, {ATTR_TILT_POSITION: tilt})
            return
        await self._handle_command(SERVICE_OPEN_COVER_TILT if tilt > current else SERVICE_CLOSE_COVER_TILT)

    # ------------------------------------------------------------------ custom services
    async def async_set_known_position(self, **kwargs: Any) -> None:
        pos = kwargs.get("position")
        tilt = kwargs.get("tilt_position")
        confident = kwargs.get("confident", False)
        ptype = kwargs.get("position_type", ATTR_POSITION_TYPE_TARGET)
        if ptype not in (ATTR_POSITION_TYPE_TARGET, ATTR_POSITION_TYPE_CURRENT):
            raise ValueError("position_type must be 'target' or 'current'")
        self._assume_uncertain_position = False if self._always_confident else not confident
        if pos is not None:
            self._delegated_position = False
            if ptype == ATTR_POSITION_TYPE_TARGET:
                self.tc.start_travel(pos)
                self.start_auto_updater()
            else:
                self.tc.set_position(pos)
        if self._has_tilt and tilt is not None:
            if self._should_block_tilt():
                self.tilt_tc.set_position(0)
            elif ptype == ATTR_POSITION_TYPE_TARGET:
                self.tilt_tc.start_travel(tilt)
                self.start_auto_updater()
            else:
                self.tilt_tc.set_position(tilt)
        self.async_write_ha_state()

    async def async_set_known_action(self, **kwargs: Any) -> None:
        action = kwargs.get(ATTR_ACTION)
        if action not in ("open", "close", "stop"):
            raise ValueError("action must be one of open, close or stop")
        self._delegated_position = False
        if action == "stop":
            self.tc.stop()
            if self._has_tilt:
                self.tilt_tc.stop()
        else:
            self._assume_uncertain_position = not self._always_confident
            if action == "open":
                self.tc.start_travel_up()
            else:
                self.tc.start_travel_down()
            self.start_auto_updater()
        self.async_write_ha_state()

    async def async_send_command(self, **kwargs: Any) -> None:
        cmd = kwargs.get("command")
        mapping = {
            "open_cover": self.async_open_cover,
            "close_cover": self.async_close_cover,
            "stop_cover": self.async_stop_cover,
        }
        if self._has_tilt:
            mapping.update({
                "open_cover_tilt": self.async_open_cover_tilt,
                "close_cover_tilt": self.async_close_cover_tilt,
                "stop_cover_tilt": self.async_stop_cover_tilt,
            })
        fn = mapping.get(cmd)
        if fn is None:
            _LOGGER.warning("%s: unknown or unsupported command: %s", self.name, cmd)
            return
        await fn()

    # ------------------------------------------------------------------ command output
    def _wrapped_supports(self, feature: CoverEntityFeature) -> bool:
        if self._cover_entity_id is None:
            return False
        state = self.hass.states.get(self._cover_entity_id)
        if state is None:
            return False
        return bool((_as_int(state.attributes.get(ATTR_SUPPORTED_FEATURES)) or 0) & feature)

    async def _call_wrapped(self, service: str, data: dict[str, Any] | None = None) -> None:
        await self.hass.services.async_call(
            "cover", service, {"entity_id": self._cover_entity_id, **(data or {})}, blocking=False
        )

    async def _handle_command(self, command: str) -> None:
        """Send a command: a configured script wins, otherwise the wrapped cover."""
        self._assume_uncertain_position = not self._always_confident
        script = self._resolve_script_entity(command)
        if script:
            await self.hass.services.async_call(
                "homeassistant", "turn_on", {"entity_id": script}, blocking=False
            )
            return
        if self._cover_entity_id is None:
            _LOGGER.debug("%s: no script configured for %s", self.name, command)
            return
        feature = _REQUIRED_FEATURE.get(command)
        if feature is not None and not self._wrapped_supports(feature):
            _LOGGER.warning(
                "%s: %s does not support %s; configure a script for it", self.name, self._cover_entity_id, command
            )
            return
        await self._call_wrapped(command)

    def _resolve_script_entity(self, command: str) -> str | None:
        if command == SERVICE_OPEN_COVER:
            return self._open_script_entity_id
        if command == SERVICE_CLOSE_COVER:
            return self._close_script_entity_id
        if command == SERVICE_STOP_COVER:
            return self._stop_script_entity_id
        if command == SERVICE_OPEN_COVER_TILT:
            return self._tilt_open_script_entity_id or self._open_script_entity_id
        if command == SERVICE_CLOSE_COVER_TILT:
            return self._tilt_close_script_entity_id or self._close_script_entity_id
        if command == SERVICE_STOP_COVER_TILT:
            return self._tilt_stop_script_entity_id or self._stop_script_entity_id
        return None
