"""Exercise the shipped unplug blueprint in HA using only synthetic states."""

import asyncio
from pathlib import Path
import shutil
import time
import unittest

import test_ha_observer as base


@unittest.skipUnless(base.HAS_HA, "isolated HA required")
class UnplugTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = base.HAObserverTests.asyncSetUp
    asyncTearDown = base.HAObserverTests.asyncTearDown
    seed = base.HAObserverTests.seed
    create = base.HAObserverTests.create

    async def test_selector_is_bound_to_scc_goe_output(self):
        from homeassistant.helpers import entity_registry

        set_state = self.hass.states.async_set
        set_state("select.example_force", "1", {"options": ["0", "1", "2"]})
        set_state("select.example_phase", "1", {"options": ["1", "3"]})
        set_state("number.example_current", "6", {"unit_of_measurement": "A", "min": 6, "max": 32, "step": 1})
        entry = await self.create(
            control_enabled=True, exclusive_control_confirmed=True,
            allow_output="select.example_force", allow_on="2", allow_off="1",
            current_output="number.example_current", phase_output="select.example_phase",
        )
        name = entity_registry.async_get(self.hass).async_get_entity_id(
            "sensor", base.DOMAIN, entry.entry_id + "_reason"
        )
        self.assertEqual(self.hass.states.get(name).attributes["goe_stop_selector"], "select.example_force")

    async def test_observer_has_no_lock_output(self):
        from homeassistant.helpers import entity_registry

        entry = await self.create()
        name = entity_registry.async_get(self.hass).async_get_entity_id(
            "sensor", base.DOMAIN, entry.entry_id + "_reason"
        )
        self.assertIsNone(self.hass.states.get(name).attributes["goe_stop_selector"])

    async def test_unplug_blueprint_only_writes_stop_while_idle(self):
        from homeassistant.helpers import condition, trigger, template, entity, translation
        from homeassistant.setup import async_setup_component

        hass = self.hass
        entity.async_setup(hass)
        template.async_setup(hass)
        translation.async_setup(hass)
        await condition.async_setup(hass)
        await trigger.async_setup(hass)
        file = Path("blueprints/automation/scc/goe_unplug_lock.yaml")
        dest = Path(self.tmp.name) / file
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base.ROOT / file, dest)
        frc = "select.example_force"
        cable = "binary_sensor.example_connected"
        wb = "sensor.example_goe"
        reason = "sensor.example_reason"
        handover = "switch.old_writer"
        other = "input_boolean.legacy"
        config = {"automation": [{"id": "test_unplug", "alias": "Example lock", "use_blueprint": {
            "path": "scc/goe_unplug_lock.yaml",
            "input": {"decision": reason, "snapshot": wb, "cable": cable, "force": frc, "handover": [handover]},
        }}]}
        calls = []
        set_state = hass.states.async_set

        async def mock(call):
            calls.append(dict(call.data))
            set_state(frc, "1")

        hass.services.async_register("select", "select_option", mock)

        def seed(car=1, plugged="off", power=0, mode="MAN", owned=False, armed=False, preheat=False,
                 legacy="off", switch="off", age=0, error=0, force="0", valid=True, missing=False,
                 observation=False, selector=frc, source=wb, connection=cable):
            set_state(other, legacy)
            set_state(handover, switch)
            status = dict(owned=owned, armed=armed, preheat_active=preheat, prefs=dict(mode=mode))
            sources = dict(external_controller_entity=other, feedback_entity=source, connected_entity=connection)
            set_state(reason, "unplugged" if valid else "unavailable", {
                "control_status": status, "observation_only": observation,
                "goe_stop_selector": selector, "sources": sources,
            })
            set_state(wb, str(time.time() - age), dict(car=car, err=error, nrg=[] if missing else [0]*11+[power]))
            set_state(cable, plugged)
            set_state(frc, force)

        seed(car=4, plugged="on", force="1")
        self.assertTrue(await async_setup_component(hass, "automation", config))
        await hass.async_start()
        await hass.async_block_till_done()
        self.assertEqual([r.state for r in hass.states.async_all("automation")], ["on"])
        self.assertFalse(calls)
        cases = [
            dict(car=2, plugged="on", power=3900), dict(car=4, plugged="on"), dict(car=3), dict(car=4),
            dict(plugged="on"), dict(plugged="unavailable"), dict(owned=True), dict(armed=True),
            dict(preheat=True), dict(legacy="on"), dict(legacy="unknown"), dict(switch="on"),
            dict(age=18), dict(age=-10), dict(power=105), dict(error=2), dict(force="1"),
            dict(force="unknown"), dict(valid=False), dict(missing=True), dict(observation=True),
            dict(selector="select.other"), dict(source="sensor.other"), dict(connection="binary_sensor.other"),
        ]
        for opts in cases:
            seed(**opts)
            await hass.async_block_till_done()
            self.assertFalse(calls, opts)
        seed()
        await asyncio.sleep(0.1)
        seed(car=3, plugged="on")
        await hass.async_block_till_done()
        self.assertFalse(calls, "a reconnect during the delay must cancel the write")
        for mode, force in [("MAN", "0"), ("AUTO", "0"), ("MAN", "2")]:
            seed(mode=mode, force=force)
            await hass.async_block_till_done()
            self.assertEqual(len(calls), 1)
            call = calls.pop()
            self.assertEqual(call["option"], "1")
            self.assertIn(call["entity_id"], (frc, [frc]))
            seed(mode=mode, force="1")
            await hass.async_block_till_done()
            self.assertFalse(calls)
