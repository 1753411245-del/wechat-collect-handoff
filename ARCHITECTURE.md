# 系统架构与模块关系

## 1. 现状架构（已运行）

```
┌──────────────────────── Windows 11 机器（运营人员工位） ────────────────────────┐
│                                                                                │
│  微信 4.x（Weixin.exe，账号 A 已登录）                                          │
│    └─ C:\Users\<账号A>\Documents\xwechat_files\<账号A>\db_storage\*.db          │
│                          │ SQLCipher（只读解密，密钥取自进程内存）               │
│                          ▼                                                     │
│  采集/助手进程（Python 3.13，venv）                                             │
│    ├─ wechatauto-replica 1.2.10   ← 第三方库（Apache-2.0）                       │
│    ├─ 水位线（sort_seq）+ 解析（前缀/@/类型）                                    │
│    └─ 输出：JSONL / SQLite / chat_log.db                                        │
│                                                                                │
└───────────────────────────────────┬────────────────────────────────────────────┘
                                    │ 文件拷贝 / SSH / 共享目录
                                    ▼
                        业务平台（规划中，Codex 开发）
```

**要点**：采集进程必须在"该微信账号的 Windows 会话"中运行；数据读取权限按用户隔离，
管理员账号也读不到别人 profile 下的 `xwechat_files`（2026-11-21 实测）。

## 2. 分层设计（建议 Codex 采用）

```
channels/           渠道层（本轮只需 wechat_pc）
  wechat_pc.py        ← 复用 source/collect + source/existing
  wecom.py            ← 后续（企业微信官方 API）
  xhs.py / douyin.py  ← 后续（浏览自动化，另立项目）
        │  统一事件
        ▼
core/               核心层（平台无关）
  ingest.py          采集调度：群名单、频率、重试、水位线
  normalize.py       消息归一化（类型/发送者/时间/引用）
  store.py           落地：SQLite/JSONL，幂等写入
  metrics.py         群活跃度、话题频次、沉默天数
  policy.py          ← 业务规则（群分层、策略建议），由 Codex 实现
        │
        ▼
api/                对外层
  http.py            REST（建议，未实现）
  export.py          JSON/CSV/XLSX 导出
```

**解耦原则**：`core/` 与 `channels/` 只通过统一 `MessageEvent` 交互：

```python
MessageEvent = {
  "platform": "wechat_pc",
  "group_id": "room_xxx@chatroom",
  "message_id": "12",          # + shard 组成复合键
  "shard": "message_0.db",
  "sort_seq": 1002,
  "sender_id": "wxid_xxx",     # 出口前必须脱敏
  "sender_role": "member|operator|unknown",
  "message_type": "文本|图片|语音|动画表情|文件/链接/卡片|系统消息|other",
  "content": "...",
  "timestamp": 1763700060,
  "collected_at": "2026-12-01T06:59:43+0800",
  "reply_to": None
}
```

## 3. 采集数据流（本轮实现）

```
config/groups.txt（授权群名单）
        │
        ▼
collect_groups.py ──► samples/groups.json（群 id / 群名 / 成员数）
        │
        ▼
collect_messages.py
  ├─ 读 watermark.json（每群 sort_seq）
  ├─ get_new_messages(chat, since_seq)   ← 失败重试 3 次
  ├─ 追加写 data/messages.jsonl
  └─ 更新 watermark.json（原子替换）
        │
        ├─► desensitize.py ──► data/messages.masked.jsonl（对外/给 AI 用）
        └─► export_dataset.py ──► dataset.json（按时间范围回溯补采）
```

## 4. 模块关系（本包文件）

| 模块 | 文件 | 依赖 | 说明 |
|---|---|---|---|
| 群列表 | `source/collect/collect_groups.py` | `wechatauto` | 输出 groups.json |
| 增量采集 | `source/collect/collect_messages.py` | `wechatauto` + watermark | JSONL 追加 |
| 回溯导出 | `source/collect/export_dataset.py` | `wechatauto` | 时间范围 + 多群 |
| 脱敏 | `source/collect/desensitize.py` | 无 | 正则 + 稳定哈希 |
| 每日任务 | `source/collect/run_daily.bat` | 上述三者 | 计划任务入口（未实测） |
| 读写基座 | `source/existing/assistant/*.py` | `wechatauto` | 生产在用，含会话/消息/看板 |
| 渠道适配器 | `source/existing/adapters/wechatauto_io.py` | `wechatauto` | 水位线 + 前缀解析参考实现 |
| 测试 | `tests/test_collect.py` + `tests/stub/` | 无真实微信 | 逻辑回归 |

## 5. 与业务平台对接的两个方案

**方案 A（推荐，低耦合）**：采集进程只产出文件（JSONL/SQLite），业务平台读取。

```
采集机：collect_messages.py → messages.jsonl（+ watermark）
业务机：定时拉取文件 → 入库（Postgres/SQLite）→ 分析与策略
```
优点：采集与业务完全隔离；采集机只需能出文件；故障不互相影响。

**方案 B**：采集机起本地 HTTP 服务（`/messages?since=...`），业务平台轮询。
优点：实时性好；缺点：多一个服务要维护，且接口未实现（见 `API.md`）。

## 6. 多账号 / 多运营人员的部署形态

```
运营人员1 工位（Windows）  微信A 登录 → 采集器A（群 1..20）
运营人员2 工位（Windows）  微信B 登录 → 采集器B（群 21..40）
        └──────────► 共享目录/对象存储（按 account 分目录）◄──────────┘
                            │
                    业务平台统一入库（带 source_account_id 区分）
```
**关键**：`source_account_id` 必须随每条消息落库，否则多账号数据会混淆。

## 7. 与"微信助手"项目的关系

同一底座（`wechatauto-replica`）上有两个产物：

| 产物 | 用途 | 是否含发送 |
|---|---|---|
| `wechat-ai-assistant`（已开源 MIT） | 自动回复助手 | 是（UIA） |
| 本交接包 `source/collect/` | 只读采集 | 否 |

两者共用读库与解析逻辑，但**采集包不依赖任何发送代码**，可独立部署。
