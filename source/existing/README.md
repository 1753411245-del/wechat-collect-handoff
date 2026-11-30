# 现有可复用代码（本项目自有，MIT）

来源仓库：https://github.com/1753411245-del/wechat-ai-assistant （MIT）

## assistant/ —— 已上线运行的完整助手（微信 4.x）

| 文件 | 作用 | 与采集的关系 |
|---|---|---|
| `wxa.py` | 主程序：读库 → 判定 → 调模型 → UIA 发送 → 落库 | 含**只读采集**的全部实现（读库部分可直接复用） |
| `setup.py` | 交互式配置向导（探测账号/列会话/写 config.env） | 群与账号枚举逻辑可复用 |
| `report.py` | 从 `chat_log.db` 生成文本/网页看板 | 报表层参考 |
| `export_xlsx.py` | 导出 Excel | 导出层参考 |
| `list_chats.py` | 列会话（wxid / 昵称 / 群 or 私聊 / 未读） | **群列表读取，已验证** |
| `peek.py` | 打印某会话最近 N 条原始消息 | **消息结构调试，已验证** |
| `check_running.ps1` | 防重复启动 | 运维脚本 |
| `quickstart.bat` / `service.bat` / `stop.bat` | 安装与常驻 | 部署参考 |
| `config.example.env` | 配置模板（不含任何密钥） | 配置项说明 |
| `requirements.txt` | 依赖锁定 | 依赖清单 |

## adapters/ —— 早期多渠道适配实验

| 文件 | 平台 | 状态 |
|---|---|---|
| `wechatauto_io.py` | 微信 4.x（读库 + UIA） | **可用**，含 sort_seq 水位线、群消息前缀解析、Listener/poll 双模式 |
| `base.py` | 适配器抽象（Event/Adapter） | 可直接作为多渠道架构基线 |

> 另有两个适配器未包含：`wcferry_io.py`（微信 3.9.x 注入）、`frida_io.py`（Android）。
> 前者因微信 4.x 不兼容已被淘汰，后者未在产品中使用。

## 复用建议（给 Codex）

1. **直接复用**：`list_chats.py`、`peek.py` 的读库方式；`wechatauto_io.py` 里
   `sort_seq` 水位线 + 群消息 `wxid_xxx:\n` 前缀解析 + `sender_username` 判定逻辑
2. **改造复用**：`wxa.py` 的采集循环可抽成"只读采集器"（本包 `source/collect/` 已给出）
3. **不要复用**：UIA 发送相关代码（本项目不需要发消息）
