"""Back up the SE-02's stored memories by RQ1: patches 06 nn (240 bytes), patterns 11 nn (144), songs 21 nn (144),
(16 songs), plus the system areas 00 / 02. Read-only. Writes <dir>/se02_<timestamp>.json.

    .venv/bin/python tools/backup.py [--dir ~/.local/share/se02-mcp/backups]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from se02_mcp.transport import Port, read_area_at  # noqa: E402

GROUPS = {"patches": (0x06, 240, 128), "patterns": (0x11, 144, 128), "songs": (0x21, 144, 16)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(Path.home() / ".local/share/se02-mcp/backups"))
    args = ap.parse_args()
    port = Port()
    out: dict = {"taken": time.strftime("%Y-%m-%d %H:%M:%S"), "system": {}}
    for a in (0x00, 0x02):
        out["system"][f"{a:02x}"] = read_area_at([a, 0, 0, 0], 16, port).hex()
    for name, (area, size, count) in GROUPS.items():
        out[name] = {}
        for n in range(count):
            try:
                out[name][str(n)] = read_area_at([area, n, 0, 0], size, port, timeout=0.5).hex()
            except TimeoutError:
                pass
        print(name, len(out[name]), flush=True)
    d = Path(args.dir).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"se02_{time.strftime('%Y%m%d_%H%M%S')}.json"
    f.write_text(json.dumps(out, indent=1))
    print(f)


if __name__ == "__main__":
    main()
