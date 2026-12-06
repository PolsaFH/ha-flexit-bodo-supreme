"""Client against the simulated fan over real UDP."""
from __future__ import annotations

import pytest

from custom_components.flexit_bodo_supreme import protocol
from custom_components.flexit_bodo_supreme.client import FlexitClient, FlexitConnectionError
from custom_components.flexit_bodo_supreme.protocol import P

from .fake_fan import DEVICE_ID, PIN, start_fake_fan


async def test_read_all_and_write() -> None:
    fan, transport, port = await start_fake_fan()
    try:
        client = FlexitClient("127.0.0.1", DEVICE_ID, PIN, port, timeout=0.5, retries=0)
        values = await client.read(protocol.STATUS_PARAMS)
        assert protocol.as_uint(values[P.HUMIDITY]) == 48
        assert protocol.as_temperature(values[P.TEMPERATURE]) == 21.5
        assert protocol.as_uint(values[P.AIR_QUALITY_SETPOINT]) == 150
        echoed = await client.write({P.HUMIDITY_CONTROL: 0, P.AIR_QUALITY_SETPOINT: 300})
        assert echoed[P.HUMIDITY_CONTROL] == b"\x00"
        assert protocol.as_uint(fan.registers[P.AIR_QUALITY_SETPOINT]) == 300
    finally:
        transport.close()


async def test_parameter_that_silences_the_fan_is_skipped() -> None:
    fan, transport, port = await start_fake_fan(silent_params={P.SILENT_START})
    try:
        client = FlexitClient("127.0.0.1", DEVICE_ID, PIN, port, timeout=0.2, retries=0)
        values = await client.read(protocol.STATUS_PARAMS)
        assert P.SILENT_START in client.skipped
        assert P.HUMIDITY in values and P.SILENT_END in values
        before = fan.requests
        await client.read(protocol.STATUS_PARAMS)
        expected = 1
        assert fan.requests - before == expected  # one request per chunk, no probing now
    finally:
        transport.close()


async def test_unsupported_parameter_reported_with_fd() -> None:
    fan, transport, port = await start_fake_fan()
    del fan.registers[P.TEMPERATURE_CONTROL]
    try:
        client = FlexitClient("127.0.0.1", DEVICE_ID, PIN, port, timeout=0.5, retries=0)
        await client.read(protocol.STATUS_PARAMS)
        assert P.TEMPERATURE_CONTROL in client.skipped
    finally:
        transport.close()


async def test_wrong_pin_or_offline() -> None:
    fan, transport, port = await start_fake_fan()
    try:
        client = FlexitClient("127.0.0.1", DEVICE_ID, "0000", port, timeout=0.2, retries=0)
        with pytest.raises(FlexitConnectionError):
            await client.read(protocol.STATUS_PARAMS)
    finally:
        transport.close()
