![ValetudoHA — local robot control for Home Assistant](https://raw.githubusercontent.com/twanjaarsveld/ValetudoHA/v0.1.2/assets/banner.png)

> [!IMPORTANT]
> **ValetudoHA is an independent, unofficial community project by Twan Jaarsveld.** It is not created, maintained, supported, or endorsed by the Valetudo developers. Please report issues with this integration here, not to the Valetudo project.

A custom Home Assistant integration that uses the robot's local Valetudo HTTP v2 API. No MQTT broker, robot token, cloud account, separate proxy or add-on is required.

<!-- ha-marketplace:exclude-start -->

## Installation (Marketplace / HACS)

[![Open ValetudoHA in Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=twanjaarsveld&repository=ValetudoHA&category=integration)

1. Open **Settings → Marketplace** in Home Assistant (or HACS on older versions).
2. Choose **Add from link** / **Custom repositories**.
3. Enter `https://github.com/twanjaarsveld/ValetudoHA` and select **Integration**.
4. Open **ValetudoHA**, and download the latest release.
5. Restart Home Assistant if requested.

### Manual alternative

1. Download the release source ZIP and extract it.
2. Copy the entire `custom_components/valetudo_local` folder into your Home Assistant configuration directory. The final path must be:
   ```
   /config/custom_components/valetudo_local/manifest.json
   ```
   Use File editor (with archive support), Studio Code Server, Samba, or SSH to copy the files.
3. Restart Home Assistant (a full core restart).
4. Open **Settings → Devices & services**. Valetudo robots broadcasting `_valetudo._tcp.local.` should appear under **Discovered**. Select **Add** for each robot.
5. If discovery is not visible, click **Add integration → ValetudoHA → Search local network**. Leave the subnet blank to search the enabled HA IPv4 networks, or enter the relevant private /24 CIDR. Confirm each discovered robot under Discovered. You can also choose Enter address manually for HTTP-authenticated or routed devices.

<!-- ha-marketplace:exclude-end -->

## Connect your robots

Open **Settings → Devices & services** and confirm each discovered Valetudo robot, or choose **Add integration → ValetudoHA** to search the local network or enter an address.

Home Assistant must be able to reach the robot's HTTP server. mDNS usually does not cross VLANs without a reflector; the subnet scan or manual address can work across routed, firewall-permitted networks. Docker users should configure HA networking so mDNS and LAN addresses are visible. Only IPv4 private /24-or-smaller scans are supported; no continual background port scanning.

The integration uses Valetudo's system ID, not IP or model, as stable device identity, and reads the friendly name from the robot. Rediscovered unauthenticated robots with changed addresses update their existing entries. For password-protected robots with a changed address, use **Reconfigure** on the existing integration entry if necessary.

## Entities

Each robot receives its own:
- Vacuum entity (start, pause, stop, return to dock, locate, suction power when supported)
- Battery percentage, battery status and raw robot status
- Suction power, water level, operation mode (when supported)
- Consumable lifetimes (remaining minutes or percent according to the API)
- Dock status and attachments if reported by the model
- Native Valetudo software update entity and update-check button (kept registered even while the built-in updater is disabled or temporarily unreachable)
- Room/segment names in vacuum entity attributes if the robot supports segment cleaning
- Native Map image entity with rendered floor plan, rooms, robot, charger, and cleaning path (where reported)
- Live Robot position and Charger location sensors
- Voice pack status with current language and installation progress (supported Roborock models)

Example room-cleaning automation (replace the entity ID and room IDs with your own):

```yaml
action: vacuum.send_command
target:
  entity_id: vacuum.roborock_s5_1
data:
  command: segment_clean
  params:
    segment_ids: ["1", "3"]
    iterations: 1
    custom_order: false
```

The room ID/name dictionary is exposed as the vacuum entity's `rooms` attribute. Only models that support map segmentation advertise this command.

## Update from Home Assistant

ValetudoHA automatically checks for compatible releases **weekly by default** for each robot. It checks initially after setup if due, and then checks at the configured interval whenever the robot is docked, online and the updater is idle. Existing offered releases remain available for your approval. Successful check times are saved across Home Assistant restarts. Failed checks are retried after a short cooldown. If the robot restarts and loses its updater result, the integration checks again when docked after a 30-minute cooldown rather than waiting until the next regular interval. Manual-only mode is respected.

To change or disable automatic checks, open **Settings → Devices & services → ValetudoHA → Configure** on the individual robot's integration entry and choose **Every hour**, **Every day**, **Every week** or **Manual only**. Manual checks remain available at any time subject to the updater's safety constraints. Automatic checks never download or install updates.

### Install a release

1. Return the robot to its charging dock.
2. Open the robot's HA device page and press **Check for Valetudo updates**.
3. If the robot's own updater finds a compatible release, the native **Valetudo update** entity reports it in Home Assistant's update UI.
4. Choose **Install**. The integration requests download, waits until the robot reports it verified and is ready, checks the expected version and dock status again, then requests apply. HA waits for the robot to return and verifies the installed release or nightly commit ID.

**This updates the Valetudo software only**, not the underlying vendor firmware. The installed Valetudo update provider is preserved. No firmware download URLs or binaries are supplied by this integration; Valetudo handles selection and verification. No automatic installation, flashing, SSH, or firmware modification. Keep the robot docked and powered, and do not interrupt an update. Back up your robot separately; the integration cannot make robot backups.

The robot needs Internet access to GitHub for its own update check/download, and a working built-in updater. Choose Manual only if you prefer no scheduled Internet checks. If the updater is disabled, unsupported, or reports an error, the integration cannot enable or bypass it. The update entity stays on the device page and reports the updater status; Home Assistant only lists a pending update when the robot actually offers a compatible release. The integration itself is updated by Marketplace/HACS, which manages its own release checks; open the repository in Marketplace to select the latest version if the update notification has not appeared yet. If an install cannot be verified after restarting, inspect the robot's webpage before retrying.

## Live map (experimental)

The **Map** image entity uses Valetudo's live `MapUpdated` server-sent events (SSE) and a shared local API connection for each robot. It renders a transparent map with sharper path, room colors and robot/charger markers; static floor layers are reused when only positions change. If a robot or proxy does not support SSE, the integration falls back to REST (approximately every 2 seconds away from the dock and 10 seconds when docked), then retries SSE. Raw JSON stays embedded in the PNG's `ValetudoMap` metadata. Position sensors share the same feed even when the image entity is disabled. Map requests pause during Valetudo installation.

Two additional map sensors are created per robot: **Robot position** (`x, y` state, `x`, `y` and optional `angle` attributes) and **Charger location** (`x, y` state, attributes `x`, `y`). These use Valetudo map coordinates, not GPS. The interface follows [Tom-Finke/valetudo-map-position](https://github.com/Tom-Finke/valetudo-map-position); no MQTT or separate integration needed.

Add a native **Picture entity** card, for example:

```yaml
type: picture-entity
entity: image.roborock_s5_4_map
show_name: true
show_state: false
```

Replace the example entity ID with the actual Map image entity for your robot. No additional dashboard card installation or MQTT is required. The original `custom:valetudo-map-card` expects a specifically named camera entity, so replace that card with the native Picture entity card above. Your existing ValetudoHA Map image entity ID remains unchanged; do not add another integration or camera. Interactive room/zone selection directly on this image is not supported. Real robot testing is still needed.

## ValetudoHA Fleet dashboard card

The integration includes its own **ValetudoHA Fleet** card. It automatically finds all vacuum entities created by ValetudoHA, including devices added later, without hard-coded entity IDs. The compact main card uses the bundled white robot image, status and battery indicators, and one smart action per robot: Start when idle or docked, Dock while cleaning or paused. Tap a robot to open its own full-screen view with a large live map and individual controls. The map expand button opens an even larger map-only view; tap it again to return to the controls. The Fleet button opens the full overview, where each map can also be expanded independently. The power symbol on the main card starts all available idle robots when none are active, or returns all undocked robots to base when any is active. The visual editor can instead configure the power-off action to stop in place. No Browser Mod, Button Card, MQTT, or additional frontend repository is needed.

After updating and restarting Home Assistant, reload the dashboard or reopen the mobile app. Search for **ValetudoHA Fleet** in the **Add card** picker. The integration automatically registers the card resource with storage-mode dashboards and upgrades its version without creating a duplicate. The built-in visual editor is available when you add or edit the card. Set the card title, columns, display fields (title, fleet summary, robot image, names, status, battery, quick action), map visibility, optional automation, and a display name for each discovered robot. Display names only change this card and its popup, not the underlying Home Assistant entities. New robots still appear automatically. Alternatively, add a **Manual** card with:

```yaml
type: custom:valetudoha-card
title: Vacuums
```

Optional settings:

```yaml
type: custom:valetudoha-card
title: Vacuums
columns: 2
show_title: true
show_summary: true
show_icon: true
show_names: true
short_names: true
show_status: true
show_battery: true
show_quick_actions: true
show_power: true
power_off_action: return_to_base # or stop
show_maps: true
names:
  vacuum.roborock_s5_1: Kitchen
automation: automation.automatic_vacuum_2
```

All display switches default to true; set them to false to hide the corresponding information. Robot names can be shortened (e.g. Roborock S5 1 becomes S5 1) on the main card, or individually overridden with `names` using the actual vacuum entity ID. On narrow cards, columns and button labels adapt to the available space. Omit `automation` if you do not have an existing automatic-cleaning automation. The card controls ValetudoHA entities only (not your previous MQTT duplicates). Add each robot in Settings → Devices & services → ValetudoHA; discoveries appear in the card after setup. "Stop" stops cleaning; "Return" sends a robot to its charging dock. The full-screen fleet popup automatically fits the available display and uses pages on smaller screens or larger fleets instead of scrolling. Each robot offers start/pause, stop, dock and (when supported) Locate to play its location sound. The robot icon animates while cleaning and respects reduced-motion settings. Voice & sounds opens a full-screen, tabbed editor. The same Map image entity is used in the popup and native picture cards. YAML-resource mode uses the global frontend module loader as a fallback; the integration does not edit your YAML. If automatic resource loading fails, manually add `/valetudoha/valetudoha-card.js?v=0.1.10` as a JavaScript module in Dashboard Resources (or YAML resources), then reload the frontend.

## Voice & sounds (experimental)

Inspired by [Johannes Deml's Voice Pack Manager for Valetudo](https://github.com/JohannesDeml/voice-pack-manager-for-valetudo) (MIT). This is an independent HA-native implementation; no third-party voice recordings are included.

Open **ValetudoHA Fleet → select a robot → Voice & sounds** (Home Assistant administrator only). Non-administrator wall dashboards now show the button with a lock and a clear permission explanation rather than hiding it. Voice management requires administrator rights, including the SSH settings; the browser talks to Home Assistant, not directly to the robot. An IoT network that can access HA is sufficient for the browser side, but the HA host must be able to reach the robot. This opens the voice tools in the same card. The Valetudo API supports complete Roborock voice packs; **Get official voice packs** loads the vendor catalog on demand, checks its published MD5, and offers installation. You can also install a compatible `.pkg` file. Installing a complete pack replaces the active pack. HA serves it at a random temporary URL for five minutes; the robot must be able to reach HA's internal URL. Start with a docked robot. This is not a firmware update.

### Edit single sounds or play speech via SSH (Roborock S5)

1. Open **SSH key settings** and choose your existing `.id_rsa` private key (OpenSSH or PEM). If you only have a WinSCP/PuTTY `.ppk`, export an OpenSSH private key using PuTTYgen. You do not need the `.pub` file. Use HTTPS while uploading a private key.
2. Select **Read robot host fingerprint**; compare it to the known host fingerprint saved in WinSCP or your trusted SSH client. Confirm it and select **Test & save key**. The integration uses root SSH on port 22, exclusively on the selected S5, with a pinned host key and the robot's Valetudo system ID. Some old S5 Dropbear builds require legacy RSA/SHA-1 algorithms; these are enabled only in this S5 connection.
3. Select **Load sounds from robot** to list existing WAV files in `/mnt/data/rockrobo/sounds`. Choose a sound and load its original for preview. You can upload an audio clip or record with your microphone (HTTPS and microphone permission required), or select an existing Home Assistant TTS provider and enter a phrase. Generate and preview the speech.
4. **Speak on robot** uploads a temporary WAV and attempts playback via an available firmware audio player (`sox`, `aplay`, or `uart_test`, including the older firmware path) without changing its voices. **Replace selected sound** converts the recording to the original sample rate, mono 16-bit PCM WAV, backs up the first original in HA, then replaces and verifies only that one existing file. **Restore original** restores that stored copy. No full voice pack is rebuilt or removed by these SSH actions. Each recording is limited to 30 seconds; changes to individual sounds should be done while docked or idle.

The private key and optional passphrase are stored in Home Assistant's private `.storage` with restricted file permissions, not encrypted at rest. Protect your HA host/backups; use a dedicated robot key if possible. Remove the key with **Remove key**. Original sound backups are retained for restoration. The SSH functionality and live playback are **experimental and S5-only**; it depends on actual firmware tools, file locations, SSH accessibility and sound format. If playback fails, the popup reports the specific transfer stage or player exit status. Some firmware may require different playback utilities; direct editing remains available even without a player. The card does not provide an arbitrary SSH shell. TTS uses your configured HA provider, which may be cloud-based. No live playback over the ordinary Valetudo API alone.

## MQTT migration

This integration is independent of MQTT. Keep MQTT enabled until you confirm the replacement entities, then disable Valetudo MQTT on the robots or remove its old HA entities if you no longer want them. Don't remove any unrelated MQTT devices. Existing MQTT automations may need their entity IDs changed. The new integration uses the separate domain `valetudo_local`.

## Technical notes and limits

- Bundled light and dark icons and landscape logos are supported by Home Assistant 2026.3 or later. Marketplace and Home Assistant may need a restart or refreshed frontend to show changed branding; the uninstalled catalog listing is independently cached.
- Designed for HA 2025.10 or later using current config flow and entity APIs; actual HA runtime and physical robot testing are still required.
- Compatible Valetudo v2 robots are identified using `/api/v2/valetudo`, `/api/v2/robot` and reported capabilities. Current attributes and updater state are polled every 15 seconds; optional maintenance, presets and segments every 60 seconds. No MQTT or map download on each poll.
- The robot identity is checked before any write, to avoid sending commands to a reassigned IP.
- Map rendering is experimental. Native MQTT map-card controls will not automatically work without MQTT.
- This is an unofficial integration, not maintained by the official Valetudo team.
- Distributed as a custom Marketplace/HACS repository, not yet in the public default catalog.

API references: the robot's `http://ROBOT_IP/swagger/` documentation, [Valetudo upstream](https://github.com/Hypfer/Valetudo) and [Home Assistant integration development docs](https://developers.home-assistant.io/).

## Tests

`python -m unittest discover -s tests -v` (requires Python 3.12+, aiohttp, Pillow and asyncssh). The test suite uses four simulated HTTP robots to verify identity, names, basic auth, target isolation, attributes, command payloads, subnet validation, map data rendering, live position/path changes, refresh intervals and PNG metadata preservation, and check/download/apply update orchestration. A local authenticated SSH server simulation tests pinned host verification, single-file replacement and playback transfer. Run `node --test tests/test_card.cjs` for frontend discovery, map updates, individual and bulk command targeting, and the optional automation toggle. The GitHub CI also includes a simulated HA browser smoke test on desktop and phone widths. These are not end-to-end Home Assistant or physical robot tests.

## License

Released under the [MIT License](LICENSE).

Voice-pack workflow credit: Johannes Deml (MIT); map-position interface credit: Tom-Finke (MIT). No voice packs or third-party audio assets are redistributed.
