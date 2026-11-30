# 样本说明

## 目录

| 目录 | 性质 | 用途 |
|---|---|---|
| `real/` | **真实采集**后脱敏重建 | 说明真实数据结构与取值；2026-11-21 实机采集 |
| `synthetic/` | **纯构造** | 供 `tests/` 的逻辑测试使用，不代表任何真实数据 |

> ⚠️ 两类样本务必区分。`synthetic/` 中的群名、wxid、内容全部是编造的，
> 不要据此推断线上数据分布。

## real/ 的来源与局限

2026-11-21 在真实账号上通过 `wechatauto-replica 1.2.10` 采集：

| 文件 | 原始来源 | 原始规模 | 本包保留 |
|---|---|---|---|
| `real/groups.json` | `list_chats.py` 会话列表输出 | 97 个会话 | 4 条（3 群 + 1 私聊） |
| `real/messages_group.json` | `peek.py` 单群消息输出 | 12 条消息 | 5 条 |
| `real/qa_record.json` | 机器人落库表 `chat_log` | 1 条问答 | 1 条 |

**局限（必须知道）**：交接时目标主机不可达，无法重新采集；以上样本是按当时
观察到的字段名与取值重建的，**结构真实、标识与正文已脱敏**。因此：
- 不能用于统计线上消息分布
- 不能验证"今天的微信是否仍返回同样字段"
- `timestamp` 在 `messages_group.json` 中留空：当时的 `peek.py` 只打印了
  `type/sender/seq/content`，没有输出 `create_time`；保留 `sort_seq` 作为排序依据

## 脱敏规则

| 原始 | 替换为 | 说明 |
|---|---|---|
| `wxid_xxxxxxxx` | `wxid_<sha256前8位>` | 加盐 `handoff-2026-12`，同值稳定 |
| `1234@chatroom` | `room_<sha256前8位>@chatroom` | 同上 |
| `@某昵称` | `@成员1`、`@成员2`… | 按出现顺序编号 |
| 手机号 `1[3-9]xxxxxxxxx` | `1**********` | 正则 |
| 11 位以上数字 | `<num:N位>` | 正则 |
| `http(s)://…` | `<url>` | 正则 |

已核验：`samples/` 下不含任何原始 wxid、群 id、昵称、手机号。

## 已知误报（给自动化扫描器）

`samples/real/messages_group.json` 里的 **`sort_seq` 是 13 位排序键**（如 `1795264900000`），
其中包含 11 位连续数字，会被"手机号正则"（`1[3-9]\d{9}`）误报。
该字段是微信消息的会话内排序键，**不含任何个人信息**，故保留原值不做替换。

如需彻底避免误报，可在导出时转换为相对偏移：`sort_seq - 该群首条 sort_seq`。

## 关于 `wxid_` 前缀的说明

脱敏后的标识仍然以 `wxid_` 开头（形如 `wxid_852c0902`），后缀是 **8 位十六进制哈希**。
自动化扫描器会命中这些字符串，属预期行为；可通过
`grep -oE "wxid_[0-9a-f]{8}"` 确认它们全部是哈希形态，而非真实账号 id。

## samples/report/

| 文件 | 性质 | 说明 |
|---|---|---|
| `demo_messages.jsonl` | **构造** | 253 条演示消息（3 群：活跃/沉寂/新群） |
| `demo_config.json` | **构造** | 示例专用配置（operators 与 demo 数据一致） |
| `weekly_report_example.md` | **构造输出** | 由 `source/report/weekly_report.py` 生成 |

生成方式（可复现）：

```bash
python source/report/weekly_report.py \
  --in samples/report/demo_messages.jsonl \
  --config samples/report/demo_config.json \
  --out /tmp/weekly.md
```
