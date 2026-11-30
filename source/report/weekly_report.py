# -*- coding: utf-8 -*-
"""群周报生成器（只读，纯标准库，不依赖微信）。

输入：collect_messages.py 产出的 JSONL（或 export_dataset.py 的 dataset.json）
输出：Markdown 周报，含
  - 群概览（消息量、活跃人数、沉默天数、运营发言占比）
  - 话题词频（2~4 字中文 n-gram，去停用词）
  - 未回答问题清单（客户提问后 20 条/6 小时内无运营回复）
  - 分时段活跃分布
  - 规则化建议动作（新群/沉默群/日常群）

用法：
    python weekly_report.py --in data/messages.masked.jsonl \
        --config config/report.json --out reports/week-2026-12-01.md
"""
import argparse
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

Q_MARK = re.compile(r"[?？]|吗|多少|怎么|怎样|几时|什么时候|能不能|可不可以|有没有|求问|请教")
PREFIX = re.compile(r"^(wxid_[A-Za-z0-9_-]+|[A-Za-z0-9_-]+@chatroom):\n")
DEFAULT_STOP = ["这个", "那个", "我们", "你们", "他们", "就是", "然后", "可以", "的话",
                "还是", "什么", "怎么", "自己", "现在", "时候", "一个", "没有", "不是",
                "已经", "因为", "所以", "但是", "如果", "这样", "那样", "知道", "看看"]


def load_records(path):
    rows = []
    if path.endswith(".jsonl"):
        with io.open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
    else:
        data = json.load(io.open(path, encoding="utf-8"))
        for gid, block in (data.get("chats") or {}).items():
            for m in block.get("messages") or []:
                m.setdefault("group_id", gid)
                rows.append(m)
    return rows


def clean(content):
    if not isinstance(content, str):
        return ""
    s = PREFIX.sub("", content).strip()
    return s if not s.startswith("[") else ""


def load_config(path):
    cfg = {"operators": {}, "group_names": {}, "stopwords": [], "lexicon": [], "top_n": 15,
           "unanswered_window": 20, "unanswered_hours": 6}
    if path and os.path.exists(path):
        cfg.update(json.load(io.open(path, encoding="utf-8")))
    cfg["stopwords"] = list(set(DEFAULT_STOP + list(cfg.get("stopwords") or [])))
    return cfg


def keywords(texts, stop, top_n=15, lexicon=None):
    """话题词提取。

    优先用 lexicon（领域词表，生产推荐）；没有词表才退回 2~4 字 n-gram 启发式
    （启发式会产生碎片，生产环境建议接 jieba 或维护词表）。
    """
    if lexicon:
        cnt = Counter()
        for t in texts:
            for w in lexicon:
                c = t.count(w)
                if c:
                    cnt[w] += c
        return [(w, c) for w, c in cnt.most_common(top_n)]

    cnt = Counter()
    for t in texts:
        for n in (2, 3, 4):
            for i in range(len(t) - n + 1):
                w = t[i:i + n]
                if not re.search(r"[\u4e00-\u9fa5]", w):
                    continue
                if w in stop:
                    continue
                cnt[w] += 1
    def chains(a, b):
        """滑窗 n-gram 去碎片。

        三个条件任一成立即视为同一片段：
          1) 互相包含
          2) 首尾 2 字相接（如 叶面喷施 / 喷施可以）
          3) 共享 >=3 字连续子串（如 叶面喷施 / 面喷施可，错位 1 字）
        """
        if a in b or b in a:
            return True
        if a[:2] == b[-2:] or a[-2:] == b[:2]:
            return True
        for i in range(len(a) - 2):
            if a[i:i + 3] in b:
                return True
        return False

    items = [(w, c) for w, c in cnt.items() if c >= 2]
    items.sort(key=lambda x: (-x[1], -len(x[0])))
    kept = []
    for w, c in items:
        if any(chains(w, k) for k, _ in kept):
            continue
        kept.append((w, c))
        if len(kept) >= top_n:
            break
    return kept


def unanswered(rows, ops, window, hours):
    """非运营提问后，window 条 / hours 小时内无运营发言 -> 未回答。"""
    out = []
    for i, r in enumerate(rows):
        if r["sender_id"] in ops:
            continue
        text = clean(r.get("content"))
        if not text or not Q_MARK.search(text):
            continue
        t0 = r.get("timestamp") or 0
        answered = False
        for j in range(i + 1, min(i + 1 + window, len(rows))):
            n = rows[j]
            if t0 and n.get("timestamp") and n["timestamp"] - t0 > hours * 3600:
                break
            if n["sender_id"] in ops:
                answered = True
                break
        if not answered:
            out.append({"time": t0, "sender": r["sender_id"], "text": text[:60]})
    return out


def fmt_ts(ts):
    try:
        return datetime.fromtimestamp(int(ts)).strftime("%m-%d %H:%M")
    except Exception:
        return "-"


def build(rows, cfg, title="群运营周报"):
    by_group = defaultdict(list)
    for r in rows:
        by_group[r.get("group_id") or "unknown"].append(r)

    lines = ["# %s" % title, "",
             "- 生成时间：%s" % datetime.now().strftime("%Y-%m-%d %H:%M"),
             "- 样本条数：%d" % len(rows),
             "- 群数量：%d" % len(by_group), ""]

    lines += ["## 一、群概览", "",
              "| 群 | 消息数 | 活跃人数 | 运营占比 | 最近发言 | 沉默天数 | 分层 |",
              "|---|---:|---:|---:|---|---:|---|"]
    detail = []
    for gid, msgs in sorted(by_group.items(), key=lambda kv: -len(kv[1])):
        ops = set(cfg["operators"].get(gid) or cfg["operators"].get("*") or [])
        name = cfg["group_names"].get(gid) or gid
        n = len(msgs)
        senders = {m["sender_id"] for m in msgs if m.get("sender_id")}
        op_n = sum(1 for m in msgs if m.get("sender_id") in ops)
        ts = [m.get("timestamp") or 0 for m in msgs if m.get("timestamp")]
        last = max(ts) if ts else 0
        first = min(ts) if ts else 0
        now = datetime.now().timestamp()
        silent = int((now - last) / 86400) if last else None
        age = int((now - first) / 86400) if first else None
        if silent is None:
            tier = "数据不足"
        elif age is not None and age <= 7:
            tier = "新群"
        elif silent >= 7:
            tier = "沉寂群"
        elif n >= 200:
            tier = "活跃群"
        else:
            tier = "日常群"
        lines.append("| %s | %d | %d | %d%% | %s | %s | %s |" % (
            name, n, len(senders),
            int(100 * op_n / n) if n else 0,
            fmt_ts(last) if last else "-",
            "-" if silent is None else silent, tier))
        detail.append((gid, name, msgs, ops, tier, silent))

    for gid, name, msgs, ops, tier, silent in detail:
        texts = [clean(m.get("content")) for m in msgs if m.get("sender_id") not in ops]
        texts = [t for t in texts if t]
        lines += ["", "## 二、群详情：%s" % name, ""]
        lines.append("- 分层：**%s**%s" % (tier, "" if silent is None else "（沉默 %d 天）" % silent))
        hrs = Counter()
        for m in msgs:
            try:
                hrs[datetime.fromtimestamp(int(m["timestamp"])).hour] += 1
            except Exception:
                pass
        if hrs:
            peak = ", ".join("%d点×%d" % (h, c) for h, c in hrs.most_common(3))
            lines.append("- 活跃时段 TOP3：%s" % peak)
        kws = keywords(texts, set(cfg["stopwords"]), cfg.get("top_n", 15),
                       cfg.get("lexicon"))
        if kws:
            lines.append("- 话题词：%s" % "、".join("%s(%d)" % (w, c) for w, c in kws))
        un = unanswered(msgs, ops, cfg.get("unanswered_window", 20),
                        cfg.get("unanswered_hours", 6))
        if un:
            lines.append("- 未回答问题：**%d 条**" % len(un))
            for u in un[:5]:
                lines.append("  - %s %s：%s" % (fmt_ts(u["time"]), u["sender"], u["text"]))
        else:
            lines.append("- 未回答问题：0 条")

    lines += ["", "## 三、建议动作（规则生成，需负责人确认）", ""]
    for gid, name, msgs, ops, tier, silent in detail:
        if tier == "沉寂群":
            act = "群已沉默 %d 天：建议 1 次低打扰唤醒（节气/病虫害提醒 + 开放式提问），不发产品广告" % (silent or 0)
        elif tier == "新群":
            act = "新群：先做 3 天破冰（自我介绍 + 常见问题合集），暂不推产品"
        elif tier == "活跃群":
            act = "活跃群：本周可安排 1 次技术答疑直播/语音，配合 1 条产品使用案例"
        else:
            act = "日常群：保持节奏，优先回答上面列出的未回答问题"
        lines.append("- **%s**：%s" % (name, act))

    lines += ["", "---", "",
              "> 本报告由规则引擎生成（无模型参与）。所有统计基于脱敏后的消息标识；",
              "> 未回答问题判定为近似值（窗口 %d 条 / %d 小时），需人工复核。"
              % (cfg.get("unanswered_window", 20), cfg.get("unanswered_hours", 6))]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--config", default="config/report.json")
    ap.add_argument("--out", default="reports/weekly.md")
    ap.add_argument("--title", default="群运营周报")
    args = ap.parse_args()

    rows = load_records(args.src)
    cfg = load_config(args.config)
    md = build(rows, cfg, args.title)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8") as f:
        f.write(md + "\n")
    print("rows=%d -> %s" % (len(rows), os.path.abspath(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
