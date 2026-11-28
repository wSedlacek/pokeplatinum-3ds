"""Stable SD-card folder names for ROM-hack builds (game.txt + save paths)."""
from __future__ import annotations

import re
from pathlib import Path

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_MAX_SLUG = 48

# Common Renegade release filenames → short ids
_STEM_ALIASES = {
    "renegadeplatinum4997": "renegade",
    "renegadeplatinum3541": "renegade",
    "renegadeplatinum": "renegade",
    "renegadeplatinumclassic": "renegade-classic",
    "renegadeplatinumcomplete": "renegade",
    "speeduppatch": "speedup",
    "shinyrate": "shiny",
    "shinyrate1_4096": "shiny-4096",
    "shinyrate1_8192": "shiny-8192",
    "shinyratenone": "shiny-none",
}


def slugify(text: str) -> str:
    """Lowercase slug safe for a single path segment (a-z, 0-9, hyphen)."""
    s = text.strip().lower().replace("_", "-")
    s = _SLUG_RE.sub("-", s).strip("-")
    while "--" in s:
        s = s.replace("--", "-")
    if not s:
        s = "hack"
    return s[:_MAX_SLUG]


def stem_to_part(stem: str) -> str:
    key = re.sub(r"[^a-z0-9]", "", stem.lower())
    if key in _STEM_ALIASES:
        return _STEM_ALIASES[key]
    # Drop trailing revision numbers like 4997 / 3541 after "renegadeplatinum"
    for prefix, alias in (("renegadeplatinum", "renegade"),):
        if key.startswith(prefix):
            return alias
    return slugify(stem)


def from_patches(patches: list[Path], *, name: str | None = None,
                 explicit: str | None = None) -> str:
    """Build id from --id, else patch filenames in order, else --name."""
    if explicit:
        return slugify(explicit)
    parts: list[str] = []
    seen: set[str] = set()
    for path in patches:
        part = stem_to_part(Path(path).stem)
        if part and part not in seen:
            parts.append(part)
            seen.add(part)
    if parts:
        return slugify("-".join(parts))
    if name:
        return slugify(name)
    return "hack"
