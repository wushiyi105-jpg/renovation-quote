# 装修核价

Owner-side quote checking (业主侧核价), not a vendor-side quoting tool. This repository is an independent task tool for the "房产/建筑" domain, not a generic chat wrapper.

## Stage

Stage B: the runtime model is on the critical path. The program recomputes every line (quantity × unit price × (1 + loss rate)), re-prices at the reference ceiling and loss cap, and cuts five kinds of difference items. The model only writes semantic attribution, owner-side actions, and addendum suggestions; 20 deterministic gates decide whether the output may become a formal sheet.

## Core model task

> 对核价差异做语义归因并提出应补报价项

Formal artifact: 报价差异与补项核对单

Amounts, totals, over-payment, loss cap and the A/B/C level are computed by code and cannot be rewritten by the model. Missing model configuration, timeouts, non-2xx responses, invalid JSON, and gate failures keep an explicit failure state; they never fabricate success.

## Gates

| Family | Checks |
| --- | --- |
| G1 structure | summary length, findings shape/order, attribution, action, addendum |
| G2 identity | exact item set, reason code, amount text, quote id + level anchors |
| G3 numbers | declared/expected totals, over-payment and ratio, area and loss cap, per-item anchors |
| G4 traceability | evidence copied verbatim and traceable, note carries item id |
| G5 wording | no commitment phrasing |
| G6 anchors | item/blocking counts, action verb plus a number |
| G7 integrity | numeric whitelist, addendum keys and amounts from the candidate pool |

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m renovation_quote run --input examples/renovation-quote-case.json
python -m renovation_quote history
uvicorn renovation_quote.iface.web:app --reload
```

## Sample result

Synthetic quote RQ-3072 (89 m², 6 lines): 7 difference items (4 blocking, 3 reminders), level C "要求重报", declared 41739.86 CNY, expected 35435.86 CNY, over-payment 6304.00 CNY (15.10%).

## Author

Seraphina Quinn · GitHub @wushiyi105-jpg · MarlysVervaeke@outlook.com
