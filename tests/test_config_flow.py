"""Config, reconfigure and options flows."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.flexit_bodo_supreme.const import CONF_DEVICE_ID, CONF_PIN, CONF_SCAN_INTERVAL, DOMAIN
from custom_components.flexit_bodo_supreme.protocol import P

from .fake_fan import DEVICE_ID, PIN, start_fake_fan


async def test_user_flow_and_bad_pin(hass: HomeAssistant, enable_custom_integrations) -> None:
    fan, transport, port = await start_fake_fan()
    try:
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        data = {CONF_NAME: "Bad oppe", CONF_HOST: "127.0.0.1", CONF_PORT: port, CONF_DEVICE_ID: DEVICE_ID, CONF_PIN: "0000"}
        result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": "cannot_connect"}
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {**data, CONF_PIN: PIN})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["title"] == "Bad oppe"
        entry = result["result"]
        await hass.async_block_till_done()

        # options: polling interval
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_SCAN_INTERVAL: 45})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
        assert entry.runtime_data.update_interval.total_seconds() == 45

        # reconfigure: new IP/port
        fan2, transport2, port2 = await start_fake_fan()
        try:
            result = await hass.config_entries.flow.async_init(
                DOMAIN, context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
            )
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {CONF_HOST: "127.0.0.1", CONF_PORT: port2, CONF_PIN: PIN}
            )
            assert result["type"] is FlowResultType.ABORT
            assert result["reason"] == "reconfigure_successful"
            assert entry.data[CONF_PORT] == port2
            await hass.async_block_till_done()
            await hass.config_entries.async_unload(entry.entry_id)
        finally:
            transport2.close()
    finally:
        transport.close()


async def test_fan_without_temperature_control(hass: HomeAssistant, enable_custom_integrations) -> None:
    """Like the downstairs fan: 0x0323/0x0324/0x0325/0x032F answer FD."""
    fan, transport, port = await start_fake_fan()
    for p in (P.TEMPERATURE_HIGH, P.TEMPERATURE_CONTROL, P.TEMPERATURE_SETPOINT, P.AIRFLOW_TEMPERATURE):
        del fan.registers[p]
    try:
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_NAME: "Bad nede", CONF_HOST: "127.0.0.1", CONF_PORT: port, CONF_DEVICE_ID: DEVICE_ID, CONF_PIN: PIN},
        )
        await hass.async_block_till_done()
        registry = er.async_get(hass)
        keys = {e.unique_id.split("_", 1)[1] for e in registry.entities.values() if e.platform == DOMAIN}
        assert "temperature_control" not in keys and "temperature_setpoint" not in keys
        assert "humidity_control" in keys and "quiet_bath" in keys
        await hass.config_entries.async_unload(result["result"].entry_id)
    finally:
        transport.close()
