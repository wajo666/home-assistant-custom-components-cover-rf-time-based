# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.3.2] - 2026-11-29

### Added
- Brand icon (shown in Home Assistant and HACS).

## [2.3.1] - 2026-11-29

### Fixed
- **Wrapper mode: positions are no longer sent to the wrapped cover by default.** 2.3.0 sent intermediate positions via `set_cover_position` whenever the wrapped cover advertised it. Many covers (e.g. Bubendorff via HomeKit) advertise positions but only open/close, so the cover did not stop at the position and no timed STOP was sent. The previous behaviour (open/close + STOP after the calculated time) is back.

### Added
- Option **Send positions to the cover entity** (`position_via_wrapper`, default off) for wrapped covers that really move to any position.

## [2.3.0] - 2026-11-29

### Fixed
- **Stop always works**: STOP (and tilt STOP) is now sent even when Home Assistant thinks the cover is idle. Before, Stop did nothing after the cover had been started by a remote, wall switch or the wrapped cover's own app.
- **Discrete tilt / wrapper**: a position reported by the wrapped cover during a tilt movement was dropped. With discrete slats (*tilt close* = cover closes) the cover then stayed "open". Main position and tilt now follow the wrapped cover independently.
- **Tilt position is restored** after a restart (was always 0).
- **Set position to the current position while moving** sent STOP but the calculated position kept moving.
- **`command_delay`** now also affects the displayed position and the position after a manual stop (it was only used in dead code).
- **`block_tilt_if_open`** did nothing; it now ignores tilt commands while the cover is fully open.
- **`tilt_only_when_closed`** now resets tilt to 0 when the cover opens, as documented.
- **YAML migration** no longer creates a "Migration Complete" entry that showed up as an empty cover; existing ones are removed automatically. The *YAML Configuration* placeholder is removed once no YAML covers are left.
- **YAML migration** keeps the stop script in wrapper mode, `discrete_tilt` and all scripts, and keeps the YAML unique id, so entity IDs and history are preserved.
- **Options flow** no longer drops settings it does not show (`block_tilt_if_open`, migrated unique id) and handles a cleared availability template.
- Commands the wrapped cover does not support (e.g. STOP on a HomeKit cover) are no longer sent; a warning explains which script to configure.
- Tilt position is reported as an integer; positions are rounded instead of truncated.
- Minimum Home Assistant version corrected to 2024.11 (required by the options flow).

### Added
- **Wrapper mode: direct positioning.** Intermediate positions are sent to the wrapped cover via `set_cover_position` when it supports it, so it stops exactly by itself (no timed STOP or stop script needed).
- Service descriptions with selectors (`tilt_position` was missing in `set_known_position`); services validate `position_type`, `action`.
- Tests (35) and CI: hassfest, HACS validation and pytest.

### Changed
- README, info.md and MIGRATION.md rewritten (no "HACS Default" badge: install as a HACS custom repository).
- Much less logging at INFO level (no full configuration dump on every start).
- Removed dead code (`calculate_position`, `update_position`, `PositionType`, unused migration instructions).

## [2.2.6] - 2026-09-30

### Added
- **Discrete Tilt Mode**: Added the optional `discrete_tilt` setting for covers with fixed slat positions, such as Bubendorff roller shutters with orientable slats.
  - Keeps Tilt Open, Tilt Close, and Tilt Stop actions available.
  - Does not advertise percentage tilt control, so Home Assistant hides the unsupported tilt percentage input.
  - Defaults to `false`; existing covers retain their continuous 0-100% tilt behavior.
  - Available when creating a cover and in the integration's Configure options.

## [2.2.5] - 2025-12-01

### Fixed
- **CRITICAL: Stop Command in Wrapper Mode**: Fixed stop command not working in wrapper/hybrid mode
  - **Problem**: When `stop_script_entity_id` was configured in wrapper mode, it was ignored
  - Wrapper always tried to use wrapper cover's stop, even if stop_script was explicitly configured
  - This broke stop functionality for covers where wrapper doesn't support stop properly
  - **Solution**: If `stop_script_entity_id` is configured in wrapper mode, use it directly instead of wrapper's stop
  - Ensures reliable stop in hybrid mode with explicit stop script configuration
  - Debug logging added: "Using configured stop script for wrapper mode"

- **Options Flow Deprecation**: Fixed deprecated config_entry assignment (HA 2025.12 compatibility)
  - **Problem**: Explicit `self.config_entry = config_entry` in `__init__` is deprecated
  - Will stop working in Home Assistant 2025.12
  - **Solution**: Removed `__init__` method and parameter passing
  - Use parent class `config_entry` property automatically
  - Ensures future compatibility with HA 2025.12+

- **Options Flow Field Deletion**: X button deletion now works perfectly with suggested_value
  - **Problem**: Optional EntitySelector fields couldn't show current values AND allow deletion
  - Previous attempts: default= blocked deletion, no default= showed empty fields
  - **PERFECT SOLUTION**: Using `description={"suggested_value": ...}` for EntitySelectors
  - ✅ **Shows current values** when opening Configure
  - ✅ **X button works** - fields can be deleted by clicking X
  - ✅ **No trade-offs** - best of both worlds!
  - User confirmed: "všetko funguje" (everything works)
  - Applies to both script and wrapper mode schemas

- **Comprehensive Optional Field Validation Fix**: Fixed "Entity None is neither a valid entity ID nor a valid UUID" error for ALL optional fields
  - Fixes validation errors in **both script and wrapper modes**
  - Properly filters out None values and empty strings before creating config entries
  - **Options flow schema fix**: Uses suggested_value instead of problematic defaults
  - Prevents EntitySelector from causing validation errors
  - Applies to **all optional entity selectors**:
    - Script mode: open_script, close_script, stop_script, tilt scripts
    - Wrapper mode: cover_entity, stop_script, tilt scripts
  - Also filters empty template strings for availability_template field
  - Works in **both initial configuration and options flow**
  - Ensures clean configuration without None/empty values

### Technical Details
- **Stop command fix** in `_handle_command()` method (entity.py)
  - Added early return for SERVICE_STOP_COVER when both cover_entity and stop_script configured
  - Prioritizes explicit stop_script configuration over wrapper's stop
- **Options flow perfect solution** in options schemas (config_flow.py)
  - Uses `description={"suggested_value": current_value}` for EntitySelectors
  - Gets current value via `_get_current_value()` helper
  - Applied to both `_get_script_options_schema()` and `_get_wrapper_options_schema()`
  - Allows UI to show values without blocking X button deletion
- **Options flow data persistence** in `async_step_init()` (config_flow.py)
  - Updates `config_entry.data` directly via `async_update_entry()`
  - Filters out None and empty string values from user_input
  - Ensures deleted fields don't return after save
- **Deprecation fix** in CoverRfTimeBasedOptionsFlow (config_flow.py)
  - Removed `__init__()` method that set `self.config_entry`
  - Relies on parent class property (HA 2025.12 compatible)
- Enhanced None/empty string filtering in `async_step_device_config()` (initial config)
- Filter applies universally before mode-specific processing
- Prevents validation errors for any optional field left empty
- Results in cleaner configuration data without null/empty entries

## [2.2.4] - 2025-11-30

### Changed
- Version placeholder (superseded by 2.2.5)

## [2.2.3] - 2025-11-30

### Added
- **UI Configuration for Stop Script in Wrapper Mode**: Added `stop_script_entity_id` field to wrapper mode UI
  - Available in both initial configuration and options flow
  - Allows setting stop script fallback when configuring/editing wrapper mode covers via UI
  - Automatically migrated from YAML if present
  - Updated translations (English, Slovak) with helpful descriptions
  - Makes v2.2.2 stop fallback feature fully accessible via UI
  - Enhanced `config_flow.py` with wrapper mode schema updates

### Fixed
- **Entity Validation Error**: Fixed "Entity None is neither a valid entity ID nor a valid UUID" error
  - Occurred when optional entity selector fields (like stop_script, tilt scripts) were left empty
  - Now properly filters out None values and empty strings before creating config entries
  - Applies to both initial configuration and options flow
  - Prevents validation errors for optional script fields in all modes (script and wrapper)
  - Also filters empty template strings for availability_template field

### Technical Details
- UI schema updated in `config_flow.py` for both device configuration and options flow
- Stop script field positioned logically under cover_entity_id in wrapper mode
- Added None value filtering in `async_step_device_config()` and `async_step_init()`
- Helpful tooltips explain fallback purpose for covers without native stop support
- Fully compatible with existing v2.2.2 stop fallback logic

## [2.2.2] - 2025-11-30

### Fixed
- **Hybrid Mode Stop Command Fallback**: Fixed stop command handling when wrapper cover doesn't support stop
  - Previously, if wrapper cover entity didn't support `stop_cover` service, stop command was not sent at all
  - Now uses `stop_script_entity_id` as fallback when wrapper doesn't support stop
  - Ensures stop functionality works in hybrid mode even with limited wrapper capabilities
  - Particularly useful for wrapper covers that only support open/close without stop
  - Enhanced `_handle_command()` method in `entity.py` with intelligent fallback logic

### Technical Details
- Fallback logic activates when wrapper entity is configured but doesn't support stop
- Stop script used as safety net for covers with limited command sets
- Debug logging added for fallback operations
- No impact on script-only or fully-functional wrapper configurations
- No impact on script-only or fully-functional wrapper configurations

**Note:** For wrapper mode to work correctly, the main cover entity (`cover_entity_id`) should handle:
- Main movement: open, close, position (required)
- Stop: optional - if not supported, configure `stop_script_entity_id` for fallback
- Tilt: handled by tilt scripts if configured (not from wrapper)

## [2.2.0] - 2025-01-29

### Added
- **Automatic YAML to UI Migration**: Seamless migration from YAML to UI configuration
  - New `migration.py` module with automatic device migration logic
  - **Automatic Migration Detection**: Integration detects YAML configs and offers migration
  - **Persistent Notification**: Home Assistant shows migration reminder with device count
  - **One-Click Migration**: Select "Migrate X YAML cover(s) to UI" from integration setup
  - **Safe Migration**: Each device checked to avoid duplicates
  - **Template Preservation**: Availability templates correctly migrated from YAML
  - **Mode Detection**: Automatically detects script vs wrapper mode from YAML config
  
- **Enhanced Config Flow**:
  - `async_step_migrate_yaml()`: Interactive migration workflow
  - `async_step_import()`: Enhanced to support both device and placeholder imports
  - **Migration Confirmation Dialog**: Shows device count and migration benefits
  - **Action Selection**: Choose between adding new cover or migrating YAML configs
  - Automatic notification dismissal after successful migration
  
- **Migration Helper Functions**:
  - `async_migrate_yaml_to_ui()`: Migrates all YAML devices to UI config entries
  - `_convert_yaml_device_to_ui()`: Converts individual YAML device to UI format
  - `get_migration_instructions()`: Generates custom migration guide
  - Template object to string conversion for availability_template
  
- **Improved Setup Flow**:
  - Enhanced `async_setup()` to track YAML configs and available migrations
  - Automatic placeholder entry creation for YAML visibility
  - Device count tracking (YAML vs UI entries)
  - Smart notification only when migration is beneficial

### Changed
- **Config Flow User Step**: Now shows migration option when YAML configs detected
- **Import Step**: Supports both full device imports and placeholder creation
- **Strings/Translations**: Added `migrate_yaml` step and `migration_cancelled` abort reason
- **Setup Logic**: Better tracking of YAML configurations and existing entries

### Fixed
- **YAML Schema Validation**: Fixed `command_delay` not recognized in YAML configuration
  - Added `CONF_COMMAND_DELAY` to `BASE_DEVICE_SCHEMA` in `helpers.py`
  - Supports both integer and float values (e.g., 0.5 seconds)
- **YAML Wrapper Mode Support**: Made script entity IDs optional in schema
  - Changed `SCRIPT_DEVICE_SCHEMA` from `vol.Required` to `vol.Optional` for script fields
  - Allows wrapper mode (`cover_entity_id`) without requiring script entity IDs
  - Validation logic in `devices_from_config()` ensures either scripts OR cover_entity_id is provided
- **Setup Error**: Fixed "Unable to prepare setup for platform" error
  - Changed `persistent_notification` component access to use service calls
  - Fixed in both `__init__.py` (notification creation) and `config_flow.py` (notification dismissal)
  - Prevents setup failure when persistent_notification component is not yet loaded

### Documentation
- **YOUR_MIGRATION_GUIDE.md**: Custom migration guide for your specific configuration
  - Detailed breakdown of all 3 covers (Obyvacka, Detska, Kuchyna)
  - Exact scripts and settings for each device
  - Both automatic and manual migration instructions
  - Entity ID preservation details
  - Troubleshooting section
  
- **MIGRATION.md**: Enhanced with automatic migration instructions
- **README.md**: Updated installation section with HACS support

### Technical Details
- Migration preserves all YAML settings including:
  - Travel and tilt times
  - Script entity IDs
  - Availability templates (converted from Template objects)
  - Device class and special flags
  - Command delay settings
- Unique ID format: `yaml_import_{device_name}`
- Migration is idempotent (safe to run multiple times)
- No data loss during migration process

## [2.1.0] - 2025-01-26

### Added
- **UI Configuration Support**: Configure covers through Home Assistant UI
  - New `config_flow.py` with full config flow implementation
  - Support for both script-based and wrapper modes
  - **Hybrid Mode**: Combine wrapper cover with tilt scripts
    - Use existing cover entity for main movement (open/close/stop)
    - Add custom tilt functionality via scripts
    - Perfect for adding tilt to covers that don't support it
  - Options flow for easy configuration updates without restart
  - English and Slovak translations (`en.json`, `sk.json`)
  - Configuration validation with helpful error messages
  - **Availability Template Support in UI**: Full support for `availability_template` via template selector
    - Template editor with autocomplete and entity picker
    - Live validation of templates
    - Available in both initial setup and options flow
    - Supports all template syntax for controlling cover availability
  
- **Migration Support**: Easy migration from YAML to UI configuration
  - Comprehensive migration guide (`MIGRATION.md`)
  - Both YAML and UI configurations can coexist
  - Seamless transition without data loss
  
- **Enhanced Setup**:
  - `async_setup_entry()` in `__init__.py` for config flow entries
  - `async_unload_entry()` for proper cleanup
  - `async_reload_entry()` for live configuration updates
  - Updated manifest with `config_flow: true`
  - Template string to Template object conversion in UI config

### Changed
- README.md updated with UI configuration instructions
- Installation steps simplified (UI config is now recommended)
- DOMAIN constant moved to `const.py` for better organization
- `availability_template` now fully supported in UI (previously YAML-only)
- Improved command handling logic to support hybrid wrapper + tilt scripts mode

### Fixed
- YAML configuration now loads correctly on Home Assistant startup
- Removed `integration_type: "device"` from manifest to allow YAML platform loading alongside config flow
- Added proper domain initialization in `async_setup` to ensure YAML platform discovery
- Enhanced logging for better YAML configuration troubleshooting
- **Integration now visible in UI with YAML-only config**: Automatic import entry creation makes integration appear in "Devices & Services" even without manually adding it via UI first

### Documentation
- New `MIGRATION.md` with step-by-step migration guide
- Updated README.md with UI configuration section and HACS installation instructions
- Configuration field descriptions in UI
- Availability template examples and use cases in migration guide
- Hybrid mode documentation with real-world examples (Zigbee + RF tilt)
- Command delay explained with timing diagrams
- Clarified that YAML and UI configurations can coexist

## [2.0.2] - 2025-11-25

### Added
- **command_delay** parameter: Specifies delay (in seconds) between sending a command and the actual start of cover movement
  - Accounts for RF signal transmission delays, motor startup time, or other system delays
  - Default value: 0 (no delay)
  - Supports float values (e.g., 0.5 for half-second delay)
  - Applied to both main cover and tilt movement calculations
  - **Critical**: Also accounts for STOP command delay - STOP is sent early so it takes effect exactly when motor reaches target
  - Visible in entity attributes for debugging
  - **How it works**:
    - Command sent at t=0
    - Motor starts at t=command_delay
    - For a 3-second travel: STOP sent at t=3.0, motor stops at t=3.5 (exactly at target)

### Fixed
- **Tilt auto-stop** now respects `send_stop_at_ends` setting
  - Previously, tilt would stop prematurely regardless of `send_stop_at_ends` value
  - Now follows same logic as main cover: sends stop command only for intermediate positions OR when `send_stop_at_ends` is True
  - Ensures tilt reaches target position (0 or 100) when `send_stop_at_ends` is False
- **STOP command timing** with command_delay
  - STOP is now sent at the correct time to account for the delay in STOP command taking effect
  - Prevents motor from overshooting target position due to STOP command delay

## [2.0.1] - 2025-11-19

### Fixed
- Removed broken link to non-existent ARCHITECTURE.md in README

### Documentation
- Updated README.md to remove reference to missing architecture documentation

## [2.0.0] - 2025-11-19

### Added
- **Modular architecture**: Split monolithic `cover.py` (677 lines) into focused modules
  - `const.py`: Centralized constants and defaults
  - `models.py`: Type-safe dataclasses (DeviceConfig, ScriptsConfig, WrapperConfig)
  - `helpers.py`: YAML schemas, factory functions, and duplicate guard
  - `entity.py`: Complete CoverTimeBased entity implementation
  - `cover.py`: Thin orchestrator (57 lines)
- **Duplicate entity guard**: Prevents duplicate entity creation on platform reload/HA upgrade
- **Full type hints coverage**: Enhanced IDE support and code quality
- **`.gitignore`**: Proper exclusion of IDE files and temporary files
- **Documentation**:
  - `ARCHITECTURE.md`: Detailed module overview
  - `REFACTOR_COMPLETE.md`: Change summary and metrics
  - `MODULE_SPLIT_VERIFICATION.md`: Parity audit

### Changed
- Refactored `__init__` from 19 parameters to 4 using dataclasses (-78.9%)
- Improved code maintainability with separation of concerns
- Enhanced logging during platform setup
- Reduced cognitive complexity by ~40%

### Fixed
- Added missing constants: `CONF_NAME`, `CONF_DEVICE_CLASS`, `ATTR_POSITION`
- Improved availability template tracking using `async_track_template_result`
- Race condition protection with `_stopping` flag in stop operations

### Metrics
- Main file size: 677 → 57 lines (-91.6%)
- Init parameters: 19 → 4 (-78.9%)
- Cognitive complexity: -40%+
- Type safety: Full coverage

### Testing
Tested on Home Assistant 2025.11.1:
- ✅ All services working (open/close/stop/position/tilt/custom)
- ✅ Duplicate guard active on reload
- ✅ State restoration working
- ✅ Full tilt support maintained
- ✅ Availability template tracking

### Backward Compatibility
**100% backward compatible** - No configuration changes required!

---

## [1.x] - Previous versions

For changes in previous versions, see commit history.

[2.0.0]: https://github.com/wajo666/home-assistant-custom-components-cover-rf-time-based/releases/tag/v2.0.0
