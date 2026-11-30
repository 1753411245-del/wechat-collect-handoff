# -*- coding: utf-8 -*-
"""按时间范围批量导出多个群的消息为单个 JSON（只读）。

不依赖水位线，适合"补采/回溯"某几天的数据：
    python export_dataset.py --groups 123@chatroom,456@chatroom \
        --start 2026-11-20 --end 2026-11-22 --per-chat 2000 --out dataset.json
"""
import argparse
import datetime as dt
import io
import json
import os
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def open_db(db_dir=None, account=None):
    from wechatauto import WeChatDB
    kw = {}
    if db_dir:
        kw["db_dir"] = db_dir
    if account:
        kw["account"] = account
    return WeChatDB(**kw)


def ts_of(day):
    return int(time.mktime(dt.datetime.strptime(day, "%Y-%m-%d").timetuple()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--groups", required=True)
    ap.add_argument("--start", default=None, help="YYYY-MM-DD，含当天 00:00")
    ap.add_argument("--end", default=None, help="YYYY-MM-DD，含当天 23:59")
    ap.add_argument("--per-chat", type=int, default=2000)
    ap.add_argument("--out", default="dataset.json")
    ap.add_argument("--db-dir", default=None)
    ap.add_argument("--account", default=None)
    args = ap.parse_args()

    start = ts_of(args.start) if args.start else 0
    end = (ts_of(args.end) + 86400) if args.end else int(time.time()) + 86400
    chats = [c.strip() for c in args.groups.split(",") if c.strip()]

    db = open_db(args.db_dir, args.account)
    info = db.get_self_info() or {}
    dataset = {
        "meta": {
            "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "source_account": info.get("username") or info.get("wxid"),
            "range_start": args.start,
            "range_end": args.end,
            "groups": chats,
            "timezone": "Asia/Shanghai",
        },
        "chats": {},
    }
    for chat in chats:
        try:
            msgs = list(db.get_messages(chat, limit=args.per_chat) or [])
        except Exception as e:  # noqa: BLE001
            dataset["chats"][chat] = {"error": repr(e), "messages": []}
            continue
        kept = [m for m in msgs if start <= int(m.get("create_time") or 0) < end]
        kept.sort(key=lambda m: int(m.get("sort_seq") or 0))
        dataset["chats"][chat] = {
            "group_name": db.get_nickname(chat) if hasattr(db, "get_nickname") else chat,
            "count": len(kept),
            "messages": [
                {
                    "message_id": m.get("local_id"),
                    "shard": m.get("shard"),
                    "sort_seq": m.get("sort_seq"),
                    "message_type": m.get("type"),
                    "sender_id": m.get("sender_username") or m.get("sender_id"),
                    "content": m.get("content"),
                    "timestamp": m.get("create_time"),
                    "datetime": dt.datetime.fromtimestamp(int(m.get("create_time") or 0))
                                    .strftime("%Y-%m-%d %H:%M:%S"),
                }
                for m in kept
            ],
        }
        print("[ok] %s: %d" % (chat, len(kept)))

    with io.open(args.out, "w", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, indent=2)
    print("-> %s" % os.path.abspath(args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
