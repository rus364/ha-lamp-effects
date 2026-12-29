# Lamp Effects

Give each light its own effect menu in Home Assistant. Pick a steady amber glow with a flicker, a slow sunrise, or a colour loop. Keep using the original light, brightness slider and wall switch.

![Lamp Effects](https://raw.githubusercontent.com/rus364/ha-lamp-effects/main/custom_components/lamp_effects/brand/icon.png)

| Effect | Behaviour |
| --- | --- |
| Candle | Starts at the selected brightness and varies it around that level. The hue stays fixed. |
| Fireplace | Slow golden-amber flicker with its own colour and brightness settings. |
| Sunrise | Ramps brightness and white temperature over 15 minutes by default. Leaves the final light on. |
| Colour loop | Starts near the current hue and travels around the colour wheel in five minutes by default. |
| Party | Picks a noticeably different hue every 1.2 seconds by default. Keeps brightness steady. |
| Normal | Stops the effect and restores the previous light. If the effect started with the light off, Normal selects steady white. |

<!-- ha-marketplace:exclude-start -->
## Install

Use Home Assistant 2026.12 or later. Tested with Core 2026.12.3. Search for **Lamp Effects** in the Home Assistant Marketplace or HACS catalog and download the integration.

[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=rus364&repository=ha-lamp-effects&category=integration)

If you already installed Lamp Effects as a custom repository, keep that installation. Marketplace picks up the catalog listing automatically. For a manual install, copy `custom_components/lamp_effects` into your Home Assistant configuration's `custom_components` folder.

Restart Home Assistant and reload the dashboard.
<!-- ha-marketplace:exclude-end -->

## Set up

Upgrading from 1.4.0 or earlier? Restart Home Assistant and reload the page. Your existing lights and settings move from **Helpers** to **Integrations** automatically. Skip the first step.

1. Open **Settings → Devices & services → Integrations → Add integration**. Choose **Lamp Effects** and pick the first dimmable light.
2. Open **Lamp Effects** under **Integrations**. Registered lights with adjustable white temperature or colour get their own selectors automatically, including lights added later. Standard light groups, disabled entities and configuration LEDs are skipped. You can add a brightness-only light manually.
3. Open the original light's device page to find its effect selector. A light without a device still gets a selector. For dashboard access, edit the light's **Tile** card and add the **Effect** feature.

A white-only light gets Candle, Fireplace and Sunrise. Colour loop and Party need a colour-capable light. An offline light cannot start an effect.

### Remove or restore a selector

Under **Lamp Effects**, disable the light's entry to keep its settings for later. Delete the entry to remove the selector and its settings. From 1.4.2, Home Assistant remembers that light as ignored across restarts and renames. The original light keeps working. To restore its selector, add the light manually through **Lamp Effects**.

### Tile example

```yaml
type: tile
entity: light.example
features:
  - type: light-brightness
  - type: light-color-temp
  - type: custom:lamp-effects-feature
```

Omit the temperature slider if the light does not support white temperature.

### Automation example

```yaml
action: select.select_option
target:
  entity_id: select.example_lamp_effect
data:
  option: Candle
```

Use the actual selector ID and option shown in your instance. Russian-language servers use Russian option names, including `Свеча` and `Обычный`. Other servers use English.

## Tune each light

Choose **Configure** on the light’s Lamp Effects entry, then pick an effect. Open **Fine tuning** for smoothing, the colour loop step interval or the white channel on dual-mode lights. Use **← Back to effects** to keep edits in a draft and adjust another effect. Choose **Save changes** to apply them together. **Discard all edits** or closing the dialog leaves saved settings intact.

A 100% transition fills one update interval. Smoothing is available on lights that advertise transitions. If the light falls behind, increase the interval. Candle's 200 ms setting can send about five commands per second per light. Use longer intervals with several bulbs, slow bridges or rate-limited devices.

For Colour loop, adjust the cycle duration to change speed. The update interval controls the size of each step. At the default 110% smoothing, a one-second interval requests a 1.1-second transition so consecutive transitions overlap slightly. Try a shorter interval on lights that change colour in visible steps.

An off report or a manual Home Assistant light command stops the effect. Effects stay stopped after restart. When Adaptive Lighting manages the light, Lamp Effects requests manual control before starting and releases its own override on Normal. An existing manual setting is preserved.

## Command rate and history

Open **Configure → Command rate** to check the command path and which related entities can write to history. Each light has its own setting.

| Setting | Timing during an effect |
| --- | --- |
| Automatic (default) | At most one step every 2 seconds on the HA service path, or if Recorder includes the light, a known parent light group or a device sensor ending in `_linkquality`. Compatible direct commands otherwise use the effect interval. |
| Economy | At most one step every 5 seconds on either path. |
| Effect timing | Use the requested interval. Fast flicker can generate many writes. |

The limit applies to repeated targets. Manual control stays immediate. Longer intervals soften flicker and slow down Party. Colour loop and Sunrise track elapsed time. Lights that support transitions can fade between targets. A lamp's own built-in effects, if available, may need only a start and stop command. Lamp Effects generates custom patterns and cannot run arbitrary effects inside a bulb.

The first frame uses Home Assistant’s light service. On a compatible Zigbee2MQTT JSON light, subsequent frames use the command topic from MQTT discovery. This avoids a service call and repeated manual-control events for every change. Other lights and unsupported conversions use the light service as usual. Identical consecutive targets are skipped.

Home Assistant still receives the actual brightness and colour. If you run effects for long periods, Recorder can store many changes for the light, its groups and signal strength. To keep a simple on/off timeline, you can add a template binary sensor and exclude the original light from Recorder. Merge these keys into existing sections, replace the example ID and check your dashboards first.

```yaml
template:
  - binary_sensor:
      - name: Example lamp power
        unique_id: example_lamp_power
        device_class: light
        availability: "{{ has_value('light.example') }}"
        state: "{{ is_state('light.example', 'on') }}"

recorder:
  exclude:
    entities:
      - light.example
```

The original light keeps working. New history for it will appear under the power sensor, with the selected effect recorded separately by the selector. Review groups and link quality individually. The integration checks these at effect start and leaves your Recorder settings untouched. Bridges may send additional reports, and service events and other integrations can still add history.

The integration runs locally. No external account, token or cloud service is needed by Lamp Effects. The light's own integration still determines how commands reach the device.

## Development

Run `python3 -m unittest discover -s tests` and `node --check custom_components/lamp_effects/feature.js`. The algorithm tests use a simulated clock and seeded randomness. They send no commands to hardware.

For the discovery tests, install `homeassistant==2026.12.3` in a Python 3.14 environment and run `python -m unittest tests.ha_discovery`. These tests use a temporary Home Assistant profile and simulated lights.

Licensed under the [MIT License](LICENSE).
