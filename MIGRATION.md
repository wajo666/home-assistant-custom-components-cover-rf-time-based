# Migration: YAML → UI configuration

YAML covers keep working; migrating is optional. UI covers can be changed without a restart (**Configure**), with entity pickers and a template editor.

## Automatic migration (recommended)

1. With YAML covers configured, Home Assistant shows the notification *Cover Time Based – migration available*.
2. **Settings → Devices & services → Cover Time Based → Add entry**, choose **Migrate N YAML cover(s) to UI** and confirm.
3. Every YAML cover becomes its own config entry with all settings. Mode is detected automatically:
   - `cover_entity_id` present: wrapper mode (stop and tilt scripts are kept, hybrid)
   - otherwise: script mode
4. **Remove the `cover_rf_time_based` entries from your YAML** and restart.

Migrated covers keep their YAML id as unique id (since 2.3.0), so **entity IDs, history and dashboards stay the same**. Until the YAML is removed, Home Assistant may log that the unique id already exists. That is expected.

The temporary *YAML Configuration* entry (it only makes the integration visible) is removed automatically once no YAML covers are left. A *Migration Complete* entry left by versions before 2.3.0 is also removed automatically.

## Manual migration

Add each cover with **Add entry**, choose the mode and copy the values:

| YAML | UI field |
|---|---|
| `name` | Name |
| `device_class` | Device class |
| `travelling_time_down` / `travelling_time_up` | Travel time down / up |
| `tilting_time_down` / `tilting_time_up` | Tilt time down / up |
| `command_delay` | Command delay |
| `open_script_entity_id`, `close_script_entity_id`, `stop_script_entity_id` | Open / Close / Stop script |
| `tilt_open_script_entity_id`, `tilt_close_script_entity_id`, `tilt_stop_script_entity_id` | Tilt open / close / stop script |
| `cover_entity_id` | Cover entity (wrapper mode) |
| `send_stop_at_ends` | Send stop at ends |
| `always_confident` | Always confident |
| `tilt_only_when_closed` | Tilt only when closed |
| `discrete_tilt` | Discrete tilt |
| `availability_template` | Availability template |
| `position_via_wrapper` | Send positions to the cover entity (wrapper mode) |
| `block_tilt_if_open` | YAML only (kept by the automatic migration) |

A manually added cover gets a new unique id: remove the YAML cover first, or rename the new entity to the old entity ID afterwards.

## Reverting

Delete the UI entries (Settings → Devices & services), put the YAML back and restart.
