"""Looks up mssb-dtk symbols and gives their address in the running game.

main.dol symbols are at fixed addresses. The RELs are loaded at runtime, into the same slot: the
menus REL on the menus and the game REL in a game. Given a running Bullpen, lookup() reads where
each loaded REL's sections are from the game's module list (rel_sections). Without one it uses the
game REL's usual place: .text at 0x8063F094 and .bss at 0x808610E0 (mssb-dtk
tools/cvt_rel_addr_to_mapped_addr.py).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .client import WORKSPACE

REL_BASES = {"game": {".text": 0x8063F094, ".bss": 0x808610E0}}
# OSModuleInfo.id of each REL, and the order of their sections (mssb-dtk config/GYQE01/*/splits.txt)
REL_IDS = {2: "menus", 3: "game"}
REL_SECTIONS = (None, ".text", ".ctors", ".dtors", ".rodata", ".data", ".bss")
_OS_MODULE_LIST = 0x800030C8  # __OSModuleInfoList.head


def rel_sections(pen) -> dict[str, dict[str, int]]:
    """Where each loaded REL's sections are, by REL name, from the game's module list: once OSLink
    has run, each module's section table holds the sections' addresses."""
    out: dict[str, dict[str, int]] = {}
    module = pen.read(_OS_MODULE_LIST, 4)
    for _ in range(16):
        if not 0x80000000 <= module < 0x81800000:
            break
        head = pen.read_bytes(module, 0x14)
        module_id, next_module, count, table = (int.from_bytes(head[o:o + 4], "big")
                                                for o in (0, 4, 12, 16))
        name = REL_IDS.get(module_id, f"rel{module_id}")
        if 0x80000000 <= table < 0x81800000 and count:
            raw = pen.read_bytes(table, 8 * min(count, len(REL_SECTIONS)))
            sections = {}
            for i, section in enumerate(REL_SECTIONS):
                if section is None or 8 * i + 8 > len(raw):
                    continue
                addr = int.from_bytes(raw[8 * i:8 * i + 4], "big") & ~1
                if addr:
                    sections[section] = addr
            out[name] = sections
        module = next_module
    return out
_LINE = re.compile(r"^(\S+)\s*=\s*(\.\w+):0x([0-9A-Fa-f]+);\s*(?://\s*(.*))?$")


def dtk_dir() -> Path:
    return Path(os.environ.get("BULLPEN_DTK", WORKSPACE / "mssb-dtk"))


def _files() -> list[tuple[str, Path]]:
    cfg = dtk_dir() / "config" / "GYQE01"
    out = [("main", cfg / "symbols.txt")]
    for rel in ("game", "menus"):
        out.append((rel, cfg / rel / "symbols.txt"))
    return [(m, p) for m, p in out if p.exists()]


def lookup(query: str, limit: int = 20, pen=None) -> list[dict]:
    """Symbols whose name contains `query` (case-insensitive); exact matches first. With a running
    Bullpen, REL symbols get the address they have now, or none if their REL isn't loaded."""
    q = query.lower()
    bases = rel_sections(pen) if pen is not None else REL_BASES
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
                base = bases.get(module, {}).get(section)
                addr = base + off if base is not None else None
            size = re.search(r"size:0x([0-9A-Fa-f]+)", comment)
            kind = re.search(r"type:(\w+)", comment)
            hits.append({"name": name, "module": module, "section": section,
                         "addr": f"0x{addr:08X}" if addr is not None else None,
                         "size": int(size.group(1), 16) if size else None,
                         "type": kind.group(1) if kind else None})
    hits.sort(key=lambda h: (h["name"].lower() != q, len(h["name"])))
    return hits[:limit]
