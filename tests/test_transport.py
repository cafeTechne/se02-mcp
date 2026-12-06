from se02_mcp.transport import parse


def test_parse_splits_running_status_realtime_and_sysex():
    data = bytes([0xB0, 74, 10, 74, 12, 0xF8, 0xC0, 5, 0xF0, 0x41, 0x10, 0xF7, 0xFE])
    assert parse(data) == [bytes([0xB0, 74, 10]), bytes([0xB0, 74, 12]), b"\xf8", bytes([0xC0, 5]),
                           bytes([0xF0, 0x41, 0x10, 0xF7]), b"\xfe"]


def test_realtime_inside_a_message():
    assert parse(bytes([0x90, 0xF8, 60, 100])) == [b"\xf8", bytes([0x90, 60, 100])]
