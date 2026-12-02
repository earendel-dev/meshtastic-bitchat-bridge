"""Bounded notification framing compatible with Bitchat's stream assembler.

Protocol reference: permissionlesstech/bitchat, NotificationStreamAssembler.swift.
Incomplete bytes are retained only through the supplied authenticated encryption.
"""
from __future__ import annotations

import time


class NotificationStream:
    MAX_BUFFER = 131072
    MAX_PAYLOAD = 65536
    STALE_SECONDS = 5.0

    def __init__(self, seal, unseal):
        """Initialize Notification Stream state and its owned resources."""
        self._seal = seal
        self._unseal = unseal
        self._pending = b''
        self._updated = 0.0

    def clear(self):
        """Discard retained BLE frame reassembly state for this lifecycle."""
        self._pending = b''
        self._updated = 0.0

    def feed(self, chunk: bytes) -> list[bytes]:
        """Append notification bytes and return complete frames within the decoder limits."""
        now = time.monotonic()
        if now - self._updated > self.STALE_SECONDS:
            self.clear()
        if len(chunk) > self.MAX_BUFFER:
            self.clear()
            return []
        pending = self._unseal(self._pending) if self._pending else b''
        if len(pending) + len(chunk) > self.MAX_BUFFER:
            self.clear()
            return []
        data = bytearray(pending)
        data.extend(chunk)
        frames = []
        start = 0
        try:
            while start < len(data):
                version = data[start]
                if version not in (1, 2):
                    start += 1
                    continue
                header = 14 if version == 1 else 16
                if len(data) - start < header + 8:
                    break
                flags = data[start + 11]
                length = int.from_bytes(data[start + 12:start + header], 'big')
                if length > self.MAX_PAYLOAD:
                    self.clear()
                    return []
                offset = header + 8 + (8 if flags & 1 else 0)
                if version == 2 and flags & 8:
                    if len(data) - start <= offset:
                        break
                    offset += 1 + data[start + offset] * 8
                frame_length = offset + length + (64 if flags & 2 else 0)
                if len(data) - start < frame_length:
                    break
                frames.append(bytes(data[start:start + frame_length]))
                start += frame_length
            remainder = bytes(data[start:])
            self._pending = self._seal(remainder) if remainder else b''
            self._updated = now
            return frames
        finally:
            data[:] = b'\0' * len(data)
