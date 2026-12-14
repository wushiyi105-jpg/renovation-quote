# 装修核价

业主侧核价，非公司侧报价。本仓从「房产/建筑」场景的独立任务出发，不做通用聊天壳。

## 当前阶段

阶段 C：运行时模型已进入核心路径，并通过只读工具取证后再出稿。程序先把报价逐行复算（工程量 × 单价 ×（1+损耗率）），再按指导价上限与损耗上限重算应报金额，裁出五类差异条目；模型只做语义归因、业主可执行动作与补项建议，是否成为正式核对单由 20 项门禁决定。

## 核心模型任务

> 对核价差异做语义归因并提出应补报价项

正式产物：报价差异与补项核对单

金额、总额、超付、损耗上限与 A/B/C 等级一律由程序算出，模型不得改写。无模型配置、超时、非 2xx、非法输出或门禁不通过时保留显式失败状态，不伪造成功。

## 硬事实口径

| 类型 | 判定 | 处置 |
| --- | --- | --- |
| ARITH 算术不符 | 申报小计与「工程量×单价×（1+损耗率）」差 > 0.01 元 | 阻断 |
| PRICE 单价超区间 | 单价高于指导价上限 | 超 30% 阻断，否则提醒 |
| LOSS 损耗超上限 | 损耗率高于 10% | 提醒，只计超出部分 |
| MISSING 漏项 | 合同必做项未单列 | 阻断 |
| DUP 重复计价 | 同一分项二次出现 | 阻断 |

应报总额按「单价取 min(申报价, 指导价上限)、损耗取 min(申报损耗, 10%)」逐行重算，重复行不计、漏项按参照价估算；等级 0 条阻断 A「可直接确认」、1-2 条 B「议价后签署」、≥3 条 C「要求重报」。

## 20 项门禁

| 族 | 校验内容 |
| --- | --- |
| G1 结构 | summary 长度、findings 条数与顺序、归因、动作、补项条数与长度 |
| G2 身份 | 条目集合严格相等、reason_code 与程序一致、金额口径照抄、报价单编号与等级锚点 |
| G3 数字 | 申报/应报总额、超付金额与比例、面积与损耗上限、逐条锚点数字 |
| G4 回溯 | 原文片段照抄且可回溯、note 带 item_id |
| G5 话术 | 无承诺类用语 |
| G6 锚点 | 待解释/阻断条数、动作词 + 数字 |
| G7 完整性 | 数字白名单（不得编造）、补项只能取自候选池且金额照抄 |

## 快速开始

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m renovation_quote run --input examples/renovation-quote-case.json
python -m renovation_quote history
uvicorn renovation_quote.iface.web:app --reload
```

- CLI 8 命令：`intake`/`run`/`show`/`export`/`revise`/`confirm`/`history`/`doctor`；输入无效退出码 2，模型问题 3，门禁不通过 4，找不到核对单 5。
- Web 11 端点：`/`、`/intake`、`POST|GET /reports`、`/reports/{id}`、`/reports/{id}/page`、`/reports/{id}/sheet`、`/reports/{id}/edits`、`/reports/{id}/confirm`、`/sample`、`/healthz`。
- 模型配置见 `.env.example`：`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_TIMEOUT_SECONDS` 逐字段优先，其次旧版 `RENOVATION_QUOTE_MODEL_*`，最后使用设置页保存的 SQLite 值；API Key 可为空。
- 存储保留原始 case、draft、原模型稿、模型稿、计划、逐字段编辑日志与摘要；确认和改稿都会重建事实、重放工具轨迹、重跑 20 项门禁并逐字节复核 Markdown。

## 合成样例结果

报价单 RQ-3072（89 平方米，6 行，成都合成指导价）：7 条差异（阻断 4 / 提醒 3），等级 C「要求重报」；申报 41739.86 元、应报 35435.86 元、超付 6304.00 元（15.10%）。

条目金额口径互不相同（超价按市场价差、重复按整行重算），不可直接相加，汇总口径以超付金额为准。

## 目录

```text
renovation_quote/
  domain/       spec 规范 / facts 复算 / model 客户端 / gate 门禁 / render 成稿 / store 存储 / engine 编排
  iface/        Typer CLI / FastAPI Web
  templates/    首页与核对单页
examples/       合成输入
docs/           商用标准、AI 能力边界、构建状态
scripts/        合成 HTTP 证据脚本
tests/          契约、事实、模型、门禁、流程测试
```

## 开发边界

- Python 3.10+；依赖用途见 `pyproject.toml`。
- 不在仓库内提交真实 Key；`.env.example` 只列变量名。
- 指导价区间与损耗上限只作核对参照，不构成市场报价承诺；样例数据为虚构合成数据。
- 商用标准全文见 `docs/PRODUCT_STANDARD.md`，能力边界见 `docs/AI_CAPABILITIES.md`。

## 作者

Seraphina Quinn · GitHub @wushiyi105-jpg · MarlysVervaeke@outlook.com
