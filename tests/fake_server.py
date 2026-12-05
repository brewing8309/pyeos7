"""Minimal in-process gecan server for client tests."""

from __future__ import annotations

import socket
import struct
import threading

from pyeos7 import protocol as p


class FakeGecan:
    def __init__(self, values: dict[tuple[int, int, int, int], int] | None = None,
                 version: bytes = b"libgecan-1.3\x00", level: int = 1,
                 corrupt: bool = False) -> None:
        self.values = values or {}
        self.version = version
        self.level = level
        self.corrupt = corrupt
        self.received: list[tuple[int, bytes]] = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _recv(self, c: socket.socket, n: int) -> bytes:
        b = b""
        while len(b) < n:
            d = c.recv(n - len(b))
            if not d:
                raise ConnectionError
            b += d
        return b

    def _reply(self, rpc: int, payload: bytes) -> bytes:
        if rpc == p.RPC_VERSION:
            return self.version
        if rpc == p.RPC_LOGIN:
            return struct.pack(">I", self.level)
        if rpc == p.RPC_NET_ONLINE_MASK:
            return struct.pack(">I", 1 << 23)
        if rpc == p.RPC_NODE_SYSTEM_TYPE:
            return struct.pack(">I", 20)
        if rpc == p.RPC_GET_PARA:
            node, mod, inst, hi, lo = payload
            return struct.pack(">I", self.values.get((node, mod, inst, hi << 8 | lo), 0))
        raise AssertionError(f"unexpected rpc {rpc}")

    def _serve(self) -> None:
        try:
            c, _ = self.sock.accept()
        except OSError:
            return
        with c:
            try:
                while True:
                    head = self._recv(c, 2)
                    rest = self._recv(c, head[1] + 1)
                    payload = p.decode_frame(head + rest)  # validates checksum
                    self.received.append((head[0], payload))
                    frame = bytearray(p.encode_frame(head[0], self._reply(head[0], payload)))
                    if self.corrupt:
                        frame[-1] ^= 0xFF
                    c.sendall(frame)
            except (ConnectionError, OSError):
                pass

    def close(self) -> None:
        self.sock.close()
