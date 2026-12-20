"""Select a registered, dimmable light."""

import probatio as vol
from homeassistant import config_entries
from homeassistant.components.light import LightEntityFeature
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from . import DOMAIN, discoverable, lamp_attributes, recorded_entities
from .effects import COLOR, DEFAULTS, options
from .zigbee import mqtt_target


class LampFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _create(self, source, state):
        await self.async_set_unique_id(source.id)
        self._abort_if_unique_id_configured()
        title = (
            state.name
            if state
            else source.name or source.original_name or source.entity_id
        )
        return self.async_create_entry(title=title, data={"source": source.id})

    async def async_step_integration_discovery(self, discovery_info):
        source = er.async_get(self.hass).async_get(discovery_info["source"])
        state = self.hass.states.get(source.entity_id) if source else None
        if not discoverable(source, state):
            return self.async_abort(reason="unsupported")
        return await self._create(source, state)

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input:
            lamp = user_input["lamp"]
            source = er.async_get(self.hass).async_get(lamp)
            state = self.hass.states.get(lamp)
            if (
                source
                and lamp.startswith("light.")
                and state
                and options(state.attributes)
            ):
                return await self._create(source, state)
            errors["lamp"] = "unsupported"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("lamp"): selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="light")
                    )
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return LampOptions()


def slider(low, high, step, unit):
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=low,
            max=high,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.SLIDER,
        )
    )


class LampOptions(config_entries.OptionsFlow):
    def __init__(self):
        super().__init__()
        self._draft = {}

    def _attributes(self):
        registry = er.async_get(self.hass)
        source = registry.async_get(self.config_entry.data["source"])
        state = self.hass.states.get(source.entity_id) if source else None
        return lamp_attributes(source, state)

    async def async_step_init(self, user_input=None):
        return self._menu()

    def _menu(self):
        modes = set(self._attributes().get("supported_color_modes") or ())
        choices = ["candle", "fire", "dawn"]
        if modes & COLOR:
            choices.extend(["rainbow", "party"])
        choices.append("traffic")
        if self._draft:
            choices = ["save", *choices, "discard"]
        return self.async_show_menu(
            step_id="init",
            menu_options=choices,
            description_placeholders={"lamp": self.config_entry.title},
        )

    async def async_step_save(self, user_input=None):
        updated = dict(self.config_entry.options)
        for key, changes in self._draft.items():
            updated[key] = {**updated.get(key, {}), **changes}
        return self.async_create_entry(title="", data=updated)

    async def async_step_discard(self, user_input=None):
        self._draft.clear()
        return self._menu()

    def _values(self, key):
        return {**self.config_entry.options.get(key, {}), **self._draft.get(key, {})}

    def _back(self, key, values, defaults):
        original = {**defaults, **self.config_entry.options.get(key, {})}
        changes = {k: v for k, v in values.items() if original.get(k) != v}
        if changes:
            self._draft[key] = changes
        else:
            self._draft.pop(key, None)
        return self._menu()

    async def async_step_traffic(self, user_input=None):
        if user_input is not None:
            return self._back("traffic", user_input, {"policy": "auto"})
        source = er.async_get(self.hass).async_get(self.config_entry.data["source"])
        if not source:
            return self.async_abort(reason="source_missing")
        lamp = source.entity_id
        route = "Zigbee2MQTT" if mqtt_target(self.hass, lamp) else "light.turn_on"
        policy = self._values("traffic").get("policy", "auto")
        return self.async_show_form(
            step_id="traffic",
            data_schema=vol.Schema(
                {
                    vol.Required("policy", default=policy): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            mode=selector.SelectSelectorMode.LIST,
                            options=["auto", "quiet", "effect"],
                            translation_key="policy",
                        )
                    )
                }
            ),
            description_placeholders={
                "lamp": self.config_entry.title,
                "route": route,
                "history": ", ".join(recorded_entities(self.hass, lamp)) or "—",
            },
            last_step=False,
        )

    async def async_step_candle(self, user_input=None):
        return self._effect("candle", user_input)

    async def async_step_fire(self, user_input=None):
        return self._effect("fire", user_input)

    async def async_step_dawn(self, user_input=None):
        return self._effect("dawn", user_input)

    async def async_step_rainbow(self, user_input=None):
        return self._effect("rainbow", user_input)

    async def async_step_party(self, user_input=None):
        return self._effect("party", user_input)

    def _effect(self, key, user_input):
        entry = self.config_entry
        saved = self._values(key)
        if user_input is not None:
            values = dict(user_input)
            advanced = values.pop("advanced", {})
            if "white_only" in advanced:
                values["use_rgb"] = not advanced["white_only"]
            values.update({k: v for k, v in advanced.items() if k != "white_only"})
            if "color" in values:
                values["color"] = list(values["color"])
            return self._back(key, values, DEFAULTS[key])

        attrs = self._attributes()
        modes = set(attrs.get("supported_color_modes") or ())
        rgb = bool(modes & COLOR)
        temperature = "color_temp" in modes
        defaults = DEFAULTS[key]
        fields = {}
        advanced = {}

        def add(name, control, *, extra=False):
            value = saved.get(name, defaults[name])
            target = advanced if extra else fields
            target[vol.Required(name, default=value)] = control

        def kelvin():
            return selector.ColorTempSelector(
                selector.ColorTempSelectorConfig(
                    unit=selector.ColorTempSelectorUnit.KELVIN, min=1000, max=10000
                )
            )

        if key == "dawn":
            add("minutes", slider(1, 90, 1, "min"))
        if key == "rainbow":
            add("seconds", slider(15, 600, 5, "s"))
        add("brightness", slider(1, 100, 1, "%"))
        if key in ("candle", "fire"):
            add("depth", slider(0, 90, 1, "%"))
            if rgb:
                add("color", selector.ColorRGBSelector())
            if temperature and rgb:
                white = not saved.get("use_rgb", defaults["use_rgb"])
                advanced[vol.Required("white_only", default=white)] = (
                    selector.BooleanSelector()
                )
            if temperature:
                add("kelvin", kelvin(), extra=rgb)
        if key == "dawn" and (temperature or rgb):
            add("start_kelvin", kelvin())
            add("end_kelvin", kelvin())
        if "saturation" in defaults:
            add("saturation", slider(1, 100, 1, "%"))
        if "interval" in defaults:
            add("interval", slider(200, 2000, 100, "ms"), extra=key == "rainbow")
        if "smooth" in defaults and (
            attrs.get("supported_features", 0) & LightEntityFeature.TRANSITION
        ):
            add("smooth", slider(0, 150, 5, "%"), extra=True)
        if advanced:
            fields[vol.Required("advanced", default=dict)] = section(
                vol.Schema(advanced), {"collapsed": saved.get("use_rgb", True)}
            )
        return self.async_show_form(
            step_id=key,
            data_schema=vol.Schema(fields),
            description_placeholders={"lamp": entry.title},
            last_step=False,
        )
