"""Looks up mssb-dtk symbols and gives their address in the running game.

main.dol symbols are at fixed addresses. The game REL is loaded at runtime: its .text sits at
0x8063F094 and its .bss at 0x808610E0 (mssb-dtk tools/cvt_rel_addr_to_mapped_addr.py). Other REL
sections aren't mapped here.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .client import WORKSPACE

REL_BASES = {"game": {".text": 0x8063F094, ".bss": 0x808610E0}}
_LINE = re.compile(r"^(\S+)\s*=\s*(\.\w+):0x([0-9A-Fa-f]+);\s*(?://\s*(.*))?$")


def dtk_dir() -> Path:
    return Path(os.environ.get("BULLPEN_DTK", WORKSPACE / "mssb-dtk"))


def _files() -> list[tuple[str, Path]]:
    cfg = dtk_dir() / "config" / "GYQE01"
    out = [("main", cfg / "symbols.txt")]
    for rel in ("game", "menus"):
        out.append((rel, cfg / rel / "symbols.txt"))
    return [(m, p) for m, p in out if p.exists()]


def lookup(query: str, limit: int = 20) -> list[dict]:
    """Symbols whose name contains `query` (case-insensitive); exact matches first."""
    q = query.lower()
    hits = []
    for module, path in _files():
        for line in path.read_text().splitlines():
            m = _LINE.match(line.strip())
            if not m or q not in m.group(1).lower():
                continue
            name, section, off, comment = m.group(1), m.group(2), int(m.group(3), 16), m.group(4) or ""
            if module == "main":
                addr = off
            else:
                base = REL_BASES.get(module, {}).get(section)
                addr = base + off if base is not None else None
            size = re.search(r"size:0x([0-9A-Fa-f]+)", comment)
            kind = re.search(r"type:(\w+)", comment)
            hits.append({"name": name, "module": module, "section": section,
                         "addr": f"0x{addr:08X}" if addr is not None else None,
                         "size": int(size.group(1), 16) if size else None,
                         "type": kind.group(1) if kind else None})
    hits.sort(key=lambda h: (h["name"].lower() != q, len(h["name"])))
    return hits[:limit]
