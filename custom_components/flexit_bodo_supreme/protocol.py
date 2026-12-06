"""Local UDP protocol for the Flexit Bodø Supreme bathroom fan.

The Bodø Supreme is built on the same controller platform as the Blauberg
O2 Supreme (also sold as Duka S8 Wi-Fi and Vents Arc Smart). Blauberg
documents the protocol and the full parameter table in the O2 Supreme
manual, "Smart House" section. Everything here follows that document and is
consistent with the packets the Flexit Fans app sends, as captured by the
original ha-flexit-bodo-supreme integration (PolsaFH, MIT licence).

Packet layout::

    FD FD | 02 | 10 <16 byte device id> | <pin length> <pin> | FUNC | DATA | CHK lo hi

The checksum is the 16 bit sum of every byte from TYPE (0x02) through the
last DATA byte, little endian.

FUNC codes: 01 read, 02 write, 03 write and reply with status, 04 increment,
05 decrement, 06 reply from the fan.

Special bytes inside DATA:

* FF <hi>        the following parameter numbers use high byte <hi>
* FE <n> <lo>    the next value is n bytes long instead of 1
* FD <lo>        (reply only) the fan does not support this parameter
* FC <func>      switch function for the rest of the packet

Values are little endian. This module has no Home Assistant imports so it
can be tested on its own.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import time

DEVICE_ID_LENGTH = 16
PACKET_MAGIC = b"\xfd\xfd"
PROTOCOL_TYPE = 0x02

FUNC_READ = 0x01
FUNC_WRITE = 0x02
FUNC_WRITE_READ = 0x03
FUNC_INCREMENT = 0x04
FUNC_DECREMENT = 0x05
FUNC_RESPONSE = 0x06

_SPECIAL_FUNC = 0xFC
_SPECIAL_UNSUPPORTED = 0xFD
_SPECIAL_SIZE = 0xFE
_SPECIAL_PAGE = 0xFF


class FlexitProtocolError(Exception):
    """A packet could not be built or parsed."""


# --- Parameter numbers (Blauberg O2 Supreme table) -------------------------

class P:
    """Parameter numbers. The high byte is the 'page'."""

    POWER = 0x0001
    BOOST = 0x0006                       # 0 off, 1 on
    AFTERRUN_ACTIVE = 0x0007             # R: turn-off delay timer running
    BOOST_COUNTDOWN = 0x000B             # R: 3 bytes s, m, h
    HUMIDITY_CONTROL = 0x000F            # 0 off, 1 auto, 2 manual (uses 0x0019)
    HUMIDITY_SETPOINT = 0x0019           # 40-80 %RH
    TEMPERATURE = 0x0021                 # R: signed, /10 degC
    HUMIDITY = 0x0025                    # R: %RH
    FAN_RPM = 0x004B                     # R: 2 bytes
    AFTERRUN_MINUTES = 0x0066            # 0-60 min
    LOW_BATTERY = 0x0083                 # R (not polled: some Bodø firmware stops answering)
    CLOUD_ALLOWED = 0x0085               # 0 off, 1 on
    FIRMWARE = 0x0086                    # R: 6 bytes
    DEVICE_TYPE = 0x00B9                 # R: 2 bytes

    HUMIDITY_HIGH = 0x0304               # R: excess humidity
    MODE_24H = 0x030D
    LIGHT_TRIGGERED = 0x030E             # R
    MOTION_TRIGGERED = 0x030F            # R
    INTERVAL_RUNNING = 0x0310            # R
    SILENT_RUNNING = 0x0311              # R
    AIR_QUALITY_BAD = 0x0312             # R
    LIGHT_SENSOR = 0x0313
    MOTION_SENSOR = 0x0314
    AIR_QUALITY_CONTROL = 0x0315         # 0 off, 1 auto, 2 manual (uses 0x031F)
    INTERVAL_MODE = 0x0316
    SILENT_MODE = 0x0317
    SILENT_START = 0x0318                # 3 bytes s, m, h
    SILENT_END = 0x0319                  # 3 bytes s, m, h
    AIRFLOW_HUMIDITY = 0x031A            # 3/4/5 = 60/90/115 m3/h
    AIRFLOW_MOTION = 0x031B              # 2/3/4/5 = 40/60/90/115 m3/h
    AIRFLOW_AIR_QUALITY = 0x031C         # 3/4/5
    AIRFLOW_INTERVAL = 0x031D            # 1/2/3 = 20/40/60 m3/h
    AIRFLOW_24H = 0x031E                 # 1/2/3 = 20/40/60 m3/h
    AIR_QUALITY_SETPOINT = 0x031F        # 2 bytes, 50-500
    AIR_QUALITY = 0x0320                 # R: 2 bytes, 0-500 index
    TEMPERATURE_HIGH = 0x0323            # R
    TEMPERATURE_CONTROL = 0x0324         # 0 off, 1 on, 2 inverted
    TEMPERATURE_SETPOINT = 0x0325        # 18-36 degC
    AIRFLOW_TEMPERATURE = 0x032F         # 3/4/5


# Value sizes for writing. Anything not listed is one byte.
WRITE_SIZES: dict[int, int] = {
    P.AIR_QUALITY_SETPOINT: 2,
    P.SILENT_START: 3,
    P.SILENT_END: 3,
}

# Everything the integration reads on each poll.
STATUS_PARAMS: tuple[int, ...] = (
    P.POWER,
    P.BOOST,
    P.AFTERRUN_ACTIVE,
    P.BOOST_COUNTDOWN,
    P.HUMIDITY_CONTROL,
    P.HUMIDITY_SETPOINT,
    P.TEMPERATURE,
    P.HUMIDITY,
    P.FAN_RPM,
    P.AFTERRUN_MINUTES,
    P.CLOUD_ALLOWED,
    P.HUMIDITY_HIGH,
    P.MODE_24H,
    P.LIGHT_TRIGGERED,
    P.MOTION_TRIGGERED,
    P.INTERVAL_RUNNING,
    P.SILENT_RUNNING,
    P.AIR_QUALITY_BAD,
    P.LIGHT_SENSOR,
    P.MOTION_SENSOR,
    P.AIR_QUALITY_CONTROL,
    P.INTERVAL_MODE,
    P.SILENT_MODE,
    P.SILENT_START,
    P.SILENT_END,
    P.AIRFLOW_HUMIDITY,
    P.AIRFLOW_MOTION,
    P.AIRFLOW_AIR_QUALITY,
    P.AIRFLOW_INTERVAL,
    P.AIRFLOW_24H,
    P.AIR_QUALITY_SETPOINT,
    P.AIR_QUALITY,
    P.TEMPERATURE_HIGH,
    P.TEMPERATURE_CONTROL,
    P.TEMPERATURE_SETPOINT,
    P.AIRFLOW_TEMPERATURE,
)

# Read once at setup for the device registry.
INFO_PARAMS: tuple[int, ...] = (P.FIRMWARE, P.DEVICE_TYPE)


# --- Framing ---------------------------------------------------------------

def checksum(body_from_type: bytes) -> bytes:
    """Return the 2 byte checksum for the bytes from TYPE through DATA."""
    return (sum(body_from_type) & 0xFFFF).to_bytes(2, "little")


def _validate_credentials(device_id: str, pin: str) -> None:
    if len(device_id) != DEVICE_ID_LENGTH:
        raise FlexitProtocolError(f"device id must be {DEVICE_ID_LENGTH} characters")
    if not 0 < len(pin) <= 8:
        raise FlexitProtocolError("pin must be 1-8 characters")


def build_packet(device_id: str, pin: str, func: int, data: bytes) -> bytes:
    """Build a complete packet."""
    _validate_credentials(device_id, pin)
    body = (
        bytes([PROTOCOL_TYPE, DEVICE_ID_LENGTH])
        + device_id.encode("ascii")
        + bytes([len(pin)])
        + pin.encode("ascii")
        + bytes([func])
        + data
    )
    return PACKET_MAGIC + body + checksum(body)


@dataclass
class Packet:
    device_id: str
    pin: str
    func: int
    data: bytes


def parse_packet(raw: bytes) -> Packet:
    """Check the framing and checksum and split a packet into its parts."""
    if len(raw) < 8 or raw[:2] != PACKET_MAGIC:
        raise FlexitProtocolError("missing FD FD header")
    body, chk = raw[2:-2], raw[-2:]
    if checksum(body) != chk:
        raise FlexitProtocolError("checksum mismatch")
    if body[0] != PROTOCOL_TYPE:
        raise FlexitProtocolError(f"unknown protocol type {body[0]:#04x}")

    pos = 1
    id_len = body[pos]
    pos += 1
    device_id = body[pos : pos + id_len].decode("ascii", errors="replace")
    pos += id_len
    if pos >= len(body):
        raise FlexitProtocolError("truncated packet")
    pin_len = body[pos]
    pos += 1
    pin = body[pos : pos + pin_len].decode("ascii", errors="replace")
    pos += pin_len
    if pos >= len(body):
        raise FlexitProtocolError("packet has no function byte")
    return Packet(device_id, pin, body[pos], bytes(body[pos + 1 :]))


# --- DATA encoding ---------------------------------------------------------

def _page_switches(params: Iterable[int]):
    """Yield (prefix bytes, low byte) for each param, adding FF <hi> when the page changes."""
    page = 0
    for param in params:
        if not 0 <= param <= 0xFFFF:
            raise FlexitProtocolError(f"bad parameter number {param}")
        hi, lo = param >> 8, param & 0xFF
        prefix = b""
        if hi != page:
            prefix = bytes([_SPECIAL_PAGE, hi])
            page = hi
        yield prefix, lo


def encode_read(params: Iterable[int]) -> bytes:
    """DATA for reading the given parameters (sorted by page to keep it short)."""
    out = bytearray()
    for prefix, lo in _page_switches(sorted(params)):
        out += prefix
        out.append(lo)
    return bytes(out)


def encode_value(param: int, value: int | bytes) -> bytes:
    if isinstance(value, bytes):
        return value
    size = WRITE_SIZES.get(param, 1)
    try:
        return int(value).to_bytes(size, "little", signed=False)
    except OverflowError as err:
        raise FlexitProtocolError(f"value {value} does not fit parameter {param:#06x}") from err


def encode_write(values: Mapping[int, int | bytes]) -> bytes:
    """DATA for writing parameter values."""
    out = bytearray()
    ordered = sorted(values)
    for (prefix, lo), param in zip(_page_switches(ordered), ordered):
        raw = encode_value(param, values[param])
        out += prefix
        if len(raw) != 1:
            out += bytes([_SPECIAL_SIZE, len(raw)])
        out.append(lo)
        out += raw
    return bytes(out)


@dataclass
class Response:
    values: dict[int, bytes] = field(default_factory=dict)
    unsupported: set[int] = field(default_factory=set)


def decode_response(data: bytes) -> Response:
    """Decode the DATA of a reply (FUNC 06) into raw values per parameter."""
    result = Response()
    page = 0
    pos = 0
    n = len(data)
    try:
        while pos < n:
            byte = data[pos]
            if byte == _SPECIAL_PAGE:
                page = data[pos + 1]
                pos += 2
            elif byte == _SPECIAL_UNSUPPORTED:
                result.unsupported.add((page << 8) | data[pos + 1])
                pos += 2
            elif byte == _SPECIAL_FUNC:
                pos += 2
            elif byte == _SPECIAL_SIZE:
                size = data[pos + 1]
                param = (page << 8) | data[pos + 2]
                value = data[pos + 3 : pos + 3 + size]
                if len(value) != size:
                    raise IndexError
                result.values[param] = bytes(value)
                pos += 3 + size
            else:
                if pos + 1 >= n:
                    raise IndexError
                result.values[(page << 8) | byte] = bytes(data[pos + 1 : pos + 2])
                pos += 2
    except IndexError as err:
        raise FlexitProtocolError("truncated data in reply") from err
    return result


# --- Value helpers ---------------------------------------------------------

def as_uint(raw: bytes | None) -> int | None:
    return None if raw is None else int.from_bytes(raw, "little")


def as_int(raw: bytes | None) -> int | None:
    return None if raw is None else int.from_bytes(raw, "little", signed=True)


def as_bool(raw: bytes | None) -> bool | None:
    value = as_uint(raw)
    return None if value is None else value == 1


def as_temperature(raw: bytes | None) -> float | None:
    """Signed tenths of a degree. -32768 means no sensor, 32767 short circuit."""
    value = as_int(raw)
    if value is None or value in (-32768, 32767):
        return None
    return value / 10


def as_time(raw: bytes | None) -> time | None:
    """3 bytes: seconds, minutes, hours."""
    if raw is None or len(raw) != 3:
        return None
    s, m, h = raw
    if h > 23 or m > 59 or s > 59:
        return None
    return time(h, m, s)


def time_to_raw(value: time) -> bytes:
    return bytes([value.second, value.minute, value.hour])


def countdown_seconds(raw: bytes | None) -> int | None:
    if raw is None or len(raw) != 3:
        return None
    s, m, h = raw
    return h * 3600 + m * 60 + s


def firmware_string(raw: bytes | None) -> str | None:
    """Major, minor, day, month, year (2 bytes)."""
    if raw is None or len(raw) != 6:
        return None
    major, minor, day, month = raw[:4]
    year = int.from_bytes(raw[4:6], "little")
    return f"{major}.{minor} ({year:04d}-{month:02d}-{day:02d})"
