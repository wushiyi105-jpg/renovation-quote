## 0.4.1

- 修复 RQ-R1：SQLite 保存原始 case、draft、原模型稿、模型稿、计划、门禁、编辑日志与摘要；确认/改稿从可信对象重建事实、重放工具观察、复算 report_id/final_sha256 并逐字节重渲染 Markdown。
- 修复 RQ-R2：每次业务调用逐字段解析配置，非空 `LLM_*` 优先，其次旧 `RENOVATION_QUOTE_MODEL_*`，最后 SQLite；空 Key 不再发送 Authorization，清除 Key 不删除外部环境变量，探活使用同一 effective_config。
- 修复 RQ-R3：新增双版本 test-evidence 证据包（17 个核心文件 + manifest/verification/tamper），覆盖双合法 base、5 步失败恢复、合法编辑与确认、live BYOK 六项。
- 新增 20 项门禁以外的来源校验与 11 个信任边界测试；版本号统一为 0.4.1。

## 0.4.0

- 阶段 C：7 个只读工具、tool-or-final 计划、确认重放、BYOK 设置与七页 UI。
- 新增 agent 证据脚本与 CI 校验；保留 20 项确定性门禁。

# Changelog

## 0.2.0 - 2026-12-11

- 阶段 B：程序复算（工程量×单价×（1+损耗率））、指导价区间与损耗上限比对、漏项与重复计价裁量。
- 五类差异条目（ARITH/PRICE/LOSS/MISSING/DUP）与 A/B/C 核价等级；模型按 20 项门禁做语义归因与补项建议。
- CLI 8 命令、Web 11 端点、SQLite 多版本、改稿重跑门禁与确认前摘要复核。
- 合成 HTTP 证据脚本与双版本 CI（含证据断言）。

## 0.1.0 - 2026-12-10

- 阶段 A 原创骨架、输入样例、契约测试与基础 CI。
