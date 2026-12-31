"""Dashboard 11: how fresh and how complete the data is, replayed day by day."""

def add_freshness(d):
    table, bars, tile, chart, m, USD, INT, PCT = d.table, d.bars, d.tile, d.chart, d.m, d.USD, d.INT, d.PCT
    strip = chart("Which days have arrived, by source", "strip", "heatmap_v2", x_axis="DayLabel", groupby="SourceName", metric=m("MAX(StatusCode)", "Status"), linear_color_scheme="vest_status", value_bounds=[0, 3],
                  normalize_across="heatmap", normalized=False, show_legend=False, show_percentage=False, show_values=True, sort_x_axis="alpha_asc", sort_y_axis="alpha_desc", xscale_interval=2, yscale_interval=1, left_margin=170, bottom_margin="auto",
                  y_axis_format=",.0f", row_limit=10000, x_axis_time_format="smart_date")
    d.dashboard("vest-data-freshness", "11. Data Freshness and Coverage", ("""
## Is it late, or is it missing?
**Timing gaps** close on their own: wait. **Coverage gaps** never close: explain them or fix them. On the first day they can look identical.

This dashboard replays how the data arrived. Pick a day in the filter, press Apply, then step forward. Good days: **2026-12-13** (an outage), **2026-12-21** (a normal day behind), **2026-12-28** (everything has landed).

The arrival times and the gaps are made up and live in `sample_data_explorer/supporting_data/freshness/`. They add cost that is **not** in the other dashboards, so totals here are higher.
""", 27), [
        ([(tile("Safe to report through", "safe_through", "MIN(CompleteThrough)", USD, sub="Every source complete up to this day", time_format="%b %d", force_timestamp_formatting=True), 3), (tile("Billed so far", "cost_bridge", "SUM(Cost)", USD, sub="Cost that has arrived"), 3),
          (tile("Telemetry missing", "cost_bridge", "COALESCE(SUM(Cost) FILTER (CostState = '9 Telemetry missing'), 0)", USD, sub="Billed, and nothing measured it"), 3),
          (tile("Hidden inside shared pools", "pool_coverage", "COALESCE(SUM(UnmeasuredCost) FILTER (MeasuredShare < 0.98), 0)", USD, sub="Charged to tasks that did not use it"), 3)], 20),
        ([(strip, 9), ("### Read the strip\n**3** complete\n\n**2** provisional: cost has arrived and may still change\n\n**1** awaited: inside its normal delay\n\n**0** overdue: past its cutoff\n\nThe first day that is not a 3, in any row, stops the report. Each provider has its own cutoff.\n\nOnly workloads that run every day are listed. For any other, a quiet day and a lost day look the same.", 3)], 54),
        ([(tile("Cost without activity", "cost_coverage", "Cost without Activity Rate", ",.1%", sub="Act above 5%. Here, idle GPUs"), 3),
          ("### The seven completeness checks\nLook at these before you trust a KPI. Red has passed the Schema's limit. They cover the finished data behind the other dashboards, so the \"As of\" filter does not change them. Tasks without Outcome Rate has no fixed limit: watch for a rise. N/A means nothing is pending.", 9)], 20),
        ([(d.agg_table("Completeness checks by workload", "kpi_summary", ["WorkloadName"], ["Activity without Cost Rate", "Cost Unlinked Rate", "Tasks without Activity Rate", "Tasks without Outcome Rate", "Outcomes without Task Rate", "Outcomes Pending Overdue Rate"], sort="Cost Production", limits=[(n, ">", v) for n, v in (("Activity without Cost Rate", 0), ("Cost Unlinked Rate", 0.05), ("Tasks without Activity Rate", 0), ("Outcomes without Task Rate", 0), ("Outcomes Pending Overdue Rate", 0))]), 12)], 47),
        ([(table("What holds back the report", "safe_through", ["SourceName", "CompleteThrough", "DaysBehind", "HoldsBackReporting"], None, (), ["CompleteThrough", "SourceName"], fmt={"DaysBehind": INT}), 5),
          (table("If you do not wait: support_bot cost per task", "early_kpi", ["DayLabel", "Tasks", "Cost", "CostPerTask", "CostStatus"], None, (), ["Day"], fmt={"Cost": USD, "CostPerTask": "$,.3f"}), 7)], 40),
        ([(bars("Where every billed dollar stands (USD)", "cost_bridge", "CostState", m("SUM(Cost)", "Cost (USD)"), None, None, fmt=USD, horizontal=True, values=True), 8),
          ("### One line per reason\n**1 and 2** reached an outcome.\n\n**3 to 5** reached work, but not a result. A cohort is recorded once a month, so December waits in 4 until December 21.\n\n**7 is explained.** A support fee never has telemetry. Report it beside AI outcomes, not inside them.\n\n**9 needs fixing.** Someone is using AI and nobody measures it.\n\nKeep 7 and 9 apart, or the fee hides the problem.", 4)], 54),
        ([(table("What to do about each gap", "aging", ["Action", "Item", "Source", "FirstDay", "LastDay", "Days", "OldestDays", "CutoffDays", "Tokens", "Cost"], None, (), ["Action", "-OldestDays"], fmt={"Cost": USD, "Tokens": INT}), 12)], 56),
        ([("### The replay\nThe charts below show every day at once and ignore the filter. Timing gaps are valued at the charge that arrived later, which you would not know on the day.", 12)], 16),
        ([(bars("Timing gaps close (USD)", "open_gaps", "SnapshotDate", m("SUM(Cost)", "Open (USD)"), "Gap", None, "GapKind = 'Timing'", grain="P1D", fmt=USD), 6),
          (bars("Coverage gaps stay (USD)", "open_gaps", "SnapshotDate", m("SUM(Cost)", "Open (USD)"), "Gap", None, "GapKind = 'Coverage'", grain="P1D", fmt=USD), 6)], 46),
        ([(bars("Late telemetry moves cost between workloads: December 8 to 10", "late_batch", "SnapshotDate", m("SUM(Cost)", "Allocated (USD)"), "WorkloadId", None, grain="P1D", fmt=USD), 8),
          ("### Nothing looked broken\n`soc_triage` lost its telemetry for three days. The bill still arrived, so its cost was spread over whoever was left.\n\n`support_bot` read **$16.11** on December 13. Its real cost was **$4.16**.\n\nThe total was right the whole time. The strip catches it, and so does checking billed usage against measured usage.", 4)], 50),
        ([(bars("Billed against measured: Claude API, claude-sonnet-5-5 (USD)", "pool_split", "Day", m("SUM(Cost)", "Cost (USD)"), "Part", None, grain="P1D", fmt=USD), 8),
          ("### The most dangerous gap\nFrom December 11, part of this pool goes unmeasured. A mistyped key labels usage with an account that does not exist, then a script skips the gateway.\n\nAllocation still shares out the whole bill, so it reconciles, and every measured task is overcharged.\n\nThe mistyped key shows up twice: here as cost without usage, and in the list above as usage without cost.", 4)], 50),
        ([(table("Charges that changed a month after it closed", "closed_month_changes", ["InvoiceIssuerName", "UsageDay", "MonthClosed", "Delivered", "ChargeDescription", "Amount", "TasksRepriced"], None, (), ["Delivered"], fmt={"Amount": USD}), 12)], 22)],
        [("As of", "snapshots", "Snapshot", "2026-12-21", False)])
