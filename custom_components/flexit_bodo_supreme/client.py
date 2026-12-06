"""Async UDP client for the fan. No Home Assistant imports, so it can be tested alone."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping

from . import protocol
from .const import DEFAULT_PORT, UDP_RETRIES, UDP_TIMEOUT

_LOGGER = logging.getLogger(__name__)

# One request per poll (the whole status fits well under the 256 byte packet
# limit), so the fan sees no more traffic than with v0.1.0. If a firmware does
# not answer a request, it is split up and the culprit skipped from then on.
CHUNK_SIZE = 40


class FlexitConnectionError(Exception):
    """The fan did not answer (or answered garbage)."""


class _OneReply(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.reply: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()

    def datagram_received(self, data: bytes, addr) -> None:  # type: ignore[override]
        if not self.reply.done():
            self.reply.set_result(data)

    def error_received(self, exc: Exception) -> None:  # type: ignore[override]
        if not self.reply.done():
            self.reply.set_exception(exc)


class FlexitClient:
    """Talks to one fan. All requests are serialised by a lock (one at a time)."""

    def __init__(
        self,
        host: str,
        device_id: str,
        pin: str,
        port: int = DEFAULT_PORT,
        timeout: float = UDP_TIMEOUT,
        retries: int = UDP_RETRIES,
    ) -> None:
        self.host = host
        self.port = port
        self.device_id = device_id
        self.pin = pin
        self.timeout = timeout
        self.retries = retries
        self._lock = asyncio.Lock()
        self.skipped: set[int] = set()

    async def _exchange(self, packet: bytes) -> protocol.Response:
        loop = asyncio.get_running_loop()
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            transport = None
            try:
                transport, proto = await loop.create_datagram_endpoint(
                    _OneReply, remote_addr=(self.host, self.port)
                )
                transport.sendto(packet)
                raw = await asyncio.wait_for(proto.reply, timeout=self.timeout)
                reply = protocol.parse_packet(raw)
                if reply.func != protocol.FUNC_RESPONSE:
                    raise protocol.FlexitProtocolError(f"unexpected function {reply.func:#04x}")
                return protocol.decode_response(reply.data)
            except (asyncio.TimeoutError, OSError, protocol.FlexitProtocolError) as err:
                last = err
                _LOGGER.debug("Attempt %d to %s failed: %s", attempt + 1, self.host, err)
            finally:
                if transport is not None:
                    transport.close()
        raise FlexitConnectionError(f"no valid answer from {self.host}:{self.port}: {last!r}")

    async def _read_chunk(self, params: list[int]) -> protocol.Response:
        packet = protocol.build_packet(
            self.device_id, self.pin, protocol.FUNC_READ, protocol.encode_read(params)
        )
        return await self._exchange(packet)

    async def read(self, params: Iterable[int]) -> dict[int, bytes]:
        """Read parameters. Raises FlexitConnectionError if the fan is unreachable."""
        wanted = [p for p in dict.fromkeys(params) if p not in self.skipped]
        values: dict[int, bytes] = {}
        async with self._lock:
            for start in range(0, len(wanted), CHUNK_SIZE):
                chunk = wanted[start : start + CHUNK_SIZE]
                try:
                    resp = await self._read_chunk(chunk)
                except FlexitConnectionError:
                    if start == 0:
                        # The fan may simply be offline: check with a parameter
                        # every unit has before blaming the chunk. Raises if offline.
                        await self._read_chunk([protocol.P.HUMIDITY])
                    values.update(await self._probe_individually(chunk))
                    continue
                values.update(resp.values)
                self.skipped.update(resp.unsupported)
        return values

    async def _probe_individually(self, chunk: list[int]) -> dict[int, bytes]:
        values: dict[int, bytes] = {}
        for param in chunk:
            try:
                resp = await self._read_chunk([param])
            except FlexitConnectionError:
                _LOGGER.warning("Fan does not answer parameter %#06x, skipping it", param)
                self.skipped.add(param)
                continue
            values.update(resp.values)
            self.skipped.update(resp.unsupported)
        return values

    async def write(self, values: Mapping[int, int | bytes]) -> dict[int, bytes]:
        """Write parameters and return what the fan reports back."""
        packet = protocol.build_packet(
            self.device_id, self.pin, protocol.FUNC_WRITE_READ, protocol.encode_write(values)
        )
        async with self._lock:
            resp = await self._exchange(packet)
        return resp.values
