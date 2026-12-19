# Mock data pack for the missing feeds

**Synthetic. Not Apex Meridian data, and not evidence about its behaviour.** It exists so the flows downstream of the four feeds the pack does not contain can be run, demonstrated and tested.

| Dependency | Feed | File | What the generator invents |
|---|---|---|---|
| DEP-01 | Bank cash receipts | `cash_receipts.csv` | For up to 1,200 eligible, uniquely numbered invoices: 70% paid on or before the due date, 20% up to 15 days late, 10% 16-45 days late; 6% part-paid |
| DEP-02 | Fraud recoveries | `fraud_recoveries.csv` | 40% of confirmed frauds recover 10-90% of the amount, 5-75 days later |
| DEP-03 | Merchant activation events | `merchant_activations.csv` | 78% of delivered, non-cancelled merchants activate; median 10 days after delivery, a minority past the 30-day SLA |
| DEP-04 | ATM balances and loads | `atm_balances.csv` | 70% of ATMs, last 7 days: 4% empty, 20% low, the rest comfortable; 15% with a truck load |

Three more files cover the ATM dispatch-outcome feeds. They attach to the latest planned day in the database, so a dispatch plan must exist (run the pipeline first):

| Feed | File | What the generator invents |
|---|---|---|
| Truck load records | `atm_executions.csv` | 90% of planned stops completed, loads within 10% of plan, 5% loaded short (50-90%), loaded 06:00 onward in stop order |
| Route actuals | `atm_route_actuals.csv` | 85% of routes report back, 0.95-1.25x planned km, 0.97-1.20x planned cost |
| Stockout events | `atm_stockouts.csv` | about 6% of ATMs run dry for 1-9 hours during the day; one in ten has no end time (still dry) |

All keys (invoice numbers, transaction ids, merchants, ATMs) come from rows already in the database. The numbers above are invented round figures chosen to exercise every branch of the code; none is an estimate of real behaviour.

## Use
```
python -m meridian.mockpack generate               # writes mock_data/*.csv + MANIFEST.json (deterministic, seed 2026)
python -m meridian.mockpack load --yes-synthetic   # loads through the real ingestors, empty feed tables only
python -m meridian.mockpack load --yes-synthetic --only cash_receipts,atm_balances   # just some feeds
python -m meridian.mockpack status
python -m meridian.mockpack unload                 # removes every mock row
```
Stop the API before running these: they open the same private database. Restart it afterwards.

## Safeguards
- **Tagged.** Every row is `source = 'MOCK:MOCK-2026-1'`.
- **Never a delivery.** A feed counts as delivered only when real rows exist. With only mock rows loaded, DEP-01..04 stay `AWAITING_FEED`, the contract checks stay `AWAITING_FEED` (and say how many synthetic rows are loaded), and the feed statuses read `SYNTHETIC`, never `LIVE`.
- **Explicit.** `load` refuses without `--yes-synthetic`, refuses if the file hashes do not match `MANIFEST.json`, refuses if any feed table already holds real rows, and refuses to load twice.
- **No mixing.** Real ingestors refuse while mock rows exist, so a real feed can never be added on top of synthetic rows. Run `unload` first.
- **Audited.** Load and unload are written to the audit trail under domain `MOCK`.

## Limits
- The pipeline (`python -m meridian.pipeline`) rebuilds the database, which removes mock rows. Figures cached in `reports/run_results.json` (settlement, recovery) are computed at pipeline time and do not change when you load the pack; the live ATM plan, merchant SLA states and the SQL marts do.
- Anything computed from the pack (on-time %, DSO, net savings, activation SLA, ATM plan priorities) describes the pack, not the business. Do not put those numbers in the steering pack or a client deck.
- **Truck loads freeze the plan.** Once truck loads are recorded for a day, that day's plan cannot be rebuilt, mock or real. If you want ATM balances to change the plan, load `atm_balances` (and rebuild with `/api/atm/replan`) before loading `atm_executions`. Loading the whole pack freezes the plan as it stands; `unload` thaws it.
- The ATM dashboard labels mock rows ("synthetic mock data") and keeps those feeds at "not received" because only real rows count as delivered. The outcomes block still shows the figures the mock rows produce, marked as including mock rows.
- The outcome feeds are not in the dependency register (only DEP-01..04 are), so no roadmap item reacts to them.
