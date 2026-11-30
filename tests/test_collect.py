# -*- coding: utf-8 -*-
"""采集脚本逻辑测试（使用 tests/stub，不接触真实微信）。

验证：群列表导出 / 首轮采集 / 水位线增量 / 重复运行不重复 / 群间隔离 / 脱敏。
运行：python tests/test_collect.py
"""
import io
import json
import os
import subprocess
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLLECT = os.path.join(BASE, "source", "collect")
STUB = os.path.join(BASE, "tests", "stub")
ENV = dict(os.environ, PYTHONPATH=STUB, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")

FAILS = []


def check(name, cond, extra=""):
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + extra) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def run(script, *args, cwd=None):
    p = subprocess.run([sys.executable, os.path.join(COLLECT, script)] + list(args),
                       capture_output=True, text=True, env=ENV, cwd=cwd, timeout=120)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    tmp = tempfile.mkdtemp(prefix="handoff_")
    groups_out = os.path.join(tmp, "groups.json")
    msgs_out = os.path.join(tmp, "messages.jsonl")
    wm = os.path.join(tmp, "watermark.json")

    print("[1] 群列表")
    rc, out = run("collect_groups.py", "--out", groups_out)
    check("退出码 0", rc == 0, out)
    data = json.loads(io.open(groups_out, encoding="utf-8").read())
    check("群数量=2", data["group_count"] == 2, str(data["group_count"]))
    check("含成员数字段", data["groups"][0]["member_count"] == 42, str(data["groups"][0]))

    print("[2] 首轮采集（无水位线，取历史）")
    rc, out = run("collect_messages.py", "--groups", "111@chatroom,222@chatroom",
                  "--out", msgs_out, "--watermark", wm, "--first-run-limit", "50")
    check("退出码 0", rc == 0, out)
    rows = [json.loads(l) for l in io.open(msgs_out, encoding="utf-8") if l.strip()]
    check("共 3 条", len(rows) == 3, str(len(rows)))
    check("字段完整", all(k in rows[0] for k in
                          ("group_id", "message_id", "sort_seq", "message_type",
                           "sender_id", "content", "timestamp", "collected_at")))
    wm_data = json.loads(io.open(wm, encoding="utf-8").read())
    check("水位线已写", wm_data.get("111@chatroom") == 1002, str(wm_data))

    print("[3] 第二次运行（应零新增）")
    before = len(rows)
    rc, out = run("collect_messages.py", "--groups", "111@chatroom,222@chatroom",
                  "--out", msgs_out, "--watermark", wm)
    rows2 = [json.loads(l) for l in io.open(msgs_out, encoding="utf-8") if l.strip()]
    check("无重复采集", len(rows2) == before, "%d -> %d" % (before, len(rows2)))

    print("[4] 群间隔离")
    g1 = {r["message_id"] for r in rows2 if r["group_id"] == "111@chatroom"}
    g2 = {r["message_id"] for r in rows2 if r["group_id"] == "222@chatroom"}
    check("两群 id 不重叠", g1.isdisjoint(g2), "%s vs %s" % (g1, g2))

    print("[5] 脱敏")
    masked = os.path.join(tmp, "masked.jsonl")
    rc, out = run("desensitize.py", "--in", msgs_out, "--out", masked)
    text = io.open(masked, encoding="utf-8").read()
    check("退出码 0", rc == 0, out)
    check("无原始 wxid 残留", "wxid_farmer1" not in text and "wxid_selfacct" not in text)
    check("群 id 已替换", "111@chatroom" not in text, text[:120])
    check("仍保留消息结构", '"message_type"' in text and '"sort_seq"' in text)

    print("[6] 异常处理（不存在的群）")
    err_out = os.path.join(tmp, "err.jsonl")
    rc, out = run("collect_messages.py", "--groups", "999@chatroom", "--out", err_out,
                  "--watermark", os.path.join(tmp, "wm2.json"))
    check("不崩溃（退出码 0）", rc == 0, out)

    print("\n%d 项失败" % len(FAILS) if FAILS else "\n全部通过")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
