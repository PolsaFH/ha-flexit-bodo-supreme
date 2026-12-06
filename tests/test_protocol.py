"""Protocol tests, checked against packets from the Flexit Fans app."""
from __future__ import annotations

from datetime import time

import pytest

from custom_components.flexit_bodo_supreme import protocol
from custom_components.flexit_bodo_supreme.protocol import P

DEV = "0012345678ABCDEF"


def _old_checksum(body: bytes) -> bytes:
    # How ha-flexit-bodo-supreme v0.1.0 computed it (sum from FD FD, minus 506).
    return ((sum(body) - 506) % 65536).to_bytes(2, "little")


def test_checksum_matches_v010_and_app_packets() -> None:
    app_poll = bytes.fromhex("0106070b21254b6683b9ff03122011100f040e0d")
    pkt = protocol.build_packet(DEV, "1234", app_poll[0], app_poll[1:])
    assert pkt[-2:] == _old_checksum(pkt[:-2])
    assert pkt.startswith(bytes.fromhex("fdfd0210") + DEV.encode() + b"\x041234")


def test_encode_matches_app_commands() -> None:
    # 24 h mode on, as the app sends it: 03 ff 03 0d 01
    assert protocol.encode_write({P.MODE_24H: 1}) == bytes.fromhex("ff030d01")
    # The app's status poll, as a read of the same parameters
    params = [0x06, 0x07, 0x0B, 0x21, 0x25, 0x4B, 0x66, 0x83, 0xB9,
              0x0312, 0x0320, 0x0311, 0x0310, 0x030F, 0x0304, 0x030E, 0x030D]
    assert protocol.encode_read(params) == bytes.fromhex("06070b21254b6683b9ff03040d0e0f10111220")


def test_encode_multibyte_and_page_order() -> None:
    data = protocol.encode_write({P.AIR_QUALITY_SETPOINT: 300, P.HUMIDITY_CONTROL: 0})
    assert data == bytes.fromhex("0f00") + bytes.fromhex("ff03fe021f") + (300).to_bytes(2, "little")
    data = protocol.encode_write({P.SILENT_START: protocol.time_to_raw(time(22, 15))})
    assert data == bytes.fromhex("ff03fe0318000f16")


def test_decode_reply_layout_used_by_v010() -> None:
    # Layout of the reply the v0.1.0 parser expected (offsets 2, 8, 14, 17, 21 ...).
    data = (
        bytes([0x06, 1, 0x07, 0])
        + bytes([0xFE, 3, 0x0B, 10, 2, 0])
        + bytes([0xFE, 2, 0x21]) + (223).to_bytes(2, "little")
        + bytes([0x25, 55])
        + bytes([0xFE, 2, 0x4B]) + (1200).to_bytes(2, "little")
        + bytes([0xFD, 0x83])
        + bytes([0xFF, 0x03, 0x0D, 1])
    )
    resp = protocol.decode_response(data)
    assert protocol.as_bool(resp.values[P.BOOST]) is True
    assert protocol.countdown_seconds(resp.values[P.BOOST_COUNTDOWN]) == 130
    assert protocol.as_temperature(resp.values[P.TEMPERATURE]) == 22.3
    assert protocol.as_uint(resp.values[P.HUMIDITY]) == 55
    assert protocol.as_uint(resp.values[P.FAN_RPM]) == 1200
    assert protocol.as_bool(resp.values[P.MODE_24H]) is True
    assert resp.unsupported == {P.LOW_BATTERY}


def test_parse_packet_round_trip_and_errors() -> None:
    pkt = protocol.build_packet(DEV, "1111", protocol.FUNC_RESPONSE, bytes([0x25, 40]))
    parsed = protocol.parse_packet(pkt)
    assert (parsed.device_id, parsed.pin, parsed.func, parsed.data) == (DEV, "1111", 6, bytes([0x25, 40]))
    with pytest.raises(protocol.FlexitProtocolError):
        protocol.parse_packet(pkt[:-1] + bytes([pkt[-1] ^ 1]))
    with pytest.raises(protocol.FlexitProtocolError):
        protocol.decode_response(bytes([0xFE, 2, 0x21, 1]))


def test_value_helpers() -> None:
    assert protocol.as_temperature((-32768).to_bytes(2, "little", signed=True)) is None
    assert protocol.as_temperature((-55).to_bytes(2, "little", signed=True)) == -5.5
    assert protocol.as_time(bytes([0, 30, 6])) == time(6, 30)
    assert protocol.firmware_string(bytes([1, 7, 15, 3, 0xE9, 0x07])) == "1.7 (2025-03-15)"
