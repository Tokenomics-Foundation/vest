"""The Data Guide: eight dashboards that teach the five datasets table by table, and prove the numbers behind the other dashboards."""

def add_data_guide(d):
    table, agg, bars, tile, m, board = d.table, d.agg_table, d.bars, d.tile, d.m, d.dashboard
    INT, USD, PCT, SMALL = d.INT, d.USD, d.PCT, "$,.6f"
    plain = lambda name, ds, x, metric, flt, fmt: bars(name, ds, x, metric, None, None, flt, fmt=fmt, horizontal=True, values=True)
    count = lambda label="Rows": m("COUNT(*)", label)

    def dictionary(ds):
        return ([(table(f"Every column in {ds}", "data_dictionary", ["Position", "ColumnName", "Role", "Required", "Meaning", "DataType", "FilledShare", "DistinctValues", "Lowest", "Highest"], None, f"Dataset = '{ds}'", ["Position"], fmt={"FilledShare": ".0%"}, page=12), 12)], 66)
    def example(ds, title, a, b, note, h=62):
        c = table(title, "example_rows", ["ColumnName", "RecordA", "RecordB", "Meaning"], None, f"Dataset = '{ds}'", ["Position"], desc=f"RecordA: {a}. RecordB: {b}.")
        return ([(c, 9), (f"### Read one record\n**RecordA** is {a}.\n\n**RecordB** is {b}.\n\n{note}", 3)], h)
    def checks(ds):
        return ([(table(f"Checks on {ds}", "checks", ["CheckNumber", "CheckName", "HowTested", "RowsTested", "Failures", "CheckResult", "Example"], None, f"Dataset = '{ds}'", ["CheckNumber"]), 12)], 40)
    def raw(ds, cols, order):
        return ([(table(f"Browse the {ds} rows", ds, cols, None, (), order, limit=5000, page=10, fmt={"EffectiveCost": SMALL, "ListUnitPrice": "$,.4f", "ActivityWeight": ",.1f"}), 12)], 58)
    def rowcount(label, sql, ds, sub, fmt=INT, flt=()): return tile(label, ds, sql, fmt, None, flt, sub)
    WORKLOAD = lambda ds: [("Workload", ds, "WorkloadId", None, True)]

    # ------------------------------------------------------------ 1
    board("data-guide-1-start-here", "Data Guide 1: Start Here", ("""
## Five tables, one chain
**Cost and Usage** says what you were billed. **Telemetry** says what work used it. **Task** says whether the work passed. **Outcome** says what changed in the business, and whether it held. **Value** says what it was worth.

Read these eight dashboards in order. One support chat, `sess_7005`, runs through all of them, with the Outcome it led to: `support_cost_2026_11`. By the end you can trace any number on the high-level dashboards back to the rows it came from. Everything is synthetic except the unit prices.
""", 24), [
        ([(rowcount("Data checks passed", "COUNT(*) FILTER (CheckResult = 'Pass')", "checks", "Details in Data Guide 8"), 3), (rowcount("Data checks failed", "COUNT(*) FILTER (CheckResult = 'Fail')", "checks", "Should be zero"), 3),
          (rowcount("Rows across the five tables", "SUM(RowCount)", "table_map", "As delivered in the CSV files"), 3), (rowcount("Columns documented", "COUNT(Meaning)", "data_dictionary", "Each one is explained in this series"), 3)], 20),
        ([(table("What one row is, in each table", "table_map", ["Step", "Dataset", "Answers", "OneRowIs", "UniqueBy", "RowCount", "UniqueRows"], None, (), ["Step"], fmt={"RowCount": INT, "UniqueRows": INT}), 9),
          ("### Learn the grain first\nMost mistakes with this data come from misreading what a row is.\n\nAn outcome can have two rows, and hundreds of tasks behind it. A ticket can have two sessions. A session can have two telemetry rows, one per model.\n\n**Looks right when** RowCount equals UniqueRows on every line.", 3)], 42),
        ([(table("How the tables join, and what does not match", "join_coverage", ["Step", "JoinName", "JoinedOn", "RowsTested", "NoPartner", "WhyNoPartner"], None, (), ["Step"], fmt={"RowsTested": INT, "NoPartner": INT}), 9),
          ("### Unmatched is not always wrong\nTwo joins leave rows behind on purpose. Work still running has no Task row, and an outcome nobody valued has no claim.\n\nThat is why every join from Telemetry must be a left join. An inner join would quietly drop cost.\n\n**Looks right when** every line marked *None expected* shows zero.", 3)], 46),
        ([(table("Reserved values in the ID columns", "reserved_ids", ["IdPattern", "WhatItMeans", "TelemetryRows"], None, (), ["-TelemetryRows"], fmt={"TelemetryRows": INT}), 6),
          (table("Rows per workload in Telemetry", "telemetry_shape", ["WorkloadId", "Source", "RowCount", "TaskIds", "FirstDay", "LastDay"], None, (), ["-RowCount"], fmt={"RowCount": INT}), 6)], 46)])

    # ------------------------------------------------------------ 2
    board("data-guide-2-cost-and-usage", "Data Guide 2: Cost and Usage", ("""
## The bill
One row is one charge: one service, one model, and one type of token, for one day. GPUs are billed as one row per machine per day. Nothing on the bill names a workload or a task. That is the gap the other tables fill.

The columns follow FOCUS 1.5, so this table has more of them than VEST needs. The Required column in the dictionary below shows which ones VEST uses.
""", 22), [
        ([(rowcount("Charge rows", "COUNT(*)", "charge_check", "One per service, model, meter, and day"), 3), (rowcount("Total cost", "SUM(EffectiveCost)", "charge_check", "The number everything ties back to", USD), 3),
          (rowcount("Days covered", "COUNT(DISTINCT Day)", "charge_check", "October 1 to December 20"), 3), (rowcount("Largest price error", "MAX(ABS(Difference))", "charge_check", "Cost minus quantity times price", SMALL), 3)], 20),
        example("CostAndUsage", "The bill on the day of sess_7005", "the output tokens charge", "the cache read charge",
                "Same service, same model, same day, two rows. The token type sits in SkuMeter, and the price differs by a factor of one hundred.\n\nThe chat is not named anywhere. This charge covers every workload that used the model that day.\n\nEmpty cells are columns that do not apply, such as ResourceId on a token charge."),
        ([(table("Every price, against the published list", "price_check", ["SkuId", "SkuMeter", "PricingUnit", "Charges", "LowestCharged", "HighestCharged", "PublishedPrice", "Cost", "MatchesPublished"], None, (), ["SkuId"], fmt={"LowestCharged": "$,.4f", "HighestCharged": "$,.4f", "PublishedPrice": "$,.4f", "Cost": USD, "Charges": INT}), 9),
          ("### Check the prices\nModel prices are per million tokens. The GPU price is per hour.\n\nCache reads cost far less than fresh input, and output costs the most. That spread is why Telemetry needs weights and cannot share cost by raw token count.\n\n**Looks right when** the lowest and highest price charged both equal the published price.", 3)], 62),
        ([(plain("Tokens billed, by type", "charge_check", "SkuMeter", m("SUM(ConsumedQuantity)", "Tokens"), "ConsumedUnit = 'Tokens'", ".3s"), 5),
          (plain("Cost billed, by type", "charge_check", "SkuMeter", m("SUM(EffectiveCost)", "Cost (USD)"), "ConsumedUnit = 'Tokens'", USD), 4),
          ("### Volume is not cost\nCache reads are most of the tokens and about a sixth of the model cost. Output and cache writes are few of the tokens and most of the cost.\n\nAnyone judging spend by token count alone will look in the wrong place.", 3)], 44),
        ([(bars("Cost per day, by service", "charge_check", "Day", m("SUM(EffectiveCost)", "Cost (USD)"), "ServiceName", None, grain="P1D", fmt=USD), 9),
          ("### Check the shape\nThe GPUs cost the same every day, because they are billed around the clock. Claude services start in November and dip on weekends.\n\n**Looks right when** the GPU band is flat and no day is missing.", 3)], 46),
        checks("CostAndUsage"), dictionary("CostAndUsage"),
        raw("CostAndUsage", ["ChargePeriodStart", "ServiceName", "SkuId", "ResourceId", "SubAccountId", "ConsumedQuantity", "ConsumedUnit", "PricingQuantity", "ListUnitPrice", "EffectiveCost"], ["ChargePeriodStart", "ServiceName", "SkuId"])],
        [("Service", "charge_check", "ServiceName", None, True)])

    # ------------------------------------------------------------ 3
    board("data-guide-3-telemetry", "Data Guide 3: Telemetry", ("""
## The meter inside the building
One row is one task's use of one model, or one GPU, for one day. The first columns match the bill. TaskId, OutcomeId, and WorkloadId are what the bill cannot tell you.

Telemetry holds usage, never dollars. Dollars arrive in Data Guide 4, when this table meets the bill.
""", 20), [
        ([(rowcount("Telemetry rows", "SUM(RowCount)", "telemetry_shape", "One per task, model, and day"), 3), (rowcount("Billed tokens measured", "SUM(Measured) FILTER (Unit = 'Tokens') / SUM(Billed) FILTER (Unit = 'Tokens')", "billed_vs_measured", "The rest had no instrumentation", ".2%"), 3),
          (rowcount("Billed GPU-hours used", "SUM(Measured) FILTER (Unit = 'Hours') / SUM(Billed) FILTER (Unit = 'Hours')", "billed_vs_measured", "The rest was idle", PCT), 3), (rowcount("Pools billed but not measured", "COUNT(*) FILTER (Measured IS NULL)", "billed_vs_measured", "Should be zero"), 3)], 20),
        example("Telemetry", "The two telemetry rows for sess_7005", "the model that answered the customer", "the small model that routed the question",
                "One session, two models, so two rows with the same TaskId.\n\nInputTokenCount already contains the cache reads and writes. Adding them again would double count. Subtract them to find the uncached part.\n\nActivityWeight is the only number that decides how much cost this row receives.", 48),
        ([(table("What each source can and cannot report", "telemetry_shape", ["WorkloadId", "Source", "RowCount", "HasCalls", "HasTokens", "HasDuration", "HasActivity"], None, (), ["Source", "WorkloadId"], fmt={k: ".0%" for k in ("HasCalls", "HasTokens", "HasDuration", "HasActivity")}), 8),
          ("### Empty cells have a reason\nInstrumented workloads report calls, tokens, and time. The catalog job kept only a daily token total in its own log, so its token columns are empty and ActivityQuantity is filled.\n\nGPU workloads fill both. Cost is shared by GPU-hours there, because hours are what the provider bills.\n\n**Looks right when** each line is all or nothing.", 4)], 50),
        ([(bars("Token mix by workload", "token_mix", "WorkloadId", m("SUM(Tokens)", "Tokens"), "TokenType", None, fmt=".3s", horizontal=True), 8),
          ("### Look for the cache\nChat and agent workloads resend the same context on every turn, so most of their input should come from cache.\n\nsoc_triage caches less because it reads fresh logs for every alert. Low cache use on a long conversation is worth a question.", 4)], 50),
        ([(bars("Tokens billed but not measured, by day", "billed_vs_measured", "Day", m("SUM(Gap) / SUM(Billed)", "Unmeasured share"), None, None, "Unit = 'Tokens'", grain="P1D", fmt=".2%"), 8),
          ("### Billed and measured never match exactly\nA few calls always escape instrumentation. This sample leaves a small gap on the Claude API and none on Claude Chat or Claude Code.\n\n**Looks right when** the gap is small, never negative, and steady. Negative means telemetry counted something twice.", 4)], 46),
        checks("Telemetry"), dictionary("Telemetry"),
        raw("Telemetry", ["TelemetryPeriodStart", "WorkloadId", "TaskId", "OutcomeId", "ServiceName", "ModelId", "InvocationCount", "InputTokenCount", "CacheReadTokenCount", "CacheWriteTokenCount", "OutputTokenCount", "ActivityQuantity", "ActivityUnit", "ActivityWeight"], ["TelemetryPeriodStart", "WorkloadId", "TaskId"])],
        WORKLOAD("telemetry_shape"))

    # ------------------------------------------------------------ 4
    board("data-guide-4-allocation", "Data Guide 4: How Cost Reaches a Task", ("""
## The one calculation to understand
Charges that share a service, model, and day form a **pool**. Each telemetry row takes a share of its pool.

**Share** = the row's ActivityWeight ÷ the pool's total ActivityWeight

**Allocated cost** = share × the pool's billed cost

The filters above start on the pool and day of `sess_7005`. Change either one to work through another. The rest of this page covers every pool.
""", 26), [
        ([(rowcount("Billed for this pool and day", "MAX(PoolCost)", "weight_walk", "From Cost and Usage", SMALL), 3), (rowcount("Allocated to the rows below", "SUM(AllocatedCost)", "weight_walk", "Should equal the first number", SMALL), 3),
          (rowcount("Total weight in the pool", "SUM(ActivityWeight)", "weight_walk", "The number each row is divided by", ",.0f"), 3), (rowcount("Rows sharing the pool", "COUNT(*)", "weight_walk", "Tasks from several workloads"), 3)], 20),
        ([(table("Work it through, row by row", "weight_walk", ["WorkloadId", "TaskId", "Uncached", "CacheWrite", "CacheRead", "Output", "ActivityQuantity", "RebuiltWeight", "ActivityWeight", "ShareOfPool", "AllocatedCost"], None, (), ["-ActivityWeight"], page=10,
                  fmt={"Uncached": INT, "CacheWrite": INT, "CacheRead": INT, "Output": INT, "ActivityQuantity": ",.2f", "RebuiltWeight": ",.1f", "ActivityWeight": ",.1f", "ShareOfPool": ".2%", "AllocatedCost": SMALL}), 9),
          ("### Where a weight comes from\nEvery token is converted to its equivalent in uncached input, using the prices on the bill.\n\nOn Sonnet, output costs five times as much as input, so each output token counts as 5. A cache read costs a twentieth, so it counts as 0.05. A five-minute cache write counts as 1.25.\n\nRebuiltWeight does that arithmetic from scratch.\n\n**Looks right when** RebuiltWeight equals ActivityWeight.", 3)], 60),
        ([(table("Every pool, shared out in full", "pool_summary", ["PoolName", "Days", "MostWorkloadsInADay", "Billed", "Allocated", "Difference", "PricedDirectly", "BilledAbovePriced"], None, (), ["-Billed"], fmt={"Billed": USD, "Allocated": USD, "Difference": "$,.4f", "PricedDirectly": USD, "BilledAbovePriced": ".2%"}), 9),
          ("### Two ways to the same answer\n**Allocated** shares out the bill. It always adds up to the bill, even if a weight is wrong.\n\n**PricedDirectly** ignores the bill and multiplies tokens by list price. It can disagree, which makes it the better test.\n\n**Looks right when** Difference is zero, and BilledAbovePriced is zero for Claude Chat and Claude Code and under 1.5 percent on the Claude API, where some calls went unmeasured.", 3)], 48),
        ([(bars("GPU-hours: used and idle", "gpu_hours", "Day", m("SUM(Hours)", "GPU-hours"), "UsedBy", None, grain="P1D", fmt=",.0f"), 8),
          ("### GPUs work differently\nThe weight is hours used. The bill covers all 24. Whoever used the machine that day carries the idle hours too.\n\nWhen product_search arrived in December, checkout_fraud's cost fell with no change in its own usage. Expect that whenever a pool is shared.", 4)], 46),
        checks("Allocation")],
        [("Pool", "weight_walk", "WalkPool", "Claude API, claude-sonnet-5-5", False), ("Day", "weight_walk", "WalkDay", "2026-11-01", False)])

    # ------------------------------------------------------------ 5
    board("data-guide-5-task", "Data Guide 5: Task", ("""
## Did the work pass?
One row is one piece of work with its own pass or fail: a chat session, a pull request, an investigation. A Task can also group others, as a release groups tickets and an incident groups alerts: ParentTaskId names the group. A cohort workload has one row for the whole month instead. The verdict is TaskQualityBarMet, and it is given when the work ends, not when the result is proven.
""", 18), [
        ([(rowcount("Task rows", "COUNT(*)", "task_check", "Including one UNLINKED row per Atomic workload"), 3), (rowcount("Single tasks that passed", "COUNT(*) FILTER (TaskResult = 'Qualified') / COUNT(*)", "task_check", "Cohorts and UNLINKED rows left out", PCT, "RowKind IN ('Single task', 'Child task', 'Parent task')"), 3),
          (rowcount("Tasks under a parent", "SUM(RowsTested) FILTER (Step = 7)", "join_coverage", "ParentTaskId is filled"), 3), (rowcount("Largest formula error", "MAX(ABS(Recalculated - Net))", "task_check", "Net against the formula", ",.2f"), 3)], 20),
        example("Task", "A session that passed, beside one that failed", "sess_7005, a session that passed", "the first support session that failed",
                "Both have a judge. Here a fixed rule decided: did the bot hand off to a person?\n\nThe failed session carries rework, which is the time a person then spent.\n\nTaskMetrics holds extras such as the number of turns. Tokens and cost are not here. They stay in Telemetry."),
        ([(bars("Tasks by kind of row and result", "task_check", "RowKind", count("Rows"), "TaskResult", None, fmt=INT), 6), (bars("Who judged the work", "task_check", "JudgedBy", count("Tasks"), "TaskResult", None, "TaskId <> 'UNLINKED'", fmt=INT, horizontal=True), 6)], 44),
        ([(table("Net quantity, worked out line by line", "task_check", ["WorkloadId", "TaskId", "TaskType", "TaskUnit", "Measures", "Baseline", "Observed", "Friction", "Rework", "Recalculated", "Net"], None, (), ["WorkloadId", "TaskPeriodStart"], limit=5000, page=10, fmt={c: ",.2f" for c in ("Baseline", "Observed", "Friction", "Rework", "Recalculated", "Net")}), 9),
          ("### What the unit measures picks the formula\n**Something to reduce**, such as minutes: baseline - observed - friction - rework. That is the amount saved.\n\n**A count of results**, such as listings: observed - friction - rework. No baseline.\n\n**No baseline, no net.** Search for `clause_43`. Its baseline is kept on its parent, `contract_43`, so this step has no net.\n\n**Retries.** Search for `sess_7019`, a failed first try. Its baseline is 0, because the retry carries it. A baseline is credited once.\n\n**Grouped tasks.** A ticket carries the baseline for all of its pull requests, so each pull request has 0 and a negative net. Search for `DEV-320`, then `pr_558`.\n\n**Parents that only group.** An incident such as `inc_520` has zeros, because the time is on its alerts.\n\n**Looks right when** Recalculated equals Net, or both are empty.", 3)], 68),
        ([(agg("Range of values, by task type", "task_check", ["WorkloadId", "TaskType", "TaskUnit"], [count("Tasks"), m("MIN(ElapsedMinutes)", "Shortest (min)"), m("MEDIAN(ElapsedMinutes)", "Median (min)"), m("MAX(ElapsedMinutes)", "Longest (min)"), m("AVG(Net)", "Average net")], None, "RowKind <> 'UNLINKED row'", fmt={"Shortest (min)": ",.0f", "Median (min)": ",.0f", "Longest (min)": ",.0f", "Average net": ",.1f"}), 9),
          ("### Do the ranges make sense?\nChat sessions last minutes. Pull requests last hours. Cohorts last a month.\n\nA chat session lasting days would point to a broken clock or a bad join.\n\nPull requests average below zero because their ticket carries the baseline.\n\nTwo support averages are below zero too. Observed time there is the whole conversation, so a slow or failed chat can outlast the baseline it replaced. The support bot's value comes from contacts that never reached an agent, not from these minutes.", 3)], 61),
        checks("Task"), dictionary("Task"),
        raw("Task", ["WorkloadId", "TaskId", "OutcomeId", "ParentTaskId", "UpstreamOutcomeId", "TaskPeriodStart", "TaskPeriodEnd", "TaskType", "TaskQualityBarMet", "TaskJudgedByRole", "NetTaskQuantity", "TaskUnit", "TaskMetrics"], ["WorkloadId", "TaskPeriodStart"])],
        WORKLOAD("task_check"))

    # ------------------------------------------------------------ 6
    board("data-guide-6-outcome", "Data Guide 6: Outcome", ("""
## What changed in the business, and did it hold?
Finished work is a Task. An Outcome is the change that work led to, such as fewer support contacts in a month, so there are few of them. This table is a ledger. The first entry records a result. If it falls apart after confirmation, the first entry stays as it was and a second entry takes it back. To know where an outcome stands, **add its entries together**. Never read the first one alone.
""", 18), [
        ([(rowcount("Ledger entries", "COUNT(*)", "outcome_check", "Rows in the table"), 3), (rowcount("Outcomes", "COUNT(DISTINCT WorkloadId || OutcomeId)", "outcome_check", "UNLINKED rows left out", INT, "OutcomeId <> 'UNLINKED'"), 3),
          (rowcount("Amendments", "COUNT(*) FILTER (RowKind = 'Amendment')", "outcome_check", "Second entries, after confirmation"), 3), (rowcount("Largest formula error", "MAX(ABS(Recalculated - Net)) + 0.0", "outcome_check", "Net against the formula", ",.2f"), 3)], 20),
        example("Outcome", "Both ledger entries for support_cost_2026_11", "entry 1, for the whole of November", "entry 2, added when three tickets reopened",
                "Entry 1 still shows 300 contacts avoided. That was right when it was confirmed.\n\nEntry 2 takes off three, so the two add to 297. The month still meets its bar.\n\nCompare OutcomeReportedDateTime with OutcomePeriodStart. The Outcome was recorded before November began, so there was a plan to compare with.\n\nObjectiveId names the goal it supports.", 66),
        ([(bars("Entries by status and gate", "outcome_check", "StatusAndGate", count("Entries"), "RowKind", None, "OutcomeId <> 'UNLINKED'", fmt=INT, horizontal=True), 6),
          (agg("Days from delivery to confirmation", "outcome_check", ["OutcomeType", "OutcomeConfirmedByRole"], [count("Confirmed"), m("MIN(DaysToConfirm)", "Fewest"), m("MAX(DaysToConfirm)", "Most")], None, "RowKind <> 'Amendment' AND OutcomeStatus = 'Confirmed'", fmt={"Fewest": ",.1f", "Most": ",.1f"}), 6)], 44),
        ([(table("Every amendment, with the entry it changes", "outcome_ledger", ["OutcomeId", "OutcomeEntryNumber", "OutcomeQualityBarMet", "NetOutcomeQuantity", "OutcomeUnit", "OutcomeEntryNotes"], None, "Amended", ["OutcomeId", "OutcomeEntryNumber"], fmt={"NetOutcomeQuantity": ",.2f"}), 9),
          ("### Read the pairs\nAn amendment records only the change.\n\nThe fraud cohort loses 4 orders out of hundreds and still meets its bar. Support loses 3 contacts out of 300. The invoice feature loses everything, and the extra contacts it caused push the net below zero.\n\n**Looks right when** every entry 2 follows a confirmed entry 1. In the table above, confirmation should never come before the date in OutcomeConfirmationDueDateTime.", 3)], 50),
        ([("### The same rule as Task\nHours and agent contacts are things to reduce, so net is the baseline minus observed, friction, and rework. Orders and breaches are counts, so net is observed minus friction and rework.\n\nOne difference: an outcome that measures something to reduce **must** have a baseline. Value is built on this net, so it can never be empty.\n\nAn amendment carries only the change. For `invoice_requests_down`, entry 2 has a baseline of 0.\n\n**Looks right when** Recalculated equals Net.", 12)], 30),
        ([(table("Net quantity, worked out line by line", "outcome_check", ["WorkloadId", "OutcomeId", "OutcomeEntryNumber", "OutcomeUnit", "Measures", "Baseline", "Observed", "Friction", "Rework", "Recalculated", "Net", "OutcomeEntryNotes"], None, (), ["WorkloadId", "OutcomeId", "OutcomeEntryNumber"], limit=5000, page=10, fmt={c: ",.2f" for c in ("Baseline", "Observed", "Friction", "Rework", "Recalculated", "Net")}), 12)], 58),
        checks("Outcome"), dictionary("Outcome"),
        raw("Outcome", ["WorkloadId", "OutcomeId", "OutcomeEntryNumber", "OutcomeType", "OutcomePeriodStart", "OutcomePeriodEnd", "OutcomeStatus", "OutcomeConfirmationDueDateTime", "OutcomeConfirmedDateTime", "OutcomeConfirmedByRole", "OutcomeQualityBarMet", "QualifiedOutcomeCount", "NetOutcomeQuantity", "OutcomeUnit"], ["WorkloadId", "OutcomePeriodStart"])],
        WORKLOAD("outcome_check"))

    # ------------------------------------------------------------ 7
    board("data-guide-7-value", "Data Guide 7: Value", ("""
## What was it worth, and who says so?
One row is one claim: one outcome, seen through one role. Two roles valuing the same outcome make two claims, and **those are never added together**. The one exception is an adjusting claim, which is added to the claim it adjusts. An adjusting claim names that claim in **OriginalValueClaimId**.
""", 18), [
        ([(rowcount("Claims", "COUNT(*)", "value_check", "Rows in the table"), 3), (rowcount("Adjusting claims", "COUNT(*) FILTER (starts_with(ClaimKind, 'Adjusts'))", "value_check", "Each corrects another claim"), 3),
          (rowcount("Booked claims", "COUNT(*) FILTER (ValueStatus = 'Booked')", "value_check", "Attested by someone else"), 3), (rowcount("Largest formula error", "MAX(ABS(Recalculated - Recorded))", "value_check", "Recorded value against the formula", ",.2f"), 3)], 20),
        example("Value", "Both claims for support_cost_2026_11", "the original claim, booked in December", "the adjusting claim made after three tickets reopened",
                "The original still shows its full value. It is not edited, because Finance attested it.\n\nThe adjustment is a claim of its own, made when the problem was found. Together they come to $2,524.50.\n\nOriginalValueClaimId is empty on RecordA, which is how you know it is an original. On RecordB it names RecordA.\n\nCompare ValueReportedById with ValueAttestedById. They must be different people.", 64),
        ([(table("Value, worked out line by line", "value_check", ["ValueClaimId", "OriginalValueClaimId", "ClaimKind", "ValueState", "Quantity", "ConversionMultiplier", "Recalculated", "Recorded", "ValueUnit"], None, (), ["WorkloadId", "ValueClaimId"], limit=5000, page=10, fmt={"Quantity": ",.2f", "ConversionMultiplier": ",.2f", "Recalculated": ",.2f", "Recorded": ",.2f"}), 9),
          ("### The formula\n**Quantity x ConversionMultiplier**.\n\nFor an original claim, quantity is the outcome's net as of the cutoff.\n\nFor an amended outcome, it is the change. For review time, it is minutes, and the multiplier becomes a rate per minute.\n\n**Looks right when** Recalculated equals Recorded.", 3)], 60),
        ([(agg("Each adjusted claim, netted", "value_check", ["ClaimGroup", "ValueUnit"], [m("SUM(Recorded) FILTER (OriginalValueClaimId IS NULL)", "As first claimed"), m("SUM(Recorded) FILTER (OriginalValueClaimId IS NOT NULL)", "Adjustments"), m("SUM(Recorded)", "Net value")], None, "HasAdjustment", fmt={k: ",.2f" for k in ("As first claimed", "Adjustments", "Net value")}, page=10), 9),
          ("### Net a claim\nAdd an original to every claim that names it.\n\nOriginalValueClaimId is empty on the original, so grouping by that column alone leaves the original out. ClaimGroup fixes that: it is OriginalValueClaimId when there is one, and ValueClaimId when there is not.\n\nThree of these follow an amended outcome. The fourth takes off the time people spent reviewing outreach drafts, which is more than the leads were worth.\n\n**Looks right when** an adjustment never appears without its original.", 3)], 60),
        ([(bars("Claims by kind and state", "value_check", "ClaimKind", count("Claims"), "ValueState", None, fmt=INT, horizontal=True), 6),
          (agg("Every lens and rate in use", "value_check", ["WorkloadId", "StakeholderRole", "ConversionMultiplier", "ValueUnit"], [count("Claims"), m("SUM(Recorded)", "Total recorded")], None, "starts_with(ClaimKind, 'Original')", fmt={"Total recorded": ",.0f", "ConversionMultiplier": ",.2f"}), 6)], 52),
        ([(agg("Who claimed, and who attested", "value_check", ["StakeholderRole", "ValueReportedById", "ValueAttestedByRole", "ValueAttestedById"], [count("Booked claims"), m("SUM(Recorded)", "Booked value")], None, "ValueStatus = 'Booked'", fmt={"Booked value": USD}), 9),
          ("### Do not add this column up\nRoles can value the same result twice. The COO and the CHRO both claim the workforce hours, one in dollars and one in hours. Neither is booked, so they are not in this table, but adding them would count the hours twice.\n\nThe high-level dashboards use one claim for each outcome, marked `IsDesignated` in `mart.value_detail`.\n\n**Looks right when** no attestor is also the claimant.", 3)], 44),
        checks("Value"), dictionary("Value"),
        raw("Value", ["WorkloadId", "OutcomeId", "ValueClaimId", "OriginalValueClaimId", "StakeholderRole", "ValueCategory", "ValueStatus", "ValuePeriodStart", "ValueAttestedByRole", "ConversionMultiplier", "PlannedValue", "EstimatedValue", "RealizedValue", "ValueUnit"], ["WorkloadId", "ValueClaimId"])],
        WORKLOAD("value_check"))

    # ------------------------------------------------------------ 8
    board("data-guide-8-validation", "Data Guide 8: Prove the Dashboards", ("""
## Can you trust the high-level numbers?
Two tests. First, every rule the data must follow, with the number of rows that break it. Second, the headline figures on the workload dashboards, worked out again from the five tables. The second calculation borrows only one thing from the reporting tables: the list of which lens each workload uses.

The loader runs the same checks and names any failure in its log. If you load your own data, start here.
""", 22), [
        ([(rowcount("Checks passed", "COUNT(*) FILTER (CheckResult = 'Pass')", "checks", "Out of every rule below"), 3), (rowcount("Checks failed", "COUNT(*) FILTER (CheckResult = 'Fail')", "checks", "Should be zero"), 3),
          (rowcount("Dashboard figures that match", "COUNT(*) FILTER (TieResult = 'Match')", "tie_out", "Second calculation agrees"), 3), (rowcount("Dashboard figures that differ", "COUNT(*) FILTER (TieResult = 'Differs')", "tie_out", "Should be zero"), 3)], 20),
        ([(table("Every check", "checks", ["CheckNumber", "Dataset", "CheckName", "HowTested", "RowsTested", "Failures", "CheckResult", "Example"], None, (), ["-Failures", "CheckNumber"], fmt={"RowsTested": INT, "Failures": INT}, page=20), 9),
          ("### How to read it\nFailures sort to the top. **Example** gives the ID of a broken row, so you can look it up in the browse table on that dataset's page.\n\nRowsTested matters as much as Failures. A rule that tested zero rows has proven nothing.\n\n**What these checks cannot tell you:** whether a baseline is fair, whether a multiplier is right, or whether an outcome was worth pursuing. Those are judgments, and people own them.", 3)], 96),
        ([(table("Dashboard figures, calculated twice", "tie_out", ["WorkloadId", "Figure", "FromRawTables", "OnDashboard", "Difference", "TieResult"], None, (), ["WorkloadId", "Figure"], fmt={"FromRawTables": ",.4f", "OnDashboard": ",.4f", "Difference": ",.4f"}, page=14), 9),
          ("### Where each figure comes from\n**Production cost** is allocated cost, without planned overhead.\n\n**Failed work** and **unlinked or running** are shares of production cost. Failed is an estimate for cohorts.\n\n**Cost confirmed** is production cost less the cost of pending outcomes, over every month. Cost per outcome and ROI are built on it.\n\n**Booked, reported, and estimated value** use one claim for each outcome, in dollars.\n\nA blank figure means there is nothing to report, such as value on a workload with no claims.", 3)], 76)],
        WORKLOAD("tie_out"))
