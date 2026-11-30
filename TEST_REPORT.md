# 测试报告

> 原则：**只记录实际执行过的测试**。未执行项单列，并说明原因与复现方法。

---

## A. 本次执行的测试（2026-12-01）

### A.1 采集器逻辑测试（不接触真实微信）

| 项 | 值 |
|---|---|
| 执行时间 | 2026-12-01 06:59（+0800） |
| 执行机器 | macOS（开发机），Python 3.9.6 |
| 被测对象 | `source/collect/*.py` |
| 依赖替身 | `tests/stub/wechatauto`（构造数据，非真实微信） |
| 命令 | `python tests/test_collect.py` |
| 结果 | **14 项断言全部通过，0 失败** |

逐项结果：

| # | 断言 | 结果 |
|---|---|---|
| 1 | `collect_groups.py` 退出码 0 | ✅ |
| 2 | 群数量 = 2 | ✅ |
| 3 | 输出含 `member_count` 字段（值 42） | ✅ |
| 4 | `collect_messages.py` 退出码 0 | ✅ |
| 5 | 首轮采集共 3 条 | ✅ |
| 6 | 字段完整（group_id/message_id/sort_seq/message_type/sender_id/content/timestamp/collected_at） | ✅ |
| 7 | `watermark.json` 写入 `111@chatroom -> 1002` | ✅ |
| 8 | 第二次运行零新增（去重） | ✅ |
| 9 | 两群 message_id 不重叠（隔离） | ✅ |
| 10 | `desensitize.py` 退出码 0 | ✅ |
| 11 | 脱敏后无原始 wxid | ✅ |
| 12 | 群 id 已被替换 | ✅ |
| 13 | 脱敏后仍保留消息结构字段 | ✅ |
| 14 | 采集不存在的群不崩溃（退出码 0） | ✅ |

### A.2 周报生成器测试（不接触真实微信）

| 项 | 值 |
|---|---|
| 执行时间 | 2026-12-01 07:08（+0800） |
| 命令 | `python tests/test_report.py` |
| 数据 | 构造数据（3 群：活跃 / 新群 / 沉寂群） |
| 结果 | **13 项断言全部通过** |

覆盖：群分层判定（活跃/新群/沉寂）、未回答问题识别（已回答不误报）、
词表模式关键词（无碎片）、`wxid_xxx:\n` 前缀剥离、占位符 `[图片]` 不当作正文、空数据健壮性。

### A.3 样本脱敏核验（2026-12-01）

| 项 | 方法 | 结果 |
|---|---|---|
| 全包隐私扫描 | `grep -r` 原始 wxid / 群 id / 昵称 / API Key 特征 | **0 处命中** |
| 脱敏稳定性 | 同一输入两次脱敏哈希一致 | 一致 |
| @昵称处理 | `@某人\u2005文本` → `@成员1` | 通过 |

---

## B. 历史实机验证（2026-11-21，真实账号）

> 这些是在微信 4.1.15.56 / Windows 11 / Python 3.13.15 上**实际跑出来的**，
> 本包保留其日志片段（已脱敏）。今天主机不可达，无法重跑。

| # | 验证内容 | 结果 | 证据（脱敏后日志/产物） |
|---|---|---|---|
| B1 | 打开本地加密库并读到账号 | ✅ | `[bot] +0.5s db ready` / `+0.5s self info ok` |
| B2 | 会话列表读取 | ✅ | 输出 `TOTAL: 97`，含 5 个群、若干私聊（样本 `samples/real/groups.json`） |
| B3 | 指定群历史消息 | ✅ | `peek.py` 输出 `COUNT: 12`，字段 type/sender/seq/content 齐全 |
| B4 | 每会话基线（防回历史） | ✅ | `[bot] XXX baseline 20 msgs` ×2（群 + 私聊） |
| B5 | 增量识别（sort_seq） | ✅ | 新消息仅处理一次；重复轮询无重复输出 |
| B6 | 自己发送的消息识别 | ✅ | `[bot] skip own msg: ...`（群消息按 `wxid_xxx:\n` 前缀判定） |
| B7 | 群消息 @ 格式解析 | ✅ | `@<昵称>\u2005文本` 实测命中（样本 `messages_group.json`） |
| B8 | 表情消息类型 | ✅ | `type='动画表情'`，正文为 `<msg><emoji …/></msg>` |
| B9 | 消息类型为中文名 | ✅ | 触发过一次 `ValueError: invalid literal for int(): '文本'`，据此修正 |
| B10 | UIA 发送（本阶段不使用） | ✅ | 实机发送成功，日志含 `WeChatGUI 初始化成功` / `已启用 UIA 驱动` |
| B11 | 人工接手提醒推送 | ✅ | `[bot] escalate -> filehelper` |
| B12 | 定时汇总 | ⚠️ **未完成验证** | 配置了 `21:00`，但当时进程是改配置前启动的，未到点重启，未观测到发送 |

**B12 说明**：这是配置时序问题，不是功能缺陷；新进程启动后会按 `WXAI_DIGEST_AT` 计算下次触发时间。

---

## C. 未执行的测试（及原因）

**原因统一**：本次调查时采集机不可达（PC 关机 / sshd 未运行，对 `192.168.1.0/24`
全段扫描 22 端口无响应），因此以下项**未执行**，不做任何结果推测：

| # | 计划测试 | 状态 | 复现方法（在实机执行） |
|---|---|---|---|
| C1 | 群列表 `member_count` 准确性 | 未执行 | 跑 `collect_groups.py`，与微信界面群人数核对 |
| C2 | `get_new_messages(since_seq)` 行为 | 未执行 | 记录 seq → 发一条消息 → 用该 seq 调用 → 看返回是否仅新消息 |
| C3 | 时间范围过滤准确性 | 未执行 | `export_dataset.py --start/--end`，抽查消息时间是否落在区间 |
| C4 | 多群批量（≥10 群）吞吐 | 未执行 | 10 群 × limit=200，记录耗时与内存 |
| C5 | 图片下载 / 解密 | 未执行 | `MediaDownloader.download_image()`，需图片密钥 |
| C6 | 语音下载 | 未执行 | `download_voice()`；转文字**不在支持范围** |
| C7 | 文件 / 链接卡片解析 | 未执行 | 找一条 `type='文件/链接/卡片'` 的消息解析 XML |
| C8 | 引用回复的目标 id | 未执行（**库不支持**） | 需自行解析 XML，可行性未知 |
| C9 | 系统消息样例 | 未执行 | 找 `type='系统消息'` 的行 |
| C10 | 计划任务按日触发 | 未执行 | 配 `taskschd.msc` 后观察 `logs\collect.log` |
| C11 | 断网/退出登录后恢复 | 未执行 | 退出微信 → 观察报错 → 重新登录 → 看是否自动恢复且不重复 |
| C12 | 多账号并行采集 | 未执行 | 两个 Windows 用户各跑一份，核对 `source_account_id` 不串 |

---

## D. 在实机上重跑全部测试的步骤

```bat
:: 0) 进入项目目录，激活 venv
cd /d D:\wechat-collect
call .venv\Scripts\activate
set PYTHONUTF8=1

:: 1) 逻辑测试（不碰真实数据）
python tests\test_collect.py

:: 2) 真实群列表
python source\collect\collect_groups.py --out samples\groups.json
type samples\groups.json

:: 3) 真实增量采集（先小样本）
python source\collect\collect_messages.py --groups-file config\groups.txt ^
    --out data\messages.jsonl --watermark data\watermark.json --limit 20

:: 4) 立刻再跑一次，应输出 +0
python source\collect\collect_messages.py --groups-file config\groups.txt ^
    --out data\messages.jsonl --watermark data\watermark.json --limit 20

:: 5) 脱敏并检查
python source\collect\desensitize.py --in data\messages.jsonl --out data\messages.masked.jsonl
findstr /c:"wxid_" data\messages.masked.jsonl
```

预期：第 4 步每群 `+0`；第 5 步 `findstr` 无输出。
