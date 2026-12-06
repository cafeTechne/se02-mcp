from se02_mcp import memory as m
from se02_mcp.transport import dt1, rq1


def test_checksums_match_roland():
    assert rq1([5, 0, 0, 0], 240) == bytes.fromhex("f0 41 10 00 00 00 44 11 05 00 00 00 00 00 01 70 0a f7")
    msg = dt1([5, 0, 0, 110], [4, 0])
    assert (sum(msg[8:-2]) + msg[-2]) % 128 == 0


def test_patch_roundtrip():
    b = bytearray(240)
    off, data = m.encode_patch_value("cutoff", 200)
    b[off:off + 2] = bytes(data)
    b[m.NAME_OFFSET:m.NAME_OFFSET + 4] = b"Test"
    d = m.decode_patch(bytes(b))
    assert d["cutoff"] == 200 and d["name"] == "Test"


def test_offsets_unique():
    offs = [o for o, _ in m.PATCH_PARAMS.values()]
    assert len(offs) == len(set(offs))


def test_pattern_decode():
    b = bytearray(144)
    b[0:3] = bytes(m.tempo_bytes(88))
    b[m.PATTERN_HEADER["shuffle"]] = 50
    b[m.PATTERN_HEADER["sync"]] = 1
    b[m.STEP_BASE + 1] = 73
    p = m.decode_pattern(bytes(b))
    assert p["header"]["tempo"] == 88 and p["header"]["shuffle"] == 0 and p["header"]["sync"] == "MIDI"
    assert p["steps"][0]["note"] == 73


def test_prm_param_ids_match_the_unit():
    assert m.prm_param_id("cutoff") == 25 and m.prm_param_id("emphasis") == 28


def test_song_parts_decode():
    b = bytearray(144)
    b[16:21] = bytes([0x00, 0x05, 0x03, 0x09, 0x0B])  # read on the display: pattern 5, bank C, patch 10, 12 repeats
    p = m.decode_song(bytes(b))["parts"]
    assert p == [{"part": 1, "pattern": 5, "bank": "C", "patch": 10, "repeats": 12}]


def test_tune_steps():
    from se02_mcp.server import TUNE_STEPS, se02_tune
    fn = getattr(se02_tune, "fn", se02_tune)
    out = fn()
    assert out["remote_trigger"] is False and out["steps"] == TUNE_STEPS
    assert any("TRANSPOSE" in s for s in TUNE_STEPS)


def test_gate_display_and_tie():
    # read on the display 2026-12-05: byte 0 = 1, byte 99 = 100, the panel's tie = 100
    assert [m.gate_value(b) for b in (0, 49, 99, 100)] == [1, 50, 100, "tie"]
    assert [m.gate_byte(g) for g in (1, 50, 100, "tie")] == [0, 49, 99, 100]


def test_header_labels_from_the_display():
    b = bytearray(m.CLEARED_PATTERN)
    b[m.PATTERN_HEADER["direction"]], b[m.PATTERN_HEADER["destination"]] = 2, 1
    b[m.PATTERN_HEADER["key_trigger"]], b[m.PATTERN_HEADER["patch_bank"]] = 2, 5
    h = m.decode_pattern(bytes(b))["header"]
    assert (h["direction"], h["destination"], h["key_trigger"], h["patch_bank"]) == \
        ("pingpong", "external", "transpose", "D")
    assert m.BANKS.index("USER") == 4 and m.MIDI_BANKS.index("D") == 4


def test_cleared_templates():
    p = m.decode_pattern(m.CLEARED_PATTERN)
    assert p["header"]["tempo"] == 88 and p["header"]["first_step"] == 1 and p["header"]["last_step"] == 16
    assert all(not s["on"] and s["note"] == 60 and s["gate"] == 50 for s in p["steps"])
    assert len(m.CLEARED_PATTERN) == 144 and len(m.CLEARED_SONG) == 144
    assert m.decode_song(m.CLEARED_SONG)["parts"] == []


def test_cleared_patch():
    d = m.decode_patch(m.CLEARED_PATCH)
    assert len(m.CLEARED_PATCH) == 240 and d["name"] == "" and d["cutoff"] == 255 and d["mix_noise"] == 0


def test_switch_labels():
    off, data = m.encode_patch_value("osc1_range", "8'")
    assert data == [0, 3]
    b = bytearray(240)
    b[off:off + 2] = bytes(data)
    lo, d2 = m.encode_patch_value("xmod_to_mod_wheel", "a")
    b[lo:lo + 2] = bytes(d2)
    d = m.decode_patch(bytes(b))
    assert d["osc1_range"] == "8'" and d["xmod_to_mod_wheel"] == "A" and d["lfo_mode"] == "FREE"
    assert all(n in m.PATCH_PARAMS for n in m.SWITCH_LABELS)
