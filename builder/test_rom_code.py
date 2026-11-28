#!/usr/bin/env python3
"""Tests for PRCD rom_code bundles (no real ROM required)."""
from __future__ import annotations

import struct
import unittest

try:
    from . import rom_code
except ImportError:
    import rom_code


class RomCodeBundleTest(unittest.TestCase):
    def test_round_trip(self):
        files = {
            rom_code.FILE_ARM9: b"ARM9" + bytes(range(64)),
            rom_code.FILE_OVT: b"OVT\0" * 8,
            16: b"BATTLE_OVERLAY" + b"\0" * 32,
            21: b"DEX",
            73: b"INTRO",
        }
        blob = rom_code.make_bundle(files)
        self.assertTrue(blob.startswith(b"PRCD"))
        parsed = rom_code.parse_bundle(blob)
        self.assertEqual(parsed.keys(), files.keys())
        for k, v in files.items():
            self.assertEqual(parsed[k], v)

    def test_rejects_garbage(self):
        with self.assertRaises(rom_code.RomCodeError):
            rom_code.parse_bundle(b"nope")

    def test_pak_id_stable(self):
        self.assertEqual(rom_code.PAK_ID, 0x10000002)


if __name__ == "__main__":
    unittest.main()
