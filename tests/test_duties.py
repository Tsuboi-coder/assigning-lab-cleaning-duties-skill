import importlib.util
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock

root = Path(__file__).resolve().parents[1]
skill = root / ".agents/skills/assign-cleaning-duties"
spec = importlib.util.spec_from_file_location("engine", skill / "scripts/duties.py")
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class TestDuties(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        with patch.object(engine, "L", self.path), patch.object(engine, "C", self.path / "2027.json"):
            engine.init(None)
            self.config = engine.load(engine.C)

    def test_calendar(self):
        self.assertTrue((skill / "SKILL.md").exists())
        self.assertFalse(self.config["ready"])
        rows = engine.plan(self.config)
        self.assertEqual(len(rows), 52)
        self.assertEqual(rows[0][1], "1/4週")
        self.assertEqual(rows[1][1], "1/12週")
        self.assertEqual(rows[0][3].isoformat(), "2027-01-01T17:30:00+09:00")
        self.assertEqual(rows[0][2]["実験室"], rows[10][2]["実験室"])
        self.assertEqual(rows[0][2]["居室"], rows[7][2]["居室"])

    def test_skip(self):
        rows = engine.plan(self.config)
        self.config["skip"] = ["2027-01-04"]
        changed = engine.plan(self.config)
        self.assertFalse(changed[0][2])
        self.assertEqual(changed[1][2], rows[0][2])

    def test_invalid_counts(self):
        self.config["rosters"]["2027-01-04"]["居室"]["counts"] = [2,2,2]
        with self.assertRaises(ValueError):
            engine.plan(self.config)

    def test_no_duplicate(self):
        api = Mock()
        api.chat_scheduledMessages_list.return_value = {"scheduled_messages":[]}
        api.chat_scheduleMessage.return_value = {"scheduled_message_id":"demo"}
        rows = engine.plan(self.config)[:1]
        stamp = int(rows[0][3].timestamp())
        args = (api, "sample", "schedule", rows, "2027-01", None, self.path / "ledger.json")
        with patch.object(engine.time, "time", return_value=stamp-3600):
            engine.send(*args)
            api.chat_scheduledMessages_list.return_value = {"scheduled_messages":[{"post_at":stamp,"id":"demo"}]}
            engine.send(*args)
            api.chat_scheduleMessage.assert_called_once()
