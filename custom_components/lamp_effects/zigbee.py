"""Send intermediate frames to compatible Zigbee2MQTT JSON lights."""

import json


def command_topic(config):
    """Accept only the standard, non-optimistic Zigbee2MQTT light schema."""
    if not isinstance(config, dict):
        return None
    origin = config.get("origin")
    state = config.get("state_topic")
    if (
        not isinstance(origin, dict)
        or origin.get("name") != "Zigbee2MQTT"
        or config.get("schema") != "json"
        or config.get("brightness") is not True
        or config.get("brightness_scale") != 254
        or config.get("optimistic")
        or config.get("retain")
        or config.get("qos", 0) != 0
        or config.get("color_temp_kelvin")
        or not isinstance(state, str)
        or not state
        or any(char in state for char in ("+", "#", "\0"))
        or config.get("command_topic") != state + "/set"
    ):
        return None
    return config["command_topic"]


def encode_frame(payload, modes, color):
    """Return None if HA needs to handle a conversion for this device."""
    message = {}
    for key, value in payload.items():
        if key == "brightness":
            message[key] = max(1, round(color.brightness_to_value((1, 254), value)))
        elif key == "transition":
            message[key] = value
        elif key == "color_temp_kelvin" and "color_temp" in modes:
            message["color_temp"] = color.color_temperature_kelvin_to_mired(value)
        elif key in ("hs_color", "xy_color") and "xy" in modes:
            x, y = color.color_hs_to_xy(*value) if key == "hs_color" else value
            message["color"] = {"x": x, "y": y}
        else:
            return None
    return json.dumps(message)


def mqtt_target(hass, lamp):
    """Use the light's own discovery data. Never guess topics from IDs."""
    from homeassistant.helpers import entity_registry as er

    source = er.async_get(hass).async_get(lamp)
    if not source or source.platform != "mqtt" or not source.device_id:
        return None
    try:
        from homeassistant.components.mqtt import debug_info

        info = debug_info.info_for_device(hass, source.device_id)
        config = next(
            (
                item["discovery_data"]["payload"]
                for item in info["entities"]
                if item["entity_id"] == lamp
            ),
            None,
        )
        topic = command_topic(config)
        if not topic:
            return None
        return topic, config.get("supported_color_modes") or ()
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        # Discovery diagnostics are optional and can differ between HA releases.
        return None
