"""Watch the SE-02's memory while the user moves one control at a time.

Polls the temporary areas by RQ1 (00 system?, 02, 05 patch?, 10 pattern?, 20 song?) and prints every byte that
changes, with the CCs the SE-02 sent in the same moment (knobs name themselves when CC Out includes USB). Read-only:
only RQ1 requests are sent. Log: one JSON line per event, for mapping afterwards.

    python tools/watch.py --log watch.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import select
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from se02_mcp.transport import find_port, parse  # noqa: E402

MODEL = [0x00, 0x00, 0x00, 0x44]
AREAS = {0x00: 0x10, 0x02: 0x10, 0x05: 240, 0x10: 144, 0x20: 144}
CC_NAMES = {5: "GLIDE", 9: "GLIDE TYPE", 13: "WHL", 16: "XMOD O2FLT", 17: "XMOD O3TO", 18: "XMOD O3PW",
            19: "OSC RANGE 2", 20: "OSC WAVE 2", 21: "OSC SYNC", 22: "OSC RANGE 1", 24: "OSC WAVE 1",
            25: "OSC RANGE 3", 26: "OSC WAVE 3", 27: "OSC FINE 1", 28: "OSC FINE 2", 29: "OSC ENV 1", 30: "OSC KYBD",
            31: "OSC XMOD TO MW", 41: "MIX NOISE", 47: "FLT ATTACK 1", 48: "MIX OSC1", 49: "MIX OSC2",
            50: "MIX OSC3", 51: "MIX FEEDBACK", 52: "FLT DECAY 1", 53: "FLT SUSTAIN 1", 56: "FLT SUSTAIN 2",
            57: "FLT KEY TRACK 1/3", 58: "FLT KEY TRACK 2/3", 59: "FLT CONTOUR", 60: "FLT MTRIG",
            61: "FLT NORM/INVERT", 62: "FLT REL", 63: "FLT GATE/LFO", 71: "FLT EMPHASIS", 73: "FLT ATTACK 2",
            74: "FLT CUTOFF", 75: "FLT DECAY 2", 80: "MOD SENS", 81: "DYNAMICS", 82: "DLY TIME", 83: "DLY REGEN",
            84: "AFT SENS 1", 85: "AFT SENS 2", 87: "BEND RANGE", 91: "DLY AMOUNT", 102: "LFO RATE", 103: "LFO OSC",
            104: "LFO WAVE", 105: "LFO FILTER", 106: "LFO MWHL OSC", 107: "LFO MWHL FLT", 108: "LFO MODE",
            109: "LFO SYNC", 112: "OCTAVE SHIFT", 113: "TRANSPOSE", 114: "TRANSPOSE SW", 115: "PATCH VOLUME"}


def rq1(addr: list[int], size: int) -> bytes:
    body = addr + [(size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F]
    return bytes([0xF0, 0x41, 0x10, *MODEL, 0x11, *body, (128 - sum(body) % 128) % 128, 0xF7])


class Unit:
    def __init__(self):
        self.fd = os.open(find_port(), os.O_RDWR | os.O_NONBLOCK)
        self.pending = bytearray()

    def pump(self, t: float) -> list[bytes]:
        end = time.time() + t
        while True:
            r, _, _ = select.select([self.fd], [], [], max(0.0, end - time.time()))
            if r:
                self.pending += os.read(self.fd, 8192)
            if time.time() >= end:
                break
        msgs, cut = [], 0
        # keep an unfinished SysEx for the next pump
        last_f0 = self.pending.rfind(0xF0)
        if last_f0 >= 0 and self.pending.find(0xF7, last_f0) < 0:
            cut = last_f0
            done, self.pending = bytes(self.pending[:cut]), bytearray(self.pending[cut:])
        else:
            done, self.pending = bytes(self.pending), bytearray()
        msgs = [m for m in parse(done) if m[0] not in (0xF8, 0xFE)]
        return msgs

    def snapshot(self, ccs: list) -> dict[int, bytes]:
        out = {}
        for a, size in AREAS.items():
            os.write(self.fd, rq1([a, 0, 0, 0], size))
            for _ in range(20):
                for m in self.pump(0.02):
                    if m[0] == 0xF0 and len(m) > 13 and m[7] == 0x12:
                        out[m[8]] = m[12:-2]
                    elif m[0] & 0xF0 == 0xB0:
                        ccs.append(m)
                if a in out:
                    break
        return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default="watch.jsonl")
    ap.add_argument("--seconds", type=float, default=3600)
    args = ap.parse_args()
    unit = Unit()
    ccs: list = []
    prev = unit.snapshot(ccs)
    ccs.clear()
    with open(args.log, "a") as log:
        log.write(json.dumps({"t": time.time(), "base": {f"{a:02x}": d.hex() for a, d in prev.items()}}) + "\n")
        print("watching: move one control at a time", flush=True)
        end = time.time() + args.seconds
        while time.time() < end:
            for m in unit.pump(0.05):
                if m[0] & 0xF0 == 0xB0:
                    ccs.append(m)
            cur = unit.snapshot(ccs)
            diffs = []
            for a, d in cur.items():
                p = prev.get(a)
                if p is None or len(p) != len(d):
                    continue
                diffs += [(f"{a:02x}", i, p[i], d[i]) for i in range(len(d)) if p[i] != d[i]]
            if diffs or ccs:
                cc_txt = sorted({f"CC{m[1]} {CC_NAMES.get(m[1], '?')}={m[2]}" for m in ccs[-3:]})
                ev = {"t": round(time.time(), 2), "diffs": diffs,
                      "ccs": [[m[0] & 0x0F, m[1], m[2]] for m in ccs]}
                log.write(json.dumps(ev) + "\n")
                log.flush()
                print(time.strftime("%H:%M:%S"), " ".join(f"{a}:{i:03d} {o}->{n}" for a, i, o, n in diffs[:12]),
                      "|", ", ".join(cc_txt), flush=True)
                ccs.clear()
            prev = {**prev, **cur}


if __name__ == "__main__":
    main()
