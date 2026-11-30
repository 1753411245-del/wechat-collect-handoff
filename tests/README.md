# 测试说明

| 文件 | 作用 |
|---|---|
| `test_collect.py` | 采集器逻辑测试：群列表、首轮采集、水位线增量、去重、群隔离、脱敏、异常处理（14 项） |
| `test_report.py` | 周报生成器测试：群分层、未回答问题识别、词表关键词、前缀剥离、空数据（13 项） |
| `stub/wechatauto/` | 测试替身：提供与真实库同名的方法，返回构造数据；**不接触任何真实微信数据** |

## 运行

```bat
:: Windows（需已装依赖，或仅跑逻辑测试时用 stub）
python tests\test_collect.py
```

```bash
# macOS / Linux（纯逻辑测试，不需要 Windows、不需要微信）
python3 tests/test_collect.py
```

两个测试都应输出 `全部通过`。

```bat
python tests\test_report.py
```

## 这个测试能证明什么

- 采集脚本的参数、输出字段、水位线、去重、隔离、脱敏逻辑正确
- **不能**证明真实微信环境可用（那需要实机测试，见 `TEST_REPORT.md` 的 B/C 节）
