#!/usr/bin/env python3
from __future__ import annotations

import unittest
from pathlib import Path

try:
    from . import hack_id
except ImportError:
    import hack_id


class HackIdTest(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(hack_id.slugify("Renegade Platinum"), "renegade-platinum")
        self.assertEqual(hack_id.slugify("  a__b  "), "a-b")

    def test_from_base_patch(self):
        self.assertEqual(
            hack_id.from_patches([Path("RenegadePlatinum4997.xdelta")]),
            "renegade",
        )

    def test_from_stack(self):
        self.assertEqual(
            hack_id.from_patches([
                Path("RenegadePlatinum4997.xdelta"),
                Path("SpeedUpPatch.xdelta"),
            ]),
            "renegade-speedup",
        )

    def test_explicit_id(self):
        self.assertEqual(
            hack_id.from_patches([Path("a.xdelta")], explicit="My Run"),
            "my-run",
        )


if __name__ == "__main__":
    unittest.main()
