# 接口说明

> **先说结论**：现有模块**没有任何 HTTP / Webhook 接口**，也没有本地服务进程。
> 目前唯一稳定的集成方式是"命令行调用 + 文件产物（JSONL / JSON / SQLite）"。
> 本文第 3 节的 REST 契约是**建议设计，尚未实现**，供 Codex 开发时参考。

---

## 1. 现状：可用的集成方式（真实存在）

| 方式 | 是否可用 | 说明 |
|---|---|---|
| 命令行调用 | ✅ | 采集器均为 CLI，参数见下表 |
| JSONL 文件 | ✅ | `collect_messages.py` 输出，一行一条消息，追加写 |
| JSON 文件 | ✅ | `collect_groups.py` / `export_dataset.py` / `desensitize.py` 输出 |
| SQLite | ✅ | `WeChatDB.export_history(fmt="sqlite")`（库能力，本包未封装 CLI） |
| HTTP REST | ❌ 未实现 | 需新建服务 |
| Webhook | ❌ 未实现 | 需新建服务 + 出站请求 |
| 消息队列 | ❌ 未实现 | — |

## 2. 命令行接口（真实可用）

### 2.1 `collect_groups.py`

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `--out` | 否 | `groups.json` | 输出路径 |
| `--db-dir` | 否 | 自动探测 | 微信数据目录 |
| `--account` | 否 | 自动选最近活跃 | 多账号时指定 |

输出结构：

```json
{
  "collected_at": "2026-12-01T06:59:43+0800",
  "source_account": "wxid_xxx",
  "account_nick": "运营助手",
  "group_count": 5,
  "groups": [
    {"group_id": "12345678@chatroom", "group_name": "示例群",
     "owner_id": "wxid_owner", "member_count": 42}
  ]
}
```

### 2.2 `collect_messages.py`

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `--groups` | 二选一 | `""` | 逗号分隔群 id |
| `--groups-file` | 二选一 | `""` | 每行一个群 id |
| `--out` | 否 | `messages.jsonl` | 追加写 |
| `--watermark` | 否 | `watermark.json` | 水位线文件 |
| `--limit` | 否 | 200 | 每次每群最多取多少条新消息 |
| `--first-run-limit` | 否 | 50 | 首次（无水位线）取多少历史 |
| `--sleep` | 否 | 0.2 | 群间休眠秒 |

JSONL 每行字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `collected_at` | string | ISO8601 带时区 |
| `group_id` | string | `xxx@chatroom` |
| `message_id` | int | `local_id`（**需配合 shard 才唯一**） |
| `shard` | string | 如 `message_0.db` |
| `sort_seq` | int | 会话内全局有序，**水位线依据** |
| `message_type` | string | 中文类型名：文本/图片/语音/动画表情/… |
| `sender_id` | string | 已解析 `sender_username`（wxid），解析失败回落数字 id |
| `content` | string | 群消息含 `wxid_xxx:\n` 前缀，需调用方剥离 |
| `timestamp` | int | Unix 秒（`create_time`） |

### 2.3 `export_dataset.py`

| 参数 | 必填 | 说明 |
|---|---|---|
| `--groups` | 是 | 逗号分隔 |
| `--start` / `--end` | 否 | `YYYY-MM-DD`，闭区间（按 `create_time` 过滤） |
| `--per-chat` | 否 | 每群最多取多少条（默认 2000） |
| `--out` | 否 | 输出 JSON |

### 2.4 `desensitize.py`

`--in` / `--out` / `--salt`；支持 `.json` 与 `.jsonl`。

## 3. 建议的 REST 契约（**未实现，供 Codex 参考**）

> 以下是设计建议，不是现有功能。若采用，建议放在业务平台侧，而不是采集机侧。

### 3.1 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 存活与版本 |
| GET | `/groups` | 群列表（含 member_count） |
| GET | `/messages` | 按群增量拉取（`group_id`、`since_seq`、`limit`） |
| GET | `/export` | 按时间范围导出（`start`、`end`、`groups`） |
| POST | `/collect` | 触发一次采集（幂等，返回本次新增条数） |

### 3.2 鉴权

`Authorization: Bearer <token>`，token 由部署方生成并存入环境变量；
**禁止**把 token 写进仓库或配置文件模板。

### 3.3 响应示例（`GET /messages`）

```json
{
  "group_id": "12345678@chatroom",
  "count": 2,
  "next_since_seq": 1002,
  "messages": [
    {
      "message_id": 11, "shard": "message_0.db", "sort_seq": 1001,
      "message_type": "文本", "sender_id": "wxid_abcd1234",
      "content": "菌剂什么时候用比较好",
      "timestamp": 1763700000,
      "collected_at": "2026-12-01T07:00:00+0800"
    }
  ]
}
```

### 3.4 错误码（建议）

| code | HTTP | 含义 |
|---|---|---|
| `DB_UNAVAILABLE` | 503 | 微信未登录 / 数据目录不可读 / 密钥获取失败 |
| `GROUP_NOT_FOUND` | 404 | 群 id 不在账号内 |
| `BAD_REQUEST` | 400 | 参数缺失或格式错误 |
| `RATE_LIMITED` | 429 | 触发采集频率限制 |
| `INTERNAL` | 500 | 未捕获异常（需带 traceback id，不回显堆栈） |

### 3.5 调用示例（设计）

```bash
curl -s -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8099/messages?group_id=12345678%40chatroom&since_seq=1000&limit=100"
```

## 4. 不建议暴露的接口

- ❌ 任何"发送消息 / 拉人入群 / 发红包"端点：本阶段业务明确禁止自动外发，
  开放此类接口会带来合规与账号风险。
- ❌ 原始 `sender_username`（未脱敏 wxid）批量接口：应在服务端就完成脱敏。

## 5. 接口实现的现实建议

1. 采集机与业务平台**通常不在同一台机器**（采集机是运营人员的 Windows 工位，
   业务平台在服务器）。因此"HTTP 直连"往往需要内网穿透或 VPN。
2. **更稳的做法是文件同步**：采集机产出 `messages.jsonl` + `watermark.json`，
   通过共享目录/对象存储/定时 `scp` 到业务平台，由平台入库。
   这样采集机无需暴露任何端口，故障面最小。
3. 若一定要 HTTP，建议只做"只读 + 本机绑定 127.0.0.1 + token + 限流"，
   并通过 SSH 隧道或内网访问，不做公网暴露。
