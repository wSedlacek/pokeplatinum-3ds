"""Apply an xdelta3 patch to a ROM using the system `xdelta3` tool.

Patches and ROMs stay on the player's machine; this never downloads them.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


class XdeltaError(RuntimeError):
    pass


def have_xdelta3() -> bool:
    return shutil.which("xdelta3") is not None


def apply(source: Path, patch: Path, dest: Path | None = None) -> Path:
    """Decode `patch` onto `source`. Write to `dest` or a temp .nds beside source."""
    if not have_xdelta3():
        raise XdeltaError(
            "xdelta3 not found on PATH. Install it (e.g. brew install xdelta) "
            "to apply Renegade Platinum patches."
        )
    source = Path(source)
    patch = Path(patch)
    if not source.is_file():
        raise XdeltaError(f"ROM not found: {source}")
    if not patch.is_file():
        raise XdeltaError(f"Patch not found: {patch}")
    if dest is None:
        dest = Path(tempfile.mkstemp(prefix="patched-", suffix=".nds")[1])
    else:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)

    # -d decode, -s source, -f force overwrite
    cmd = ["xdelta3", "-d", "-f", "-s", str(source), str(patch), str(dest)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "").strip()
        raise XdeltaError(f"xdelta3 failed ({result.returncode}): {err}")
    if not dest.is_file() or dest.stat().st_size < 0x200:
        raise XdeltaError("xdelta3 produced no usable ROM")
    return dest


def pick_renegade_base_patch(patch_dir: Path, rom_sha1: str) -> Path:
    """Choose RenegadePlatinum4997.xdelta or 3541 from a extracted patch folder."""
    patch_dir = Path(patch_dir)
    # Rev 1 (4997) is the common No-Intro dump; Rev 0 early carts use 3541.
    rev1 = "0862ec35b24de5c7e2dcb88c9eea0873110d755c"
    name = "RenegadePlatinum3541.xdelta" if rom_sha1 != rev1 else "RenegadePlatinum4997.xdelta"
    # Search recursively: players often leave the zip layout intact.
    matches = list(patch_dir.rglob(name))
    if not matches:
        # Try the other name as a fallback (xdelta checksums will reject a mismatch).
        alt = "RenegadePlatinum4997.xdelta" if name.endswith("3541.xdelta") else "RenegadePlatinum3541.xdelta"
        matches = list(patch_dir.rglob(alt))
    if not matches:
        raise XdeltaError(
            f"No {name} (or alternate) under {patch_dir}. "
            "Unzip Drayano's Renegade Platinum release and pass that folder."
        )
    return matches[0]
