# 部署说明

> 目标：在运营人员的 Windows 工位机上部署"只读采集器"，每天把授权群的消息
> 导出成 JSONL，供业务平台入库分析。**不发送任何消息。**

---

## 1. 环境要求

| 项 | 要求 | 说明 |
|---|---|---|
| 操作系统 | Windows 10 / 11 x64 | 已实测 Windows 11 `10.0.26200.9711` |
| 微信 | **4.1.12+**（PC 客户端） | 已实测 4.1.15.56；需保持登录 |
| Python | 3.10+ 64 位（3.13 可用） | 已实测 3.13.15；3.13 无 `winsdk` 轮子，不影响只读采集 |
| 磁盘 | ≥ 500MB 可用 | 依赖包约 300MB（含 opencv） |
| 权限 | 必须是**该微信账号登录的 Windows 用户** | 其他账号（含管理员）读不到 `xwechat_files` |

## 2. 安装

```bat
:: 1) 建虚拟环境
py -3.12 -m venv .venv
call .venv\Scripts\activate

:: 2) 装核心库（跳过 winsdk，避免源码编译）
pip install wechatauto-replica --no-deps -i https://pypi.tuna.tsinghua.edu.cn/simple
pip install uiautomation pywin32 pyperclip Pillow psutil colorama cryptography ^
            imageio-ffmpeg zstandard pyautogui opencv-python pypinyin ^
            -i https://pypi.tuna.tsinghua.edu.cn/simple

:: 3) 自检
python -c "import wechatauto;print(wechatauto.__version__)"
```

> `winsdk` 只有 cp38–cp312 轮子；若你的 Python ≤3.12 且需要 OCR 兜底，可正常安装。
> 本方案不需要 OCR，跳过即可。

## 3. 配置

```
config/
  groups.txt         # 授权群 id，每行一个（用 collect_groups.py 导出的 group_id）
  collect.example.json  # 参数样例（可选，CLI 参数优先）
```

`groups.txt` 示例：

```
# 授权采集的客户群（不要写群名，写 group_id）
12345678@chatroom
23456789@chatroom
```

**必须留痕**：建议在同目录另存 `authorization.md`，记录"谁在什么时候授权了哪个群"，
用于合规审计（本包 `RISKS.md` 有要求说明）。

## 4. 首次运行

```bat
python source\collect\collect_groups.py --out samples\groups.json
:: 用上面的输出核对群 id，填进 config\groups.txt

python source\collect\collect_messages.py ^
    --groups-file config\groups.txt ^
    --out data\messages.jsonl ^
    --watermark data\watermark.json ^
    --first-run-limit 50

python source\collect\desensitize.py ^
    --in data\messages.jsonl --out data\messages.masked.jsonl
```

首跑只取每群 50 条历史（避免一次拉爆）；之后每次只取增量。

### 4.1 生成周报（可选）

```bat
copy config\report.example.json config\report.json
:: 编辑 report.json：operators 填运营人员 wxid，lexicon 填产品/作物领域词
python source\report\weekly_report.py ^
    --in data\messages.masked.jsonl --config config\report.json ^
    --out reports\weekly.md
```

产出 Markdown，包含：群概览（分层/沉默天数/运营占比）、话题词、未回答问题、建议动作。
可直接粘进飞书/钉钉文档或转 PDF 发给群负责人。

## 5. 定时任务（每日采集）

**方式 A：任务计划程序（推荐）**

1. `Win+R` → `taskschd.msc`
2. 创建任务 → 触发器"每天 08:00" → 操作"启动程序"：
   - 程序：`C:\Windows\System32\cmd.exe`
   - 参数：`/c "D:\wechat-collect\source\collect\run_daily.bat"`
   - 起始于：`D:\wechat-collect\source\collect`
3. **勾选"只在用户登录时运行"**（微信数据需要登录会话）
4. 测试：右键任务 → 运行 → 检查 `logs\collect.log`

**方式 B：常驻循环**
若需要更高频率（如每小时），把 `collect_messages.py` 放进 while 循环，
两次之间 `timeout /t 3600`。注意不要低于 5 分钟，避免频繁读库。

## 6. 多账号 / 多运营人员

| 场景 | 做法 |
|---|---|
| 一台机器一个微信号 | 默认，最简单 |
| 一台机器多个微信号 | 每个账号一个项目目录 + 独立 `watermark.json`，CLI 加 `--account wxid_xxx` |
| 多个运营人员各自一台机器 | 各自部署，导出文件汇总到共享目录，按 `account` 分目录 |
| 同一群被多人采集 | **禁止**：会造成重复数据；群归属必须唯一 |

## 7. 升级与回滚

```bat
:: 升级库
pip install --upgrade wechatauto-replica --no-deps

:: 回滚到已验证版本（当前生产版本）
pip install wechatauto-replica==1.2.10 --no-deps
```

升级后**必须**跑一次 `tests/test_collect.py`（逻辑）+ 一次真实采集（结构）再上生产。

## 8. 目录约定

```
D:\wechat-collect\
  .venv\                    虚拟环境
  config\groups.txt         授权群清单
  data\messages.jsonl       原始采集（含 wxid，**不得外传**）
  data\messages.masked.jsonl 脱敏后（可给业务平台/AI）
  data\watermark.json       水位线（勿手改，勿删除）
  logs\collect.log          采集日志
  samples\groups.json       群列表快照
```

## 9. 上线检查清单

- [ ] `python -c "import wechatauto"` 成功
- [ ] `collect_groups.py` 能列出群，`group_id` 与 `groups.txt` 一致
- [ ] 首跑产出 JSONL，行数字段完整（对照 `API.md` 字段表）
- [ ] 二次运行**零新增**（去重正常）
- [ ] `watermark.json` 有每群的 `sort_seq`
- [ ] `desensitize.py` 后无 wxid / 手机号残留（`grep wxid_ data\messages.masked.jsonl`）
- [ ] 计划任务能按时触发，`logs\collect.log` 有当天记录
- [ ] 断网/关微信后重启，能自动恢复采集（不重复、不漏）

## 10. 常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| `未找到微信数据库目录` | 数据目录不在默认位置 | `--db-dir` 指定；或确认微信已登录 |
| `无法获取密钥` | 微信未登录 / 版本不匹配 / 权限不足 | 重新登录微信；确认是同一 Windows 用户 |
| 采集到 0 条 | 群 id 错误 / 该群无新消息 | 用 `collect_groups.py` 核对 id |
| 中文乱码 | 控制台编码 | 设 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8` |
| 任务计划没跑 | 勾了"不管用户是否登录" | 改为"只在用户登录时运行" |
