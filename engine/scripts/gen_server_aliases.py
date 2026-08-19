"""Generate core/server_aliases.py from dd373_server_chips.json."""
from __future__ import annotations

import json
import re
from pathlib import Path

CHIPS = Path(__file__).with_name("dd373_server_chips.json")
OUT = Path(__file__).resolve().parents[1] / "core" / "server_aliases.py"


def clean_cjk(text: str) -> str:
    t = re.sub(r"\s+", "", text or "")
    t = re.sub(r"^[（(]?新区[)）]?", "", t)
    t = re.sub(r"[天魔]\d+$", "", t)
    return t.strip("()（）")


def main() -> None:
    data = json.loads(CHIPS.read_text(encoding="utf-8"))
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for label in ("塔2天", "塔2魔", "天堂经典"):
        for row in data.get(label) or []:
            hangul = (row.get("hangul") or "").strip()
            if not hangul or hangul in seen:
                continue
            chip = row.get("text") or ""
            m = re.search(r"[가-힣]+(.+)$", chip)
            cjk = clean_cjk(m.group(1)) if m else ""
            if not cjk:
                cjk = clean_cjk(row.get("cjk") or "")
            if not cjk:
                continue
            seen.add(hangul)
            pairs.append((hangul, cjk))

    lines = [
        '"""Hangul ↔ DD373 Chinese server name aliases (from chip probe)."""',
        "",
        "from __future__ import annotations",
        "",
        "# Canonical key is hangul. Map both hangul and Chinese forms → hangul.",
        "SERVER_TO_HANGUL: dict[str, str] = {",
    ]
    for hangul, cjk in pairs:
        lines.append(f"    {hangul!r}: {hangul!r},")
        lines.append(f"    {cjk!r}: {hangul!r},")
    lines.extend(
        [
            "}",
            "",
            "",
            "def to_hangul_server(key: str) -> str:",
            '    """Map hangul or DD373 Chinese server token to hangul canonical key."""',
            '    k = (key or "").strip()',
            "    if not k:",
            '        return ""',
            "    return SERVER_TO_HANGUL.get(k, k)",
            "",
        ]
    )
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT} ({len(pairs)} servers, {len(pairs) * 2} aliases)")


if __name__ == "__main__":
    main()
