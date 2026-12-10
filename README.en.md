# 装修核价

业主侧核价，非公司侧报价. This repository is an independent task tool for the "房产/建筑" domain, not a generic chat wrapper.

## Stage

Stage A: original repository skeleton. The runtime model path is not implemented yet. The CLI and Web entry points currently validate input, summarize deterministic facts, and emit a `model_pending` draft only. Stage B will add the real model call, confirmation, persistence, and export.

## Core model task

> 对核价差异做语义归因并提出应补报价项

Formal artifact: 报价差异与补项核对单

The model performs semantic judgement, evidence selection, attribution, routing, or generation. Amounts, ratios, thresholds, and eligibility are computed by code first and cannot be rewritten by the model. Missing model configuration, timeouts, invalid output, and unknown references keep an explicit failure state; they never fabricate success.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m renovation_quote intake --input examples/renovation-quote-case.json --out draft.json
uvicorn renovation_quote.iface.web:app --reload
```

## Author

Luo Zhizhi · GitHub @wushiyi105-jpg · 15071889700
