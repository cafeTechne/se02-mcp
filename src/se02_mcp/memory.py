"""The SE-02's memory map, mapped on hardware (tools/watch.py: each control moved once while the buffers were polled).

Roland RQ1 / DT1, model ID 00 00 00 44. Temporary (edit buffer) areas, read and written live; nothing here is saved
until it is written to a stored number (06 / 11 / 21 below) or saved on the panel:

- 05 00 00 00, 240 bytes: the current PATCH. Values are nibble pairs (hi, lo) = 0-255; switches use the low nibble
  of their pair. The name is 16 ASCII bytes at 208.
- 10 00 00 00, 144 bytes: the current PATTERN. A 16-byte header, then 16 steps x 8 plain 7-bit bytes.
- 20 00 00 00, 144 bytes: the current SONG. A 16-byte header, then 16 parts x 8 bytes (PART below).
- 00, 16 bytes: SYSTEM (see SYSTEM below); 02, 16 bytes: not mapped (no system setup page changed it). Stored memories answer at 06 nn (patches), 11 nn
  (patterns), 21 nn (songs).
"""
from __future__ import annotations

PATCH, PATTERN, SONG = 0x05, 0x10, 0x20
SIZES = {0x00: 16, 0x02: 16, PATCH: 240, PATTERN: 144, SONG: 144}

# name: (offset of the nibble pair, CC number or None). Range 0-255 unless a switch (then small enums).
PATCH_PARAMS: dict[str, tuple[int, int | None]] = {
    "bend_range": (0, 87), "mod_wheel_depth": (2, 80), "aftertouch_osc_lfo": (4, 84), "aftertouch_cutoff": (6, 85),
    "contour_depth": (8, 81), "patch_volume": (10, 115), "pwm_lfo_rate": (12, 116), "pwm_lfo_depth": (14, 117),
    "octave_shift": (34, 112), "transpose": (36, 113), "transpose_sw": (38, 114),
    "glide": (40, 5), "glide_type": (42, 9), "wheel_mix": (44, 13),
    "osc1_range": (50, 22), "osc2_range": (52, 19), "osc3_range": (54, 25),
    "osc2_tune": (58, 27), "osc3_tune": (60, 28),  # Roland's chart: "OSC FINE 1 / 2"
    "osc1_wave": (62, 24), "osc2_wave": (64, 20), "osc3_wave": (66, 26), "osc_sync": (68, 21),
    "osc2_filter_env": (70, 29), "osc3_kybd": (72, 30), "xmod_to_mod_wheel": (74, 31),
    "xmod_o2_filter": (80, 16), "xmod_o3_to": (82, 17), "xmod_o3_pw": (84, 18),
    "mix_osc1": (90, 48), "mix_osc2": (92, 49), "mix_osc3": (94, 50), "mix_feedback": (96, 51), "mix_noise": (98, 41),
    "cutoff": (110, 74), "filter_attack": (112, 47), "amp_attack": (114, 73), "emphasis": (116, 71),
    "filter_decay": (118, 52), "amp_decay": (120, 75), "key_track_1_3": (122, 57), "key_track_2_3": (124, 58),
    "filter_sustain": (126, 53), "amp_sustain": (128, 56), "contour": (130, 59), "multi_trigger": (132, 60),
    "filter_norm_invert": (134, 61), "release": (136, 62), "gate_lfo": (138, 63),
    "lfo_rate": (150, 102), "lfo_osc": (152, 103), "lfo_wave": (154, 104), "lfo_filter": (156, 105),
    "lfo_mwhl_osc": (158, 106), "lfo_mwhl_filter": (160, 107), "lfo_mode": (162, 108), "lfo_sync": (164, 109),
    "delay_time": (170, 82), "delay_regen": (172, 83), "delay_amount": (174, 91),
}
NAME_OFFSET, NAME_LEN = 208, 16

# Switch positions: the stored value is the list index. Watched while each switch was moved and the panel read
# (unlabelled on/off switches: the CC they send, 0 off / 127 on). Waveform names follow the manual's order, which the
# panel symbols match; OSC 3's second position is the reverse saw (panel: diagonal up, then straight down).
_OFF_ON = ["off", "on"]
_RANGE = ["LO", "32'", "16'", "8'", "4'", "2'"]
_WAVE = ["triangle", "tri_saw", "saw", "pulse1", "pulse2", "pulse3"]
SWITCH_LABELS: dict[str, list[str]] = {
    "transpose_sw": _OFF_ON, "glide_type": ["OFF", "EXP", "LIN"],
    "osc1_range": _RANGE, "osc2_range": _RANGE, "osc3_range": _RANGE,
    "osc1_wave": _WAVE, "osc2_wave": _WAVE, "osc3_wave": ["triangle", "reverse_saw", *_WAVE[2:]],
    "osc_sync": _OFF_ON, "osc3_kybd": _OFF_ON, "xmod_to_mod_wheel": ["C", "B", "A"],
    "key_track_1_3": _OFF_ON, "key_track_2_3": _OFF_ON, "multi_trigger": _OFF_ON,
    "filter_norm_invert": ["INVERT", "NORM"], "release": ["OFF", "1,2", "2"], "gate_lfo": ["GATE", "LFO"],
    "lfo_wave": ["S&H", "sine", "triangle", "saw", "reverse_saw", "square1", "square2", "square3", "random"],
    "lfo_mwhl_osc": ["OFF", "H", "F"], "lfo_mwhl_filter": ["OFF", "H", "F"],
    "lfo_mode": ["FREE", "KEY", "1X"], "lfo_sync": ["off", "L", "D", "LD"],
}

# Pattern header (plain bytes). tempo: 3 nibbles at 0-2 = BPM x 10. shuffle stored +50.
PATTERN_HEADER = {"patch_bank": 3, "patch_number": 4, "scale": 5, "first_step": 7, "last_step": 8, "direction": 9,
                  "shuffle": 10, "destination": 11, "sync": 12, "key_trigger": 13}
SCALES = ["1/16", "1/8", "1/4", "1/16T", "1/8T", "1/4T"]
SYNC = ["Int", "MIDI", "USB", "Trigger"]
STEP_BASE, STEP_SIZE = 16, 8
# Per step: on, note, gate, glide, then one stored knob value (PRM): prm_on, prm_param, value as a nibble pair.
STEP = {"on": 0, "note": 1, "gate": 2, "glide": 3, "prm_on": 4, "prm_param": 5, "prm_value": 6}
# Gate byte 0-99 = 1-100 % on the display (the knob's floor is 10); 100 = tie (v1.10). Read on the display 2026-12-05.
TIE = 100
# Pattern / song header values, read on the display 2026-12-05 (direction: lit PERFORM button [9]-[12]).
DIRECTIONS = ["forward", "backward", "pingpong", "random"]
DESTINATIONS = ["internal", "external", "both"]   # display Int / Ext / bot
KEY_TRIGGERS = ["off", "on", "transpose"]         # display OFF / On / trn


def gate_byte(gate) -> int:
    """'tie' or 1-100 (%) -> the stored byte."""
    if str(gate).lower() == "tie":
        return TIE
    return max(1, min(100, int(gate))) - 1


def gate_value(b: int):
    return "tie" if b >= TIE else b + 1


def _label(names: list, i: int):
    return names[i] if i < len(names) else i


def prm_param_id(name: str) -> int:
    """The PRM parameter number of a patch knob: (offset - 60) / 2 (cutoff 25, emphasis 28: seen on the unit)."""
    off, _ = PATCH_PARAMS[name]
    if off < 60:
        raise ValueError(f"{name} cannot be stored on a step")
    return (off - 60) // 2

# Song header: tempo 3 nibbles at 0-2 (BPM x 10), then destination, sync, key trigger, loop.
SONG_HEADER = {"destination": 3, "sync": 4, "key_trigger": 5, "loop": 6}
# Song part (8 bytes from 16 + 8 * part): pattern number as a nibble pair (as displayed, 1-128), patch bank, patch
# number - 1, repetitions - 1 (confirmed on the display 2026-12-05). A part with pattern 0 = unused (a cleared song).
PART = {"pattern": 0, "bank": 2, "patch": 3, "repeats": 4}
# Patch bank in songs and patterns: D (v1.10) comes after USER (set on the panel and read back 2026-12-05); 0 assumed
# manual. Over MIDI, bank select CC0 is 0-4 = A, B, C, USER, D (4 showed bank D, 2026-12-05).
BANKS = ["MANUAL?", "A", "B", "C", "USER", "D"]
MIDI_BANKS = ["A", "B", "C", "USER", "D"]

# What the unit's own clear (v1.10: COMP + PLAY / NOTE + GATE / EDIT + PTN, then [9]) leaves, read 2026-12-05. The
# patch (cleared on user patch 128) has an empty name, unlike the factory "----------------" blanks.
CLEARED_PATCH = bytes([0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 7, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 0, 12, 0, 0, 2, 5, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 0, 3, 0, 3, 0, 0, 8, 0, 8, 0, 0, 2, 0, 2, 0, 2, 0, 1, 8, 0, 0, 1, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 15, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 15, 15, 0, 0, 0, 0, 0, 0, 15, 15, 15, 15, 0, 1, 0, 0, 15, 15, 15, 15, 8, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 8, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
CLEARED_PATTERN = bytes([3, 7, 0, 1, 0, 0, 15, 0, 15, 0, 50, 0, 0, 0, 0, 0] + [0, 60, 49, 0, 0, 0, 0, 0] * 16)
CLEARED_SONG = bytes([3, 7, 0] + [0] * 13 + [0, 0, 5, 0, 0, 0, 0, 0] * 16)


def decode_patch(b: bytes) -> dict:
    out: dict = {"name": b[NAME_OFFSET:NAME_OFFSET + NAME_LEN].split(b"\0")[0].decode("ascii", "replace")}
    for name, (off, _) in PATCH_PARAMS.items():
        v = b[off] * 16 + b[off + 1]
        out[name] = _label(SWITCH_LABELS[name], v) if name in SWITCH_LABELS else v
    return out


def encode_patch_value(name: str, value) -> tuple[int, list[int]]:
    """(offset, data) to write one patch parameter; switches also take their label (e.g. "8'", "saw", "LIN")."""
    off, _ = PATCH_PARAMS[name]
    if isinstance(value, str) and name in SWITCH_LABELS:
        low = [s.lower() for s in SWITCH_LABELS[name]]
        if value.lower() not in low:
            raise ValueError(f"{name}: {value!r} not in {SWITCH_LABELS[name]}")
        value = low.index(value.lower())
    if not 0 <= value <= 255:
        raise ValueError(f"{name}: {value} outside 0-255")
    return off, [value >> 4, value & 0x0F]


def tempo(b: bytes) -> float:
    return (b[0] * 256 + b[1] * 16 + b[2]) / 10


def tempo_bytes(bpm: float) -> list[int]:
    if not 40 <= bpm <= 300:
        raise ValueError("tempo 40-300")
    v = round(bpm * 10)
    return [v >> 8, (v >> 4) & 0x0F, v & 0x0F]


def decode_pattern(b: bytes) -> dict:
    h = {k: b[i] for k, i in PATTERN_HEADER.items()}
    h["tempo"] = tempo(b)
    h["shuffle"] -= 50
    h["scale"] = SCALES[h["scale"]] if h["scale"] < len(SCALES) else h["scale"]
    h["sync"] = SYNC[h["sync"]] if h["sync"] < len(SYNC) else h["sync"]
    h["patch_bank"] = _label(BANKS, h["patch_bank"])
    h["direction"] = _label(DIRECTIONS, h["direction"])
    h["destination"] = _label(DESTINATIONS, h["destination"])
    h["key_trigger"] = _label(KEY_TRIGGERS, h["key_trigger"])
    h["patch_number"] += 1
    h["first_step"] += 1
    h["last_step"] += 1
    steps = []
    for s in range(16):
        base = STEP_BASE + s * STEP_SIZE
        st = {"step": s + 1, "on": bool(b[base]), "note": b[base + 1], "gate": gate_value(b[base + 2]),
              "glide": bool(b[base + 3])}
        if b[base + 4]:
            st["prm"] = {"param": b[base + 5], "value": b[base + 6] * 16 + b[base + 7]}
        steps.append(st)
    return {"header": h, "steps": steps}


def decode_song(b: bytes) -> dict:
    h = {k: b[i] for k, i in SONG_HEADER.items()}
    h["tempo"] = tempo(b)
    h["sync"] = SYNC[h["sync"]] if h["sync"] < len(SYNC) else h["sync"]
    h["destination"] = _label(DESTINATIONS, h["destination"])
    h["key_trigger"] = _label(KEY_TRIGGERS, h["key_trigger"])
    parts = []
    for p in range(16):
        x = b[16 + p * 8:24 + p * 8]
        pat = x[0] * 16 + x[1]
        if pat:
            parts.append({"part": p + 1, "pattern": pat, "bank": _label(BANKS, x[2]), "patch": x[3] + 1, "repeats": x[4] + 1})
    return {"header": h, "parts": parts}


# System setup (area 00; read / written over USB only outside the system setup screen, which doesn't answer RQ1).
# Mapped 2026-12-05 by changing values on the unit and by writing probes and reading them back on the display.
SYSTEM = {"midi_ch": 0,          # 1-16, 17 = ONn (all channels: a PC on channel 9 was obeyed, 2026-12-05); 0 OFF assumed
          "cc_out": 1,           # 0 OFF, 1 USB, 2 MIDI, 3 USB + MIDI
          "pc_out": 2,           # same values
          "midi_thru": 3, "chain": 4,
          "saver": 5,            # 0 OFF, 1 / 3 / 10 min (one probe reading disagreed; low stakes)
          "midi_key_trigger": 6,
          "auto_off": 7,         # 0 OFF, 1 = 30 min, 2 = 240 min
          "sync": 8}             # 0 P-S (pattern / song setting), 1 Int, then MIDI / USB / Trigger (assumed order)
CV_FINE_TUNE, CV_KEY_FOLLOW = 10, 12  # nibble pairs 0-255
