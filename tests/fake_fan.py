"""A simulated Bodø Supreme on localhost UDP, speaking the Blauberg protocol."""
from __future__ import annotations

import asyncio

from custom_components.flexit_bodo_supreme import protocol
from custom_components.flexit_bodo_supreme.protocol import P

DEVICE_ID = "0012345678ABCDEF"
PIN = "4321"


def default_registers() -> dict[int, bytes]:
    r: dict[int, int | bytes] = {
        P.POWER: 1, P.BOOST: 0, P.AFTERRUN_ACTIVE: 0, P.BOOST_COUNTDOWN: bytes([30, 4, 0]),
        P.HUMIDITY_CONTROL: 1, P.HUMIDITY_SETPOINT: 60,
        P.TEMPERATURE: (215).to_bytes(2, "little"), P.HUMIDITY: 48,
        P.FAN_RPM: (1450).to_bytes(2, "little"), P.AFTERRUN_MINUTES: 10, P.CLOUD_ALLOWED: 1,
        P.FIRMWARE: bytes([1, 7, 15, 3, 0xE9, 0x07]), P.DEVICE_TYPE: (13).to_bytes(2, "little"),
        P.HUMIDITY_HIGH: 0, P.MODE_24H: 1, P.LIGHT_TRIGGERED: 0, P.MOTION_TRIGGERED: 0,
        P.INTERVAL_RUNNING: 0, P.SILENT_RUNNING: 0, P.AIR_QUALITY_BAD: 0, P.LIGHT_SENSOR: 1,
        P.MOTION_SENSOR: 1, P.AIR_QUALITY_CONTROL: 1, P.INTERVAL_MODE: 0, P.SILENT_MODE: 0,
        P.SILENT_START: bytes([0, 0, 22]), P.SILENT_END: bytes([0, 30, 6]),
        P.AIRFLOW_HUMIDITY: 5, P.AIRFLOW_MOTION: 3, P.AIRFLOW_AIR_QUALITY: 4,
        P.AIRFLOW_INTERVAL: 1, P.AIRFLOW_24H: 2, P.AIR_QUALITY_SETPOINT: (150).to_bytes(2, "little"),
        P.AIR_QUALITY: (87).to_bytes(2, "little"), P.TEMPERATURE_HIGH: 0,
        P.TEMPERATURE_CONTROL: 0, P.TEMPERATURE_SETPOINT: 26, P.AIRFLOW_TEMPERATURE: 3,
    }
    return {k: v if isinstance(v, bytes) else bytes([v]) for k, v in r.items()}


class FakeFan(asyncio.DatagramProtocol):
    def __init__(self, *, silent_params: set[int] | None = None) -> None:
        self.registers = default_registers()
        # Requests that include any of these get no answer at all (like the
        # 0x0083 problem seen on real Bodø firmware).
        self.silent_params = silent_params or set()
        self.writes: list[dict[int, bytes]] = []
        self.transport: asyncio.DatagramTransport | None = None
        self.requests = 0

    def connection_made(self, transport) -> None:  # type: ignore[override]
        self.transport = transport

    def datagram_received(self, raw: bytes, addr) -> None:  # type: ignore[override]
        self.requests += 1
        try:
            pkt = protocol.parse_packet(raw)
        except protocol.FlexitProtocolError:
            return
        if pkt.device_id != DEVICE_ID or pkt.pin != PIN:
            return
        reads, writes = self._decode(pkt.func, pkt.data)
        touched = set(reads) | set(writes)
        if touched & self.silent_params:
            return
        if writes:
            self.writes.append(writes)
            for k, v in writes.items():
                if k in self.registers:
                    self.registers[k] = v
        if pkt.func == protocol.FUNC_WRITE:
            return
        answer = bytearray()
        page = 0
        for param in sorted(dict.fromkeys(reads + list(writes))):
            hi, lo = param >> 8, param & 0xFF
            if hi != page:
                answer += bytes([0xFF, hi])
                page = hi
            value = self.registers.get(param)
            if value is None:
                answer += bytes([0xFD, lo])
            elif len(value) == 1:
                answer += bytes([lo]) + value
            else:
                answer += bytes([0xFE, len(value), lo]) + value
        reply = protocol.build_packet(DEVICE_ID, PIN, protocol.FUNC_RESPONSE, bytes(answer))
        assert self.transport is not None
        self.transport.sendto(reply, addr)

    @staticmethod
    def _decode(func: int, data: bytes) -> tuple[list[int], dict[int, bytes]]:
        reads: list[int] = []
        writes: dict[int, bytes] = {}
        page = 0
        pos = 0
        size = 1
        while pos < len(data):
            b = data[pos]
            if b == 0xFF:
                page = data[pos + 1]; pos += 2; continue
            if b == 0xFC:
                func = data[pos + 1]; pos += 2; continue
            if b == 0xFE:
                size = data[pos + 1]; pos += 2; continue
            param = (page << 8) | b
            if func == protocol.FUNC_READ:
                reads.append(param); pos += 1
            else:
                writes[param] = bytes(data[pos + 1 : pos + 1 + size]); pos += 1 + size
            size = 1
        return reads, writes


async def start_fake_fan(**kwargs) -> tuple[FakeFan, asyncio.DatagramTransport, int]:
    loop = asyncio.get_running_loop()
    transport, fan = await loop.create_datagram_endpoint(
        lambda: FakeFan(**kwargs), local_addr=("127.0.0.1", 0)
    )
    port = transport.get_extra_info("sockname")[1]
    return fan, transport, port
