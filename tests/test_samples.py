import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_duties import FIXTURE, engine, root


class SampleLayout(unittest.TestCase):
    def test_sample_rebuild(self):
        samples = root / "samples"
        source = samples / "source/history-2026.md"
        self.assertEqual(source.read_text(), FIXTURE.read_text())
        self.assertEqual(engine.load(samples / "destination.json"), {"workspace": None, "channel": None})
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            with patch.multiple(engine, L=base, C=base / "2027.json"):
                engine.init(source)
                config = engine.load(engine.C)
                self.assertFalse(config["ready"])
                self.assertEqual(config, engine.load(samples / "2027.json"))
                names = [n for r in config["rosters"]["2027-01-04"].values() for n in r["names"]]
                self.assertEqual(len(names), 17)
                self.assertTrue(all(re.fullmatch(r"M\d{2}", n) for n in names))
                self.assertEqual(len(engine.audit(base / "history-2026.json")), 13)
                self.assertEqual(len(engine.plan(config)), 52)
