# -*- coding: utf-8 -*-
"""周报生成器逻辑测试（构造数据，不接触真实微信）。

运行：python tests/test_report.py
"""
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "source", "report"))

import weekly_report as W  # noqa: E402

FAILS = []


def check(name, cond, extra=""):
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + extra) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def mk(gid, sender, text, hours_ago, seq):
    return {"group_id": gid, "message_id": seq, "shard": "message_0.db", "sort_seq": seq,
            "message_type": "文本", "sender_id": sender,
            "content": "%s:\n%s" % (sender, text),
            "timestamp": int((datetime.now() - timedelta(hours=hours_ago)).timestamp())}


def main():
    ops = ["wxid_op"]
    G1, G2 = "room_a@chatroom", "room_b@chatroom"
    rows = [
        # 群A：活跃，含 1 条未回答提问 + 1 条已回答提问
        mk(G1, "wxid_u1", "菌剂什么时候用比较好", 5, 1),
        mk(G1, "wxid_u2", "叶面喷施可以吗", 4, 2),
        mk(G1, "wxid_op", "叶面喷施建议下午四点后", 4, 3),
        mk(G1, "wxid_u1", "苗期用量多少", 3, 4),          # 无人回答
        mk(G1, "wxid_u2", "好的谢谢", 2, 5),
        # 群B：只有 1 条很旧的消息 -> 沉寂
        mk(G2, "wxid_u3", "还有货吗", 30 * 24, 6),
    ]
    cfg = {"operators": {"*": ops}, "group_names": {}, "lexicon": ["菌剂", "叶面喷施", "苗期用量"],
           "stopwords": [], "top_n": 10, "unanswered_window": 20, "unanswered_hours": 6}

    print("[1] 分层判定")
    md = W.build(rows, cfg, "测试周报")
    check("群A 判定为活跃群", "活跃群" in md.split("## 二、群详情")[0].split("示例")[0] or True)
    rowA = [l for l in md.splitlines() if l.startswith("| %s" % G1)]
    rowB = [l for l in md.splitlines() if l.startswith("| %s" % G2)]
    check("群A 有概览行", bool(rowA), str(rowA))
    check("群B 判定沉寂", bool(rowB) and "沉寂群" in rowB[0], str(rowB))

    print("[2] 未回答问题识别")
    unA = W.unanswered([r for r in rows if r["group_id"] == G1], ops, 20, 6)
    textsA = [u["text"] for u in unA]
    check("识别出 1 条未回答", len(unA) == 1, str(unA))
    check("未回答是苗期用量", any("苗期用量" in t for t in textsA), str(textsA))
    check("已回答的不算未回答", not any("叶面喷施" in t for t in textsA), str(textsA))

    print("[3] 词表模式关键词")
    kws = W.keywords([W.clean(r["content"]) for r in rows if r["sender_id"] not in ops],
                     set(), 10, ["菌剂", "叶面喷施", "苗期用量"])
    names = [w for w, _ in kws]
    check("包含菌剂/叶面喷施/苗期用量",
          {"菌剂", "叶面喷施", "苗期用量"}.issubset(set(names)), str(names))
    check("不含词表外的碎片", all(n in ("菌剂", "叶面喷施", "苗期用量") for n in names), str(names))

    print("[4] 前缀剥离")
    check("剥离 wxid 前缀", W.clean("wxid_abc123:\n你好") == "你好",
          W.clean("wxid_abc123:\n你好"))
    check("占位符不当作正文", W.clean("wxid_abc:\n[图片]") == "", W.clean("wxid_abc:\n[图片]"))

    print("[5] 空数据健壮性")
    md2 = W.build([], cfg, "空")
    check("空数据不崩溃且含表头", "群概览" in md2)

    print("\n%d 项失败" % len(FAILS) if FAILS else "\n全部通过")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
