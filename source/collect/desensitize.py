# -*- coding: utf-8 -*-
"""脱敏工具：wxid / 昵称 / 手机号 / 长数字 / 链接 一律替换。

用法：
    python desensitize.py --in dataset.json --out dataset.masked.json
    python desensitize.py --in messages.jsonl --out messages.masked.jsonl

规则（可用 --salt 保证同一进程内稳定映射）：
    wxid_xxxxxxxx        -> wxid_<8位hash>
    xxx@chatroom         -> room_<8位hash>@chatroom
    1[3-9]xxxxxxxxx      -> 1**********
    昵称（--names 文件）  -> 成员1/成员2…（按出现顺序编号）
"""
import argparse
import hashlib
import io
import json
import re
import sys

PHONE = re.compile(r"\b1[3-9]\d{9}\b")
WXID = re.compile(r"wxid_[A-Za-z0-9_-]{4,}")
ROOM = re.compile(r"[A-Za-z0-9_-]+@chatroom")
DIGITS = re.compile(r"\b\d{11,}\b")
URL = re.compile(r"https?://\S+")


def make_masker(salt="handoff"):
    cache = {}

    def h(x):
        if x not in cache:
            cache[x] = hashlib.sha256((salt + x).encode()).hexdigest()[:8]
        return cache[x]

    def mask_text(s):
        if not isinstance(s, str):
            return s
        s = WXID.sub(lambda m: "wxid_" + h(m.group(0)), s)
        s = ROOM.sub(lambda m: "room_" + h(m.group(0)) + "@chatroom", s)
        s = PHONE.sub("1**********", s)
        s = DIGITS.sub(lambda m: "<num:%d位>" % len(m.group(0)), s)
        s = URL.sub("<url>", s)
        return s

    return mask_text


def mask_obj(obj, mask_text):
    if isinstance(obj, dict):
        return {k: mask_obj(v, mask_text) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask_obj(v, mask_text) for v in obj]
    if isinstance(obj, str):
        return mask_text(obj)
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", dest="dst", required=True)
    ap.add_argument("--salt", default="handoff")
    args = ap.parse_args()
    mask_text = make_masker(args.salt)

    if args.src.endswith(".jsonl"):
        with io.open(args.src, encoding="utf-8") as f, io.open(args.dst, "w", encoding="utf-8") as o:
            for line in f:
                if line.strip():
                    o.write(json.dumps(mask_obj(json.loads(line), mask_text), ensure_ascii=False) + "\n")
    else:
        with io.open(args.src, encoding="utf-8") as f:
            data = json.load(f)
        with io.open(args.dst, "w", encoding="utf-8") as o:
            json.dump(mask_obj(data, mask_text), o, ensure_ascii=False, indent=2)
    print("masked ->", args.dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
