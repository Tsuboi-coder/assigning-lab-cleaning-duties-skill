# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow>=10", "tzdata", "jpholiday>=1.0"]
# ///
"""Offline cleaning calendar, review snapshots and connector ledger."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import jpholiday
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont

L = Path(__file__).resolve().parents[4] / "local"
C = L / "config.json"
JST = ZoneInfo("Asia/Tokyo")
DAY = timedelta(days=1)
TASKS = {
    "実験室": ["ピペット・器具・溶媒", "イオン交換水・エバポ", "掃除機・ごみ捨て"],
    "居室": ["掃除機", "水道", "クイックルワイパー・はたき"],
}


def config_path():
    paths = set(L.glob("[0-9][0-9][0-9][0-9].json"))
    if C.exists():
        paths.add(C)
    if len(paths) > 1:
        raise ValueError("設定ファイルが複数あります。使用する名簿を確認してください")
    return next(iter(paths), C)


@lru_cache(maxsize=64)
def holidays(year):
    return frozenset(day for day, _ in jpholiday.year_holidays(year))


def first_monday(year):
    first = date(year, 1, 1)
    return first + (-first.weekday() % 7) * DAY


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2)


def save(path, data, *, create=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(dump(data).encode())
    try:
        if create:
            os.link(tmp, path)
        else:
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def rotate(names, n=1):
    k = n % len(names)
    return names[k:] + names[:k]


def split(names, counts):
    a, b, _ = counts
    return [names[:a], names[a : a + b], names[a + b :]]


def valid_name(name):
    return (
        isinstance(name, str)
        and name
        and name == name.strip()
        and not re.search(r"[（）()<>@~|\r\n]|^[UW][A-Z0-9]{8,}$", name)
    )


def history_lines(path):
    if path.suffix != ".json":
        return path.read_text(encoding="utf-8-sig").splitlines()
    # Older archives store three name arrays per room/date. Never infer missing marks.
    archive = load(path)
    lines = []
    for room in TASKS:
        lines.append("### " + room)
        if isinstance(archive, list):
            rows = [
                (w["date"], w["rooms"][room]["cells"])
                for w in archive
            ]
        else:
            rows = [
                (day, ["・".join(group) for group in groups]) for day, groups in archive[room].items()
            ]
        lines.extend("|" + "|".join([day, *cells]) + "|" for day, cells in rows)
    return lines


def parse_history(path, year=None):
    lines = history_lines(path)
    if year is None:
        hints = {int(y) for text in [path.stem, *[l for l in lines if l.startswith("# ")]]
                 for y in re.findall(r"(?<![0-9])([12][0-9]{3})(?![0-9])", text)}
        if len(hints) == 1:
            year = hints.pop()
    tables = {room: {} for room in TASKS}
    room = None
    for line, raw in enumerate(lines, 1):
        row = raw.strip()
        if row.startswith("#"):
            match = re.fullmatch(r"###\s+(実験室|居室)", row)
            room = match[1] if match else None
            continue
        if room and re.match(r"^(?:\d{4}[/-])?\d{1,2}[/-]\d{1,2}\s*\|", row):
            row = "|" + row
        if not room or not row.startswith("|"):
            continue
        cells = [c.strip() for c in row[1:].removesuffix("|").split("|")]
        where = f"{line}行 {room}"
        if cells[0] in ("当番日", "日付", "週") or all(re.fullmatch(":?-+:?", c) for c in cells):
            continue
        if len(cells) != 4:
            raise ValueError(f"{where} 列数異常")
        token = cells[0].replace("-", "/")
        if re.fullmatch(r"\d{1,2}/\d{1,2}", token):
            if year is None:
                raise ValueError(f"{where} 履歴年を --history-year で指定してください")
            token = f"{year}/{token}"
        try:
            d = datetime.strptime(token, "%Y/%m/%d").date()
        except ValueError:
            raise ValueError(f"{where} 不正日付") from None
        if d in tables[room]:
            raise ValueError(f"{where} 日付重複 {d}")
        groups = []
        for cell in cells[1:]:
            group = []
            for token in cell.split("・"):
                token = token.strip()
                struck = token.startswith("（") and token.endswith("）")
                name = token[1:-1] if struck else token
                if not valid_name(name):
                    raise ValueError(f"{where} 空名・不正な名前または括弧破損")
                group.append({"name": name, "struck": struck})
            groups.append(group)
        tables[room][d] = {
            "line": line,
            "cells": cells[1:],
            "tasks": dict(zip(TASKS[room], groups)),
            "counts": list(map(len, groups)),
            "names": [p["name"] for g in groups for p in g],
            "struck": sum(p["struck"] for g in groups for p in g),
        }
    return tables


def audit(path, year=None):
    tables = parse_history(Path(path), year)
    dates = sorted(set().union(*tables.values()))
    if not dates:
        raise ValueError("履歴表がありません")
    weeks, previous, seen = [], {}, set()
    for d in dates:
        monday = d - DAY * d.weekday()
        rooms = {}
        current = {}
        line = next(t[d]["line"] for t in tables.values() if d in t)
        if monday in seen:
            raise ValueError(f"{line}行 {d} 同一週の重複")
        seen.add(monday)
        for room, table in tables.items():
            if d not in table:
                raise ValueError(f"{line}行 {d} {room} 欠落")
            data = rooms[room] = table[d]
            for name in data["names"]:
                if name in current:
                    raise ValueError(f"{data['line']}行 {d} {room} 重複名・二重所属")
                current[name] = room
            prior = weeks[-1]["rooms"][room] if weeks else None
            data.update(
                size=len(data["names"]),
                rotation=rotate(prior["names"]) == data["names"] if prior else None,
                counts_changed=prior["counts"] != data["counts"] if prior else None,
            )
        weeks.append(
            {
                "date": str(d),
                "monday": str(monday),
                "rooms": rooms,
                "joined": {n: r for n, r in current.items() if n not in previous} if previous else {},
                "left": {n: r for n, r in previous.items() if n not in current},
                "moved": {
                    n: [previous[n], r] for n, r in current.items() if n in previous and previous[n] != r
                },
            }
        )
        previous = current
    return weeks


def init(history, year=None, history_year=None, start=None):
    if config_path().exists():
        raise ValueError("初期化済み。既存設定・履歴を保持します")
    if not history and history_year is not None:
        raise ValueError("履歴ファイルが必要です")
    if start and year is not None:
        raise ValueError("--year と --start は同時に指定できません")
    roster = {}
    if history:
        weeks = audit(Path(history), history_year)
        last = date.fromisoformat(weeks[-1]["date"])
        archive = L / f"history-{last.year}.json"
        if archive.exists():
            raise ValueError("既存履歴を保持します")
        if year is None:
            year = last.year + 1
        for room, data in weeks[-1]["rooms"].items():
            roster[room] = {"names": rotate(data["names"]), "counts": data["counts"]}
    else:
        for room, counts in zip(TASKS, ([4, 3, 3], [3, 2, 2])):
            roster[room] = {
                "names": [room[0] + str(i + 1) for i in range(sum(counts))],
                "counts": counts,
            }
    if start is None:
        start = first_monday(year if year is not None else datetime.now(JST).year)
    if start.weekday() or (history and start <= last):
        raise ValueError("開始日は最終履歴より後の月曜日を指定してください")
    config = {
        "ready": False,
        "closed": [],
        "opened": [],
        "skip": [],
        "force": [],
        "rosters": {str(start): roster},
    }
    plan(config)
    if history:
        save(archive, weeks, create=True)
    save(C, config, create=True)


def plan(config, through_year=None):
    closed, opened, skip, force, changes = (
        set(map(date.fromisoformat, config[k])) for k in ("closed", "opened", "skip", "force", "rosters")
    )
    if closed & opened or skip & force:
        raise ValueError("カレンダー指定が競合しています")
    if not changes:
        raise ValueError("開始週の名簿が必要です")
    start = min(changes)
    if any(d.weekday() or d < start for d in skip | force | changes):
        raise ValueError("編成・skip・force は開始週以降の月曜指定")
    end_year = start.year if through_year is None else through_year
    if end_year < start.year or end_year >= 9999:
        raise ValueError("対象年を確認してください")
    end = date(end_year + 1, 1, 1)
    rows, active = [], {}
    for offset in range(0, (end - start).days, 7):
        mon = start + offset * DAY
        updates = config["rosters"].get(str(mon), {})
        if set(updates) - TASKS.keys():
            raise ValueError(f"{mon} 不明な所属")
        active.update(updates)
        seen = set()
        for room in TASKS:
            if room not in active:
                raise ValueError(f"{mon} {room} 名簿なし")
            names, counts = active[room]["names"], active[room]["counts"]
            if (
                not isinstance(names, list)
                or len(counts) != 3
                or any(type(c) is not int or c < 1 for c in counts)
                or sum(counts) != len(names)
                or not all(map(valid_name, names))
                or len(set(names)) != len(names)
                or seen.intersection(names)
            ):
                raise ValueError(f"{mon} {room} 人数・名前・重複を確認")
            seen.update(names)
        days = sorted(
            ({d for d in (mon + j * DAY for j in range(5)) if d not in holidays(d.year)} - closed)
            | {d for d in opened if mon <= d < mon + 7 * DAY}
        )
        if not days and mon in force:
            raise ValueError(f"{mon} 全休の強制実施不可")
        groups = {}
        if mon in force or (len(days) >= 3 and mon not in skip):
            for room, spec in active.items():
                groups[room] = split(spec["names"], spec["counts"])
                active[room] = dict(spec, names=rotate(spec["names"]))
        first = days[0] if days else mon
        when = datetime.combine(first, datetime.min.time(), JST).replace(hour=9)
        rows.append((mon, f"{first.month}/{first.day}週", groups, when if days else None, first))
    return rows


def body(row):
    _, _, groups, when, first = row
    lines = [first.strftime("%Y/%m/%d")]
    if not groups:
        lines.extend(["", "休止" if when else "全休"])
    for room, tasks in groups.items():
        lines.extend(["", room])
        for task, names in zip(TASKS[room], tasks):
            label = task.replace("・", ", ")
            lines.extend(f"{label}: {name}" for name in names)
    return "\n".join(lines)


def month_rows(config, month):
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("YYYY-MM を指定")
    if config["rosters"] and month < min(config["rosters"])[:7]:
        raise ValueError("開始月より前の当番は計算できません")
    return [r for r in plan(config, int(month[:4])) if str(r[4])[:7] == month]


def render(rows, month, path):
    fonts = [
        os.environ.get("JP_FONT"),
        "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
    ]
    font = next((p for p in fonts if p and Path(p).is_file()), None)
    if not font:
        raise ValueError("JP_FONT に日本語フォントを指定してください")
    title, heading, normal = [ImageFont.truetype(font, s) for s in (42, 29, 25)]
    ink, teal = "#17334b", "#006d66"
    width = max(460, int(max(normal.getlength(t) for ts in TASKS.values() for t in ts)) + 44)
    day_width = 200
    w = day_width + 3 * width + 64
    commands = []
    y = 118
    for room, tasks in TASKS.items():
        commands.append((32, y, w - 32, y + 70, room, heading, teal, "white"))
        for j, task in enumerate(tasks):
            x = 32 + day_width + j * width
            commands.append((x, y, x + width, y + 70, task, normal, teal, "white"))
        y += 70
        for i, (_, label, groups, when, _) in enumerate(rows):
            bg = "#edf4f6" if i % 2 == 0 else "#f8fafb"
            wrapped = []
            for group in groups.get(room, []):
                lines = [""]
                for ch in "、".join(group):
                    if normal.getlength(lines[-1] + ch) > width - 42:
                        lines.append("")
                    lines[-1] += ch
                wrapped.append("\n".join(lines))
            height = 72 + 42 * max((s.count("\n") for s in wrapped), default=0)
            if not groups:
                wrapped = ["休止" if when else "全休"]
                bg = "#fff0db"
            commands.append((32, y, 32 + day_width, y + height, label, heading, bg, ink))
            for j, text in enumerate(wrapped):
                x = 32 + day_width + j * width
                commands.append(
                    (
                        x,
                        y,
                        x + width if groups else w - 32,
                        y + height,
                        text,
                        normal,
                        bg,
                        ink if groups else "#964611",
                    )
                )
            y += height
        y += 32
    image = Image.new("RGB", (w, y), "white")
    draw = ImageDraw.Draw(image)
    draw.text((36, 28), f"掃除当番表    {month[:4]}年{int(month[-2:])}月", font=title, fill=ink)
    for x, y, right, bottom, text, f, bg, fg in commands:
        draw.rectangle((x, y, right - 2, bottom - 2), fill=bg)
        draw.multiline_text((x + 18, y + 16), text, font=f, fill=fg, spacing=9)
    image.save(path)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def jobs(config, month):
    rows = month_rows(config, month)
    items = []
    for row in rows:
        if row[3]:
            items.append(
                {"key": "week-" + str(row[0]), "at": int(row[3].timestamp()), "text": body(row)}
            )
    for item in items:
        item["jst"] = datetime.fromtimestamp(item["at"], JST).isoformat()
    items.sort(key=lambda j: j["at"])
    signature = digest(dump(config).encode())
    return {
        "month": month,
        "config": signature,
        "items": items,
        "review": digest(dump([signature, items]).encode()),
    }


def preview(month):
    config = load(config_path())
    rows = month_rows(config, month)
    render(rows, month, L / (month + ".png"))
    snapshot = jobs(config, month)
    save(L / (month + "-jobs.json"), snapshot)
    return snapshot


def select(snapshot, scope):
    return [
        j for j in snapshot["items"]
        if j["key"].startswith("week-") and "file" not in j and scope in ("week", j["key"])
    ]


def weekly_target(config, now):
    today = now.astimezone(JST).date()
    # Select by calendar date only. Delivery history must never advance the target.
    horizon = (today + 14 * DAY).year
    row = next((r for r in plan(config, horizon) if r[4] >= today), None)
    if row is None or row[0] > today + 7 * DAY:
        raise ValueError("対象週は名簿の運用範囲外です")
    if not row[3]:
        raise ValueError(f"{row[0]}週は全休のため投稿しません")
    return str(row[4])[:7], "week-" + str(row[0])


def destination():
    path = L / "destination.json"
    settings = load(path) if path.exists() else {}
    return {k: settings.get(k) for k in ("workspace", "channel")}


def weekly(now=None):
    """Prepare one text candidate. No claim or external operation."""
    config = load(config_path())
    month, key = weekly_target(config, now or datetime.now(JST))
    snapshot = jobs(config, month)
    save(L / (month + "-jobs.json"), snapshot)
    item, = select(snapshot, key)
    target = destination()
    slot = json.dumps([target["workspace"], target["channel"], key])
    notice = duplicate_notice(read_ledger()["entries"].get(slot, []), item, {})
    return {
        "month": month,
        "item": {"key": key, "text": item["text"]},
        "ready": config["ready"],
        "notice": notice,
        "context": {**target, "scope": key, "mode": "immediate",
                    "weekly": True, "review": snapshot["review"]},
    }


def identity(context, key):
    if not all(
        isinstance(context.get(k), str) and context[k].strip() for k in ("workspace", "channel", "actor")
    ):
        raise ValueError("本人と宛先を確定してください")
    return json.dumps([context["workspace"], context["channel"], key])


def read_ledger():
    path = L / "connector-ledger.json"
    ledger = load(path) if path.exists() else {"entries": {}}
    if not isinstance(ledger, dict) or not isinstance(ledger.get("entries"), dict):
        raise TypeError("未知の台帳形式。旧予約を照合してください")
    return ledger


def duplicate_notice(history, item, context):
    key = item["key"]
    label = item["text"].splitlines()[0] + "週"
    last = history[-1] if history else {}
    accepted = last.get("status") == "accepted"
    if key in context.get("posted", []) or (accepted and last["mode"] == "immediate"):
        return f"{label}の掃除当番はSlackに投稿済みです。再投稿しません。"
    if key in context.get("reserved", []) or (accepted and last["mode"] == "schedule"):
        return f"{label}の掃除当番は予約済みです。配信結果は未確認のため再送しません。"
    if last and last["status"] != "released":
        return f"{label}の投稿結果は未確認です。再送せずSlackと台帳を照合してください。"
    if context.get("suspected"):
        return f"{label}の投稿状況を確認できないため送信を保留します。"
    return None


def record(change):
    path = L / "connector-ledger.json"
    with (L / "connector.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = read_ledger()
        result = change(ledger["entries"])
        save(path, ledger)
        return result


def claim(snapshot, key, context, now=None):
    """Return a single-use local ticket only after persisting pending."""
    if not key.startswith("week-") or context.get("scope") not in ("week", key):
        raise ValueError("Slackに送れるのは週次本文のみです。月間表はローカル専用です")
    slot = identity(context, key)
    mode = context.get("mode")
    if mode == "schedule" and context.get("schedule_requested") is not True:
        raise ValueError("予約には今回の明示的な予約依頼が必要です")
    if mode == "immediate" and context["scope"] != key:
        raise ValueError("即時投稿は指定した1週分に限ります")
    if (
        context.get("self_verified") is not True
        or context.get("internal") is not True
        or mode not in ("schedule", "immediate")
        or context.get(mode) is not True
        or not select(snapshot, context.get("scope"))
        or context.get("remote") not in ("checked", "unavailable")
    ):
        raise ValueError("本人・範囲・連携機能・予約状況を確認してください")
    if context["remote"] == "unavailable" and context.get("sole_device") is not True:
        raise ValueError("別端末の予約未確認")

    def reserve(entries):
        timestamp = now or datetime.now(JST)
        config = load(config_path())
        if config["ready"] is not True:
            raise ValueError("ready が無効です")
        if context.get("weekly"):
            if (mode != "immediate" or context["scope"] != key
                    or (snapshot["month"], key) != weekly_target(config, timestamp)
                    or any(context[k] != value for k, value in destination().items())
                    or context.get("review") != snapshot["review"]):
                raise ValueError("対象週・投稿先・本文を再確認してください")
        fresh = jobs(config, snapshot["month"])
        chosen = [j for j in select(snapshot, context["scope"]) if j["key"] == key]
        if len(chosen) != 1 or snapshot["config"] != fresh["config"] or chosen[0] not in fresh["items"]:
            raise ValueError("対象・設定・内容を再プレビューしてください")
        item = chosen[0]
        history = entries.setdefault(slot, [])
        notice = duplicate_notice(history, item, context)
        if notice:
            raise ValueError(notice)
        if mode == "schedule" and not (
            timestamp.timestamp() < item["at"] <= context.get("latest", 0)
            and item["at"] >= context.get("earliest", 0)
        ):
            raise ValueError("過去または予約範囲外")
        old = L / "ledger.json"
        if old.exists() and load(old) and context.get("legacy_clear") != key:
            raise ValueError("旧台帳と予約の照合が必要です")
        ticket = {
            "id": uuid4().hex,
            "status": "pending",
            "actor": context["actor"],
            "mode": mode,
            "item": item,
            "config": snapshot["config"],
            "claimed": timestamp.isoformat(),
            "remote": context["remote"],
            "legacy_clear": context.get("legacy_clear"),
        }
        history.append(ticket)
        return ticket

    return record(reserve)


def finish(ticket_id, receipt=None, *, cancelled=False):
    def update(entries):
        for history in entries.values():
            if not history or history[-1]["id"] != ticket_id:
                continue
            ticket = history[-1]
            if cancelled and ticket["status"] in ("pending", "accepted"):
                ticket.update(status="released", released=datetime.now(JST).isoformat())
            elif ticket["status"] == "pending" and receipt and receipt.strip():
                ticket.update(
                    status="accepted", receipt=receipt, confirmed=datetime.now(JST).isoformat()
                )
            else:
                raise ValueError("状態または受付IDが不正です")
            return ticket
        raise ValueError("対象のclaimがありません")

    return record(update)


def confirm(ticket_id, receipt):
    return finish(ticket_id, receipt)


def send(*args, **kwargs):
    raise ValueError("直接送信は廃止。preview と本人連携の claim / confirm を使用してください")


schedule = upload = send


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("weekly")
    p = sub.add_parser("init")
    p.add_argument("history", nargs="?")
    p.add_argument("--year", type=int, help="当番を開始する年")
    p.add_argument("--start", type=date.fromisoformat, help="開始週の月曜 YYYY-MM-DD")
    p.add_argument("--history-year", type=int, help="年を省略した履歴の日付に使う年")
    p = sub.add_parser("audit")
    p.add_argument("history", type=Path)
    p.add_argument("--json", action="store_true")
    p.add_argument("--history-year", "--year", type=int)
    for name in ("preview", "jobs", "claim"):
        p = sub.add_parser(name)
        p.add_argument("month")
        if name == "claim":
            p.add_argument("key")
            p.add_argument("context", type=Path)
    p = sub.add_parser("confirm")
    p.add_argument("ticket")
    p.add_argument("receipt")
    p = sub.add_parser("release")
    p.add_argument("ticket")
    p.add_argument("--user-verified-absent", action="store_true", required=True)
    if (
        sys.argv[1:2]
        and sys.argv[1] in ("schedule", "upload", "send")
        or any(a in ("--send", "--replace") for a in sys.argv[1:])
    ):
        parser.error("直接送信は廃止。preview と本人連携の claim / confirm を使用してください")
    args = parser.parse_args()
    try:
        if args.command == "init":
            init(args.history, args.year, args.history_year, args.start)
        elif args.command == "weekly":
            print(dump(weekly()))
        elif args.command == "audit":
            weeks = audit(args.history, args.history_year)
            if args.json:
                print(dump(weeks))
            else:
                for w in weeks:
                    print(w["date"], "加入", w["joined"], "離脱", w["left"], "移動", w["moved"])
                    for room, data in w["rooms"].items():
                        print(
                            room,
                            data["size"],
                            "枠",
                            data["counts"],
                            "取消線",
                            data["struck"],
                            "巡回一致",
                            data["rotation"],
                            "枠変更",
                            data["counts_changed"],
                        )
        elif args.command == "preview":
            print(dump(preview(args.month)))
        elif args.command in ("jobs", "claim"):
            month_rows(load(config_path()), args.month)
            snapshot = load(L / (args.month + "-jobs.json"))
            if any(not j["key"].startswith("week-") or "file" in j for j in snapshot["items"]):
                raise ValueError("旧形式の候補です。preview で週次本文を再生成してください")
            if args.command == "jobs":
                print(dump(snapshot))
            else:
                context = load(args.context)
                if context.get("review") != snapshot["review"] or snapshot["month"] != args.month:
                    raise ValueError("確認したプレビューを指定してください")
                print(dump(claim(snapshot, args.key, context)))
        elif args.command == "confirm":
            print(dump(confirm(args.ticket, args.receipt)))
        else:
            print(dump(finish(args.ticket, cancelled=True)))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
