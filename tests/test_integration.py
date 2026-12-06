"""Full Home Assistant setup against the simulated fan."""
from __future__ import annotations

from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.flexit_bodo_supreme.const import CONF_DEVICE_ID, CONF_PIN, DOMAIN
from custom_components.flexit_bodo_supreme.protocol import P

from .fake_fan import DEVICE_ID, PIN, start_fake_fan


@pytest.fixture
async def fan(hass: HomeAssistant, enable_custom_integrations):
    fan, transport, port = await start_fake_fan(silent_params={P.LOW_BATTERY})
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DEVICE_ID,
        title="Bad vifte",
        # Exactly what v0.1.0 stored, so existing entries keep working.
        data={CONF_NAME: "Bad vifte", CONF_HOST: "127.0.0.1", CONF_PORT: port,
              CONF_DEVICE_ID: DEVICE_ID, CONF_PIN: PIN},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield fan, entry
    await hass.config_entries.async_unload(entry.entry_id)
    transport.close()


async def test_entities_and_unique_ids(hass: HomeAssistant, fan) -> None:
    registry = er.async_get(hass)
    ids = {e.unique_id: e.entity_id for e in registry.entities.values() if e.platform == DOMAIN}
    # v0.1.0 unique ids are kept
    for key in ("temperature", "humidity", "air_quality", "speed", "boost", "mode_24h"):
        assert f"{DEVICE_ID}_{key}" in ids
    assert hass.states.get(ids[f"{DEVICE_ID}_humidity"]).state == "48"
    assert hass.states.get(ids[f"{DEVICE_ID}_temperature"]).state == "21.5"
    assert hass.states.get(ids[f"{DEVICE_ID}_humidity_control"]).state == "auto"
    assert hass.states.get(ids[f"{DEVICE_ID}_airflow_humidity"]).state == "115"
    assert hass.states.get(ids[f"{DEVICE_ID}_humidity_setpoint"]).state == "60"
    assert hass.states.get(ids[f"{DEVICE_ID}_silent_start"]).state == "22:00:00"
    assert hass.states.get(ids[f"{DEVICE_ID}_quiet_bath"]).state == "off"


async def test_change_humidity_settings(hass: HomeAssistant, fan) -> None:
    fake, _ = fan
    registry = er.async_get(hass)
    sel = registry.async_get_entity_id("select", DOMAIN, f"{DEVICE_ID}_airflow_humidity")
    num = registry.async_get_entity_id("number", DOMAIN, f"{DEVICE_ID}_humidity_setpoint")
    await hass.services.async_call("select", "select_option", {"entity_id": sel, "option": "60"}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": num, "value": 75}, blocking=True)
    await hass.async_block_till_done()
    assert fake.registers[P.AIRFLOW_HUMIDITY] == b"\x03"
    assert fake.registers[P.HUMIDITY_SETPOINT] == bytes([75])
    assert hass.states.get(sel).state == "60"


async def test_quiet_bath_turns_humidity_off_and_back(hass: HomeAssistant, fan) -> None:
    fake, _ = fan
    fake.registers[P.BOOST] = b"\x01"
    registry = er.async_get(hass)
    sw = registry.async_get_entity_id("switch", DOMAIN, f"{DEVICE_ID}_quiet_bath")
    await hass.config_entries.async_reload(fan[1].entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(DOMAIN, "start_quiet_bath", {"entity_id": sw, "minutes": 30}, blocking=True)
    await hass.async_block_till_done()
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x00"
    assert fake.registers[P.BOOST] == b"\x00"
    assert hass.states.get(sw).state == "on"
    assert hass.states.get(sw).attributes["minutes"] == 120  # duration setting unchanged

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=31))
    await hass.async_block_till_done()
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x01"
    assert hass.states.get(sw).state == "off"


async def test_quiet_bath_manual_stop_restores_manual_mode(hass: HomeAssistant, fan) -> None:
    fake, _ = fan
    registry = er.async_get(hass)
    sel = registry.async_get_entity_id("select", DOMAIN, f"{DEVICE_ID}_humidity_control")
    sw = registry.async_get_entity_id("switch", DOMAIN, f"{DEVICE_ID}_quiet_bath")
    await hass.services.async_call("select", "select_option", {"entity_id": sel, "option": "manual"}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x00"
    await hass.services.async_call("switch", "turn_off", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x02"
    assert hass.states.get(sel).state == "manual"


async def test_quiet_bath_restore_retries_when_fan_offline(hass: HomeAssistant, fan) -> None:
    fake, _ = fan
    registry = er.async_get(hass)
    sw = registry.async_get_entity_id("switch", DOMAIN, f"{DEVICE_ID}_quiet_bath")
    await hass.services.async_call(DOMAIN, "start_quiet_bath", {"entity_id": sw, "minutes": 10}, blocking=True)
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x00"

    fake.silent_params = {P.HUMIDITY_CONTROL}  # fan ignores the restore write
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=11))
    await hass.async_block_till_done()
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x00"
    assert hass.states.get(sw).state == "on"

    fake.silent_params = set()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=13))
    await hass.async_block_till_done()
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x01"
    assert hass.states.get(sw).state == "off"


async def test_humidity_sensor_switch(hass: HomeAssistant, fan) -> None:
    fake, _ = fan
    registry = er.async_get(hass)
    sw = registry.async_get_entity_id("switch", DOMAIN, f"{DEVICE_ID}_humidity_sensor")
    sel = registry.async_get_entity_id("select", DOMAIN, f"{DEVICE_ID}_humidity_control")
    assert hass.states.get(sw).state == "on"
    await hass.services.async_call("select", "select_option", {"entity_id": sel, "option": "manual"}, blocking=True)
    await hass.services.async_call("switch", "turn_off", {"entity_id": sw}, blocking=True)
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x00"
    assert hass.states.get(sw).state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    assert fake.registers[P.HUMIDITY_CONTROL] == b"\x02"  # back to manual, not auto
    aq = registry.async_get_entity_id("switch", DOMAIN, f"{DEVICE_ID}_air_quality_sensor")
    await hass.services.async_call("switch", "turn_off", {"entity_id": aq}, blocking=True)
    assert fake.registers[P.AIR_QUALITY_CONTROL] == b"\x00"
