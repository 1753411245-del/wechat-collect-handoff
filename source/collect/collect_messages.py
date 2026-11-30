# -*- coding: utf-8 -*-
"""按群增量采集消息（只读），JSONL 追加写 + 水位线持久化。

特性：
  - 用 sort_seq 作水位线（local_id 只在单分片内唯一，不能跨分片比较）
  - 水位线存 watermark.json，进程重启不重复采集
  - 单群读取失败重试 3 次（指数退避），失败写入 errors.jsonl 后继续下一个群
  - 输出 JSONL，每行一条消息，字段见 docs/samples 映射

用法：
    python collect_messages.py --groups 123@chatroom,456@chatroom --out msgs.jsonl
    python collect_messages.py --groups-file groups.txt --limit 200 --first-run-limit 50
"""
import argparse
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


def load_json(path, default):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def fetch(db, chat, since_seq, limit, retries=3):
    """取 sort_seq > since_seq 的消息；失败重试。"""
    last_err = None
    for attempt in range(retries):
        try:
            if since_seq and hasattr(db, "get_new_messages"):
                return list(db.get_new_messages(chat, since_seq=since_seq, limit=limit) or [])
            return list(db.get_messages(chat, limit=limit) or [])
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError("fetch failed for %s: %r" % (chat, last_err))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--groups", default="", help="逗号分隔的群 id")
    ap.add_argument("--groups-file", default="", help="每行一个群 id")
    ap.add_argument("--out", default="messages.jsonl")
    ap.add_argument("--watermark", default="watermark.json")
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--first-run-limit", type=int, default=50,
                    help="首次采集（无水位线）每群最多取多少条历史")
    ap.add_argument("--db-dir", default=None)
    ap.add_argument("--account", default=None)
    ap.add_argument("--sleep", type=float, default=0.2, help="群与群之间休眠，降低 IO 压力")
    args = ap.parse_args()

    chats = [c.strip() for c in args.groups.split(",") if c.strip()]
    if args.groups_file and os.path.exists(args.groups_file):
        with io.open(args.groups_file, encoding="utf-8") as f:
            chats += [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]

    db = open_db(args.db_dir, args.account)
    wm = load_json(args.watermark, {})
    errors = []

    total = 0
    with io.open(args.out, "a", encoding="utf-8") as out:
        for chat in chats:
            since = int(wm.get(chat, 0) or 0)
            try:
                msgs = fetch(db, chat, since, args.limit if since else args.first_run_limit)
            except Exception as e:  # noqa: BLE001
                errors.append({"group_id": chat, "error": repr(e), "ts": time.time()})
                print("[warn] %s: %r" % (chat, e))
                continue
            msgs.sort(key=lambda m: int(m.get("sort_seq") or 0))
            for m in msgs:
                row = {
                    "collected_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "group_id": chat,
                    "message_id": m.get("local_id"),
                    "shard": m.get("shard"),
                    "sort_seq": m.get("sort_seq"),
                    "message_type": m.get("type"),
                    "sender_id": m.get("sender_username") or m.get("sender_id"),
                    "content": m.get("content"),
                    "timestamp": m.get("create_time"),
                }
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                total += 1
            if msgs:
                wm[chat] = int(msgs[-1].get("sort_seq") or since)
            save_json(args.watermark, wm)
            print("[ok] %s: +%d (watermark=%s)" % (chat, len(msgs), wm.get(chat)))
            time.sleep(args.sleep)

    if errors:
        with io.open("errors.jsonl", "a", encoding="utf-8") as f:
            for e in errors:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print("total=%d chats=%d errors=%d -> %s" % (total, len(chats), len(errors),
                                                 os.path.abspath(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
