# Cover Time Based (script/entity)

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=for-the-badge)](https://hacs.xyz/docs/faq/custom_repositories)
[![GitHub release](https://img.shields.io/github/release/wajo666/home-assistant-custom-components-cover-rf-time-based.svg?style=for-the-badge)](https://github.com/wajo666/home-assistant-custom-components-cover-rf-time-based/releases)
[![Validate](https://img.shields.io/github/actions/workflow/status/wajo666/home-assistant-custom-components-cover-rf-time-based/validate.yml?style=for-the-badge&label=validate)](https://github.com/wajo666/home-assistant-custom-components-cover-rf-time-based/actions/workflows/validate.yml)

A Home Assistant cover whose **position is calculated from travel time**. Use it for covers that give no position feedback: RF (433 MHz) motors driven by an RF bridge, relay or switch controlled motors, or an existing cover entity that can only open/close.

Optional **tilt** (venetian blinds, shutters with orientable slats), continuous or discrete. Positions survive Home Assistant restarts.

Based on [davidramosweb's Cover Time Based](https://github.com/davidramosweb/home-assistant-custom-components-cover-time-based) and [nagyrobi's RF version](https://github.com/nagyrobi/home-assistant-custom-components-cover-rf-time-based).

## Features

- **Three modes**
  - **Script**: open / close / stop scripts (RF bridge, MQTT, relays, anything)
  - **Wrapper**: adds positions (and tilt) to an existing cover entity
  - **Hybrid**: wrapper for the main movement, scripts for tilt and/or stop
- **UI configuration** (config flow + options), YAML still supported, one-click YAML → UI migration
- **Tilt**: separate tilt times and scripts, *discrete tilt* for fixed slat positions, `tilt_only_when_closed`, `block_tilt_if_open`
- **Wrapper mode**: follows position changes of the wrapped cover (wall switch, its own app); optionally sends intermediate positions to the wrapped cover directly
- **Command delay** for slow RF/motor reaction, applied to start *and* stop
- **Availability template**, custom services to sync with sensors or captured RF codes

## Installation

### HACS

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/wajo666/home-assistant-custom-components-cover-rf-time-based`, category **Integration**
2. Download **Cover Time Based (script/entity)** and restart Home Assistant

### Manual

Copy `custom_components/cover_rf_time_based` into `<config>/custom_components/` and restart.

Requires Home Assistant **2024.11** or newer.

## Configuration (UI)

**Settings → Devices & services → Add integration → Cover Time Based**, then choose **Script** or **Wrapper** mode. Each cover is its own entry; change it later with **Configure**.

| Option | Description |
|---|---|
| Name, Device class | Entity name and icon type (`shutter`, `blind`, `curtain`, `garage`, …) |
| Travel time down / up | Seconds for a full close / open. Measure with the original remote, not through Home Assistant |
| Tilt time down / up | Seconds for a full tilt (only used with tilt) |
| Command delay | Seconds between sending a command and the motor reacting (see below) |
| Open / Close / Stop script | Script mode: required. Wrapper mode: optional stop script, used instead of the cover's own stop |
| Tilt open / close / stop script | Enables tilt. Missing tilt scripts fall back to the main scripts |
| Cover entity | Wrapper mode: the cover to wrap |
| Send positions to the cover entity | Wrapper mode, default off: send intermediate positions to the wrapped cover instead of open/close + timed stop |
| Send stop at ends | Run STOP also after reaching 0 % / 100 % (interlocked relays) |
| Always confident | Treat the position as exact (`assumed_state: false`); see below |
| Tilt only when closed | Tilt only when the cover is fully closed; opening resets tilt to 0 |
| Discrete tilt | Tilt open / close / stop only, no tilt percentage (slats with fixed positions, e.g. Bubendorff) |
| Availability template | Template that makes the cover unavailable, e.g. when the RF bridge is offline |

### How commands are sent

- A configured **script always wins**; otherwise the command goes to the wrapped cover.
- Commands the wrapped cover does not support (e.g. STOP on a HomeKit cover) are not sent; a warning asks you to configure a script for it.
- **Stop is always sent**, even when Home Assistant thinks the cover is idle. The cover may be moving because of a remote or wall switch.

### Wrapper mode

- **Intermediate positions**: by default the cover is opened/closed and stopped after the calculated time (stop script or the cover's own stop).
  With **Send positions to the cover entity** (`position_via_wrapper: true`) the position is sent to the wrapped cover via `set_cover_position` and it stops by itself. Enable it only if the cover really moves to any position: many covers (e.g. Bubendorff via HomeKit) advertise positions but only open/close.
- **Following the wrapped cover**: position (and tilt, if the wrapped cover handles tilt) reported by the wrapped cover is taken over whenever that part is not moving under our control. A tilt command that moves the whole cover (discrete slats: *tilt close* = close) therefore still updates the main position.

### Tilt

- **Continuous** (default): tilt percentage is calculated from the tilt times; intermediate tilt positions send a tilt STOP.
- **Discrete tilt**: only tilt open / close / stop are offered.
- `tilt_only_when_closed`: tilt commands are ignored unless the position is 0 %.
- `block_tilt_if_open` (YAML only): tilt commands are ignored while the position is 100 %.
- Attribute `tilt_is_allowed` shows whether tilt commands are accepted right now.

### Command delay

`command_delay` (seconds, default 0) is the time between sending a command and the motor reacting. It is applied to start **and** stop:

- the displayed position starts moving `command_delay` after the command,
- STOP for a target is sent after exactly the travel time, so the late STOP stops the motor on the target.

Use `0` for Zigbee / Z-Wave / Wi-Fi, typically `0.3`–`0.5` for RF.

### Always confident

`false` (default): the position is an estimate, all buttons stay active. Use it whenever the cover can also be moved outside Home Assistant.
`true`: Home Assistant trusts the position and disables e.g. *Open* at 100 %. Only for covers controlled exclusively by Home Assistant.

## Configuration (YAML)

YAML covers keep working. Home Assistant shows a notification offering the migration to the UI (Add entry → *Migrate*). Migrated covers keep their entity IDs and history; remove the YAML afterwards. See [MIGRATION.md](MIGRATION.md).

```yaml
cover:
  - platform: cover_rf_time_based
    devices:
      bedroom_cover:                      # unique id
        name: Bedroom Cover
        travelling_time_up: 36
        travelling_time_down: 34
        open_script_entity_id: script.rf_bedroom_up
        close_script_entity_id: script.rf_bedroom_down
        stop_script_entity_id: script.rf_bedroom_stop
        # optional
        device_class: shutter
        command_delay: 0.4
        send_stop_at_ends: false
        always_confident: false
        availability_template: "{{ is_state('binary_sensor.rf_bridge_status', 'on') }}"
        # tilt (optional)
        tilting_time_up: 1.5
        tilting_time_down: 1.5
        tilt_open_script_entity_id: script.rf_bedroom_tilt_up
        tilt_close_script_entity_id: script.rf_bedroom_tilt_down
        tilt_stop_script_entity_id: script.rf_bedroom_tilt_stop
        tilt_only_when_closed: false
        block_tilt_if_open: false
        discrete_tilt: false
```

Hybrid example (main movement from an existing cover, tilt and stop from scripts):

```yaml
cover:
  - platform: cover_rf_time_based
    devices:
      living_room_blinds:
        name: Living Room Blinds
        travelling_time_up: 28
        travelling_time_down: 29
        cover_entity_id: cover.living_room_motor
        position_via_wrapper: false                        # motor only knows open/close
        stop_script_entity_id: script.living_room_stop     # wrapped cover cannot stop
        tilting_time_up: 5
        tilting_time_down: 10
        tilt_open_script_entity_id: script.living_room_slats_open
        tilt_close_script_entity_id: script.living_room_slats_close
        discrete_tilt: true
        availability_template: "{{ not is_state('cover.living_room_motor', 'unavailable') }}"
```

## Services

### `cover_rf_time_based.set_known_position`

Sets a position learned elsewhere (sensor, other system) **without sending a command**.

| Field | Description |
|---|---|
| `position` | 0–100 |
| `tilt_position` | 0–100 (tilt covers) |
| `confident` | `true` when the position is confirmed (e.g. reed contact); default `false` |
| `position_type` | `target` (default): animate from the current position; `current`: set immediately |

```yaml
# garage door reed contact closed -> position is exactly 0
- trigger:
    - trigger: state
      entity_id: binary_sensor.garage_door_contact
      to: "off"
  actions:
    - action: cover_rf_time_based.set_known_position
      target:
        entity_id: cover.garage_door
      data:
        position: 0
        confident: true
        position_type: current
```

### `cover_rf_time_based.set_known_action`

The cover was opened, closed or stopped outside Home Assistant (e.g. an RF bridge caught the remote's code). The movement is played in Home Assistant **without sending a command**. `action`: `open`, `close` or `stop`.

### `cover_rf_time_based.send_command`

Runs a cover command by name: `open_cover`, `close_cover`, `stop_cover`, `open_cover_tilt`, `close_cover_tilt`, `stop_cover_tilt`.

## Example scripts

### RF bridge (Tasmota or ESPHome)

One queued transmitter script keeps a gap between codes; the cover scripts only pass the code:

```yaml
rf_transmitter:
  alias: RF transmitter
  mode: queued
  max: 30
  sequence:
    # Tasmota
    - action: mqtt.publish
      data:
        topic: cmnd/rf-bridge-1/rfraw
        payload: "{{ rfraw_data }}"
    # or ESPHome
    # - action: esphome.sonoff_rf_bridge_send_rf_raw
    #   data:
    #     raw: "{{ rfraw_data }}"
    - delay: "00:00:01"

rf_bedroom_down:
  alias: RF bedroom DOWN
  sequence:
    - action: script.turn_on
      target:
        entity_id: script.rf_transmitter
      data:
        variables:
          rfraw_data: "AAB0XXXXX....XXXXXXXXXX"
# rf_bedroom_up / rf_bedroom_stop: same with their codes
```

RAW codes on a Sonoff RF Bridge need the [Portisch firmware](https://github.com/Portisch/RF-Bridge-EFM8BB1/wiki). With Tasmota, send `rfraw 0` once some time after the last movement to stop raw sniffing.

ESPHome can expose the raw send as an API service:

```yaml
rf_bridge:

api:
  services:
    - service: send_rf_raw
      variables:
        raw: string
      then:
        - rf_bridge.send_raw:
            raw: !lambda "return raw;"
```

### Two-gang relay (Tasmota), with `send_stop_at_ends: true`

```yaml
bedroom_down:
  sequence:
    - action: mqtt.publish
      data: {topic: cmnd/bedroomcover/POWER1, payload: "OFF"}   # direction
    - action: mqtt.publish
      data: {topic: cmnd/bedroomcover/POWER2, payload: "ON"}    # power
bedroom_stop:
  sequence:
    - action: mqtt.publish
      data: {topic: cmnd/bedroomcover/POWER2, payload: "OFF"}
    - action: mqtt.publish
      data: {topic: cmnd/bedroomcover/POWER1, payload: "OFF"}
bedroom_up:
  sequence:
    - action: mqtt.publish
      data: {topic: cmnd/bedroomcover/POWER1, payload: "ON"}
    - action: mqtt.publish
      data: {topic: cmnd/bedroomcover/POWER2, payload: "ON"}
```

## Tips

- If RF motors miss codes: improve the antenna (≈17 cm wire for 433 MHz), add RF repetitions to `0xB0` codes, and avoid sending many covers in one action. Use separate actions with short delays instead of cover groups.
- Since ESPHome 1.15 a time based cover can also run entirely on the RF bridge ([time based cover](https://esphome.io/components/cover/time_based.html)).
- A position drifts if the cover is moved outside Home Assistant. Use `set_known_position` / `set_known_action` from sensors or captured RF codes, or a wrapped cover that reports its position.

## Development

```bash
pip install -r requirements_test.txt   # inside a Home Assistant environment
python -m pytest
```

CI runs hassfest, the HACS validation and the tests on every push.

## Credits

[davidramosweb](https://github.com/davidramosweb), [nagyrobi](https://github.com/nagyrobi), [Alfiegerner](https://github.com/Alfiegerner), [VDRainer](https://github.com/VDRainer) and all contributors of the original components.
