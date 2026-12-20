"""A cancellable effect selector per physical light."""

import asyncio
import logging

from homeassistant.components.light import LightEntityFeature
from homeassistant.components.select import SelectEntity
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import target
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.state import async_reproduce_state
from homeassistant.util import color

from . import lamp_attributes
from .effects import ENGLISH, NORMAL, frames, options, settings, white
from .zigbee import command_topic, encode_frame

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    lamp = er.async_validate_entity_id(er.async_get(hass), entry.data["source"])
    async_add_entities([LampEffect(entry, lamp, hass.config.language)])


class LampEffect(SelectEntity):
    _attr_should_poll = False
    _attr_icon = "mdi:creation"

    def __init__(self, entry, lamp, language):
        self._entry = entry
        self._lamp = lamp
        self._attr_unique_id = entry.unique_id
        # Preserve existing Russian automation values on Russian-language hosts.
        russian = language == "ru"
        self._labels = {mode: mode if russian else en for mode, en in ENGLISH.items()}
        self._modes = {label: mode for mode, label in self._labels.items()}
        self._attr_name = f"{entry.title} · {'Эффект' if russian else 'Effect'}"
        self._attr_current_option = self._labels[NORMAL]
        self.entity_id = f"select.{lamp.split('.')[1]}_lamp_effect"
        self._attr_extra_state_attributes = {"effect_source": lamp}
        self._attr_options = []
        self._attr_available = False
        self._task = None
        self._previous = None
        self._adaptive = []
        self._lock = asyncio.Lock()
        self._context_id = None

    async def async_added_to_hass(self):
        source = er.async_get(self.hass).async_get(self._lamp)
        modes = options(lamp_attributes(source, None)) or [NORMAL]
        self._attr_options = [self._labels[mode] for mode in modes]
        self._sync(self.hass.states.get(self._lamp))
        self.async_on_remove(
            async_track_state_change_event(self.hass, self._lamp, self._changed)
        )
        self.async_on_remove(
            self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._command)
        )
        self.async_on_remove(self._cancel)

    @callback
    def _sync(self, state):
        choices = (
            [self._labels[mode] for mode in options(state.attributes)] if state else []
        )
        self._attr_available = bool(choices and state.state in ("on", "off"))
        if choices and choices != self._attr_options:
            self._attr_options = choices

    @callback
    def _changed(self, event):
        state = event.data["new_state"]
        old = event.data["old_state"]
        changed = self.available, self.options
        self._sync(state)
        switched_off = state and state.state == "off" and old and old.state == "on"
        if self._task and (
            switched_off
            or not self.available
            or self.current_option not in self.options
        ):
            self._cancel()
            self.async_write_ha_state()
        elif changed != (self.available, self.options):
            self.async_write_ha_state()

    @callback
    def _command(self, event):
        """A user, switch or automation has taken over. Never undo its command."""
        if not self._task or event.context.id == self._context_id:
            return
        if event.data["domain"] not in ("light", "homeassistant"):
            return
        if event.data["service"] not in ("turn_on", "turn_off", "toggle"):
            return
        data = event.data["service_data"]
        if data.get("entity_id") != "all":
            ids = target.async_extract_referenced_entity_ids(
                self.hass, target.TargetSelection(data)
            )
            if self._lamp not in ids.referenced | ids.indirectly_referenced:
                return
        self._cancel()
        self.async_write_ha_state()

    @callback
    def _cancel(self):
        if self._task:
            self._task.cancel()
        self._task = None
        self._attr_current_option = self._labels[NORMAL]

    def _adaptive_switches(self):
        """Only resume profiles which were automatic for this lamp at start."""
        registry = er.async_get(self.hass)
        for entry in self.hass.config_entries.async_loaded_entries("adaptive_lighting"):
            if self._lamp not in {**entry.data, **entry.options}.get("lights", []):
                continue
            for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
                state = self.hass.states.get(entity.entity_id)
                if (
                    state
                    and state.state == "on"
                    and "manual_control" in state.attributes
                    and self._lamp not in state.attributes["manual_control"]
                ):
                    yield state.entity_id

    async def _normal(self):
        if not self.hass.states.is_state(self._lamp, "on"):
            await self._set_manual(False)
            return
        if self._previous.state == "on":
            await async_reproduce_state(self.hass, self._previous)
        else:
            await self._turn_on(
                {"brightness": 160, **white(self._previous.attributes, 3000)}
            )
        await self._set_manual(False)

    async def _set_manual(self, manual):
        # Adaptive Lighting can replace the first turn_on while the lamp is off.
        # Pause just this lamp before sending its first colour and brightness.
        for switch in self._adaptive:
            if self.hass.states.is_state(switch, "on"):
                await self.hass.services.async_call(
                    "adaptive_lighting",
                    "set_manual_control",
                    {
                        "entity_id": switch,
                        "lights": [self._lamp],
                        "manual_control": manual,
                    },
                    blocking=True,
                )

    async def async_select_option(self, option):
        async with self._lock:
            if self.current_option == option:
                return
            state = self.hass.states.get(self._lamp)
            if not self.available or not state:
                raise HomeAssistantError("Light unavailable")
            if option not in self.options:
                raise HomeAssistantError("Unsupported effect")
            if not self._task:
                self._previous = state
                self._adaptive = list(self._adaptive_switches())
            running = self._task
            self._cancel()
            if running:
                await asyncio.gather(running, return_exceptions=True)
            if option == self._labels[NORMAL]:
                self.async_write_ha_state()
                await self._normal()
                return
            self._attr_current_option = option
            self._task = self._entry.async_create_background_task(
                self.hass,
                self._run(self._modes[option], state.attributes),
                f"lamp_effects {self._lamp}",
                eager_start=False,
            )
            self.async_write_ha_state()

    async def _turn_on(self, payload):
        context = Context()
        self._context_id = context.id
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": self._lamp, **payload},
            blocking=True,
            context=context,
        )

    def _frame_publisher(self):
        """Use the light's own discovery data. Never guess topics from IDs."""
        source = er.async_get(self.hass).async_get(self._lamp)
        if not source or source.platform != "mqtt" or not source.device_id:
            return None
        try:
            from homeassistant.components import mqtt
            from homeassistant.components.mqtt import debug_info

            info = debug_info.info_for_device(self.hass, source.device_id)
            config = next(
                (
                    item["discovery_data"]["payload"]
                    for item in info["entities"]
                    if item["entity_id"] == self._lamp
                ),
                None,
            )
            topic = command_topic(config)
            if not topic:
                return None
            modes = config.get("supported_color_modes") or ()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            # Discovery diagnostics are optional and can differ between HA releases.
            _LOGGER.debug("No MQTT discovery data for %s", self._lamp, exc_info=True)
            return None

        async def publish(payload):
            message = encode_frame(payload, modes, color)
            if message is None:
                await self._turn_on(payload)
            else:
                await mqtt.async_publish(self.hass, topic, message)

        return publish

    async def _run(self, option, attrs):
        transition = attrs.get("supported_features", 0) & LightEntityFeature.TRANSITION
        try:
            await self._set_manual(True)
            params = None
            publish = self._frame_publisher() or self._turn_on
            i = 0
            while True:
                current = settings(option, self._entry.options)
                if current != params:
                    params = current
                    state = self.hass.states.get(self._lamp)
                    stream = frames(
                        option,
                        state.attributes if state else attrs,
                        config=self._entry.options,
                        hs_to_xy=color.color_hs_to_xy,
                    )
                    previous = None
                payload, delay = next(stream)
                tick = asyncio.get_running_loop().time()
                if i and not self.hass.states.is_state(self._lamp, "on"):
                    break
                if transition and delay:
                    payload["transition"] = round(
                        delay * params.get("smooth", 100) / 100, 1
                    )
                # Route initial power/colour through HA. Subsequent frames
                # should neither request power nor trigger manual control again.
                target_values = {k: v for k, v in payload.items() if k != "transition"}
                if previous is None:
                    await self._turn_on(payload)
                elif any(previous.get(k) != v for k, v in target_values.items()):
                    await publish(payload)
                previous = target_values
                if not i and not self.hass.states.is_state(self._lamp, "on"):
                    # Wait for the first Zigbee report without repeatedly turning on.
                    for _ in range(30):
                        await asyncio.sleep(0.1)
                        if self.hass.states.is_state(self._lamp, "on"):
                            break
                    else:
                        raise HomeAssistantError("Light did not confirm power on")
                if not delay:
                    break
                i += 1
                # Include service latency, never queue missed frames.
                elapsed = asyncio.get_running_loop().time() - tick
                await asyncio.sleep(max(0.08, delay - elapsed))
        except Exception:
            _LOGGER.exception("Effect %s failed on %s", option, self._lamp)
            await self._set_manual(False)
        finally:
            if asyncio.current_task() is self._task:
                self._task = None
                self._attr_current_option = self._labels[NORMAL]
                self.async_write_ha_state()
