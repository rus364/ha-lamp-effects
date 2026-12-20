"""Select a registered, dimmable light."""

import probatio as vol
from homeassistant import config_entries
from homeassistant.components.light import LightEntityFeature
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from . import DOMAIN, discoverable, lamp_attributes
from .effects import COLOR, DEFAULTS, options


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
        )
    )


class LampOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        entry = self.config_entry
        if user_input is not None:
            updated = {
                key: {**entry.options.get(key, {}), **user_input.get(key, {})}
                for key in DEFAULTS
            }
            return self.async_create_entry(title="", data=updated)

        source = er.async_get(self.hass).async_get(entry.data["source"])
        state = self.hass.states.get(source.entity_id) if source else None
        attrs = lamp_attributes(source, state)
        modes = set(attrs.get("supported_color_modes") or ())
        rgb = bool(modes & COLOR)
        temperature = "color_temp" in modes
        controls = {
            "brightness": slider(1, 100, 1, "%"),
            "depth": slider(0, 90, 1, "%"),
            "interval": slider(200, 2000, 100, "ms"),
            "minutes": slider(1, 90, 1, "min"),
            "seconds": slider(15, 600, 5, "s"),
            "saturation": slider(1, 100, 1, "%"),
        }
        if attrs.get("supported_features", 0) & LightEntityFeature.TRANSITION:
            controls["smooth"] = slider(0, 150, 5, "%")
        if rgb:
            controls["color"] = selector.ColorRGBSelector()
        if rgb and temperature:
            controls["use_rgb"] = selector.BooleanSelector()
        if temperature or rgb:
            for name in ("start_kelvin", "end_kelvin", "kelvin"):
                controls[name] = slider(1000, 10000, 50, "K")
        sections = {}
        for key, defaults in DEFAULTS.items():
            if key in ("rainbow", "party") and not rgb:
                continue
            saved = entry.options.get(key, {})
            fields = {
                vol.Required(k, default=saved.get(k, value)): controls[k]
                for k, value in defaults.items()
                if k in controls
            }
            sections[vol.Required(key, default=dict)] = section(
                vol.Schema(fields), {"collapsed": key != "candle"}
            )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(sections))
