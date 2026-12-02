# Finished Goods Logistics Prototype

**Live:** https://stambi292.github.io/logistics-prototype/

A working prototype of the five tasks in a project & data management internship in logistics. It runs on 180,519 order lines from the public DataCo supply-chain dataset.

| Task | What the prototype does |
|---|---|
| Power BI reports for data transparency | Interactive report with market / mode / year filters, KPI tiles, and late-rate charts by mode, market and month |
| Validations | 11 automated data-quality checks on all lines: 9 pass, 2 fail, and the 2 failures are findings |
| Simulations and sensitivity analysis | Replays every order against new lead-time promises and a shipping-mix shift, with a sensitivity curve |
| Automation (Power Apps-style) | An order check that recommends a shipping mode, plus a weekly late-order exception report with CSV export |
| Process-efficiency workshop | A 90-minute agenda and an action list with owners and KPIs |

## Key findings
- **57% of deliveries are late.** First Class promises 1 day but every shipment takes 2, so 100% are late. Second Class promises 2 days but takes 2–6, so 80% are late.
- **Fixing the First Class master data alone** lifts on-time delivery from 43% to 58%.
- **Promising what the network delivers for 80% of shipments** lifts on-time delivery to 96%, at an average promise of 4.9 days instead of 2.9.

## Limits
The dataset belongs to a sporting-goods retailer and is partly synthetic, with shipping days spread evenly. The method carries over to any finished-goods network, but the numbers do not. Freight cost is not modelled.

## Run
```bash
pip install pandas numpy
python scripts/analysis.py   # writes results/page_data.json
```
The page embeds the JSON, so it runs with no server.
