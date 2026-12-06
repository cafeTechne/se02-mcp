"""Raw MIDI access to the SE-02 over USB (class compliant on Linux: `amidi -l` shows "SE-02 MIDI 1").

The port is found by name in /proc/asound; reads and writes go to /dev/snd/midiC<card>D<dev>. Sends bank select /
program change and Roland RQ1 (read) / DT1 (write) SysEx for model ID 00 00 00 44.
"""
from __future__ import annotations

import os
import re
import select
import time
from pathlib import Path
from typing import Optional


class PortNotFound(RuntimeError):
    pass


def find_port(name: str = "SE-02") -> str:
    """'/dev/snd/midiC4D0' for the first rawmidi device whose card name contains `name`."""
    for card in sorted(Path("/proc/asound").glob("card[0-9]*")):
        ident = (card / "id").read_text().strip() if (card / "id").exists() else ""
        longname = Path(card, "midi0").read_text() if (card / "midi0").exists() else ""
        if name.replace("-", "").upper() in (ident + longname).replace("-", "").upper():
            n = re.sub(r"\D", "", card.name)
            dev = Path(f"/dev/snd/midiC{n}D0")
            if dev.exists():
                return str(dev)
    raise PortNotFound(f"no MIDI port for {name!r}: is the SE-02 on USB?")


def parse(data: bytes) -> list[bytes]:
    """Split a raw MIDI stream into messages (running status, SysEx, real-time bytes)."""
    out, cur, status = [], bytearray(), None
    sizes = {0x80: 3, 0x90: 3, 0xA0: 3, 0xB0: 3, 0xC0: 2, 0xD0: 2, 0xE0: 3}
    for b in data:
        if b >= 0xF8:  # real-time: a message of its own, even inside another
            out.append(bytes([b]))
            continue
        if b == 0xF0:
            cur, status = bytearray([b]), 0xF0
            continue
        if status == 0xF0:
            cur.append(b)
            if b == 0xF7:
                out.append(bytes(cur))
                cur, status = bytearray(), None
            continue
        if b & 0x80:
            status, cur = b, bytearray([b])
        elif status is not None:
            if not cur:
                cur = bytearray([status])
            cur.append(b)
        if status is not None and status < 0xF0 and len(cur) == sizes.get(status & 0xF0, 3):
            out.append(bytes(cur))
            cur = bytearray()
    return out


class Port:
    def __init__(self, path: Optional[str] = None):
        self.path = path or find_port()

    def send(self, msg: bytes) -> None:
        fd = os.open(self.path, os.O_WRONLY)
        try:
            os.write(fd, msg)
        finally:
            os.close(fd)

    def listen(self, seconds: float) -> bytes:
        fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)
        buf = bytearray()
        try:
            end = time.time() + seconds
            while time.time() < end:
                r, _, _ = select.select([fd], [], [], max(0.0, end - time.time()))
                if r:
                    buf += os.read(fd, 4096)
        finally:
            os.close(fd)
        return bytes(buf)


# --- Roland SysEx (RQ1 read / DT1 write), model ID 00 00 00 44; see memory.py for the map -------------------------
MODEL = [0x00, 0x00, 0x00, 0x44]


def _size4(n: int) -> list[int]:
    return [(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F]


def _addr(area: int, offset: int, sub: int = 0) -> list[int]:
    return [area, sub, (offset >> 7) & 0x7F, offset & 0x7F]


def rq1(addr: list[int], size: int) -> bytes:
    body = addr + _size4(size)
    return bytes([0xF0, 0x41, 0x10, *MODEL, 0x11, *body, (128 - sum(body) % 128) % 128, 0xF7])


def dt1(addr: list[int], data: list[int]) -> bytes:
    body = addr + list(data)
    return bytes([0xF0, 0x41, 0x10, *MODEL, 0x12, *body, (128 - sum(body) % 128) % 128, 0xF7])


def read_area(area: int, size: int, port: Optional["Port"] = None, timeout: float = 1.0) -> bytes:
    """One RQ1 of a whole temporary area; returns the DT1 payload."""
    return read_area_at([area, 0, 0, 0], size, port, timeout)


def read_area_at(addr: list[int], size: int, port: Optional["Port"] = None, timeout: float = 1.0) -> bytes:
    """One RQ1 at a 4-byte address; returns the DT1 payload."""
    p = port or Port()
    area = addr[0]
    fd = os.open(p.path, os.O_RDWR | os.O_NONBLOCK)
    buf = bytearray()
    try:
        os.write(fd, rq1(addr, size))
        end = time.time() + timeout
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], max(0.0, end - time.time()))
            if r:
                buf += os.read(fd, 8192)
            for m in parse(bytes(buf)):
                if m[0] == 0xF0 and len(m) > 13 and m[7] == 0x12 and list(m[8:12]) == addr:
                    return m[12:-2]
    finally:
        os.close(fd)
    raise TimeoutError(f"no reply for area {area:02x}")


def write(area: int, offset: int, data: list[int], port: Optional["Port"] = None, sub: int = 0) -> bytes:
    """DT1 at area / sub / offset (sub = the stored memory's 0-based number for areas 06, 11, 21)."""
    msg = dt1(_addr(area, offset, sub), data)
    (port or Port()).send(msg)
    time.sleep(0.02)
    return msg
