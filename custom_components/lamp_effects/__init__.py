"""Effects for existing lights. One config entry per light."""

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import SOURCE_IGNORE, SOURCE_INTEGRATION_DISCOVERY
from homeassistant.const import EVENT_STATE_CHANGED, Platform
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import discovery_flow
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_entity_registry_updated_event
from homeassistant.helpers.recorder import DATA_INSTANCE
from homeassistant.helpers.start import async_at_started

from .effects import COLOR

DOMAIN = "lamp_effects"
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = (Platform.SELECT,)


def recorded_entities(hass, lamp):
    """Find recorded sources of frame updates, including nested light groups."""
    recorder = hass.data.get(DATA_INSTANCE)
    if recorder is None:
        return []
    related = {lamp}
    groups = {
        state.entity_id: members
        for state in hass.states.async_all("light")
        if isinstance(members := state.attributes.get("entity_id"), (list, tuple))
    }
    while parents := {
        group for group, members in groups.items()
        if group not in related and not related.isdisjoint(members)
    }:
        related.update(parents)
    registry = er.async_get(hass)
    source = registry.async_get(lamp)
    if source and source.device_id:
        related.update(
            item.entity_id
            for item in er.async_entries_for_device(registry, source.device_id)
            if not item.disabled and item.entity_id.endswith("_linkquality")
        )
    include = recorder.entity_filter
    return sorted(item for item in related if include is None or include(item))


def lamp_attributes(source, state):
    """Use registered capabilities while a light is offline or still loading."""
    if state and state.attributes.get("supported_color_modes"):
        return state.attributes
    if source:
        return {
            **(source.capabilities or {}),
            "supported_features": source.supported_features,
        }
    return {}


def discoverable(source, state):
    if (
        not source
        or source.domain != "light"
        or source.disabled
        or source.entity_category
        or source.platform in ("group", "switch_as_x")
        or (state and state.attributes.get("entity_id"))
    ):
        return False
    modes = lamp_attributes(source, state).get("supported_color_modes") or ()
    return not (COLOR | {"color_temp"}).isdisjoint(modes)


@callback
def _start_discovery(hass):
    registry = er.async_get(hass)

    @callback
    def discover(source):
        if not source or source.domain != "light":
            return
        if hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, source.id):
            return
        if discoverable(source, hass.states.get(source.entity_id)):
            discovery_flow.async_create_flow(
                hass,
                DOMAIN,
                {"source": SOURCE_INTEGRATION_DISCOVERY},
                {"source": source.id},
            )

    @callback
    def changed(event):
        discover(registry.async_get(event.data["entity_id"]))

    @callback
    def modes_changed(data):
        # A device can report its modes after registration. Ignore brightness,
        # colour and power changes, including our own effect frames.
        if not data["entity_id"].startswith("light.") or not (new := data["new_state"]):
            return False
        old = data["old_state"]
        return not old or new.attributes.get(
            "supported_color_modes"
        ) != old.attributes.get("supported_color_modes")

    hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, changed)
    hass.bus.async_listen(EVENT_STATE_CHANGED, changed, event_filter=modes_changed)
    for source in list(registry.entities.values()):
        discover(source)


async def async_setup(hass, config):
    url = "/lamp_effects/feature.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(url, str(Path(__file__).with_name("feature.js")), False)]
    )
    add_extra_js_url(hass, url)
    async_at_started(hass, _start_discovery)
    return True


async def async_setup_entry(hass, entry):
    source = er.async_validate_entity_id(er.async_get(hass), entry.data["source"])

    async def changed(event):
        if event.data["action"] == "remove":
            await hass.config_entries.async_remove(entry.entry_id)
        elif event.data.get("old_entity_id") or "device_id" in event.data["changes"]:
            await hass.config_entries.async_reload(entry.entry_id)

    entry.async_on_unload(
        async_track_entity_registry_updated_event(hass, source, changed)
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    """Ignore a removed selector until the user adds the light again."""
    # Removing the source light also removes its selector. In that case there
    # is no light left to ignore.
    if er.async_get(hass).async_get(entry.data["source"]) is None:
        return
    await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_IGNORE},
        data={"unique_id": entry.unique_id, "title": entry.title},
    )
