import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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
            engine.init(None, year=2027)
            self.config = engine.load(engine.C)

    def test_calendar(self):
        self.assertTrue((skill / "SKILL.md").exists())
        self.assertFalse(self.config["ready"])
        rows = engine.plan(self.config)
        self.assertEqual(len(rows), 52)
        self.assertEqual(rows[0][1], "1/4週")
        self.assertEqual(rows[1][1], "1/12週")
        self.assertEqual(rows[0][3].isoformat(), "2027-01-04T09:00:00+09:00")
        self.assertEqual(rows[0][2]["実験室"], rows[10][2]["実験室"])
        self.assertEqual(rows[0][2]["居室"], rows[7][2]["居室"])

    def test_skip(self):
        rows = engine.plan(self.config)
        self.config["skip"] = ["2027-01-04"]
        changed = engine.plan(self.config)
        self.assertFalse(changed[0][2])
        self.assertEqual(changed[1][2], rows[0][2])

    def test_invalid_counts(self):
        self.config["rosters"]["2027-01-04"]["居室"]["counts"] = [2, 2, 2]
        with self.assertRaises(ValueError):
            engine.plan(self.config)


FIXTURE = root / "tests/fixtures/cleaning-history-fixture-2026.md"


def ids(groups):
    return "/".join(" ".join(n[1:] for n in group) for group in groups)


class History(unittest.TestCase):
    def setUp(self):
        self.weeks = engine.audit(FIXTURE)

    def test_all_rows(self):
        dates = "09-28 10-05 10-12 10-19 10-26 11-02 11-09 11-16 11-24 11-30 12-07 12-14 12-21"
        self.assertEqual([w["date"] for w in self.weeks], ["2026-" + s for s in dates.split()])
        self.assertEqual(self.weeks[8]["monday"], "2026-11-23")
        names = set()
        for room, counts, strikes, total in [
            ("実験室", "322 423 434 533 533 533 433 433 433 433 433 433 433", "2212212011111", 17),
            ("居室", "212 212 222 222 312 312 322 322 322 322 322 322 322", "2000112243114", 21),
        ]:
            rows = [w["rooms"][room] for w in self.weeks]
            self.assertEqual(sum(r["struck"] for r in rows), total)
            for data, c, s in zip(rows, counts.split(), strikes):
                self.assertEqual(data["counts"], list(map(int, c)))
                self.assertEqual(data["size"], sum(map(int, c)))
                self.assertEqual(data["struck"], int(s))
                names.update(data["names"])
                for group, cell in zip(data["tasks"].values(), data["cells"]):
                    self.assertEqual(
                        "・".join("（" + p["name"] + "）" if p["struck"] else p["name"] for p in group),
                        cell,
                    )
        self.assertEqual(names, {f"M{i:02}" for i in range(1, 18)})

    def test_changes(self):
        w = self.weeks
        self.assertEqual(w[1]["joined"], {"M13": "実験室", "M14": "実験室"})
        self.assertEqual(w[2]["joined"], {"M15": "実験室", "M16": "実験室", "M17": "居室"})
        self.assertTrue(w[1]["rooms"]["居室"]["rotation"])
        self.assertFalse(any(v["joined"] or v["left"] for v in w[3:]))
        for i, expected in [
            (3, [(False, True), (False, False)]),
            (4, [(True, False), (True, True)]),
            (5, [(True, False)] * 2),
        ]:
            self.assertEqual(
                [(r["rotation"], r["counts_changed"]) for r in w[i]["rooms"].values()], expected
            )
        self.assertEqual(
            w[6]["moved"],
            {
                **{key: ["居室", "実験室"] for key in ["M12", "M09"]},
                **{key: ["実験室", "居室"] for key in ["M03", "M05", "M06"]},
            },
        )

    def test_six_transitions_from_november_9(self):
        answers = [
            ("15 01 12 04/16 02 13/14 09 07", "17 03 05/06 08/11 10"),
            ("01 12 04 16/02 13 14/09 07 15", "03 05 06/08 11/10 17"),
            ("12 04 16 02/13 14 09/07 15 01", "05 06 08/11 10/17 03"),
            ("04 16 02 13/14 09 07/15 01 12", "06 08 11/10 17/03 05"),
            ("16 02 13 14/09 07 15/01 12 04", "08 11 10/17 03/05 06"),
            ("02 13 14 09/07 15 01/12 04 16", "11 10 17/03 05/06 08"),
        ]
        for room, expected in zip(("実験室", "居室"), zip(*answers)):
            seed = self.weeks[6]["rooms"][room]
            names = seed["names"]
            for i, answer in enumerate(expected, 7):
                names = engine.rotate(names)
                self.assertEqual(ids(engine.split(names, seed["counts"])), answer)
                actual = self.weeks[i]["rooms"][room]
                self.assertTrue(actual["rotation"])
                self.assertFalse(actual["counts_changed"])
                self.assertEqual(names, actual["names"])

    def test_invalid_input(self):
        original = FIXTURE.read_text()
        row = next(l for l in original.splitlines() if l.startswith("| 10/05"))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.md"
            path.write_bytes(original.replace("\n", "\r\n").encode())
            self.assertEqual(engine.audit(path), self.weeks)
            for replacement in (
                "",
                row + "\n" + row,
                row.replace("10/05", "02/30"),
                row + " x |",
                row.replace("M02", ""),
                row.replace("（", ""),
                row.replace("M02", "M03"),
                row.replace("M02", "M09"),
            ):
                path.write_text(original.replace(row, replacement))
                with self.assertRaisesRegex(ValueError, "行"):
                    engine.audit(path)


class Local(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        p = patch.multiple(engine, L=self.path, C=self.path / "2027.json")
        p.start()
        self.addCleanup(p.stop)
        engine.init(FIXTURE)
        self.config = engine.load(engine.C)


class Calendar(Local):
    def test_january(self):
        expected = [
            ("1/4週", "13 14 09 07/15 01 12/04 16 02", "10 17 03/05 06/08 11"),
            ("1/12週", "14 09 07 15/01 12 04/16 02 13", "17 03 05/06 08/11 10"),
            ("1/18週", "09 07 15 01/12 04 16/02 13 14", "03 05 06/08 11/10 17"),
            ("1/25週", "07 15 01 12/04 16 02/13 14 09", "05 06 08/11 10/17 03"),
        ]
        rows = engine.month_rows(self.config, "2027-01")
        self.assertEqual([(r[1], ids(r[2]["実験室"]), ids(r[2]["居室"])) for r in rows], expected)
        self.assertNotIn("（", engine.body(rows[0]))
        with self.assertRaises(ValueError):
            engine.init(None, year=2027)
        self.assertEqual(engine.load(engine.C), self.config)

    def test_times(self):
        items = engine.preview("2027-01")["items"] + engine.preview("2027-02")["items"][:1]
        self.assertEqual(
            [(j["key"], j["jst"]) for j in items],
            [
                ("week-2027-01-04", "2027-01-04T09:00:00+09:00"),
                ("week-2027-01-11", "2027-01-12T09:00:00+09:00"),
                ("week-2027-01-18", "2027-01-18T09:00:00+09:00"),
                ("week-2027-01-25", "2027-01-25T09:00:00+09:00"),
                ("week-2027-02-01", "2027-02-01T09:00:00+09:00"),
            ],
        )

    def test_calendar_changes(self):
        rows = engine.plan(self.config)
        shifted = engine.plan(dict(self.config, closed=["2027-01-04"]))
        self.assertEqual(shifted[0][3].isoformat(), "2027-01-05T09:00:00+09:00")
        self.assertEqual(engine.body(shifted[0]).splitlines()[0], "2027/01/05")
        self.assertEqual(shifted[0][1:3], ("1/5週", rows[0][2]))
        self.assertEqual(engine.body(rows[17]), "2027/05/06\n\n休止")
        force = dict(self.config, force=["2027-05-03"])
        changed = engine.plan(force)
        self.assertEqual(changed[17][2], rows[18][2])
        self.assertEqual(changed[18][2], rows[19][2])
        opened = engine.plan(dict(self.config, opened=["2027-05-05"]))
        self.assertEqual(opened[17][1], "5/5週")
        self.assertEqual(opened[17][2], changed[17][2])
        self.assertEqual(opened[18:], changed[18:])
        closed = ["2027-05-06", "2027-05-07"]
        full = engine.plan(dict(self.config, closed=closed))
        self.assertIsNone(full[17][3])
        self.assertEqual(full[18], rows[18])
        for bad in (
            dict(force, closed=closed),
            dict(force, skip=force["force"]),
            dict(force, skip=["2027-05-04"]),
        ):
            with self.assertRaises(ValueError):
                engine.plan(bad)
        cross = dict(self.config, closed=["2027-05-31"])
        self.assertEqual(engine.month_rows(cross, "2027-06")[0][1], "6/1週")

    def test_join(self):
        rows = engine.plan(self.config)
        names = sum(rows[2][2]["実験室"], []) + ["M18"]
        self.config["rosters"]["2027-01-18"] = {"実験室": {"names": names, "counts": [5, 3, 3]}}
        changed = engine.plan(self.config)
        self.assertEqual(changed[:2], rows[:2])
        self.assertEqual(changed[2][2]["居室"], rows[2][2]["居室"])
        self.assertEqual(changed[2][2]["実験室"][0], names[:5])
        names.pop()
        with self.assertRaises(ValueError):
            engine.plan(self.config)

    def test_message(self):
        self.assertEqual(
            engine.preview("2027-01")["items"][0]["text"],
            """2027/01/04

実験室
ピペット, 器具, 溶媒: M13
ピペット, 器具, 溶媒: M14
ピペット, 器具, 溶媒: M09
ピペット, 器具, 溶媒: M07
イオン交換水, エバポ: M15
イオン交換水, エバポ: M01
イオン交換水, エバポ: M12
掃除機, ごみ捨て: M04
掃除機, ごみ捨て: M16
掃除機, ごみ捨て: M02

居室
掃除機: M10
掃除機: M17
掃除機: M03
水道: M05
水道: M06
クイックルワイパー, はたき: M08
クイックルワイパー, はたき: M11""",
        )

    def test_archive_and_departure(self):
        weeks = engine.audit(self.path / "history-2026.json")
        self.assertEqual(weeks[-1]["rooms"]["居室"]["struck"], 4)
        archive = self.path / "legacy.json"
        engine.save(
            archive,
            {
                "実験室": {"12/14": [["A", "B"], ["C"], ["D"]], "12/21": [["B"], ["C"], ["D"]]},
                "居室": {"12/14": [["E"], ["F"], ["G"]], "12/21": [["F"], ["G"], ["E"]]},
            },
        )
        self.assertEqual(engine.audit(archive, year=2026)[1]["left"], {"A": "実験室"})

    def test_full_closure_and_long_names(self):
        self.config["closed"] = [f"2027-01-0{i}" for i in range(4, 9)]
        self.config["rosters"]["2027-01-04"]["実験室"]["names"][0] = "仮名" * 20
        engine.save(engine.C, self.config)
        snapshot = engine.preview("2027-01")
        self.assertNotIn("week-2027-01-04", [j["key"] for j in snapshot["items"]])
        self.assertIn("全休", engine.body(engine.plan(self.config)[0]))
        with engine.Image.open(self.path / "2027-01.png") as png:
            self.assertGreater(png.height, 900)
            png.verify()
