import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from unittest.mock import Mock

from test_duties import Local, engine, root


class Connector(Local):
    def setUp(self):
        super().setUp()
        self.now = datetime(2026, 12, 20, tzinfo=engine.JST)
        self.context = {
            "workspace": "lab",
            "channel": "test",
            "actor": "member",
            "mode": "schedule",
            "scope": "week",
            "schedule": True,
            "schedule_requested": True,
            "immediate": True,
            "latest": 1803859200,
            "self_verified": True,
            "internal": True,
            "remote": "checked",
        }
        self.api = Mock()
        self.api.schedule.return_value = "scheduled"
        self.api.immediate.return_value = "posted"
        self.api.private_upload.return_value = "file"
        engine.save(engine.C, dict(self.config, ready=True))
        self.snapshot = engine.preview("2027-01")
        self.key = "week-2027-01-04"

    def attempt(self, **changes):
        context = dict(self.context, **changes)
        for j in engine.select(self.snapshot, context["scope"]):
            try:
                ticket = engine.claim(self.snapshot, j["key"], context, self.now)
            except ValueError:
                continue
            args = {"channel": context["channel"], "workspace": context["workspace"], "text": j["text"]}
            if "file" in j:
                args["file"] = self.api.private_upload(self.path / j["file"])
            try:
                if ticket["mode"] == "schedule":
                    receipt = self.api.schedule(**args, post_at=j["at"])
                else:
                    receipt = self.api.immediate(**args)
            except TimeoutError:
                continue
            engine.confirm(ticket["id"], receipt)

    def test_s01(self):
        for changes in [
            {"mode": "preview"},
            {"actor": ""},
            {"channel": ""},
            {"workspace": ""},
            {"internal": False},
            {"self_verified": False},
            {"latest": 1},
        ]:
            self.attempt(**changes)
        engine.save(engine.C, self.config)
        self.snapshot = engine.preview("2027-01")
        self.attempt()
        self.assertFalse(self.api.mock_calls)

    def test_s02(self):
        self.attempt()
        self.assertEqual(len(self.api.mock_calls), 4)
        for i, call in enumerate(self.api.schedule.call_args_list):
            self.assertEqual(
                call.kwargs,
                {
                    "channel": "test",
                    "workspace": "lab",
                    "text": self.snapshot["items"][i]["text"],
                    "post_at": int(datetime(2027, 1, (4, 12, 18, 25)[i], 9, tzinfo=engine.JST).timestamp()),
                },
            )

    def test_s03(self):
        self.assertTrue((self.path / "2027-01.png").is_file())
        self.assertEqual(len(self.snapshot["items"]), 4)
        self.assertTrue(all(j["key"].startswith("week-") and "file" not in j
                            for j in self.snapshot["items"]))
        old = {"key": "image-2027-01", "file": "2027-01.png", "text": "月間表"}
        self.snapshot["items"].append(old)
        for mode in ("schedule", "immediate"):
            for scope in ("image", "both", old["key"]):
                context = dict(self.context, mode=mode, scope=scope, attach=True, private_upload=True)
                self.assertEqual(engine.select(self.snapshot, scope), [])
                with self.assertRaisesRegex(ValueError, "月間表"):
                    engine.claim(self.snapshot, old["key"], context, self.now)
                self.attempt(**context)
        self.assertFalse(self.api.mock_calls)
        self.assertFalse((self.path / "connector-ledger.json").exists())

    def test_s04(self):
        self.attempt(schedule=False)
        self.assertFalse(self.api.mock_calls)
        self.assertEqual(engine.load(self.path / "2027-01-jobs.json"), self.snapshot)
        self.attempt(mode="immediate", scope=self.key, schedule=False)
        self.api.immediate.assert_called_once()
        self.api.schedule.assert_not_called()

    def test_s05(self):
        self.now = datetime(2027, 1, 4, 9, tzinfo=engine.JST)
        self.attempt()
        self.assertEqual(self.api.schedule.call_count, 3)
        self.api.private_upload.assert_not_called()

    def test_s06_no_duplicate(self):
        self.api.schedule.side_effect = [TimeoutError(), "a", "b", "c"]
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: self.attempt(), range(2)))
        self.attempt(actor="next")
        self.assertEqual(self.api.schedule.call_count, 4)
        self.assertEqual(len({c.kwargs["post_at"] for c in self.api.schedule.call_args_list}), 4)
        entries = engine.load(self.path / "connector-ledger.json")["entries"]
        self.assertCountEqual(
            [h[-1]["status"] for h in entries.values()], ["pending"] + ["accepted"] * 3
        )

    def test_s07(self):
        self.snapshot["items"][0]["text"] = "変更済み"
        self.attempt(scope=self.key)
        self.snapshot = engine.preview("2027-01")
        engine.save(engine.C, dict(self.config, ready=True, skip=["2027-05-10"]))
        self.attempt()
        self.snapshot = engine.preview("2027-01")
        engine.save(self.path / "ledger.json", {self.key: "old"})
        self.attempt()
        self.assertFalse(self.api.mock_calls)

    def test_s08(self):
        self.attempt(remote="unavailable")
        self.attempt(remote="unavailable", sole_device=True, suspected=True)
        self.attempt(scope=self.key, reserved=[self.key])
        self.assertFalse(self.api.mock_calls)

    def test_confirm_after_change_and_release(self):
        ticket = engine.claim(self.snapshot, self.key, self.context, self.now)
        engine.save(engine.C, self.config)
        result = engine.confirm(ticket["id"], "receipt")
        self.assertEqual(result["item"], self.snapshot["items"][0])
        engine.finish(ticket["id"], cancelled=True)
        engine.save(engine.C, dict(self.config, ready=True))
        self.attempt(scope=self.key)
        self.api.schedule.assert_called_once()
        entries = engine.load(self.path / "connector-ledger.json")["entries"]
        self.assertEqual(next(iter(entries.values()))[0]["receipt"], "receipt")

    def test_retired(self):
        with self.assertRaises(ValueError):
            engine.send(self.api)
        self.assertFalse(self.api.mock_calls)
        for cmd in ["schedule", "upload", "--send", "--replace"]:
            result = subprocess.run(
                [sys.executable, root / "duties.py", cmd], check=False, capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("preview", result.stderr)

    def test_weekly_short_request(self):
        self.now = datetime(2027, 1, 1, 9, tzinfo=engine.JST)
        candidate = engine.weekly(self.now)
        self.assertEqual(candidate["item"]["key"], self.key)
        self.assertNotIn("at", candidate["item"])
        self.assertIsNone(candidate["notice"])
        self.assertIsNone(candidate["context"]["channel"])
        self.attempt(**candidate["context"])
        self.assertFalse(self.api.mock_calls)
        engine.save(self.path / "destination.json", {"workspace": "lab", "channel": "test"})
        context = engine.weekly(self.now)["context"]
        self.attempt(**dict(context, channel="other"))
        self.attempt(**dict(context, mode="schedule"))
        self.attempt(**dict(context, scope="both"))
        self.assertFalse(self.api.mock_calls)
        self.attempt(**context)
        repeat = engine.weekly(self.now)
        self.assertEqual(repeat["item"]["key"], self.key)
        self.assertIn("2027/01/04週の掃除当番はSlackに投稿済み", repeat["notice"])
        self.attempt(**repeat["context"])
        self.api.immediate.assert_called_once_with(
            workspace="lab", channel="test", text=candidate["item"]["text"]
        )
        self.assertEqual(len(self.api.mock_calls), 1)

    def test_weekly_boundaries(self):
        for day, key in [(4, self.key), (5, "week-2027-01-11"), (7, "week-2027-01-11"), (8, "week-2027-01-11"),
                         (10, "week-2027-01-11"), (12, "week-2027-01-11")]:
            now = datetime(2027, 1, day, tzinfo=engine.JST)
            self.assertEqual(engine.weekly_target(self.config, now), ("2027-01", key))
        now = datetime(2027, 4, 30, tzinfo=engine.JST)
        self.assertEqual(engine.weekly(now)["item"]["text"], "2027/05/06\n\n休止")
        self.config["closed"] = ["2027-05-06", "2027-05-07"]
        with self.assertRaisesRegex(ValueError, "全休"):
            engine.weekly_target(self.config, now)
        self.assertEqual(
            engine.weekly_target(self.config, datetime(2027, 12, 31, tzinfo=engine.JST)),
            ("2028-01", "week-2028-01-03"),
        )

    def test_schedule_requires_explicit_request(self):
        self.context.pop("schedule_requested")
        self.attempt()
        self.attempt(mode="immediate", scope="week")
        self.assertFalse(self.api.mock_calls)
        self.attempt(mode="immediate", scope=self.key)
        self.api.immediate.assert_called_once()
        self.api.schedule.assert_not_called()

    def test_already_posted_on_slack(self):
        context = dict(self.context, mode="immediate", scope=self.key, posted=[self.key])
        with self.assertRaisesRegex(ValueError, "Slackに投稿済み"):
            engine.claim(self.snapshot, self.key, context, self.now)
        self.attempt(**context)
        self.assertFalse(self.api.mock_calls)

    def test_reservation_and_unknown_are_not_posted(self):
        engine.save(self.path / "destination.json", {"workspace": "lab", "channel": "test"})
        ticket = engine.claim(self.snapshot, self.key, self.context, self.now)
        now = datetime(2027, 1, 4, 23, 59, tzinfo=engine.JST)
        result = engine.weekly(now)
        self.assertIn("結果は未確認", result["notice"])
        self.assertNotIn("投稿済み", result["notice"])
        engine.confirm(ticket["id"], "scheduled")
        result = engine.weekly(now)
        self.assertIn("予約済み", result["notice"])
        self.assertNotIn("投稿済み", result["notice"])
        self.now = now
        self.attempt(**result["context"])
        self.assertFalse(self.api.mock_calls)
