# VEST Explorer

Query and demo the VEST sample data. DuckDB holds the data, and [Apache Superset](https://superset.apache.org) provides the SQL editor and the dashboards. Both are open source.

## Start

From this folder:

```sh
docker compose up -d --build
```

The five VEST datasets come from `../sample_data`, so keep the two folders side by side. Everything else is here:

| Folder | What it holds |
| :-- | :-- |
| `supporting_data/` | `Objective.csv`, the company's goals; `freshness/`, arrival times and deliberate gaps; and `WorkloadKpis.csv`, the output of `kpis.sql`. None of it is a VEST dataset |
| `scripts/` | `generate.py` rebuilds the five datasets and `Objective.csv`, `generate_freshness.py` rebuilds `freshness/`, `validate.py` runs 54 checks against the Schema's rules, and `kpis.sql` holds the joins and KPIs for DuckDB |
| `sql/`, `superset/` | The reporting tables, the dashboards, and the Superset build |

Open http://localhost:8088 and sign in as `admin` / `admin`. The first build downloads Superset's packages, so it needs internet access.

To change the port or password, or to reach it from another machine, copy `.env.example` to `.env` before the first start. It listens only on localhost until you set `BIND_ADDRESS`.

## Dashboards

| Dashboard | What it demonstrates |
| :-- | :-- |
| Executive Summary | For leaders: progress on each Objective and how much came from AI, value against plan, and what needs a decision, ranked by dollars |
| 00. VEST Portfolio | Start here: what the data is, the ten KPIs for every workload, and where every billed dollar went |
| 01. Follow One Result | Any Task, from the bill to the claim and the Objective, with every column of all five datasets |
| 02. Support Bot | Chat sessions that led to fewer agent contacts each month, amended after booking |
| 03. Workforce Assistant | A monthly chat cohort, one result in dollars and in hours |
| 04. Coding Agent | Releases as Tasks and features as Outcomes: one held, one missed, one recalled, two open |
| 05. SOC Triage | Alerts under incidents, analyst hours returned each month, and two contained breaches, reported with evidence |
| 06. Sales Outreach | Finished with no return |
| 07. Contract Review | Still in progress, estimates only |
| 08. Catalog Enrichment | Finished, never valued |
| 09. Checkout Fraud | An application API on shared GPUs, booked, with late chargebacks |
| 10. Product Search | A live experiment sharing those GPUs |
| 11. Data Freshness and Coverage | The completeness checks, what is late, what is missing, and which day is safe to report through |
| 12. Drill Down | Cost by Objective, workload, outcome, and three levels of Task; by month and day; by provider, service, and model; and value by role |

Share the Portfolio's address, not the home page: `/superset/dashboard/vest-portfolio/` on whichever host you use. On the home page, the Portfolio can be anywhere in the list.

Each dashboard opens with what it shows and what to point out. A good demo path is 00, then one workload, then 01 with the TaskId that workload's dashboard names. For leaders, open the Executive Summary.

## Objectives

`ObjectiveId` on Outcome links a change in the business to the Objective it supports: a goal such as a board goal, a strategic initiative, or the objective in an OKR (objectives and key results). This company uses OKRs, so its IDs start with `okr_`. The goals themselves are in `supporting_data/Objective.csv`, which stands in for the company's own goal-tracking system and is **not a VEST dataset**. It loads as `ref.Objective`. To use your own, replace that file and keep its columns. `CurrentValue` is for `MeasureMonth`, the last full month. For a goal in USD, `MeasureVolume` is what the rate is divided by, such as orders in that month.

Each Outcome names at most one Objective. To add up value under one, or across the Portfolio, use one claim for each Outcome plus any claims that adjust it: `IsDesignated` in `mart.value_detail` marks them. Objective progress is made up, and it covers everything the company did, not AI alone.

## Late or missing data

Dashboard 11 replays how the data arrived, day by day. The five CSVs hold the finished picture and match completely. `supporting_data/freshness/` adds arrival times and deliberate gaps on top, so its totals are higher than the other dashboards'. All of it is made up.

| File | What it sets |
| :-- | :-- |
| `SourceSchedule.csv` | How long each provider takes to deliver first and final cost, and the cutoff after which a gap is overdue |
| `LateTelemetry.csv` | Telemetry that arrived late: `soc_triage`, December 8 to 10 |
| `TelemetryExpected.csv` | Services that never have telemetry. Any service not listed is expected to have it |
| `ExtraCharges.csv` | FOCUS charges for a support fee, an account nobody instrumented, a mistyped key, a script that skips the gateway, and a correction to a closed month |
| `ExtraTelemetry.csv` | The usage sent under the mistyped key |
| `BillingPeriodClose.csv` | When each billing month closed |

VEST Schema 0.5 has no arrival time on Cost and Usage or Telemetry, so these files stand in for one. In your own pipeline, record when each file or batch lands. FOCUS recency metadata can supply it for cost.

## Data Guide

Eight more dashboards explain the tables themselves. Read them in order. One support chat, `sess_7005`, runs through the series.

| Dashboard | What you learn |
| :-- | :-- |
| Data Guide 1: Start Here | What one row is in each table, how the tables join, and what does not match on purpose |
| Data Guide 2: Cost and Usage | The bill, and every price against the published one |
| Data Guide 3: Telemetry | What each source reports, and measured usage against billed usage |
| Data Guide 4: How Cost Reaches a Task | The allocation arithmetic for any pool and day, row by row |
| Data Guide 5: Task | Pass or fail, and how net quantity is worked out |
| Data Guide 6: Outcome | The ledger, confirmation windows, and amendments |
| Data Guide 7: Value | Claims, lenses, rates, and who attested |
| Data Guide 8: Prove the Dashboards | 47 checks on the data, and the headline figures calculated a second time |

The table pages also carry a dictionary of every column and a searchable view of the raw rows. Column definitions live in `sql/data_dictionary.csv`, so you can edit them there and run the loader again.

## Query

Open **SQL > SQL Lab** and choose the VEST database. Seven saved queries are under **SQL > Saved Queries**. Always include the schema name:

* `vest.` holds the five datasets as delivered: `CostAndUsage`, `Telemetry`, `Task`, `Outcome`, `Value`.
* `ref.` holds `Objective`, the company's goals.
* `guide.` holds the tables behind the Data Guide, built in `sql/guide.sql`. `guide.checks` and `guide.weight_walk` are the most useful.
* `fresh.` holds the tables behind dashboard 11, built in `sql/freshness.sql`. Start with `fresh.aging`, `fresh.cost_bridge`, and `fresh.safe_through`, and filter on one `Snapshot`.
* `mart.` holds the reporting tables built in `sql/marts.sql`. Start with `mart.objective_summary`, `mart.outcome_brief`, `mart.kpi_summary`, `mart.cost_by_class`, `mart.drill_cost`, `mart.allocated_cost`, and `mart.trace`.

The database is read only from Superset.

## Measures

The measures from VEST Schema 0.5, section 4, are saved as metrics in Superset, with the Schema's names. Each description says what must not be added together. They are defined in `superset/measures.py`.

| Dataset | What is there |
| :-- | :-- |
| `CostAndUsage`, `Telemetry`, `Task`, `Outcome`, `Value` | The 47 measures that need only one dataset, plus booked and reported versions |
| `kpi_summary` | The ten KPIs and how the seven Quality and Efficiency ones have changed, the cost measures behind them, and six of the seven completeness checks. One row per workload and month |
| `cost_coverage` | The seventh check, Cost without Activity Rate. It belongs to a cost pool, not a workload |

`kpi_summary` stores only totals, so the ratios recalculate for any month or workload. Cost, tasks, and value sit in the month their Outcome began. Work with no Outcome sits in the month it happened. It cannot be split by model or TaskType.

Each change compares a workload's latest month with its earlier months together, as a share of the earlier figure. The Schema asks for a three-month average, and this data covers less than three months.

The five VEST datasets are marked as certified and keep the Schema's column names. Every other table is a helper.

## Change things

| To | Do this |
| :-- | :-- |
| Load new data | Replace the CSVs in `../sample_data/`, then `docker compose run --rm loader`. Refresh the browser. |
| Change a reporting table | Edit `sql/marts.sql`, `sql/guide.sql`, or `sql/freshness.sql`, then run the loader again. |
| Edit a dashboard | Edit it in Superset. Your changes survive restarts. |
| Restore the shipped dashboards | `RESET_DASHBOARDS=1 docker compose up -d --build`. This overwrites edits to them, once. Dashboards you made yourself are not touched. |
| Upgrade to a newer version of this project | `docker compose up -d --build`. New dashboards are added. Ones you already have are left as they are. If a chart then reports a missing column, restore the shipped dashboards as above. |
| Change the shipped dashboards | Edit `superset/dashboards.py`, `superset/data_guide.py`, `superset/freshness.py`, or `superset/measures.py`, run `docker compose build`, then restore as above. |
| Start over | `docker compose down -v`. This deletes your Superset edits. |

The loader stops if allocated cost does not match the bill, and leaves the previous database in place. It also runs every data check and names each failure in its log: `docker compose logs loader`. New workloads also need a row in `mart.dim_workload`, at the top of `sql/marts.sql`. Each pending Outcome needs its `OutcomeConfirmationDueDateTime`, which decides when it counts as overdue. New units need a row in `guide.unit_rule`, in `sql/guide.sql`, to say whether they measure something to reduce or count results. New providers need a row in `../sample_data/freshness/SourceSchedule.csv`.

## Reading the numbers

* The data is synthetic. Only the unit prices are real. Do not quote its returns.
* Stakeholder roles are alternative views of one result. Every total uses one claim per Outcome, marked `IsDesignated`: the claim from the role that owns the workload, or from the CISO for a contained breach. Workload and Objective totals therefore match.
* The data follows VEST Schema 0.5. Cost per outcome, margin, and ROI use Cost Confirmed: production cost less the cost of pending Outcomes, unlinked cost included.
* Across several months, add the totals first, then work out the ratio. Months with no confirmed Outcome count too, because failed and unlinked work is still a cost. Cost per outcome, margin, and ROI are blank only when nothing in the whole range is confirmed.
* N/A in a KPI means nothing is confirmed yet, or nobody has made that kind of claim. It is not a zero or a loss.
* Failed work is an estimate for Cohort Mode workloads: the share of attempts that failed, times the cost.
* Idle GPU cost is the explorer's own figure, not a VEST measure. It is inside production cost, and the charts show it as its own category.
* Booked and reported ROI each subtract the same cost. Never add them. Cost covers billed charges only, not labor.
