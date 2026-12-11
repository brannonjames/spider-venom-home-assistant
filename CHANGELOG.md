# Changelog

## v0.2.1 - 2026-12-11

### Fixed

- Restore AWS IoT shadow access through MQTT over WebSocket after the guest Cognito role began returning HTTP 403 for direct REST shadow requests.
- Refresh expired or rejected Cognito credentials once before surfacing an authentication error.
- Report invalid Spider Grills credentials separately from general connection failures during setup.
- Prevent duplicate config entries from reaching device validation and improve the account form's email, password, and retry behavior.
- Correct temperature number device classes and harden entities against incomplete or malformed shadow data.
- Keep number and switch controls responsive with short-lived optimistic state while awaiting cloud confirmation.
- Register the grill's MAC address as a device connection when available.

### Changed

- Add explicit network timeouts, cached TLS setup, credential locking, identity reuse, and broader secret redaction.
- Add `paho-mqtt` as the MQTT-over-WebSocket runtime dependency.

### Maintenance

- Add Ruff and pytest configuration with 16 tests covering authentication, API behavior, config flow, entity state, controls, and service lifecycle.
- Add HACS, Hassfest, lint, and test validation jobs.
- Add the Apache License 2.0.

## v0.2.0 - 2026-07-25

### Added

- Add target temperature controls for Probe 1 and Probe 2.
- Add debug response-body logging for API discovery with token redaction.

### Notes

- Debug response logging is only emitted when `custom_components.spider_venom` is set to `debug`.
- Debug logs may include device and network metadata such as model, firmware version, Wi-Fi SSID, BSSID, and MAC address.
