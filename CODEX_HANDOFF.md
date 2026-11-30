# 交给 Codex 的开发交接说明

> 阅读顺序：先 `CAPABILITY_MATRIX.md`（有什么）→ 本文件（怎么用）→ `ARCHITECTURE.md`（怎么搭）。
> 本文只写**已验证的能力**与**明确的开发任务**；未验证项一律标注。

---

## 1. 任务边界（先对齐）

**要做**：每天自动采集多个微信群的聊天记录 → 结构化入库 → 分析话题/需求/活跃度 →
生成运营策略与内容建议 → 分派给群负责人 → 根据反馈迭代。

**不要做**：
- ❌ 自动发消息、自动回复、自动发红包（业务明确禁止，且账号风险高）
- ❌ 读取非授权群、读取通讯录/朋友圈/支付数据
- ❌ 把未脱敏原文送第三方 AI

**已有资产**（可直接用，别重写）：
- 只读采集器：`source/collect/{collect_groups,collect_messages,export_dataset,desensitize}.py`
- 生产验证过的读库/解析实现：`source/existing/assistant/{list_chats,peek}.py`、
  `source/existing/adapters/wechatauto_io.py`
- 逻辑测试与替身：`tests/test_collect.py`、`tests/stub/`
- 脱敏样本：`samples/real/`、`samples/synthetic/`

---

## 2. 技术底座（一句话）

`wechatauto-replica`（Apache-2.0，PyPI，实测 1.2.10）解密微信 4.x 本地 SQLCipher 库，
提供 `get_groups / get_messages / get_new_messages / get_group_members / get_nickname /
export_history`。**只读，无官方接口，仅 Windows。**

已验证的调用姿势：

```python
from wechatauto import WeChatDB
db = WeChatDB()                      # 自动探测账号；多账号用 account=/db_dir=
info = db.get_self_info()            # {'username': 'wxid_xxx', 'nick_name': '...'}
groups = db.get_groups()             # [{username, name, owner, member_count, members}]
msgs = db.get_new_messages(chat, since_seq=1000, limit=200)   # 升序，按 sort_seq
row = db.get_messages(chat, limit=20)[-1]
# row: {local_id, type(中文), sender_id(数字), sender_username(wxid), create_time, content, sort_seq, shard}
```

---

## 3. 三条硬约束（踩过坑，别再踩）

1. **水位线用 `sort_seq`**
   `local_id` 只在单分片（`message_*.db`）内唯一，跨片会重复；用它做增量会漏采/重采。

2. **`type` 是中文名**
   `文本 / 图片 / 语音 / 动画表情 / 位置 / 文件/链接/卡片 / 系统消息 / 音视频通话 / 红包`。
   判断文本用 `str(type) in {"文本","文字","1","text"}`。

3. **群消息正文带发送者前缀**
   `content` 形如 `wxid_xxx:\n正文`，且 `sender_id` 是数字。
   入库前必须：解析前缀 → 写 `sender_id` → 剥离前缀后再存 `content`。

补充坑：
- 采集进程必须是**微信登录的那个 Windows 用户**（换账号读不到 `xwechat_files`）
- `winsdk` 无 cp313 轮子 → Python 3.13 上跳过依赖，不影响只读采集
- 第三方库在 import 时替换了 `sys.stdout`（块缓冲），如需日志实时落盘要 `reconfigure(write_through=True)`

---

## 4. 推荐架构（最小改动）

```
采集机（运营人员 Windows）
  collect_messages.py（每日/每小时）→ data/messages.jsonl + watermark.json
  desensitize.py                    → data/messages.masked.jsonl
        │ 文件同步（共享目录 / scp / 对象存储）
        ▼
业务平台（Codex 主战场）
  ingest: 读 masked.jsonl → 入库（建议 Postgres）
  metrics: 群活跃度 / 话题频次 / 沉默天数 / 需求关键词
  strategy: 群分层（新群/沉寂群/活跃群）→ 策略模板
  content: 课程 / 活动方案 / 推广话术（模型生成，人工审核）
  assign: 群 → 负责人 分派与反馈闭环
```

**为什么用文件而不是 HTTP**：采集机在员工工位、业务平台在服务器，HTTP 需要穿透；
文件同步故障面最小，且天然支持断点/重放（按 `sort_seq`）。

---

## 5. 开发顺序（建议）

| 阶段 | 内容 | 验收 |
|---|---|---|
| P0 | 采集器落地：实机跑通 `collect_groups` + `collect_messages`，每日定时 | 连续 3 天，每天增量正确、无重复 |
| P1 | 入库与脱敏管道：masked.jsonl → DB，含 `source_account_id`/`group_id` 隔离 | 抽样核对 20 条，脱敏后无 wxid |
| P2 | 指标体系：日活/发言人数、话题词频、沉默天数、未答问题识别 | 输出一份真实群周报（可直接用 `source/report/weekly_report.py`） |
| P3 | 策略引擎：群分层 + 运营建议模板（规则优先，模型增强） | 生成 3 类群的差异化建议并被负责人采纳 |
| P4 | 闭环：负责人反馈（有用/没用）→ 策略权重调整 | 反馈可回流、可统计 |
| P5（可选） | 本地只读 HTTP API（`API.md` 第 3 节） | 仅供内网，绑定 127.0.0.1 + token |

---

## 6. MVP 验收标准（可直接写进需求）

1. 指定 3 个授权群，连续 3 天自动采集，**消息零丢失、零重复**（用 `sort_seq` 对账）
2. 每条消息可追溯：`group_id`、`sender_id`（脱敏）、`timestamp`、`message_type`
3. 输出一份《群周报》：发言人数、TOP 话题、未回答问题清单、建议动作
4. 脱敏校验通过：`grep -c "wxid_" data/messages.masked.jsonl` = 0
5. 采集进程崩溃/重启后自动恢复，不重复入库
6. 全程**未发送任何消息**

---

## 7. 需要 Codex 新增的模块（清单）

| 模块 | 说明 |
|---|---|
| `ingest/scheduler` | 定时调度（Windows 计划任务 或 业务平台侧 cron 拉取） |
| `ingest/loader` | JSONL → DB，幂等（`(group_id, shard, message_id)` 唯一键） |
| `normalize/wechat` | 前缀剥离、@ 解析、类型归一化（中文名 → 枚举） |
| `metrics/group` | 活跃度、沉默天数、发言分布 |
| `metrics/topic` | **已给最小实现**：`source/report/weekly_report.py`（lexicon 模式推荐；n-gram 仅兜底） |
| `strategy/rules` | 群分层规则 + 策略模板 |
| `content/generator` | 课程/活动/话术生成（模型 + 模板约束） |
| `assign/feedback` | 群 → 负责人，反馈采集与权重 |
| `api/readonly`（可选） | 只读 HTTP |

---

## 8. 已知不可用（别在这些上排期）

| 需求 | 结论 |
|---|---|
| 语音转文字 | 库无 ASR；需外接服务，单独立项 |
| 引用消息的目标 id | 库未暴露字段；需自己解析 XML，可行性未知 |
| 红包金额/领取状态 | 不支持 |
| 群成员完整昵称 | 备注/昵称可能缺失（实机观察到只解析到自己） |
| 官方 API 读个人群 | 不存在 |

---

## 9. 与"自动回复助手"的关系

同一底座另有一个产物（本项目已开源，MIT）：`wechat-ai-assistant`。
它包含**发送**能力（UIA），本交接包**不包含、也不需要**发送代码。
若未来要复用，请确认：①业务允许 ②账号风险已评估 ③AI 输出必须人工确认。
