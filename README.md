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

Use Home Assistant 2026.12 or later. Tested with Core 2026.12.3.

[![Open in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=rus364&repository=ha-lamp-effects&category=integration)

Alternatively, add `https://github.com/rus364/ha-lamp-effects` as a custom integration repository in Marketplace. For a manual install, copy `custom_components/lamp_effects` into your Home Assistant configuration's `custom_components` folder.

Restart Home Assistant and reload the dashboard.
<!-- ha-marketplace:exclude-end -->

## Set up

1. Open **Settings → Devices & services → Helpers → Create helper**. Choose **Lamp Effects** and pick the first dimmable light.
2. Open **Lamp Effects** under **Integrations**. Registered lights with adjustable white temperature or colour get their own selectors automatically, including lights added later. Standard light groups, disabled entities and configuration LEDs are skipped. You can add a brightness-only light manually.
3. Edit a light's **Tile** card and add the **Effect** feature. Alternatively, use the new select entity directly. Existing dashboards stay as you arranged them.

A white-only light gets Candle, Fireplace and Sunrise. Colour loop and Party need a colour-capable light. An offline light cannot start an effect. Disable an unwanted integration entry to keep it out of discovery.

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

Use **Configure** on the light's Lamp Effects entry. A 100% transition fills one update interval. Smoothing is available on lights that advertise transitions. If the light falls behind, increase the interval. Candle's 200 ms setting can send about five commands per second per light. Use longer intervals with several bulbs, slow bridges or rate-limited devices.

For Colour loop, adjust the cycle duration to change speed. The update interval controls the size of each step. At the default 110% smoothing, a one-second interval requests a 1.1-second transition so consecutive transitions overlap slightly. Try a shorter interval on lights that change colour in visible steps.

An off report or a manual Home Assistant light command stops the effect. Effects stay stopped after restart. When Adaptive Lighting manages the light, Lamp Effects requests manual control before starting and releases its own override on Normal. An existing manual setting is preserved.

The integration runs locally and uses Home Assistant light services. No external account, token or cloud service is needed by Lamp Effects. The light's own integration still determines how commands reach the device.

## Development

Run `python3 -m unittest discover -s tests` and `node --check custom_components/lamp_effects/feature.js`. The algorithm tests use a simulated clock and seeded randomness. They send no commands to hardware.

Licensed under the [MIT License](LICENSE).
