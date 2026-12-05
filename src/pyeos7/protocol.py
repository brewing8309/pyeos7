"""Pure, I/O-free helpers for the gecan wire protocol.

Frame layout (request and response)::

    [rpc_nr:1][len:1][payload:len][cksum:1]
    cksum = (rpc_nr + len + sum(payload)) & 0xFF
"""

from __future__ import annotations

import hashlib
import struct
from datetime import datetime, timezone

from .exceptions import ChecksumError, ProtocolError

API_VERSION = "libgecan-1"
DEFAULT_PORT = 5434

# Level-1 (read-only) secret. Write/service secrets are intentionally NOT part
# of this library.
READ_SECRET = "66hFy68V_read_L2KjkB3y"

RPC_VERSION = 0x00
RPC_LOGIN = 0x05
RPC_NET_ONLINE_MASK = 0x0F
RPC_NODE_SYSTEM_TYPE = 0x27
RPC_GET_PARA = 0x3B

MAX_PAYLOAD = 0xFF


def checksum(rpc: int, payload: bytes) -> int:
    """Return the frame checksum for ``rpc`` and ``payload``."""
    return (rpc + len(payload) + sum(payload)) & 0xFF


def encode_frame(rpc: int, payload: bytes = b"") -> bytes:
    """Build a complete request frame."""
    if not 0 <= rpc <= 0xFF:
        raise ValueError(f"rpc out of range: {rpc}")
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"payload too long: {len(payload)}")
    return bytes([rpc, len(payload)]) + payload + bytes([checksum(rpc, payload)])


def decode_frame(frame: bytes, expected_rpc: int | None = None) -> bytes:
    """Validate a complete frame and return its payload."""
    if len(frame) < 3:
        raise ProtocolError(f"frame too short: {len(frame)} bytes")
    rpc, length = frame[0], frame[1]
    if len(frame) != length + 3:
        raise ProtocolError(f"length mismatch: header {length}, got {len(frame) - 3}")
    payload, ck = frame[2 : 2 + length], frame[2 + length]
    if checksum(rpc, payload) != ck:
        raise ChecksumError(f"bad checksum {ck:#04x} for rpc {rpc:#04x}")
    if expected_rpc is not None and rpc != expected_rpc:
        raise ProtocolError(f"rpc mismatch: got {rpc:#04x}, expected {expected_rpc:#04x}")
    return payload


def make_key(secret: str = READ_SECRET, when: datetime | None = None) -> str:
    """Return the hourly login key (hex SHA-1) for ``secret`` at ``when`` (UTC).

    Naive datetimes are interpreted as UTC; aware ones are converted to UTC.
    """
    if when is None:
        when = datetime.now(timezone.utc)
    elif when.tzinfo is not None:
        when = when.astimezone(timezone.utc)
    s = f"{API_VERSION}_{secret}_{when.year:04d}_{when.month:02d}_{when.day:02d}_{when.hour:02d}"
    return hashlib.sha1(s.encode("ascii")).hexdigest()


def login_payload(key: str) -> bytes:
    """Login RPC payload: ASCII hex key plus NUL terminator."""
    return key.encode("ascii") + b"\x00"


def get_para_payload(node: int, module: int, instance: int, para: int) -> bytes:
    """Payload for RPC_GET_PARA."""
    for name, val, hi in (("node", node, 0xFF), ("module", module, 0xFF),
                          ("instance", instance, 0xFF), ("para", para, 0xFFFF)):
        if not 0 <= val <= hi:
            raise ValueError(f"{name} out of range: {val}")
    return bytes([node, module, instance, (para >> 8) & 0xFF, para & 0xFF])


def u32(payload: bytes) -> int:
    """Decode a 4-byte big-endian unsigned integer."""
    if len(payload) != 4:
        raise ProtocolError(f"expected 4-byte value, got {len(payload)} bytes")
    return struct.unpack(">I", payload)[0]


def s16(raw: int) -> int:
    """Interpret the low 16 bits of ``raw`` as a signed integer."""
    v = raw & 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v
