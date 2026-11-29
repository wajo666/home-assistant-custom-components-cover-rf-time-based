"""Tests for cover_rf_time_based: travel calculation and entity behaviour.

The entity is driven with a fake ``hass`` and a controllable clock, so the
tests run without a Home Assistant instance (only the package is needed).
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.cover_rf_time_based import entity as entity_mod
from custom_components.cover_rf_time_based.entity import CoverTimeBased
from custom_components.cover_rf_time_based.models import DeviceConfig, ScriptsConfig, WrapperConfig
from custom_components.cover_rf_time_based.travelcalculator import TravelCalculator, TravelStatus

WRAPPED = "cover.hk_roleta"
# HomeKit-like cover: OPEN | CLOSE | SET_POSITION (no STOP)
FEATURES_NO_STOP = 1 | 2 | 4


# ------------------------------------------------------------------ helpers
def make_config(**kw) -> DeviceConfig:
    base = dict(
        name="Test",
        device_class="shutter",
        travel_time_down=20,
        travel_time_up=20,
        tilting_time_down=4,
        tilting_time_up=4,
        send_stop_at_ends=False,
        always_confident=False,
        block_tilt_if_open=False,
        tilt_only_when_closed=False,
        discrete_tilt=False,
        availability_template=None,
        command_delay=0,
        position_via_wrapper=False,
    )
    base.update(kw)
    return DeviceConfig(**base)


def make_scripts(**kw) -> ScriptsConfig:
    base = dict(open_script=None, close_script=None, stop_script=None,
                tilt_open_script=None, tilt_close_script=None, tilt_stop_script=None)
    base.update(kw)
    return ScriptsConfig(**base)


class FakeHass:
    def __init__(self, wrapped_features: int | None = None, wrapped_attrs: dict | None = None):
        self.services = SimpleNamespace(async_call=AsyncMock())
        self._states = {}
        if wrapped_features is not None:
            attrs = {"supported_features": wrapped_features, **(wrapped_attrs or {})}
            self._states[WRAPPED] = SimpleNamespace(attributes=attrs)
        self.states = SimpleNamespace(get=self._states.get)
        self.tasks = []

    def async_create_task(self, coro, *args, **kwargs):
        task = asyncio.get_running_loop().create_task(coro)
        self.tasks.append(task)
        return task


class Clock:
    def __init__(self, cover: CoverTimeBased):
        self.cover = cover
        self.now = 1000.0
        self._apply()

    def _apply(self):
        self.cover.tc.time_set_from_outside = self.now
        self.cover.tilt_tc.time_set_from_outside = self.now

    async def advance(self, seconds: float, step: float = 0.1):
        """Advance time, ticking the 100 ms updater like Home Assistant would."""
        end = self.now + seconds
        while self.now < end - 1e-9:
            self.now = min(end, self.now + step)
            self._apply()
            self.cover._update_cover_position()
            await asyncio.sleep(0)
        await asyncio.sleep(0)


def make_cover(config=None, scripts=None, wrapped=None, hass=None) -> tuple[CoverTimeBased, FakeHass, Clock]:
    cover = CoverTimeBased("dev1", config or make_config(), scripts or make_scripts(), WrapperConfig(wrapped))
    cover.hass = hass or FakeHass()
    cover.entity_id = "cover.test"
    cover.async_write_ha_state = MagicMock()
    return cover, cover.hass, Clock(cover)


def calls(hass: FakeHass) -> list[tuple]:
    out = []
    for c in hass.services.async_call.call_args_list:
        domain, service, data = c.args[:3]
        out.append((domain, service, data.get("entity_id"), {k: v for k, v in data.items() if k != "entity_id"}))
    return out


@pytest.fixture(autouse=True)
def no_timer():
    with patch.object(entity_mod, "async_track_time_interval", return_value=MagicMock()):
        yield


SCRIPT_TRIO = dict(open_script="script.up", close_script="script.down", stop_script="script.stop")


# ------------------------------------------------------------------ travel calculator
class TestTravelCalculator:
    def calc(self, delay=0):
        tc = TravelCalculator(20, 10, delay)
        tc.time_set_from_outside = 0.0
        return tc

    def test_linear_up_and_down_times(self):
        tc = self.calc()
        tc.start_travel_up()
        tc.time_set_from_outside = 5.0
        assert tc.current_position() == 50  # up takes 10 s
        tc.set_position(100)
        tc.time_set_from_outside = 0.0
        tc.start_travel_down()
        tc.time_set_from_outside = 5.0
        assert tc.current_position() == 75  # down takes 20 s

    def test_position_reached_at_travel_time(self):
        tc = self.calc()
        tc.start_travel(30)  # 0 -> 30 up: 3 s
        tc.time_set_from_outside = 2.9
        assert not tc.position_reached()
        tc.time_set_from_outside = 3.0
        assert tc.position_reached()

    def test_rounding_not_truncation(self):
        tc = self.calc()
        tc.set_position(100)
        tc.start_travel_down()
        tc.time_set_from_outside = 0.1  # 0.5 % travelled
        assert tc.current_position() == 100

    def test_command_delay_lags_display_but_not_stop(self):
        tc = self.calc(delay=1.0)
        tc.start_travel_up()  # 10 s up
        tc.time_set_from_outside = 0.5
        assert tc.current_position() == 0  # motor not started yet
        tc.time_set_from_outside = 3.0
        assert tc.current_position() == 20  # 2 s of real travel
        tc.stop()  # STOP is delayed as well: motor runs 3 s in total
        assert tc.current_position() == 30
        assert not tc.is_traveling()

    def test_command_delay_target_reached_after_travel_time(self):
        tc = self.calc(delay=1.0)
        tc.start_travel(50)  # 5 s
        tc.time_set_from_outside = 5.0
        assert tc.position_reached()
        tc.stop()
        assert tc.current_position() == 50

    def test_open_when_already_open_finishes_immediately(self):
        tc = self.calc()
        tc.set_position(100)
        tc.start_travel_up()
        assert tc.travel_direction == TravelStatus.DIRECTION_UP
        assert tc.position_reached()

    def test_reverse_mid_travel_starts_from_current_position(self):
        tc = self.calc()
        tc.start_travel_up()
        tc.time_set_from_outside = 4.0  # 40
        tc.start_travel_down()
        assert tc.last_known_position == 40
        tc.time_set_from_outside = 8.0  # 4 s down = 20 %
        assert tc.current_position() == 20


# ------------------------------------------------------------------ script mode
class TestScriptMode:
    async def test_open_runs_script_and_finishes_without_stop(self):
        cover, hass, clock = make_cover(scripts=make_scripts(**SCRIPT_TRIO))
        await cover.async_open_cover()
        await clock.advance(21)
        assert calls(hass) == [("homeassistant", "turn_on", "script.up", {})]
        assert cover.current_cover_position == 100
        assert not cover.tc.is_traveling()

    async def test_intermediate_position_sends_stop(self):
        cover, hass, clock = make_cover(scripts=make_scripts(**SCRIPT_TRIO))
        await cover.async_set_cover_position(position=40)
        await clock.advance(9)
        assert cover.current_cover_position == 40
        assert [c[2] for c in calls(hass)] == ["script.up", "script.stop"]

    async def test_send_stop_at_ends(self):
        cover, hass, clock = make_cover(make_config(send_stop_at_ends=True), make_scripts(**SCRIPT_TRIO))
        await cover.async_close_cover()
        await clock.advance(1)
        cover.tc.set_position(100)
        await cover.async_close_cover()
        await clock.advance(21)
        assert [c[2] for c in calls(hass)][-1] == "script.stop"

    async def test_stop_is_sent_even_when_not_travelling(self):
        cover, hass, _ = make_cover(scripts=make_scripts(**SCRIPT_TRIO))
        await cover.async_stop_cover()
        assert calls(hass) == [("homeassistant", "turn_on", "script.stop", {})]

    async def test_set_position_equal_while_travelling_stops_calculation(self):
        cover, hass, clock = make_cover(scripts=make_scripts(**SCRIPT_TRIO))
        await cover.async_open_cover()
        await clock.advance(5)  # 25 %
        await cover.async_set_cover_position(position=cover.current_cover_position)
        assert not cover.tc.is_traveling()
        pos = cover.current_cover_position
        await clock.advance(5)
        assert cover.current_cover_position == pos
        assert [c[2] for c in calls(hass)] == ["script.up", "script.stop"]

    async def test_no_double_stop(self):
        cover, hass, clock = make_cover(scripts=make_scripts(**SCRIPT_TRIO))
        await cover.async_set_cover_position(position=50)
        await clock.advance(15, step=0.05)
        assert [c[2] for c in calls(hass)].count("script.stop") == 1


# ------------------------------------------------------------------ wrapper / hybrid
class TestWrapperMode:
    async def test_intermediate_position_delegated_when_enabled(self):
        hass = FakeHass(wrapped_features=FEATURES_NO_STOP)
        cover, hass, clock = make_cover(make_config(position_via_wrapper=True), wrapped=WRAPPED, hass=hass)
        await cover.async_set_cover_position(position=50)
        await clock.advance(12)
        assert calls(hass) == [("cover", "set_cover_position", WRAPPED, {"position": 50})]
        assert cover.current_cover_position == 50

    async def test_default_open_and_timed_stop_script_even_if_wrapped_has_set_position(self):
        """HomeKit covers advertise SET_POSITION but often only open/close (e.g. Bubendorff)."""
        hass = FakeHass(wrapped_features=FEATURES_NO_STOP)
        cover, hass, clock = make_cover(scripts=make_scripts(stop_script="script.stop"), wrapped=WRAPPED, hass=hass)
        await cover.async_set_cover_position(position=50)
        await clock.advance(11)
        assert calls(hass) == [
            ("cover", "open_cover", WRAPPED, {}),
            ("homeassistant", "turn_on", "script.stop", {}),
        ]
        assert cover.current_cover_position == 50

    async def test_ends_use_open_close(self):
        hass = FakeHass(wrapped_features=FEATURES_NO_STOP)
        cover, hass, _ = make_cover(wrapped=WRAPPED, hass=hass)
        await cover.async_set_cover_position(position=100)
        assert calls(hass) == [("cover", "open_cover", WRAPPED, {})]

    async def test_without_set_position_falls_back_to_timed_stop(self):
        hass = FakeHass(wrapped_features=1 | 2 | 8)  # OPEN | CLOSE | STOP
        cover, hass, clock = make_cover(wrapped=WRAPPED, hass=hass)
        await cover.async_set_cover_position(position=50)
        await clock.advance(11)
        assert [c[1] for c in calls(hass)] == ["open_cover", "stop_cover"]

    async def test_stop_script_wins_over_wrapped_stop(self):
        hass = FakeHass(wrapped_features=FEATURES_NO_STOP)
        cover, hass, _ = make_cover(scripts=make_scripts(stop_script="script.stop"), wrapped=WRAPPED, hass=hass)
        await cover.async_stop_cover()
        assert calls(hass) == [("homeassistant", "turn_on", "script.stop", {})]

    async def test_unsupported_stop_is_not_called(self):
        hass = FakeHass(wrapped_features=FEATURES_NO_STOP)
        cover, hass, _ = make_cover(wrapped=WRAPPED, hass=hass)
        await cover.async_stop_cover()
        assert calls(hass) == []

    async def test_follows_wrapped_position_when_idle(self):
        hass = FakeHass(wrapped_features=FEATURES_NO_STOP)
        cover, _, _ = make_cover(wrapped=WRAPPED, hass=hass)
        event = SimpleNamespace(data={"new_state": SimpleNamespace(attributes={"current_position": 100})})
        cover._wrapper_state_changed(event)
        assert cover.current_cover_position == 100

    async def test_ignores_wrapped_position_while_travelling(self):
        hass = FakeHass(wrapped_features=FEATURES_NO_STOP)
        cover, _, clock = make_cover(wrapped=WRAPPED, hass=hass)
        await cover.async_open_cover()
        await clock.advance(2)
        event = SimpleNamespace(data={"new_state": SimpleNamespace(attributes={"current_position": 100})})
        cover._wrapper_state_changed(event)
        assert cover.current_cover_position == 10

    async def test_discrete_tilt_close_updates_main_position(self):
        """Bubendorff style: tilt close = cover closes; wrapped report must not be dropped."""
        hass = FakeHass(wrapped_features=FEATURES_NO_STOP)
        scripts = make_scripts(stop_script="script.stop", tilt_open_script="script.slats_open",
                               tilt_close_script="script.close", tilt_stop_script="script.stop")
        cover, hass, clock = make_cover(make_config(discrete_tilt=True, tilting_time_down=10), scripts, WRAPPED, hass)
        cover.tc.set_position(100)
        cover.tilt_tc.set_position(100)
        await cover.async_close_cover_tilt()
        await clock.advance(3)
        event = SimpleNamespace(data={"new_state": SimpleNamespace(attributes={"current_position": 0})})
        cover._wrapper_state_changed(event)
        assert cover.current_cover_position == 0
        assert cover.is_closed
        await clock.advance(8)
        assert cover.current_cover_tilt_position == 0

    async def test_discrete_tilt_has_no_tilt_percentage(self):
        scripts = make_scripts(tilt_open_script="script.a", tilt_close_script="script.b")
        cover, _, _ = make_cover(make_config(discrete_tilt=True), scripts, WRAPPED, FakeHass(FEATURES_NO_STOP))
        from homeassistant.components.cover import CoverEntityFeature
        assert not cover.supported_features & CoverEntityFeature.SET_TILT_POSITION
        assert cover.supported_features & CoverEntityFeature.CLOSE_TILT


# ------------------------------------------------------------------ tilt
class TestTilt:
    def tilt_cover(self, **cfg):
        scripts = make_scripts(**SCRIPT_TRIO, tilt_open_script="script.t_up",
                               tilt_close_script="script.t_down", tilt_stop_script="script.t_stop")
        return make_cover(make_config(**cfg), scripts)

    async def test_tilt_position_int_and_timed(self):
        cover, hass, clock = self.tilt_cover()
        await cover.async_set_cover_tilt_position(tilt_position=50)
        await clock.advance(2.5)
        assert cover.current_cover_tilt_position == 50
        assert isinstance(cover.current_cover_tilt_position, int)
        assert [c[2] for c in calls(hass)] == ["script.t_up", "script.t_stop"]

    async def test_tilt_stop_always_sent(self):
        cover, hass, _ = self.tilt_cover()
        await cover.async_stop_cover_tilt()
        assert calls(hass) == [("homeassistant", "turn_on", "script.t_stop", {})]

    async def test_tilt_only_when_closed(self):
        cover, hass, _ = self.tilt_cover(tilt_only_when_closed=True)
        cover.tc.set_position(40)
        await cover.async_open_cover_tilt()
        assert calls(hass) == []
        assert cover.extra_state_attributes["tilt_is_allowed"] is False

    async def test_tilt_only_when_closed_resets_tilt_on_opening(self):
        cover, _, _ = self.tilt_cover(tilt_only_when_closed=True)
        cover.tilt_tc.set_position(80)
        await cover.async_open_cover()
        assert cover.current_cover_tilt_position == 0

    async def test_block_tilt_if_open(self):
        cover, hass, _ = self.tilt_cover(block_tilt_if_open=True)
        cover.tc.set_position(100)
        await cover.async_close_cover_tilt()
        assert calls(hass) == []
        cover.tc.set_position(50)
        await cover.async_close_cover_tilt()
        assert [c[2] for c in calls(hass)] == ["script.t_down"]


# ------------------------------------------------------------------ restore / services
class TestRestoreAndServices:
    async def test_restore_position_and_tilt(self):
        scripts = make_scripts(**SCRIPT_TRIO, tilt_open_script="script.t_up")
        cover, _, _ = make_cover(scripts=scripts)
        old = SimpleNamespace(attributes={"current_position": 30, "current_tilt_position": 70.0,
                                          "unconfirmed_state": "False"})
        cover.async_get_last_state = AsyncMock(return_value=old)
        await cover._restore_state()
        assert cover.current_cover_position == 30
        assert cover.current_cover_tilt_position == 70
        assert cover.assumed_state is False

    async def test_set_known_position_current(self):
        cover, hass, _ = make_cover(scripts=make_scripts(**SCRIPT_TRIO))
        await cover.async_set_known_position(position=60, confident=True, position_type="current")
        assert cover.current_cover_position == 60
        assert cover.assumed_state is False
        assert calls(hass) == []

    async def test_set_known_action_open_moves_without_command(self):
        cover, hass, clock = make_cover(scripts=make_scripts(**SCRIPT_TRIO))
        await cover.async_set_known_action(action="open")
        await clock.advance(21)
        assert cover.current_cover_position == 100
        assert calls(hass) == []

    async def test_send_command(self):
        cover, hass, _ = make_cover(scripts=make_scripts(**SCRIPT_TRIO))
        await cover.async_send_command(command="close_cover")
        assert calls(hass) == [("homeassistant", "turn_on", "script.down", {})]


# ------------------------------------------------------------------ migration
class TestMigration:
    async def test_wrapper_keeps_stop_script_tilt_and_yaml_id(self):
        from custom_components.cover_rf_time_based.migration import _convert_yaml_device_to_ui

        ui = await _convert_yaml_device_to_ui(None, "obyvacka", {
            "name": "Obyvacka", "cover_entity_id": WRAPPED, "stop_script_entity_id": "script.stop",
            "tilt_close_script_entity_id": "script.close", "discrete_tilt": True,
        })
        assert ui["mode"] == "wrapper"
        assert ui["stop_script_entity_id"] == "script.stop"
        assert ui["tilt_close_script_entity_id"] == "script.close"
        assert ui["discrete_tilt"] is True
        assert ui["yaml_device_id"] == "obyvacka"


class TestSetupCleanup:
    async def test_marker_entries_removed(self):
        from custom_components.cover_rf_time_based import async_setup

        ghost = SimpleNamespace(entry_id="g", title="Migration Complete", data={"migration_completed": True})
        placeholder = SimpleNamespace(entry_id="p", title="YAML Configuration", data={"yaml_config": True})
        real = SimpleNamespace(entry_id="r", title="Cover", data={"name": "Cover"})
        hass = MagicMock()
        hass.data = {}
        hass.config_entries.async_entries.return_value = [ghost, placeholder, real]
        hass.config_entries.async_remove = AsyncMock()
        assert await async_setup(hass, {})
        removed = [c.args[0] for c in hass.config_entries.async_remove.call_args_list]
        assert removed == ["g", "p"]


def test_all_modules_import():
    import importlib

    for mod in ("cover", "config_flow", "helpers", "migration"):
        importlib.import_module(f"custom_components.cover_rf_time_based.{mod}")


class TestOptionsFlow:
    async def test_options_keep_hidden_keys_and_drop_cleared(self):
        from unittest.mock import PropertyMock

        from custom_components.cover_rf_time_based.config_flow import CoverRfTimeBasedOptionsFlow

        data = {
            "name": "Obyvacka", "mode": "wrapper", "yaml_device_id": "obyvacka", "block_tilt_if_open": True,
            "cover_entity_id": WRAPPED, "stop_script_entity_id": "script.stop",
            "tilt_close_script_entity_id": "script.close", "travelling_time_down": 29,
        }
        entry = SimpleNamespace(data=data, options={})
        flow = CoverRfTimeBasedOptionsFlow()
        flow.hass = MagicMock()
        flow.flow_id, flow.handler = "f", "h"
        with patch.object(CoverRfTimeBasedOptionsFlow, "config_entry", new_callable=PropertyMock, return_value=entry):
            # user cleared the tilt close script and changed the travel time
            await flow.async_step_init({
                "cover_entity_id": WRAPPED, "stop_script_entity_id": "script.stop", "travelling_time_down": 31,
            })
        new = flow.hass.config_entries.async_update_entry.call_args.kwargs["data"]
        assert new["yaml_device_id"] == "obyvacka"
        assert new["block_tilt_if_open"] is True
        assert new["name"] == "Obyvacka" and new["mode"] == "wrapper"
        assert new["travelling_time_down"] == 31
        assert "tilt_close_script_entity_id" not in new
