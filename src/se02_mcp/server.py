"""SE-02 MCP server: find the unit, listen to it, select patches, and read / edit the current patch, pattern and
song over SysEx (map: memory.py). number 0 edits what is loaded (heard at once); a stored number writes that memory
directly (saved immediately: back up first with tools/backup.py)."""
from __future__ import annotations

from fastmcp import FastMCP

mcp = FastMCP("se02-mcp")


def _port():
    from se02_mcp.transport import Port
    return Port()


@mcp.tool()
def se02_about() -> dict:
    """The SE-02 and how this server reaches it (USB MIDI port)."""
    from se02_mcp.transport import find_port
    return {"unit": "Roland Boutique SE-02 (Studio Electronics): 3-VCO monophonic analog synth, 16-step sequencer",
            "port": find_port(),
            "notes": "Stored numbers are written directly (no Write on the unit): back up first (tools/backup.py). "
                     "The SE-02's keys can feel sluggish while USB is connected: unplug USB to play."}


@mcp.tool()
def se02_listen(seconds: float = 5.0, include_clock: bool = False) -> dict:
    """Capture what the SE-02 sends over USB for `seconds` (turn a knob: its CC; save / dump: SysEx). Read-only."""
    from se02_mcp.transport import parse
    msgs = parse(_port().listen(seconds))
    if not include_clock:
        msgs = [m for m in msgs if m[0] not in (0xF8, 0xFE)]
    return {"count": len(msgs), "messages": [m.hex(" ") for m in msgs[:200]]}


@mcp.tool()
def se02_program_change(program: int, channel: int = 1, bank: str = "") -> dict:
    """Select a patch: program 1-128 on `channel`; bank "A" / "B" / "C" / "USER" / "D" sends bank select first
    (CC0 0-4; D needs firmware 1.10)."""
    from se02_mcp import memory as m
    ch = channel - 1
    out = b""
    if bank:
        out += bytes([0xB0 | ch, 0, m.MIDI_BANKS.index(bank.upper()), 0xB0 | ch, 32, 0])
    out += bytes([0xC0 | ch, program - 1])
    _port().send(out)
    return {"sent": out.hex(" ")}


STORED = {0x05: 0x06, 0x10: 0x11, 0x20: 0x21}  # edit-buffer area -> stored-memory area


def _where(area: int, number: int) -> tuple[int, int]:
    """(area, sub): number 0 = the edit buffer; 1-128 (songs 1-16) = that stored memory, written directly (persists
    through a power cycle, no Write on the unit)."""
    if not number:
        return area, 0
    limit = 16 if area == 0x20 else 128
    if not 1 <= number <= limit:
        raise ValueError(f"number 1-{limit}")
    return STORED[area], number - 1


def _read(area: int, number: int, port) -> bytes:
    from se02_mcp import memory as m
    from se02_mcp.transport import read_area_at
    a, sub = _where(area, number)
    return read_area_at([a, sub, 0, 0], m.SIZES[area], port)


@mcp.tool()
def se02_read(what: str = "patch", number: int = 0) -> dict:
    """Read and decode a `patch`, `pattern` (header + 16 steps) or `song` (header + parts), or `system`. number 0 =
    what is loaded now (edit buffer); 1-128 = a stored user patch / pattern (songs 1-16)."""
    from se02_mcp import memory as m
    from se02_mcp.transport import Port, read_area_at
    port = Port()
    if what == "system":
        raw = read_area_at([0x00, 0, 0, 0], 16, port)
        return {k: raw[i] for k, i in m.SYSTEM.items()}
    area = {"patch": m.PATCH, "pattern": m.PATTERN, "song": m.SONG}[what]
    raw = _read(area, number, port)
    return {"patch": m.decode_patch, "pattern": m.decode_pattern, "song": m.decode_song}[what](raw)


@mcp.tool()
def se02_set_patch(values: dict, number: int = 0, name: str = "") -> dict:
    """Set patch parameters, e.g. {"cutoff": 90, "emphasis": 140, "osc1_wave": "saw", "osc1_range": "8'"}; knobs
    0-255, switches by label (memory.SWITCH_LABELS) or index (names: the keys of se02_read("patch")). number 0 = the edit buffer (heard now); 1-128 = stored user patch, saved directly.
    name: up to 16 characters."""
    from se02_mcp import memory as m
    from se02_mcp.transport import Port, write
    port = Port()
    a, sub = _where(m.PATCH, number)
    for key, v in values.items():
        off, data = m.encode_patch_value(key, v if isinstance(v, str) and key in m.SWITCH_LABELS else int(v))
        write(a, off, data, port, sub)
    if name:
        write(a, m.NAME_OFFSET, list(name.encode("ascii", "replace")[:m.NAME_LEN].ljust(m.NAME_LEN, b" ")), port, sub)
    now = m.decode_patch(_read(m.PATCH, number, port))
    return {"name": now["name"], **{k: now[k] for k in values}}


@mcp.tool()
def se02_set_pattern(number: int = 0, tempo: float = 0, sync: str = "", scale: str = "", first_step: int = 0,
                     last_step: int = 0, direction: str = "", shuffle: int = -99, destination: str = "",
                     key_trigger: str = "", patch_bank: str = "", patch: int = 0,
                     steps: list[dict] | None = None) -> dict:
    """Edit a pattern. number 0 = the edit buffer; 1-128 = stored pattern, saved directly. tempo 40-300 BPM; sync
    Int / MIDI / USB / Trigger (MIDI = follow an external MIDI clock); scale 1/16, 1/8, 1/4, 1/16T, 1/8T, 1/4T; first_step /
    last_step 1-16; direction forward / backward / pingpong / random; shuffle -50..50; destination internal /
    external / both; key_trigger off / on / transpose; patch_bank A / B / C / USER / D with patch 1-128 = the sound
    saved with the pattern. steps: [{"step": 1-16, "note": 0-127, "gate": 1-100 (%) or "tie", "on": true,
    "glide": false, "prm": {"param": "cutoff", "value": 0-255}}] (prm: one knob value stored on the step;
    {"prm": null} clears)."""
    from se02_mcp import memory as m
    from se02_mcp.transport import Port, write
    port, H = Port(), m.PATTERN_HEADER
    a, sub = _where(m.PATTERN, number)
    if tempo:
        write(a, 0, m.tempo_bytes(tempo), port, sub)
    if sync:
        write(a, H["sync"], [m.SYNC.index(sync)], port, sub)
    if scale:
        write(a, H["scale"], [m.SCALES.index(scale)], port, sub)
    if first_step:
        write(a, H["first_step"], [max(1, min(16, first_step)) - 1], port, sub)
    if last_step:
        write(a, H["last_step"], [max(1, min(16, last_step)) - 1], port, sub)
    if direction:
        write(a, H["direction"], [m.DIRECTIONS.index(direction.lower())], port, sub)
    if shuffle != -99:
        write(a, H["shuffle"], [max(-50, min(50, shuffle)) + 50], port, sub)
    if destination:
        write(a, H["destination"], [m.DESTINATIONS.index(destination.lower())], port, sub)
    if key_trigger:
        write(a, H["key_trigger"], [m.KEY_TRIGGERS.index(key_trigger.lower())], port, sub)
    if patch_bank:
        write(a, H["patch_bank"], [m.BANKS.index(patch_bank.upper())], port, sub)
    if patch:
        write(a, H["patch_number"], [max(1, min(128, patch)) - 1], port, sub)
    for st in steps or []:
        base = m.STEP_BASE + (int(st["step"]) - 1) * m.STEP_SIZE
        if "note" in st:
            write(a, base + m.STEP["note"], [int(st["note"]) & 0x7F], port, sub)
        if "gate" in st:
            write(a, base + m.STEP["gate"], [m.gate_byte(st["gate"])], port, sub)
        if "on" in st:
            write(a, base + m.STEP["on"], [1 if st["on"] else 0], port, sub)
        if "glide" in st:
            write(a, base + m.STEP["glide"], [1 if st["glide"] else 0], port, sub)
        if "prm" in st:
            if st["prm"]:
                v = max(0, min(255, int(st["prm"]["value"])))
                write(a, base + m.STEP["prm_on"], [1, m.prm_param_id(st["prm"]["param"]), v >> 4, v & 0x0F], port, sub)
            else:
                write(a, base + m.STEP["prm_on"], [0], port, sub)
    return m.decode_pattern(_read(m.PATTERN, number, port))


@mcp.tool()
def se02_set_song(number: int = 0, tempo: float = 0, sync: str = "", loop: int = -1, destination: str = "",
                  key_trigger: str = "", parts: list[dict] | None = None) -> dict:
    """Edit a song (a chain of patterns). number 0 = the edit buffer; 1-16 = stored song, saved directly. parts:
    [{"part": 1-16, "pattern": 1-128, "bank": "A" / "B" / "C" / "USER" / "D", "patch": 1-128, "repeats": 1-100}]
    ({"part": n, "pattern": 0} empties that part). sync as for patterns; loop 0 / 1; destination internal / external
    / both; key_trigger off / on / transpose (the unit: K-25m only)."""
    from se02_mcp import memory as m
    from se02_mcp.transport import Port, write
    port, H = Port(), m.SONG_HEADER
    a, sub = _where(m.SONG, number)
    if tempo:
        write(a, 0, m.tempo_bytes(tempo), port, sub)
    if sync:
        write(a, H["sync"], [m.SYNC.index(sync)], port, sub)
    if loop in (0, 1):
        write(a, H["loop"], [loop], port, sub)
    if destination:
        write(a, H["destination"], [m.DESTINATIONS.index(destination.lower())], port, sub)
    if key_trigger:
        write(a, H["key_trigger"], [m.KEY_TRIGGERS.index(key_trigger.lower())], port, sub)
    for pt in parts or []:
        base = 16 + (int(pt["part"]) - 1) * 8
        pat = int(pt.get("pattern", 0))
        if not pat:
            write(a, base, [0, 0, 5, 0, 0], port, sub)  # as the unit's own clear leaves an empty part
            continue
        bank = m.BANKS.index(str(pt.get("bank", "USER")).upper())
        write(a, base, [pat >> 4, pat & 0x0F, bank, int(pt.get("patch", 1)) - 1,
                        max(1, min(100, int(pt.get("repeats", 1)))) - 1], port, sub)
    return m.decode_song(_read(m.SONG, number, port))


@mcp.tool()
def se02_set_system(values: dict) -> dict:
    """Set system settings (saved directly), e.g. {"midi_ch": 4, "auto_off": 0}. Keys and values: memory.SYSTEM
    (cc_out / pc_out 0 OFF, 1 USB, 2 MIDI, 3 both; auto_off 0 OFF, 1 30 min, 2 240 min; sync 0 = per pattern)."""
    from se02_mcp import memory as m
    from se02_mcp.transport import Port, read_area_at, write
    port = Port()
    for k, v in values.items():
        write(0x00, m.SYSTEM[k], [int(v) & 0x7F], port)
    raw = read_area_at([0x00, 0, 0, 0], 16, port)
    return {k: raw[i] for k, i in m.SYSTEM.items()}


@mcp.tool()
def se02_clear(what: str, number: int = 0) -> dict:
    """Clear a `patch` (default sound, empty name), `pattern` (every step off, C4, gate 50 %) or `song` (no parts),
    as the unit's v1.10 clear does. Patches: 1-128 = user patches.
    number 0 = the edit buffer; a stored number (patches / patterns 1-128, songs 1-16) is cleared in memory at once."""
    from se02_mcp import memory as m
    from se02_mcp.transport import Port, write
    port = Port()
    area, blank, decode = {"patch": (m.PATCH, m.CLEARED_PATCH, m.decode_patch),
                           "pattern": (m.PATTERN, m.CLEARED_PATTERN, m.decode_pattern),
                           "song": (m.SONG, m.CLEARED_SONG, m.decode_song)}[what]
    a, sub = _where(area, number)
    for off in range(0, len(blank), 120):  # patches in two messages (one DT1 per 144 bytes is proven, 240 isn't)
        write(a, off, list(blank[off:off + 120]), port, sub)
    return decode(_read(area, number, port))


TUNE_STEPS = [
    "Let the SE-02 warm up about 10 minutes first (tuning a cold unit drifts again as it warms).",
    "Flip the mode select switch (left of the front panel) to PATCH.",
    "Hold [TRANSPOSE] and push the [VALUE] knob down (press it, don't turn it); let go of both.",
    "The display shows 'Start tuning ?' ([EXIT] cancels).",
    "Push the [VALUE] knob down again to start; don't play any keys while it tunes.",
    "Wait until the display returns to normal.",
]


@mcp.tool()
def se02_tune() -> dict:
    """Automatic tuning (PITCH CALIBRATION, owner's manual): corrects pitch drift from time or temperature. It can
    only be started from the panel: the SE-02 sends and accepts nothing for it over USB (watched 2026-12-05: the
    calibration produced no MIDI and changed no readable memory). Returns the steps to read to the user."""
    return {"remote_trigger": False, "when": "pitch sounds off, after transport, or big temperature changes",
            "steps": TUNE_STEPS}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
