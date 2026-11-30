# -*- coding: utf-8 -*-
"""列出所有群：群 wxid、群名、群主、成员数（只读）。

用法：
    python collect_groups.py --out groups.json
    python collect_groups.py --db-dir D:\\WeChatData --account wxid_xxx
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="groups.json")
    ap.add_argument("--db-dir", default=None)
    ap.add_argument("--account", default=None)
    args = ap.parse_args()

    db = open_db(args.db_dir, args.account)
    info = db.get_self_info() or {}
    rows = db.get_groups() or []
    out = {
        "collected_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source_account": info.get("username") or info.get("wxid"),
        "account_nick": info.get("nick_name") or info.get("nickname"),
        "group_count": len(rows),
        "groups": [
            {
                "group_id": g.get("username"),
                "group_name": g.get("name"),
                "owner_id": g.get("owner"),
                "member_count": g.get("member_count"),
            }
            for g in rows
        ],
    }
    with io.open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("groups=%d -> %s" % (len(rows), os.path.abspath(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
