"""Blocking TCP client for the gecan RPC protocol (read-only)."""

from __future__ import annotations

import socket
from datetime import datetime
from types import TracebackType

from . import protocol as p
from .exceptions import AuthError, Eos7Error


class Gecan:
    """Read-only gecan client.

    Usage::

        with Gecan("192.0.2.24") as dev:   # connects + handshake + login
            raw = dev.get_para(23, 3, 0, 1)

    Only read RPCs are implemented on purpose: the controller drives real
    stove air dampers.
    """

    def __init__(self, host: str, port: int = p.DEFAULT_PORT, timeout: float = 8.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.version: str | None = None
        self.level: int | None = None
        self._sock: socket.socket | None = None

    # -- connection -----------------------------------------------------
    def connect(self) -> None:
        """Open the TCP connection."""
        self.close()
        self._sock = socket.create_connection((self.host, self.port), self.timeout)
        self._sock.settimeout(self.timeout)

    def close(self) -> None:
        """Close the connection (idempotent)."""
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self.level = None

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def __enter__(self) -> "Gecan":
        self.connect()
        try:
            self.handshake()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 tb: TracebackType | None) -> None:
        self.close()

    # -- low level ------------------------------------------------------
    def _recv_exact(self, n: int) -> bytes:
        assert self._sock is not None
        buf = bytearray()
        while len(buf) < n:
            chunk = self._sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("peer closed connection")
            buf += chunk
        return bytes(buf)

    def call(self, rpc: int, payload: bytes = b"") -> bytes:
        """Send one RPC and return the validated response payload."""
        if self._sock is None:
            raise Eos7Error("not connected")
        self._sock.sendall(p.encode_frame(rpc, payload))
        head = self._recv_exact(2)
        rest = self._recv_exact(head[1] + 1)
        return p.decode_frame(head + rest, expected_rpc=rpc)

    # -- session --------------------------------------------------------
    def get_version(self) -> str:
        """Return the server version string, e.g. ``libgecan-1.3``."""
        raw = self.call(p.RPC_VERSION)
        return raw.split(b"\x00", 1)[0].decode("ascii", errors="replace")

    def login(self, when: datetime | None = None) -> int:
        """Log in with the read-only key for the current UTC hour; return granted level."""
        key = p.make_key(p.READ_SECRET, when)
        self.level = p.u32(self.call(p.RPC_LOGIN, p.login_payload(key)))
        if self.level < 1:
            raise AuthError(f"login rejected (level {self.level})")
        return self.level

    def handshake(self) -> tuple[str, int]:
        """Check the server version and log in. Returns ``(version, level)``."""
        version = self.get_version()
        if not version.startswith(p.API_VERSION):
            raise AuthError(f"unexpected server version {version!r}")
        self.version = version
        return version, self.login()

    # -- reads ----------------------------------------------------------
    def net_online_mask(self) -> int:
        """Bitmask of CAN nodes currently online (bit n = node n)."""
        return p.u32(self.call(p.RPC_NET_ONLINE_MASK))

    def online_nodes(self) -> list[int]:
        """List of online node numbers."""
        mask = self.net_online_mask()
        return [n for n in range(32) if mask >> n & 1]

    def node_system_type(self, node: int) -> int:
        """System type of ``node`` (EOS 7 reports 20)."""
        return p.u32(self.call(p.RPC_NODE_SYSTEM_TYPE, bytes([node])))

    def get_para(self, node: int, module: int, instance: int, para: int) -> int:
        """Read the raw 32-bit value of parameter ``module.instance.para`` on ``node``."""
        return p.u32(self.call(p.RPC_GET_PARA, p.get_para_payload(node, module, instance, para)))
