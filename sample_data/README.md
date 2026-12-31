# VEST Sample Data

Synthetic data for Value Evidence for Spend and Telemetry (VEST) Schema 0.5. Nine workloads run end to end through all five datasets, from the bill to the value claim.

**Everything here is made up except the unit prices.** The organization, people, tickets, volumes, baselines, and value rates are synthetic. Do not quote any ratio or return from this data as a benchmark.

* **Period:** October 1 to December 20, 2026, in daily charge periods. `checkout_fraud` starts in October; everything else starts in November or later.
* **Snapshot:** December 21, 2026, 00:00 UTC. Pending means pending as of that moment.
* **Prices:** [Claude API list prices](https://platform.claude.com/docs/en/about-claude/pricing) and the [AWS g6.2xlarge on-demand rate](https://instances.vantage.sh/aws/ec2/g6.2xlarge) in us-east-1. No discounts or commitments, so EffectiveCost equals BilledCost.

## Files

| File | Rows | Contents |
| :-- | --: | :-- |
| CostAndUsage.csv | 1,158 | FOCUS 1.5 charge rows. ModelId sits inside SkuPriceDetails. |
| Telemetry.csv | 3,000 | One row per billed service and model, workload, task, and day |
| Task.csv | 1,466 | One row per task or cohort. A parent Task groups others |
| Outcome.csv | 28 | Ledger entries for 20 Outcomes, including amendments |
| Value.csv | 27 | Claims, including adjusting claims |

This folder holds only the five VEST datasets. The scripts that build and check them, the KPI queries, the company's Objectives, and the dashboards are in [sample_data_explorer](../sample_data_explorer/README.md).

## Workloads

| Workload | Kind | Mode | Where it stands | What it shows |
| :-- | :-- | :-- | :-- | :-- |
| support_bot | Customer chat sessions | Atomic | November booked, December pending | A session as a Task, tickets that took two sessions, handoffs, abandoned chats, an amendment after booking |
| workforce_assistant | Employee chat sessions | Cohort | November valued, December pending | Hours saved against a baseline, two lenses in different units, no sub-account |
| coding_agent | Agentic coding | Atomic | One feature held, one missed, one recalled, one pending, and a quarter of maintenance pending | Three levels of Task: release, ticket, and pull request. Features that span releases, and a release that serves several features |
| soc_triage | Autonomous multi-agent | Atomic | November and two breaches confirmed, December pending | Alerts under incidents, an independent agent as Task judge, non-monetary value, risk avoidance reported with evidence |
| sales_outreach_agent | Agentic | Atomic | Finished and retired, negative value | Heavy scrap, policy breaches, accepted leads that never became opportunities, an Outcome with no Objective |
| contract_review | Document agent | Atomic | Pending | Estimated value only, tasks still running, evaluation runs before launch |
| catalog_enrichment | Application API, batch | Cohort | Finished and confirmed, no value claim | Telemetry from application logs, an Outcome nobody has valued |
| checkout_fraud | Application API, self-hosted model | Cohort | October booked, later months pending | GPU cost allocated by hours, late chargebacks, a 30-day window |
| product_search | Application API, self-hosted model | Cohort | Live experiment, pending | Shares two GPUs with checkout_fraud from December 1 |

Also present: usage from a key nobody has claimed (WorkloadId `UNLINKED`), and two contained breaches that each start a `coding_agent` ticket through UpstreamOutcomeId.

## Follow one Task

The session `sess_7005` is a chat on November 1. Its telemetry carries a share of that day's bill. It is one of the Tasks behind the Outcome `support_cost_2026_11`: contacts that needed an agent fell from 352 to 52. Finance booked $2,550.00. Three tickets then reopened, so a second entry and an adjusting claim take off three contacts and $25.50. The Outcome supports `okr_support_cost_2026`.

## Outcomes and Objectives

An Outcome is a measurable change in the business. The company is an online retailer with its own software team, and what counts as an Outcome depends on that.

| Outcome | Workload | Unit | Net | Status | Objective |
| :-- | :-- | :-- | --: | :-- | :-- |
| `catalog_enrichment_2026_11` | catalog_enrichment | Orders | 225 | Held | Grow online orders |
| `checkout_fraud_2026_10` | checkout_fraud | Orders | 607 | Held | Grow online orders |
| `checkout_fraud_2026_11` | checkout_fraud | Orders | 644 | Pending | Grow online orders |
| `checkout_fraud_2026_12` | checkout_fraud | Orders | 429 | Pending | Grow online orders |
| `less_downtime_2026_q4` | coding_agent | Downtime Hours | 4.5 | Pending | Keep the store safe and available |
| `invoice_requests_down` | coding_agent | Agent Contacts | -9 | Recalled | Lower support cost |
| `order_questions_down` | coding_agent | Agent Contacts | -11 | Missed | Lower support cost |
| `tax_refund_errors_down` | coding_agent | Agent Contacts | 37 | Pending | Lower support cost |
| `faster_product_pages` | coding_agent | Orders | 112 | Held | Grow online orders |
| `contract_time_2026_12` | contract_review | Hours | 51.47 | Pending | Give teams time back |
| `product_search_2026_12` | product_search | Orders | 53 | Pending | Grow online orders |
| `outbound_pipeline_2026_11` | sales_outreach_agent | Opportunities | 3 | Missed | None |
| `analyst_time_2026_11` | soc_triage | Hours | 89.3 | Held | Give teams time back |
| `admin_endpoint_contained` | soc_triage | Breaches | 1 | Held | Keep the store safe and available |
| `analyst_time_2026_12` | soc_triage | Hours | 60.8 | Pending | Give teams time back |
| `service_token_contained` | soc_triage | Breaches | 1 | Held | Keep the store safe and available |
| `support_cost_2026_11` | support_bot | Agent Contacts | 297 | Held | Lower support cost |
| `support_cost_2026_12` | support_bot | Agent Contacts | 191 | Pending | Lower support cost |
| `workforce_assistant_2026_11` | workforce_assistant | Hours | 400 | Held | Give teams time back |
| `workforce_assistant_2026_12` | workforce_assistant | Hours | 269 | Pending | Give teams time back |

All four goals roll up to `okr_profitable_growth_2026`. The goals, targets, and progress are in `sample_data_explorer/supporting_data/Objective.csv`, and all are made up. They stand in for a company's own goal-tracking system. An Objective can be a board goal, a strategic initiative, or the objective in an OKR (objectives and key results). This company uses OKRs, so its IDs start with `okr_`. CurrentValue is for November, in MeasureMonth. Hours returned include 489.30 from these workloads; the rest, up to 640, came from other work.

## Results

US dollars. Value uses one claim for each Outcome. A blank means nothing is confirmed yet, or nobody has made that kind of claim. The data is synthetic, so do not quote the returns.

| Workload | Production cost | Failed | Unlinked or running | Cost pending | Cost confirmed | Cost per qualified outcome | Cost per net quantity | Confirmed / pending outcomes |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: |
| support_bot | 60.33 | 14.7% | 5.4% | 23.05 | 37.28 | 37.28 | 0.126 | 1 / 1 |
| workforce_assistant | 1,784.10 | 7.4%* | 0.0% | 717.35 | 1,066.75 | 7.06 | 2.67 | 1 / 1 |
| coding_agent | 506.53 | 20.6% | 12.9% | 166.11 | 340.42 | 340.42 |  | 3 / 2 |
| soc_triage | 246.98 | 10.7% | 2.9% | 96.92 | 150.06 | 50.02 |  | 3 / 1 |
| sales_outreach_agent | 197.45 | 38.6% | 8.9% | 0.00 | 197.45 |  | 65.82 | 1 / 0 |
| contract_review | 76.75 | 4.3% | 10.1% | 69.04 | 7.71 |  |  | 0 / 1 |
| catalog_enrichment | 11.04 | 3.4%* | 0.0% | 0.00 | 11.04 | 0.049 | 0.049 | 1 / 0 |
| checkout_fraud | 3,518.05 | 0.4%* | 0.0% | 2,063.38 | 1,454.67 | 2.40 | 2.40 | 1 / 2 |
| product_search | 282.86 | 2.1%* | 0.0% | 282.86 | 0.00 |  |  | 0 / 1 |

\* An estimate: the share of the cohort's attempts that failed. Cost per net quantity is blank where a workload measures its confirmed Outcomes in more than one unit.

| Workload | Booked | Net margin, booked | ROI, booked | Reported | Net margin, reported | ROI, reported | Still estimated |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| support_bot | 2,524.50 | 2,487.22 | 6,671% |  |  |  | 1,623.50 |
| workforce_assistant |  |  |  | 24,800.00 | 23,733.25 | 2,225% | 16,678.00 |
| coding_agent |  |  |  | 4,534.00 | 4,193.58 | 1,232% | 4,364.50 |
| soc_triage |  |  |  | 13,936.60 | 13,786.54 | 9,187% | 3,769.60 |
| sales_outreach_agent |  |  |  | -405.40 | -602.85 | -305% |  |
| contract_review |  |  |  |  |  |  | 5,661.70 |
| catalog_enrichment |  |  |  |  |  |  |  |
| checkout_fraud | 25,494.00 | 24,039.33 | 1,653% |  |  |  | 45,066.00 |
| product_search |  |  |  |  |  |  | 2,226.00 |

The CISO values the two contained breaches at $4,200.00 each. They are reported, not booked, because an avoided loss changes no budget. The claim used for each Outcome belongs to the role that owns the workload. For the breaches it is the CISO, because nobody else valued them in dollars, so `soc_triage` adds COO and CISO claims on different Outcomes. Totals by Objective use the same rule.

Margin and ROI compare value with Cost Confirmed, which is production cost less the cost of pending Outcomes, unlinked cost included. It covers the whole period, including months with no confirmed Outcome. Booked and reported ROI subtract the same cost, so never add them.

The bill totals $6,745.38: $6,684.09 in the table, $51.19 of planned overhead, and $10.11 from the unclaimed key, with a cent of rounding. Production cost excludes planned overhead. Cost covers billed charges only, not labor.

## Where the schema left a choice

Two places where Schema 0.5 is still silent or ambiguous. Each lists what this sample does.

1. **Running tasks count as scrap.** TaskPeriodEnd and TaskQualityBarMet are required, so a task in progress has no row and its cost is unlinked. Five running tasks here cost $14.56, which is 8.9% of `contract_review`. `scripts/kpis.sql` in the explorer reports them on their own line.
2. **Cache writes have two prices and one column.** Five-minute and one-hour cache writes are billed at different rates, but CacheWriteTokenCount combines them. This sample uses one duration per service.

Cohort Mode workloads carry no `UNLINKED` rows.

## How the sample applies newer rules

* **Net quantity.** For something to reduce (`Minutes`, `Hours`, `Agent Contacts`, and `Downtime Hours` here), net is baseline minus observed, friction, and rework. For a count of results, it is observed minus friction and rework, with no baseline.
* **No baseline, no net.** On `contract_43`, `contract_47`, and `contract_50`, the baseline is kept on the contract. The two steps under each have no baseline, so their NetTaskQuantity is empty.
* **Parent Tasks.** A parent Task groups others and has its own pass or fail. Its time and baseline usually stay on its children, so its quantities are 0. A ticket settled in one session needs no parent: the session is the whole Task. Every incident, contract, and release has a parent row, because someone judges it separately.
* **Releases that serve several features.** Each ticket and pull request carries its own feature's Outcome, and the release carries the main one. Routine maintenance shares one Outcome for the quarter.
* **Alerts and incidents.** In `soc_triage`, 329 alerts sit under 131 incidents. A routine incident is a Task, and together they lead to analyst hours returned. A contained breach is an Outcome of its own. How alerts are grouped is made up.
* **Planned first.** Every Outcome is recorded as Pending, with its Objective and any planned value, before the work starts. Breaches are the exception, because nobody plans one.
* **Confirmation windows.** Each OutcomeType has its own: seven days for support contacts, employee time, and the page speed experiment, 14 for most others, and 30 for fraud and contracts. `OutcomeConfirmationDueDateTime` holds the date each window is due to close. It is kept after confirmation, and empty on amendments and `UNLINKED` rows.
* **New products.** `catalog_enrichment` lists products that were not for sale before. Publishing a listing is the Task, and the orders those products bring in are the Outcome. An order counts once the 14 days for returns have passed. The order counts are made up. No other Outcome counts these orders.
* **Counted once.** Each change counts under one Outcome. Support Bot counts contacts that start in chat. The three `coding_agent` features count only phone and email, each on its own topic.
* **Retries.** A baseline is credited once, to the task that ends with the work done. Earlier failed attempts carry 0.
* **Grouped tasks.** A `coding_agent` ticket carries the baseline for all of its pull requests, and each pull request carries 0. A pull request therefore shows a negative net: the time it took, with the saving on its ticket.
* **`UNLINKED` rows.** Type and unit are both `UNLINKED`.
* **One workload per OutcomeId.** UpstreamOutcomeId is therefore enough to find an outcome in another workload. `DEV-320` and `DEV-325` in `coding_agent` were started by breaches contained in `soc_triage`.
* **Adjusting claims.** OriginalValueClaimId is filled only on an adjusting claim, where it names the original claim. To net a claim, group by `COALESCE(OriginalValueClaimId, ValueClaimId)`.
