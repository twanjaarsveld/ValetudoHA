# ValetudoHA · v0.1.1

![ValetudoHA icon](custom_components/valetudo_local/brand/icon.png)

A custom Home Assistant integration that uses the robot's local Valetudo HTTP v2 API. No MQTT broker, robot token, cloud account, separate proxy or add-on is required.

## Installation (HACS)

1. Open HACS in Home Assistant.
2. Open the three-dot menu → **Custom repositories**.
3. Enter `https://github.com/twanjaarsveld/ValetudoHA` and select **Integration**.
4. Add the repository, open **ValetudoHA**, and download the latest version.
5. Restart Home Assistant, then open **Settings → Devices & services**.
6. Confirm each discovered robot, or add **ValetudoHA** manually to search the local network.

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

Home Assistant must be able to reach the robot's HTTP server. mDNS usually does not cross VLANs without a reflector; the subnet scan or manual address can work across routed, firewall-permitted networks. Docker users should configure HA networking so mDNS and LAN addresses are visible. Only IPv4 private /24-or-smaller scans are supported; no continual background port scanning.

The integration uses Valetudo's system ID, not IP or model, as stable device identity, and reads the friendly name from the robot. Rediscovered unauthenticated robots with changed addresses update their existing entries. For password-protected robots with a changed address, use **Reconfigure** on the existing integration entry if necessary.

## Entities

Each robot receives its own:
- Vacuum entity (start, pause, stop, return to dock, locate, suction power when supported)
- Battery percentage, battery status and raw robot status
- Suction power, water level, operation mode (when supported)
- Consumable lifetimes (remaining minutes or percent according to the API)
- Dock status and attachments if reported by the model
- Native Valetudo software update entity and update-check button if the built-in updater is enabled
- Room/segment names in vacuum entity attributes if the robot supports segment cleaning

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

ValetudoHA automatically checks for compatible releases **weekly by default** for each robot. It checks initially after setup if due, and then checks at the configured interval whenever the robot is docked, online and the updater is idle. Existing offered releases remain available for your approval. Successful check times are saved across Home Assistant restarts. Failed checks are retried after a short cooldown.

To change or disable automatic checks, open **Settings → Devices & services → ValetudoHA → Configure** on the individual robot's integration entry and choose **Every hour**, **Every day**, **Every week** or **Manual only**. Manual checks remain available at any time subject to the updater's safety constraints. Automatic checks never download or install updates.

### Install a release

1. Return the robot to its charging dock.
2. Open the robot's HA device page and press **Check for Valetudo updates**.
3. If the robot's own updater finds a compatible release, the native **Valetudo update** entity reports it in Home Assistant's update UI.
4. Choose **Install**. The integration requests download, waits until the robot reports it verified and is ready, checks the expected version and dock status again, then requests apply. HA waits for the robot to return and verifies the installed release or nightly commit ID.

**This updates the Valetudo software only**, not the underlying vendor firmware. The installed Valetudo update provider is preserved. No firmware download URLs or binaries are supplied by this integration; Valetudo handles selection and verification. No automatic installation, flashing, SSH, or firmware modification. Keep the robot docked and powered, and do not interrupt an update. Back up your robot separately; the integration cannot make robot backups.

The robot needs Internet access to GitHub for its own update check/download, and a working built-in updater. Choose Manual only if you prefer no scheduled Internet checks. If the updater is disabled, unsupported, or reports an error, the integration cannot enable or bypass it. If an install cannot be verified after restarting, inspect the robot's webpage before retrying.

## MQTT migration

This integration is independent of MQTT. Keep MQTT enabled until you confirm the replacement entities, then disable Valetudo MQTT on the robots or remove its old HA entities if you no longer want them. Don't remove any unrelated MQTT devices. Existing MQTT automations may need their entity IDs changed. The new integration uses the separate domain `valetudo_local`.

## Technical notes and limits

- The bundled ValetudoHA icon is displayed by Home Assistant 2026.3 or later; older versions and some HACS listing views may show a generic placeholder.
- Designed for HA 2025.10 or later using current config flow and entity APIs; actual HA runtime and physical robot testing are still required.
- Compatible Valetudo v2 robots are identified using `/api/v2/valetudo`, `/api/v2/robot` and reported capabilities. Current attributes and updater state are polled every 15 seconds; optional maintenance, presets and segments every 60 seconds. No MQTT or map download on each poll.
- The robot identity is checked before any write, to avoid sending commands to a reassigned IP.
- Map dashboard rendering is not included in this initial version. Native MQTT map cards will not automatically work with these new entities.
- This is an unofficial integration, not maintained by the official Valetudo team.
- Distributed as a custom HACS repository; not included in the default HACS catalog.

API references: the robot's `http://ROBOT_IP/swagger/` documentation, [Valetudo upstream](https://github.com/Hypfer/Valetudo) and [Home Assistant integration development docs](https://developers.home-assistant.io/).

## Tests

`python -m unittest discover -s tests -v` (requires Python 3.12+ and aiohttp). The test suite uses four simulated HTTP robots to verify identity, names, basic auth, target isolation, attributes, command payloads, subnet validation, and check/download/apply update orchestration. These are not end-to-end Home Assistant or physical robot tests.
