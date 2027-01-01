import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_duties import engine


class TestYears(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        paths = patch.multiple(engine, L=self.base, C=self.base / "config.json")
        paths.start()
        self.addCleanup(paths.stop)

    def test_no_history_and_53_mondays(self):
        engine.init(None, year=2029)
        rows = engine.plan(engine.load(engine.C))
        self.assertEqual(len(rows), 53)
        self.assertEqual(rows[0][0], date(2029, 1, 1))
        self.assertEqual(rows[0][4], date(2029, 1, 2))
        self.assertEqual(rows[-1][0], date(2029, 12, 31))
        self.assertIn("2029/01/02", engine.preview("2029-01")["items"][0]["text"])

    def test_continue_across_year_with_skip(self):
        engine.init(None, start=date(2028, 12, 18))
        c = engine.load(engine.C)
        c["skip"] = ["2028-12-25"]
        c["rosters"]["2029-01-08"] = {"居室": {"names": list("ABCDEF"), "counts": [2, 2, 2]}}
        january = engine.month_rows(c, "2029-01")
        self.assertEqual(january[0][2]["実験室"][0][0], "実2")
        self.assertEqual(january[1][2]["居室"][0], ["A", "B"])
        self.assertEqual(january[1][4], date(2029, 1, 9))
        with self.assertRaises(ValueError):
            engine.month_rows(c, "2028-11")

    def test_cross_year_display(self):
        engine.init(None, year=2029)
        c = engine.load(engine.C)
        c["closed"] = ["2029-12-31"]
        first = engine.month_rows(c, "2030-01")[0]
        self.assertEqual(first[0], date(2029, 12, 31))
        self.assertEqual(first[4], date(2030, 1, 2))
        self.assertNotIn(first, engine.month_rows(c, "2029-12"))

    def test_history_year_and_midyear_start(self):
        source = self.base / "input.md"
        source.write_text("### 実験室\n|02/29|A・B|C|D|\n### 居室\n|02/29|E|F|G|")
        with self.assertRaisesRegex(ValueError, "履歴年"):
            engine.audit(source)
        with self.assertRaisesRegex(ValueError, "不正日付"):
            engine.audit(source, 2031)
        engine.init(source, history_year=2032, start=date(2032, 3, 1))
        self.assertEqual(engine.audit(self.base / "history-2032.json")[0]["date"], "2032-02-29")
        self.assertEqual(engine.plan(engine.load(engine.C))[0][2]["実験室"][0], ["B", "C"])

    def test_multiple_years_in_one_history(self):
        source = self.base / "input.md"
        source.write_text("### 実験室\n|2028/12/25|A|B|C|\n|2029-01-02|B|C|A|\n"
                          "### 居室\n|2028/12/25|D|E|F|\n|2029-01-02|E|F|D|")
        engine.init(source)
        self.assertEqual(list(engine.load(engine.C)["rosters"]), ["2030-01-07"])
        weeks = engine.audit(self.base / "history-2029.json")
        self.assertEqual([w["date"] for w in weeks], ["2028-12-25", "2029-01-02"])

    def test_single_legacy_file(self):
        engine.init(None, year=2031)
        legacy = self.base / "2031.json"
        engine.C.rename(legacy)
        self.assertEqual(engine.config_path(), legacy)
        self.assertTrue(engine.preview("2032-01")["items"])
        with self.assertRaises(ValueError):
            engine.init(None, year=2032)
        engine.C.write_text("{}")
        with self.assertRaisesRegex(ValueError, "複数"):
            engine.config_path()
