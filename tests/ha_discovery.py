"""Exercise discovery, persisted exclusions and manual setup in Home Assistant."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from homeassistant import bootstrap, config_entries, core, loader, setup
from homeassistant.helpers import entity_registry as er

DOMAIN = "lamp_effects"
ATTRS = {"supported_color_modes": ["xy"]}


class DiscoveryTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.profile = self.enterContext(TemporaryDirectory())
        Path(self.profile, "custom_components").symlink_to(
            Path(__file__).resolve().parents[1] / "custom_components"
        )
        await self.start()

    async def start(self):
        self.hass = hass = core.HomeAssistant(self.profile)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        self.entries = hass.config_entries = config_entries.ConfigEntries(hass, {})
        await loader.async_get_custom_components(hass)
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        self.registry = er.async_get(hass)
        # Keep the real registries, config flows and select platform, without
        # starting an HTTP server or loading a dashboard.
        hass.config.components.update({"http", "frontend"})
        hass.http = AsyncMock()
        with patch("custom_components.lamp_effects.add_extra_js_url"):
            self.assertTrue(await setup.async_setup_component(hass, DOMAIN, {}))
        await hass.async_start()
        await self.settle()

    async def asyncTearDown(self):
        await self.hass.async_stop(force=True)

    async def settle(self):
        await self.hass.async_block_till_done(wait_background_tasks=True)

    def entry(self, light):
        return self.entries.async_entry_for_domain_unique_id(DOMAIN, light.id)

    async def add_light(self, name):
        light = self.registry.async_get_or_create(
            "light", "test", name, suggested_object_id=name, capabilities=ATTRS
        )
        self.hass.states.async_set(light.entity_id, "off", ATTRS)
        await self.settle()
        self.assertEqual(
            self.entry(light).source, config_entries.SOURCE_INTEGRATION_DISCOVERY
        )
        return light

    async def test_delete_restart_and_add_again(self):
        light = await self.add_light("bulb")
        selector = self.registry.async_get_entity_id("select", DOMAIN, light.id)
        await self.entries.async_remove(self.entry(light).entry_id)
        renamed = self.registry.async_update_entity(
            light.entity_id, new_entity_id="light.renamed"
        )
        self.hass.states.async_set(renamed.entity_id, "off", ATTRS)
        await self.settle()
        self.assertEqual(self.entry(renamed).source, config_entries.SOURCE_IGNORE)
        self.assertEqual(self.hass.states.async_entity_ids("select"), [])

        other = await self.add_light("other")
        await self.hass.async_stop(force=True)
        await self.start()
        self.assertEqual(self.entry(renamed).source, config_entries.SOURCE_IGNORE)
        self.assertEqual(self.entries.async_loaded_entries(DOMAIN), [self.entry(other)])
        self.hass.states.async_set(renamed.entity_id, "off", ATTRS)
        await self.settle()
        result = await self.entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={"lamp": renamed.entity_id},
        )
        self.assertEqual(result["result"].source, config_entries.SOURCE_USER)
        self.assertEqual(len(self.entries.async_loaded_entries(DOMAIN)), 2)
        self.assertEqual(len(self.entries.async_entries(DOMAIN)), 2)
        restored = self.hass.states.get(selector)
        self.assertEqual(restored.attributes["effect_source"], renamed.entity_id)
        self.assertEqual(restored.state, "Normal")

    async def test_reload_and_disable_preserve_settings(self):
        light = await self.add_light("bulb")
        entry = self.entry(light)
        settings = {"candle": {"brightness": 27}}
        self.entries.async_update_entry(entry, options=settings)
        await self.entries.async_reload(entry.entry_id)
        await self.entries.async_set_disabled_by(
            entry.entry_id, config_entries.ConfigEntryDisabler.USER
        )
        self.registry.async_update_entity(light.entity_id, name="Renamed")
        await self.settle()
        self.assertIs(self.entry(light), entry)
        self.assertEqual(self.hass.states.async_entity_ids("select"), [])
        await self.entries.async_set_disabled_by(entry.entry_id, None)
        self.assertEqual(self.entries.async_loaded_entries(DOMAIN), [entry])
        self.assertEqual(entry.options, settings)

    async def test_removing_source_does_not_ignore_it(self):
        light = await self.add_light("bulb")
        self.registry.async_remove(light.entity_id)
        await self.settle()
        self.assertIsNone(self.entry(light))
        self.assertEqual(self.hass.states.async_entity_ids("select"), [])
        await self.add_light("bulb")
