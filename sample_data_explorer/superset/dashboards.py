"""Dashboards as code. Reads the DuckDB tables for column types and writes one Superset asset bundle (a zip of YAML)."""
import os, re, sys, uuid, zipfile
import duckdb, yaml
from measures import MEASURES, DESCRIPTIONS

DB = os.getenv("DUCKDB_FILE", "/warehouse/explorer.duckdb")
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/vest_assets.zip"
uid = lambda *p: str(uuid.uuid5(uuid.NAMESPACE_URL, "vest-explorer/" + "/".join(p)))
STAMP = "2026-12-23T00:00:00+00:00"
files = {}
def put(path, obj): files[path] = yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=1000)

# Colors follow the meaning, on every dashboard.
BLUE, RED, YELLOW, VIOLET, GREEN, ORANGE, GRAY, PALE = "#257de0", "#dc3c3d", "#f2a600", "#6a4ce2", "#008a17", "#f47230", "#9c9c9c", "#9dc8f7"
COLORS = {"Qualified Task": BLUE, "Failed Task": RED, "Unlinked": YELLOW, "Running Task": VIOLET, "Planned Overhead": GRAY, "Unlinked Workload": ORANGE,
          "Idle GPU": "#475569", "Failed, Estimated": "#ef9a9a", "Cost Failed Rate": RED, "Cost Unlinked Rate": YELLOW,
          "Qualified": BLUE, "Failed": RED, "Cost Confirmed": BLUE, "Cost Pending": GRAY, "Value Booked": GREEN, "Value Reported": BLUE, "Value Estimated Pending": GRAY, "Parent task": VIOLET, "Child task": BLUE, "Single task": PALE, "Pending": GRAY, "Recalled After Confirmation": ORANGE, "Booked": GREEN, "Reported": BLUE, "Estimated": GRAY,
          "1 Planned": PALE, "2 Realized": BLUE, "checkout_fraud": BLUE, "product_search": ORANGE, "Idle": GRAY, "Original": BLUE, "Adjusting": ORANGE,
          "claude-opus-5-5": BLUE, "claude-sonnet-5-5": ORANGE, "claude-haiku-5-5": "#00b894",
          "1 Cache read": PALE, "2 Cache write": VIOLET, "3 Uncached input": BLUE, "4 Output": ORANGE, "UNLINKED row": GRAY, "Amendment": ORANGE, "Cohort": VIOLET, "Single outcome": BLUE,
          "Claude API": BLUE, "Claude Chat": ORANGE, "Claude Code": "#00b894", "Amazon Elastic Compute Cloud": GRAY,
          "Cost not arrived": BLUE, "Cost still provisional": YELLOW, "Telemetry late": RED, "Account never instrumented": RED, "Shared pool partly measured": ORANGE, "No telemetry expected": GRAY,
          "Cost explained by telemetry": BLUE, "Cost nobody measured": ORANGE, "support_bot": BLUE, "soc_triage": ORANGE, "UNLINKED": GRAY}

# ---------------------------------------------------------------- database and datasets
DBU = uid("db")
put("databases/VEST.yaml", dict(database_name="VEST", sqlalchemy_uri=f"duckdb:///{DB}", cache_timeout=0, expose_in_sqllab=True, allow_run_async=False, allow_ctas=False, allow_cvas=False,
    allow_dml=False, allow_file_upload=False, extra=dict(engine_params=dict(connect_args=dict(read_only=True)), metadata_params={}, metadata_cache_timeout={}, schemas_allowed_for_file_upload=[]), uuid=DBU, version="1.0.0"))
con = duckdb.connect(DB, read_only=True)
MAIN_TIME = {"allocated_cost": "Day", "gpu_hours": "Day", "task_detail": "TaskPeriodStart", "outcome_detail": "PeriodStart", "outcome_ledger": "OutcomeReportedDateTime", "value_detail": "ValuePeriodStart",
             "plan_vs_actual": "ValuePeriodStart", "outcome_view": "PeriodStart", "trace": "RecordedAt", "trace_charges": "ChargePeriodStart", "trace_telemetry": "TelemetryPeriodStart", "outcome_brief": "PeriodStart", "parent_task": "TaskPeriodStart", "outcome_value": "WindowCloses", "charge_check": "Day", "token_mix": "Day", "billed_vs_measured": "Day", "weight_walk": "Day", "task_check": "TaskPeriodStart", "outcome_check": "OutcomePeriodEnd", "CostAndUsage": "ChargePeriodStart", "Telemetry": "TelemetryPeriodStart", "Task": "TaskPeriodStart", "Outcome": "OutcomePeriodStart", "Value": "ValuePeriodStart",
             "open_gaps": "SnapshotDate", "late_batch": "SnapshotDate", "pool_coverage": "Day", "strip": "Day", "early_kpi": "Day", "cost_by_class": "Day", "kpi_summary": "Month", "cost_coverage": "Day", "drill_cost": "Day"}
# The five VEST datasets keep the Schema's column names. These helpers sit behind the Portfolio, so they get plain ones.
PLAIN = {"kpi_summary", "workload_summary", "cost_by_class", "drill_cost", "objective_summary", "objective_value_plan", "outcome_brief", "parent_task"}
plain = {"WorkloadName": "Workload", "OutcomeId": "Outcome", "TaskId": "Task", "ChildTaskId": "Child Task", "GrandchildTaskId": "Grandchild Task", "ObjectiveName": "Objective", "ObjectiveOwnerRole": "Owner", "ObjectiveStatus": "Status", "MeasureName": "Measured by", "MeasureUnit": "Unit", "BaselineValue": "Started at", "CurrentValue": "Now", "TargetValue": "Target", "OutcomeName": "Outcome", "WindowCloses": "Final by", "Decision": "Decision needed", "DollarsAtStake": "Dollars at stake", "AiConfirmed": "From AI", "AiPending": "From AI, pending", "AiShare": "AI share of the change", "ValueState": "State", "CostWithChildren": "Cost", "DayLabel": "Day", "ServiceProviderName": "Provider", "ServiceName": "Service", "ModelOrResource": "Model or resource", "CostClass": "What it produced"}
def label_of(table, col):
    if table not in PLAIN: return None
    return plain.get(col) or re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", col).capitalize().replace("gpu", "GPU").replace(" id", " ID")
for schema, table in con.execute("SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema IN ('vest', 'ref', 'mart', 'guide', 'fresh') ORDER BY ALL").fetchall():
    cols = con.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = ? AND table_name = ? ORDER BY ordinal_position", [schema, table]).fetchall()
    put(f"datasets/VEST/{schema}_{table}.yaml", dict(table_name=table, main_dttm_col=MAIN_TIME.get(table), description=("One of the five VEST datasets, with the Schema's column names. Synthetic." if schema == "vest" else "Helper for the charts, not a VEST dataset. " + DESCRIPTIONS.get(table, "")).strip(), default_endpoint=None, offset=0, cache_timeout=0, catalog=None, schema=schema, sql=None, params=None,
        template_params=None, filter_select_enabled=True, fetch_values_predicate=None, extra=dict(certification=dict(certified_by="the VEST project", details="One of the five VEST datasets. Synthetic, and follows VEST Schema 0.5.")) if schema == "vest" else None, normalize_columns=False, always_filter_main_dttm=False, uuid=uid("ds", table),
        metrics=[dict(metric_name="count", verbose_name="Rows", metric_type="count", expression="COUNT(*)", description=None, d3format=None, currency=None, extra={}, warning_text=None)]
            + [dict(metric_name=n, verbose_name=short[0] if short else None, metric_type="expression", expression=sql, description=text, d3format=fmt or None, currency=None, extra={}, warning_text=None) for n, sql, fmt, text, *short in MEASURES.get(table, [])],
        columns=[dict(column_name=n, verbose_name=label_of(table, n), is_dttm=t.startswith("TIMESTAMP"), is_active=True, type=t, advanced_data_type=None, groupby=True, filterable=True, expression=None, description=None, python_date_format=None, extra={}) for n, t in cols],
        version="1.0.0", database_uuid=DBU))

# ---------------------------------------------------------------- chart helpers
GUIDE_TABLES = {t for (t,) in con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'guide'").fetchall()}
def pick(ds, sql, fmt, label):
    """A saved measure by name. Superset ignores a tile's own format on one, so where the format differs, use its formula."""
    known = {n: (f, x) for n, x, f, *_ in MEASURES.get(ds, [])}
    if sql not in known: return m(sql, label)
    return sql if known[sql][0] == fmt else m(known[sql][1], label)
def m(sql, label): return dict(expressionType="SQL", sqlExpression=sql, label=label, hasCustomLabel=True, optionName="metric_" + uid("m", sql, label)[:8])
def where(sql): return dict(clause="WHERE", expressionType="SQL", sqlExpression=sql, filterOptionName="filter_" + uid("f", sql)[:8])
def chart(name, ds, viz, w=None, flt=(), desc=None, **p):
    f = ([where(f"WorkloadId = '{w}'")] if w else []) + [where(x) for x in ([flt] if isinstance(flt, str) else flt)]
    u = uid("chart", w or "all", name) if ds not in GUIDE_TABLES else uid("chart", "guide", ds, name)
    path = f"charts/{w or ('guide_' + ds if ds in GUIDE_TABLES else 'all')}_{''.join(c if c.isalnum() else '_' for c in name)}.yaml"
    assert path not in files, f"Two charts would share {path}"
    put(path, dict(slice_name=name, description=desc, certified_by=None, certification_details=None, viz_type=viz,
        params=dict(viz_type=viz, adhoc_filters=f, color_scheme="vest", extra_form_data={}, annotation_layers=[], **p), query_context=None, cache_timeout=0, uuid=u, version="1.0.0", dataset_uuid=uid("ds", ds)))
    return (u, name)
def tile(name, ds, sql, fmt, w=None, flt=(), sub="", **k):
    """sql is a formula, or the name of a measure saved on the dataset."""
    return chart(name, ds, "big_number_total", w, flt, metric=pick(ds, sql, fmt, name), y_axis_format=fmt, subheader=sub, header_font_size=0.35, subheader_font_size=0.15, conditional_formatting=[], **({"time_format": "smart_date"} | k))
def bars(name, ds, x, metric, by=None, w=None, flt=(), stack=True, grain=None, fmt=",.2f", horizontal=False, xt="", yt="", total=False, values=False, desc=None, sort=None):
    p = dict(x_axis=x, metrics=metric if isinstance(metric, list) else [metric], groupby=[by] if by else [], stack="Stack" if stack and (by or isinstance(metric, list)) else None, orientation="horizontal" if horizontal else "vertical", row_limit=10000,
        show_legend=bool(by) or isinstance(metric, list), legendType="plain", legendOrientation="top", rich_tooltip=True, showTooltipTotal=bool(by), tooltipTimeFormat="%Y-%m-%d", y_axis_format=fmt, x_axis_time_format="%b %d", order_desc=True,
        show_value=values or total, only_total=total, truncateXAxis=True, truncate_metric=True, y_axis_bounds=[None, None], x_axis_title=xt, y_axis_title=yt, x_axis_title_margin=30 if xt else 0, y_axis_title_margin=45 if yt else 0,
        y_axis_title_position="Left", x_axis_sort_asc=True, sort_series_type="name", sort_series_ascending=True, time_shift_color=True, minorTicks=False)
    if grain: p["time_grain_sqla"] = grain
    else: p |= dict(xAxisForceCategorical=True, x_axis_sort=sort or x, x_axis_sort_asc=not horizontal)
    return chart(name, ds, "echarts_timeseries_bar", w, flt, desc, **p)
def table(name, ds, cols, w=None, flt=(), order=(), limit=1000, fmt=None, page=0, desc=None, stamp="%Y-%m-%d"):
    import json
    return chart(name, ds, "table", w, flt, desc, query_mode="raw", all_columns=cols, order_by_cols=[json.dumps([c.lstrip("-"), not c.startswith("-")]) for c in order], row_limit=limit, server_page_length=10, page_length=page,
        table_timestamp_format=stamp, show_cell_bars=False, color_pn=False, allow_render_html=False, column_config={c: {"d3NumberFormat": f, "d3SmallNumberFormat": f} for c, f in (fmt or {}).items()}, include_search=page > 0)
def agg_table(name, ds, by, metrics, w=None, flt=(), fmt=None, desc=None, page=0, limits=(), sort=None):
    """limits: (measure, operator, value) marks a cell that has passed it."""
    return chart(name, ds, "table", w, flt, desc, query_mode="aggregate", groupby=by, metrics=metrics, timeseries_limit_metric=sort, order_desc=True, page_length=page, include_search=page > 0, row_limit=1000, table_timestamp_format="%Y-%m-%d", show_cell_bars=False, color_pn=False,
        conditional_formatting=[dict(column=c, operator=op, targetValue=v, colorScheme="#f4a9a8", useGradient=False) for c, op, v in limits],
        column_config={c: {"d3NumberFormat": f, "d3SmallNumberFormat": f} for c, f in ({n: f for n, _, f, *_ in MEASURES.get(ds, []) if n in metrics} | (fmt or {})).items()})

def dashboard(slug, title, story, rows, filters=(), css=""):
    """rows: list of rows; each row is a list of (chart or markdown text, width) with a shared height, given last."""
    pos = {"DASHBOARD_VERSION_KEY": "v2", "ROOT_ID": dict(type="ROOT", id="ROOT_ID", children=["GRID_ID"]), "GRID_ID": dict(type="GRID", id="GRID_ID", children=[], parents=["ROOT_ID"]), "HEADER_ID": dict(type="HEADER", id="HEADER_ID", meta=dict(text=title))}
    def row(i, items):
        rid = f"ROW-{slug}-{i}"; pos["GRID_ID"]["children"].append(rid)
        pos[rid] = dict(type="ROW", id=rid, children=[], parents=["ROOT_ID", "GRID_ID"], meta=dict(background="BACKGROUND_TRANSPARENT"))
        for j, (kind, meta) in enumerate(items):
            cid = f"{kind}-{slug}-{i}-{j}"; pos[rid]["children"].append(cid); pos[cid] = dict(type=kind, id=cid, children=[], parents=["ROOT_ID", "GRID_ID", rid], meta=meta)
    text, h = story
    row(0, [("MARKDOWN", dict(code=text.strip(), width=12, height=h))])
    for i, (items, height) in enumerate(rows, 1):
        row(i, [("MARKDOWN", dict(code=c, width=wd, height=height)) if isinstance(c, str) else ("CHART", dict(chartId=0, uuid=c[0], sliceName=c[1], width=wd, height=height)) for c, wd in items])
    nf = [dict(id=f"NATIVE_FILTER-{slug}-{n}", name=label, filterType="filter_select", type="NATIVE_FILTER", description="", targets=[dict(column=dict(name=col), datasetUuid=uid("ds", ds))], cascadeParentIds=[f"NATIVE_FILTER-{slug}-{p}" for p in parents], scope=dict(rootPath=["ROOT_ID"], excluded=[]),
        controlValues=dict(multiSelect=multi, enableEmptyFilter=not multi, defaultToFirstItem=False, inverseSelection=False, searchAllOptions=True),
        defaultDataMask=dict(extraFormData=dict(filters=[dict(col=col, op="IN", val=[default])]), filterState=dict(value=[default], label=default), ownState={}) if default else dict(extraFormData={}, filterState={}, ownState={}))
        for n, (label, ds, col, default, multi, *parents) in enumerate(filters)]
    put(f"dashboards/{slug}.yaml", dict(dashboard_title=title, description=None, css=css, slug=slug, certified_by="", certification_details="", published=True, uuid=uid("dash", slug), version="1.0.0", position=pos,
        metadata=dict(color_scheme="vest", label_colors=COLORS, shared_label_colors=[], map_label_colors={}, cross_filters_enabled=False, show_native_filters=bool(filters), refresh_frequency=0, timed_refresh_immune_slices=[], expanded_slices={}, default_filters="{}", filter_bar_orientation="HORIZONTAL" if filters else "VERTICAL",
            chart_configuration={}, native_filter_configuration=nf)))

USD, USD0, PCT, INT = "$,.2f", "$,.0f", ".1%", ",.0f"
COST, CLASS_COST = m("SUM(AllocatedCost)", "Cost (USD)"), m("SUM(Cost)", "Cost (USD)")
def money(col): return f"SUM({col})"
# ---------------------------------------------------------------- pieces every workload dashboard shares
COHORTS = {x for (x,) in con.execute("SELECT WorkloadId FROM mart.dim_workload WHERE AttributionMode = 'Cohort'").fetchall()}
def tiles(w, value):
    est = "Estimate, by attempts" if w in COHORTS else "Tasks that did not pass"
    return ([(tile("Production cost", "kpi_summary", "Cost Production", USD, w, sub="Planned testing left out"), 2),
             (tile("Failed work", "kpi_summary", "Cost Failed Rate", PCT, w, sub=est), 2),
             (tile("Unlinked or running", "kpi_summary", "Cost Unlinked Rate", PCT, w, sub="Not tied to a finished task yet"), 2),
             (tile("Confirmed", "workload_summary", "SUM(OutcomesConfirmed)", INT, w, sub="Outcomes past their window"), 2),
             (tile("Pending", "kpi_summary", "Outcomes Pending", INT, w, sub="Outcomes inside their window"), 2), (value, 2)], 20)
def returns(w, status, per="$,.2f", unit=None):
    """Cost beside the results it paid for. Confirmed work only; pending cost has its own tile."""
    s = status.lower()
    confirmed, first = con.execute("SELECT count(*) FILTER (OutcomeStatus = 'Confirmed'), min(WindowCloses) FILTER (OutcomeStatus = 'Pending') FROM mart.outcome_detail WHERE WorkloadId = ?", [w]).fetchone()
    if not confirmed:                                    # empty tiles would look broken, so say why instead
        when = f"The first result can be confirmed on **{first:%B} {first.day}, {first.year}**." if first else "The work is still under way, so there is no confirmation date yet."
        return ([(tile("Cost pending", "kpi_summary", "Cost Pending", USD, w, sub="Result not known yet"), 2),
                 (f"### Nothing is confirmed yet\n{when} Until then there is no cost per outcome, margin, or ROI to show. That is not a loss: the results are not known yet.", 10)], 20)
    return ([(tile("Cost confirmed", "kpi_summary", "Cost Confirmed", USD, w, sub="Production cost less pending"), 2),
             (tile("Cost pending", "kpi_summary", "Cost Pending", USD, w, sub="Result not known yet"), 2),
             (tile(f"Cost per {unit}", "kpi_summary", "Cost per Outcome Net Quantity", per, w, sub="Confirmed cost over the net result") if unit else tile("Cost per outcome", "kpi_summary", "Cost per Outcome Qualified", per, w, sub="Confirmed and qualified"), 2),
             (tile("Value against plan", "kpi_summary", f"Value Realized Rate {status}", PCT, w, sub=f"Share of plan, {s} value"), 2),
             (tile("Net margin", "kpi_summary", f"Margin Net {status}", USD, w, sub=f"{status} less confirmed cost"), 2),
             (tile(f"ROI, {s}", "kpi_summary", f"ROI {status}", ",.0%", w, sub="Synthetic, labor not included"), 2)], 20)
def cost_by_class(w, grain="P1D"):
    return bars("Daily cost by what it produced", "cost_by_class", "Day", CLASS_COST, "CostClass", w, grain=grain, fmt=USD, desc="Every allocated dollar, counted once.")
def tasks_by_week(w): return bars("Tasks by week and result", "task_detail", "TaskPeriodStart", m("COUNT(*)", "Tasks"), "TaskResult", w, "NOT IsParent", grain="P1W", fmt=INT, desc="Parent Tasks are left out, so each piece of work counts once.")
def results(w, name): return table(name, "outcome_brief", ["OutcomeName", "Result", "Cost", "ValueBooked", "ValueReported", "ValueStillEstimated", "WindowCloses", "Notes"], w, order=["PeriodStart", "OutcomeName"], fmt={"Cost": USD, "ValueBooked": USD0, "ValueReported": USD0, "ValueStillEstimated": USD0})
def value_state(w, x="LensAndUnit"): return bars("Value by lens and state", "value_detail", x, m("SUM(Amount)", "Value"), "ValueState", w, fmt=",.0f", total=False, values=True, desc="Lenses are alternatives. Read one at a time; never add them.")
def plan(w, x="LensAndUnit", flt=()): return bars("Planned against realized, confirmed outcomes", "plan_vs_actual", x, m("SUM(Amount)", "Value"), "Measure", w, flt, stack=False, fmt=",.0f", values=True)
def quantities(w, name, x="Measure", by=None, flt=()): return bars(name, "outcome_quantities", x, m("SUM(Quantity)", "Quantity"), by, w, flt, stack=False, fmt=",.0f", values=True)
def funnel(w): return bars("From attempted task to qualified outcome", "workload_funnel", "Step", m("SUM(Quantity)", "Count"), None, w, fmt=INT, horizontal=True, values=True)
def ledger(w, name="Outcome ledger", flt=(), page=0, short=False):
    return table(name, "outcome_ledger", ["OutcomeId", "OutcomeEntryNumber", "OutcomeStatus"] + ([] if short else ["OutcomeQualityBarMet"]) + ["NetOutcomeQuantity", "OutcomeEntryNotes"], w, flt, ["OutcomeId", "OutcomeEntryNumber"], page=page, fmt={"NetOutcomeQuantity": ",.2f"})
def claims(w, name="Value claims", flt=(), page=0, cols=None):
    return table(name, "value_detail", cols or ["ValueClaimId", "OriginalValueClaimId", "LensAndUnit", "ValueState", "PlannedValue", "Amount", "ValueAttestedByRole", "ValueBookedDestination", "EvidenceId"], w, flt, ["ValueClaimId"], page=page, fmt={"Amount": ",.2f", "PlannedValue": ",.2f"})
def value_tile(w, label, col, sub): return tile(label, "workload_summary", f"SUM({col})", USD0, w, sub=sub)

# ---------------------------------------------------------------- 00. portfolio
LINK = "/superset/dashboard/{}/".format
dashboard("vest-portfolio", "00. VEST Portfolio", (f"""
## About this data
**VEST (Value Evidence for Spend and Telemetry) joins what AI costs to the results it produces and what those results are worth.** This is a made-up company with one bill and nine workloads. Only the unit prices are real, so do not quote the returns.

The data is **five datasets**: Cost and Usage, Telemetry, Task, Outcome, and Value. They are marked as certified; every other table here is a helper for the charts. It follows VEST Schema 0.5. The website may still show an earlier version.

**Read more:** [Project Hub](https://www.tokeneconomics.com/projects/vest/) | [Schema](https://www.tokeneconomics.com/projects/vest/schema/) | [Concepts and Glossary](https://www.tokeneconomics.com/projects/vest/concepts-glossary/) | **Feedback:** hello@tokeneconomics.com

**Presenting to leaders?** Use the [Executive Summary]({LINK("vest-executive")}). **New here?** Start with [01. Follow One Result]({LINK("vest-follow-one-result")}). To open up a number, use [12. Drill Down]({LINK("vest-drill-down")}). Before trusting one, check [11. Data Freshness and Coverage]({LINK("vest-data-freshness")}).
""", 31), [
    ([(agg_table("KPIs: is the work good, and what does it cost?", "kpi_summary", ["WorkloadName"], [x for n in ("Tasks Qualified Rate", "Outcomes Qualified Rate", "Cost Scrap Rate", "Task Friction and Rework Rate", "Cost per Task Qualified", "Cost per Outcome Net Quantity", "Cost per Outcome Qualified") for x in (n, n + " Change")],
        limits=[(n + " Change", "<", -0.05) for n in ("Tasks Qualified Rate", "Outcomes Qualified Rate")] + [(n + " Change", ">", 0.1) for n in ("Cost Scrap Rate", "Task Friction and Rework Rate", "Cost per Task Qualified", "Cost per Outcome Net Quantity", "Cost per Outcome Qualified")], sort="Cost Production"), 12)], 74),
    ([("""**Each change** compares a workload's latest month with its earlier months, as a share of the earlier figure. Red means it has passed the Schema's limit: more than 5% worse for the first two, more than 10% worse for the rest. The limits are starting points, and December is only part of a month. **Compare a workload with its own past, not with the row above it.**

**N/A** means there is nothing to show yet: one month of data, nothing confirmed, no claim, or a net result of zero or less. It is not a loss. A workload has only one to five Outcomes, so many of the Outcome columns are N/A until more months are confirmed. A workload that measures its Outcomes in more than one unit has no cost per net quantity. The alert investigator has two kinds of Outcome, hours returned and breaches contained, so do not read a trend into its cost per Outcome.""", 12)], 18),
    ([(agg_table("KPIs: is it worth it? Synthetic, labor not included", "kpi_summary", ["WorkloadName", "StakeholderRole"], ["Outcomes without Value Rate", "Value Realized Rate Booked", "Value Realized Rate Reported", "ROI Booked", "ROI Reported"], sort="Cost Production"), 12)], 48),
    ([(tile("Total billed", "cost_by_class", "SUM(Cost)", USD, sub="Matches Cost and Usage"), 2), (tile("Cost that reached a qualified task", "cost_by_class", "SUM(Cost) FILTER (CostClass = 'Qualified Task') / SUM(Cost)", PCT, sub="Idle GPUs and failed work left out"), 3), (tile("Idle GPU cost", "cost_by_class", "SUM(Cost) FILTER (CostClass = 'Idle GPU') / SUM(Cost)", PCT, sub="Share of the bill nobody used"), 2),
      (tile("Booked value", "workload_summary", "SUM(BookedValue)", USD0, sub="Attested, one claim per Outcome"), 3), (tile("Still estimated", "workload_summary", "SUM(EstimatedValue)", USD0, sub="Inside the window"), 2)], 20),
    ([(bars("Cost by workload and what it produced", "cost_by_class", "WorkloadName", CLASS_COST, "CostClass", fmt=USD0, horizontal=True, desc="Every billed dollar, once. Idle GPU time is taken out first, so failed work here is failed work on used time."), 6), (bars("Value by workload and state (USD)", "value_detail", "WorkloadName", m("SUM(Amount)", "Value (USD)"), "ValueState", flt="IsDesignated", fmt=USD0, horizontal=True), 6)], 50),
    ([(bars("Scrap by workload: failed, and unlinked or running", "kpi_summary", "WorkloadName", ["Cost Failed Rate", "Cost Unlinked Rate"], fmt=PCT, horizontal=True, desc="Shares of production cost. The two add up to Cost Scrap Rate. Failed is an estimate for cohort workloads."), 6), (bars("Daily cost by what it produced", "cost_by_class", "Day", CLASS_COST, "CostClass", grain="P1D", fmt=USD0), 6)], 46),
    ([("""### Behind the KPIs
**Cost Confirmed** is all production cost, unlinked cost included, less the cost of pending Outcomes. It covers every month, even one with nothing confirmed, because failed and unlinked work is still a cost. Margin and ROI are worked out from those totals. Cost is the model and machine bill, with no labor in it.

Booked and reported value each have their own margin and ROI. Both subtract the same cost, so never add them. Stakeholder roles are alternative views of one result, so each Outcome uses one claim. That is the same rule as the Executive Summary. Value nobody planned, such as a contained breach, counts in value and ROI but not in Value Realized Rate.""", 12)], 16),
    ([(agg_table("Behind the KPIs: cost, value, and margin", "kpi_summary", ["WorkloadName", "StakeholderRole"], ["Cost Production", "Cost Failed", "Cost Unlinked", "Cost Idle GPU", "Cost Pending", "Cost Confirmed", "Value Booked", "Margin Net Booked", "Value Reported", "Margin Net Reported"], sort="Cost Production"), 12)], 50),
    ([("### Every workload has a story\n" + "\n".join("* **" + con.execute("SELECT WorkloadName FROM mart.dim_workload WHERE WorkloadId = ?", [w]).fetchone()[0] + f":** [{t}]({LINK(slug)})" for w, slug, t in (
        ("support_bot", "vest-support-bot", "02. Support Bot"), ("workforce_assistant", "vest-workforce-assistant", "03. Workforce Assistant"), ("coding_agent", "vest-coding-agent", "04. Coding Agent"), ("soc_triage", "vest-soc-triage", "05. SOC Triage"),
        ("sales_outreach_agent", "vest-sales-outreach", "06. Sales Outreach"), ("contract_review", "vest-contract-review", "07. Contract Review"), ("catalog_enrichment", "vest-catalog-enrichment", "08. Catalog Enrichment"), ("checkout_fraud", "vest-checkout-fraud", "09. Checkout Fraud"), ("product_search", "vest-product-search", "10. Product Search"))), 12)], 35)],
    [("Workload", "workload_summary", "WorkloadName", None, True)])

# ---------------------------------------------------------------- the executive summary
OBJECTIVE_COST, OBJECTIVE_VALUE = ["Cost Confirmed", "Cost Pending"], ["Value Booked", "Value Reported", "Value Estimated Pending"]
REAL = "LineOrder < 3"
FIRST, LAST = con.execute("SELECT MIN(ChargePeriodStart), MAX(ChargePeriodStart) FROM vest.CostAndUsage").fetchone()
def words(name, ds, big, small):
    """A tile whose number and note are both worked out, so the note stays right when a filter is on. It is a one-row table; the dashboard's CSS makes it look like a tile."""
    return agg_table(name, ds, [], [big, small])
MONTH = con.execute("SELECT MAX(MeasureMonth) FROM ref.Objective").fetchone()[0]
dashboard("vest-executive", "Executive Summary", (f"""
**Data through {LAST:%Y/%m/%d}.** Costs start {FIRST:%Y/%m/%d}. {LAST:%B} is only part of a month.

## What did AI spending change, and which goals did it help?
Spending is grouped by the company goal it supports. **Booked** value changed a budget or the P&L, and Finance attested it. **Reported** value is confirmed and not booked. **Estimated** value is not final. Never add the three together. This is a made-up company, so do not quote the returns.

For each workload's KPIs, see the [Portfolio]({LINK("vest-portfolio")}). To open up a number, use [Drill Down]({LINK("vest-drill-down")}).
""", 23), [
    ([(tile("Total AI cost", "objective_summary", "Cost", USD0, sub="Billed. Labor not included"), 2), (tile("Value booked", "objective_summary", "Value Booked", USD0, sub="Attested by Finance"), 2),
      (words("Value reported", "objective_summary", "Value Reported Text", "Value Reported Note"), 2), (tile("Value still estimated", "objective_summary", "Value Estimated Pending", USD0, sub="Result not final"), 2),
      (words("Outcomes that held", "objective_summary", "Held Rate Text", "Held Count Text"), 2), (tile("Cost pending", "objective_summary", "SUM(CostPending) / SUM(Cost)", ".0%", sub="Spent, with no final result"), 2)], 20),
    ([(table("Are we reaching our goals, and how much came from AI?", "objective_summary", ["ObjectiveName", "ObjectiveOwnerRole", "MeasureName", "BaselineValue", "CurrentValue", "TargetValue", "Progress", "AiConfirmed", "AiShare", "AiPending", "ObjectiveStatus"], None, "LineOrder = 1", ["-Progress"], fmt={"BaselineValue": ",.2~f", "CurrentValue": ",.2~f", "TargetValue": ",.2~f", "Progress": ".0%", "AiConfirmed": ",.2~f", "AiPending": ",.2~f", "AiShare": ".0%"}), 9),
      (f"""### How much of it was AI?
**From AI** is confirmed, in the goal's own unit, for {MONTH:%B}, the same month as Now. **AI share of the change** divides it by the move since Started at. The rest came from other work.

Downtime shows N/A because its Outcome covers the quarter and is still pending.""", 3)], 34),
    ([(agg_table("Did we get the value we planned?", "objective_value_plan", ["ValueState"], ["Value", "Value Planned", "Share of plan", "Value with no plan"], sort=m("-MIN(CAST(LEFT(ValueState, 1) AS INTEGER))", "Order")), 7),
      (f"""### Read the last line with care
Each line compares value with the plan for **the same Outcomes**. Value with no plan is the two contained breaches: nobody plans one, so they are not in the share.

For estimated value, the plan covers whole months and the estimates stop at {LAST:%B} {LAST.day}, so the share looks lower than it will be.""", 5)], 30),
    ([(table("What needs a decision, by dollars at stake", "outcome_brief", ["OutcomeName", "Decision", "WindowCloses", "DollarsAtStake", "Cost", "Result", "ObjectiveName", "Notes"], None, "Decision IS NOT NULL", ["-DollarsAtStake"], fmt={"Cost": USD0, "DollarsAtStake": USD0}), 9),
      ("""### What puts a result here
A result worth $1,000 or more is due within three weeks. Or one missed its target, was recalled, or has no agreed value.

**Dollars at stake** is the estimate for a pending result. For a miss, it is how far value fell short of plan. N/A means nobody has put a value on it.""", 3)], 64),
    ([(bars("What AI returned, by goal (USD)", "objective_summary", "ObjectiveName", OBJECTIVE_VALUE, None, None, REAL, stack=False, fmt=USD0, horizontal=True, values=True, desc="Booked, reported, and estimated value stay apart. One claim for each Outcome."), 6),
      (bars("What AI cost, by goal (USD)", "objective_summary", "ObjectiveName", OBJECTIVE_COST, None, None, REAL, fmt=USD0, horizontal=True, desc="Pending cost is already spent, on results that are not final."), 6)], 52),
    ([(agg_table("Cost, value, and results by goal", "objective_summary", ["ObjectiveName"], ["Cost", "Cost Confirmed", "Cost Pending", "Value Booked", "Value Realized Rate Booked", "Value Reported", "Value Realized Rate Reported", "Value Estimated Pending", "Value Planned Pending", "Outcomes Held", "Outcomes Missed", "Outcomes Pending"], sort="Cost"), 12)], 44),
    ([("""**(no Objective)** is work that supports no current goal: the outreach agent, now retired. **(no Outcome)** is cost not tied to a result: unlinked work and tasks still running, which count as confirmed cost, and $51 of planned tests, which count as neither confirmed nor pending. With those two lines, cost adds up to the bill.""", 12)], 11),
    ([(table("Every Outcome", "outcome_brief", ["ObjectiveName", "OutcomeName", "WorkloadName", "Result", "Cost", "ValuePlanned", "ValueBooked", "ValueReported", "ValueStillEstimated", "WindowCloses"], None, (), ["ObjectiveName", "PeriodStart", "OutcomeName"], fmt={"Cost": USD0, "ValuePlanned": USD0, "ValueBooked": USD0, "ValueReported": USD0, "ValueStillEstimated": USD0}), 12)], 90),
    ([("""**How value is added up.** Each Outcome counts once, through one stakeholder role, with any later adjustment. That is the role that owns the workload, or the CISO for a contained breach, which nobody else valued in dollars. The Portfolio uses the same rule, so the totals match.""", 12)], 12)],
    [("Objective", "objective_summary", "ObjectiveName", None, True)],
    css="".join(f'[data-test-chart-name="{n}"] {part} {{ {rule} }} ' for n in ("Value reported", "Outcomes that held") for part, rule in ((".superset-chart-table div", "visibility: visible !important; overflow: hidden !important;"), ("thead", "display: none;"),
        ("tbody tr", "display: block; background: transparent !important;"), ("tbody td", "display: block; border: 0 !important; background: transparent !important; padding: 0 !important; white-space: normal !important;"),
        ("tbody td:first-child", "font-size: 28px; line-height: 1.5;"), ("tbody td:last-child", "font-size: 12px; line-height: 1.3;"))))

# ---------------------------------------------------------------- 02 to 10. one per workload
w = "support_bot"
dashboard("vest-support-bot", "02. Support Bot: chat sessions with value", ("""
## Each chat is a Task. Fewer contacts for agents is the Outcome.
A session that hands off to a person fails its check, and a ticket reopened within seven days counts as a contact that needed an agent after all. There is one Outcome a month: the contacts that still needed an agent, against one for every ticket.

**In the demo:** November fell from 352 contacts to 52, and Finance booked it. Three tickets then came back in December. The first entry stays as it was, a second entry takes three contacts off, and an adjusting claim takes off their value. Trace `sess_7005` in dashboard 01.
""", 23), [tiles(w, value_tile(w, "Booked value", "BookedValue", "CCO, attested by FP&A")),
    returns(w, "Booked", "$,.3f", "contact avoided"),
    ([(cost_by_class(w), 6), (tasks_by_week(w), 6)], 46),
    ([(quantities(w, "Agent contacts, by month", by="OutcomeId"), 6), (bars("Sessions by question type and result", "task_detail", "TaskType", m("COUNT(*)", "Sessions"), "TaskResult", w, "NOT IsParent", fmt=INT, values=True), 6)], 44),
    ([(ledger(w, "The ledger: November has two entries", short=True), 6), (claims(w, "Its claims and the adjustment", cols=["ValueClaimId", "OriginalValueClaimId", "ValueState", "Amount", "ValueAttestedByRole"]), 6)], 46),
    ([(table("Tickets that took two sessions", "parent_task", ["TaskId", "TaskType", "TaskPeriodStart", "TaskResult", "Children", "FailedChildren", "CostWithChildren"], w, order=["TaskPeriodStart"], page=10, fmt={"CostWithChildren": "$,.4f"}), 7),
      ("### When a Task has a parent\nMost tickets are settled in one session, so the session is the whole Task.\n\nThese took two. The ticket is the **parent Task**, and each session is a child with its own pass or fail.\n\nThe parent has no cost of its own. What you see is its sessions, added up.", 5)], 56)])

w = "workforce_assistant"
dashboard("vest-workforce-assistant", "03. Workforce Assistant: a chat cohort", ("""
## Hours returned, measured once a month
Nobody tags each employee chat. The whole month is one Task and one Outcome, employee time returned, compared with a baseline from a time survey. November is confirmed. December is still open.

**In the demo:** the COO reads November in dollars and the CHRO reads the same hours as hours. One result, two lenses, never added. Trace `workforce_assistant_2026_11`.
""", 21), [tiles(w, value_tile(w, "Reported value", "ReportedValue", "COO, not booked")),
    returns(w, "Reported"),
    ([(bars("Daily cost by model", "allocated_cost", "Day", COST, "ModelId", w, grain="P1D", fmt=USD), 6), (quantities(w, "Hours, by month", by="OutcomeId"), 6)], 46),
    ([(bars("November: planned against realized (USD)", "plan_vs_actual", "Measure", m("SUM(Amount)", "Value (USD)"), None, w, "IsDesignated", fmt=USD0, values=True), 4), (claims(w, "Two lenses on the same hours", cols=["ValueClaimId", "LensAndUnit", "ValueState", "PlannedValue", "Amount", "ConversionMultiplier"]), 8)], 36)])

w = "coding_agent"
dashboard("vest-coding-agent", "04. Coding Agent: releases ship, features count", ("""
## A release is a Task. What the feature changed is the Outcome.
Pull requests roll up to tickets, and tickets to releases. That is all work. Each **feature** has one Outcome, judged by what it changed: more orders, or fewer contacts for support. One feature can take several releases, and one release can carry several features. Routine maintenance shares one Outcome for the quarter.

**In the demo:** five releases shipped, but only one feature has held so far. One was rolled back, one was recalled after it was confirmed, and one is still open. Cost stays pending until the feature is judged, however many releases go out. Trace `pr_544`.
""", 25), [tiles(w, value_tile(w, "Reported value", "ReportedValue", "CPO, after adjustments")),
    returns(w, "Reported"),
    ([(results(w, "What each feature changed"), 12)], 48),
    ([(bars("Cost by feature and what it produced", "cost_by_class", "OutcomeId", CLASS_COST, "CostClass", w, fmt=USD, horizontal=True), 6), (cost_by_class(w), 6)], 46),
    ([(bars("Task cost by type and result", "task_detail", "TaskType", m("SUM(AllocatedCost)", "Cost (USD)"), "TaskResult", w, "TaskType <> 'Code Release'", fmt=USD, values=True), 4), (table("Releases", "parent_task", ["TaskId", "TaskResult", "OutcomeId", "Children", "CostWithChildren"], w, "TaskType = 'Code Release'", ["TaskId"], fmt={"CostWithChildren": USD}), 8)], 42),
    ([(table("Releases, tickets, and pull requests", "task_detail", ["TicketId", "ParentTaskId", "TaskId", "TaskType", "TaskName", "TaskResult", "TaskJudgedByRole", "OutcomeId", "UpstreamOutcomeId", "NetTaskQuantity", "AllocatedCost"], w, order=["TicketId", "TaskPeriodStart", "TaskId"], page=12, fmt={"AllocatedCost": USD, "NetTaskQuantity": ",.2f"}), 12)], 62),
    ([("### Hours belong to the Task\nHours saved describe the work, so they stay on the Task. Each ticket carries the baseline for all of its pull requests. A pull request therefore shows a negative net: the time it took, with the saving on its ticket.\n\nTasks marked `UNLINKED` are tickets nobody has tied to a feature yet.", 4), (claims(w), 8)], 42)])

w = "soc_triage"
dashboard("vest-soc-triage", "05. SOC Triage: hours back, and breaches contained", ("""
## An alert is work. So is a routine incident.
Each alert is a **Task**, judged by an independent evaluator agent. Related alerts sit under a parent Task: the incident. Closing a routine incident is finished work, so the Outcome is what they add up to: **analyst hours that came back** each month.

**A contained breach is different.** Each one is an Outcome of its own, confirmed after 14 days without a repeat. Nobody plans a breach, so it has no plan to compare with.

**In the demo:** the two breaches are reported, not booked, because an avoided loss changes no budget. Each still has evidence and an auditor's attestation, and each one started a coding ticket. An alert can fail and its incident still be handled: in `inc_520`, one of five investigations failed and a later one closed it. Trace `alert_3445`, then `inc_520`.
""", 30), [tiles(w, value_tile(w, "Reported value", "ReportedValue", "Analyst hours and two breaches")),
    returns(w, "Reported"),
    ([(results(w, "What changed"), 12)], 36),
    ([(cost_by_class(w), 6), (tasks_by_week(w), 6)], 46),
    ([(bars("Analyst hours, by month", "outcome_quantities", "Measure", m("SUM(Quantity)", "Hours"), "OutcomeId", w, "OutcomeUnit = 'Hours'", stack=False, fmt=",.1f", values=True), 6),
      (claims(w, "Risk avoidance, reported with evidence", ["ValueCategory = 'Risk Avoidance'", "ValueUnit = 'USD'"], cols=["OutcomeId", "ValueState", "Amount", "ValueAttestedByRole", "EvidenceId"]), 6)], 40),
    ([(table("Incidents", "parent_task", ["TaskId", "TaskName", "TaskResult", "Children", "FailedChildren", "CostWithChildren", "OutcomeId"], w, order=["-Children", "TaskId"], page=10, fmt={"CostWithChildren": USD}), 7),
      (table("The alerts inside them", "task_detail", ["ParentTaskId", "TaskId", "TaskPeriodStart", "TaskResult", "AllocatedCost"], w, "NOT IsParent", order=["ParentTaskId", "TaskPeriodStart"], page=10, fmt={"AllocatedCost": USD}, stamp="%Y-%m-%d %H:%M"), 5)], 56),
    ([(table("Coding tickets the breaches started", "task_detail", ["TaskId", "TaskName", "WorkloadId", "UpstreamOutcomeId", "OutcomeId", "TaskResult"], None, "UpstreamOutcomeId IS NOT NULL", ["TaskId"]), 6), (agg_table("Who judged, and what they decided", "task_detail", ["TaskJudgedByRole", "TaskJudgedById", "TaskResult"], [m("COUNT(*)", "Tasks"), m("SUM(AllocatedCost)", "Cost")], w, fmt={"Cost": USD}), 6)], 30)])

w = "sales_outreach_agent"
dashboard("vest-sales-outreach", "06. Sales Outreach: finished, no return", ("""
## Good drafts, no pipeline
Over half the drafts were accepted as leads. An accepted lead is a handoff between teams, so it is still work. The Outcome is new sales pipeline, and only 3 leads became real opportunities, against a target of 25. Review time then turned a small gain into a loss, and the agent was retired. It supports no current Objective.

**In the demo:** the pass rate on its own would have kept this funded. Two drafts also broke policy, and a breach fails the check however good the draft. Trace `outreach_623`.
""", 22), [tiles(w, value_tile(w, "Reported value", "ReportedValue", "CRO, after review time")),
    returns(w, "Reported", unit="opportunity"),
    ([(funnel(w), 6), (cost_by_class(w), 6)], 46),
    ([(bars("What review time did to the value (USD)", "value_detail", "ClaimType", m("SUM(Amount)", "Value (USD)"), None, w, fmt=USD0, values=True), 4), (table("Drafts that broke policy", "task_detail", ["TaskId", "TaskType", "TaskResult", "PolicyBreach", "TaskPeriodStart", "AllocatedCost"], w, "PolicyBreach", ["TaskId"], fmt={"AllocatedCost": USD}), 8)], 38)])

w = "contract_review"
dashboard("vest-contract-review", "07. Contract Review: still in progress", ("""
## Real cost, no realized value yet
A reviewed contract is a parent Task with two steps under it. The Outcome is one for the month: Legal spends less time on contracts. December has not closed, and the result must then hold for 30 days, so the claim is an estimate. Three redlines are still running and have no Task row, so their cost is unlinked until they finish.

**In the demo:** this is what an honest early report looks like. There is no return to quote yet, and the page says when there will be. Trace `clause_41`.
""", 22), [tiles(w, value_tile(w, "Still estimated", "EstimatedValue", "General Counsel's claim")),
    returns(w, "Reported"),
    ([(cost_by_class(w), 6), (quantities(w, "Legal hours so far"), 6)], 46),
    ([(table("Contracts", "parent_task", ["TaskId", "TaskResult", "Children", "FailedChildren", "CostWithChildren", "TaskPeriodStart"], w, order=["TaskPeriodStart"], page=10, fmt={"CostWithChildren": USD}), 7),
      (agg_table("Running tasks with no Task row", "allocated_cost", ["TaskId", "ModelId"], [m("SUM(InvocationCount)", "Calls"), m("SUM(AllocatedCost)", "Cost so far")], w, "CostClass = 'Running Task'", fmt={"Cost so far": USD, "Calls": INT}), 5)], 56)])

w = "catalog_enrichment"
dashboard("vest-catalog-enrichment", "08. Catalog Enrichment: finished, never valued", ("""
## The work was good. Nobody said what it was worth.
A batch API job wrote listings for products that were not for sale before. Writing a listing is the work, and 8,830 of them passed the check before publishing. The Outcome is the 225 orders those new products brought in. Merchandising confirmed them once the 14 days for returns had passed. The margin used for other orders was never agreed for these products, so there is no value claim.

**In the demo:** cost per order is as far as this can go. A cohort has one pass or fail, so failed work is an estimate: 310 of 9,140 listings failed the check before publishing, about 3% of the cost. Trace `catalog_enrichment_2026_11`.
""", 21), [([(tile("Production cost", "kpi_summary", "Cost Production", USD, w, sub="Telemetry from application logs"), 3), (tile("Cost per new order", "kpi_summary", "Cost per Outcome Net Quantity", "$,.3f", w, sub="Confirmed cost over orders kept"), 3),
      (tile("Failed work", "kpi_summary", "Cost Failed Rate", PCT, w, sub="Estimate: the share of listings that failed"), 3), (tile("Value claims", "workload_summary", "SUM(ValueClaims)", INT, w, sub="No rate agreed"), 3)], 20),
    ([(funnel(w), 6), (bars("Tokens per day, from application logs", "allocated_cost", "Day", m("SUM(ActivityQuantity)", "Tokens"), None, w, grain="P1D", fmt=".2s"), 6)], 46), ([(ledger(w), 12)], 22)])

w = "checkout_fraud"
dashboard("vest-checkout-fraud", "09. Checkout Fraud: booked, on shared GPUs", ("""
## Billed by the hour, valued by the order
The Outcome is good orders the earlier rules would have declined, once a month. Two GPUs are billed around the clock whether or not they are busy. Cost is allocated by GPU-hours used, which spreads the idle time across whoever used the machine that day.

**In the demo:** October is booked to order margin. Its own cost is $1,455, so each good order cost $2.40; the other two months are pending, and so is their cost. Four late chargebacks then arrive as a second entry and an adjusting claim in December. November is not ready to book: its 30 days are not up. Trace `checkout_fraud_2026_10`.
""", 21), [tiles(w, value_tile(w, "Booked value", "BookedValue", "CRO, attested by Controller")),
    returns(w, "Booked"),
    ([(bars("GPU-hours per day, used and idle", "gpu_hours", "Day", m("SUM(Hours)", "GPU-hours"), "UsedBy", None, grain="P1D", fmt=",.0f"), 6), (bars("Value by month and state (USD)", "value_detail", "OutcomeId", m("SUM(Amount)", "Value (USD)"), "ValueState", w, fmt=USD0), 6)], 46),
    ([(table("Cost and result by month", "outcome_detail", ["OutcomeId", "OutcomeResult", "Attempted", "Qualified", "AllocatedCost"], w, order=["OutcomeId"], fmt={"AllocatedCost": USD}), 5), (ledger(w, short=True), 7)], 34), ([(claims(w), 12)], 28)])

w = "product_search"
dashboard("vest-product-search", "10. Product Search: a live experiment", ("""
## A second tenant on the same machines
Search joined the fraud GPUs on December 1. The machines cost the same as before, so its arrival lowered the fraud engine's share of the bill.

The Outcome is orders above the control group.

**In the demo:** the experiment has not closed, so value is only an estimate. The cost is real, and it was already being paid for as idle time. Trace `product_search_2026_12`.
""", 21), [tiles(w, value_tile(w, "Still estimated", "EstimatedValue", "CRO lens")),
    returns(w, "Reported"),
    ([(bars("GPU cost per day, by workload (USD)", "gpu_hours", "Day", m("SUM(AllocatedCost)", "Cost (USD)"), "UsedBy", None, ["UsedBy <> 'Idle'", "Day >= TIMESTAMP '2026-11-15'"], grain="P1D", fmt=USD), 6), (bars("GPU-hours per day since launch", "gpu_hours", "Day", m("SUM(Hours)", "GPU-hours"), "UsedBy", None, "Day >= TIMESTAMP '2026-12-01'", grain="P1D", fmt=",.0f"), 6)], 46),
    ([(ledger(w, short=True), 7), (claims(w, cols=["LensAndUnit", "ValueState", "PlannedValue", "Amount"]), 5)], 24)])

# ---------------------------------------------------------------- 01. one result, end to end
def every_column(name, dataset, ds, order):
    """The rows behind one result, with every column of the dataset in schema order."""
    cols = con.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = 'vest' AND table_name = ? ORDER BY ordinal_position", [dataset]).fetchall()
    numeric = [n for n, t in cols if t.startswith(("BIGINT", "DOUBLE", "DECIMAL", "INTEGER"))]
    return table(f"{name} ({len(cols)} columns)", ds, [n for n, _ in cols], None, (), order, page=10, fmt={n: ",.6~f" for n in numeric}, stamp="%Y-%m-%d %H:%M")
def every_field(dataset):
    """The same, turned on its side: one line per column, one column per record."""
    n = con.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = 'vest' AND table_name = ?", [dataset]).fetchone()[0]
    return chart(f"{dataset} ({n} columns)", "trace_fields", "pivot_table_v2", None, f"Dataset = '{dataset}'", groupbyRows=["Field", "Meaning"], groupbyColumns=["RecordId"], metrics=[m("MAX(Value)", "Value")], metricsLayout="COLUMNS", aggregateFunction="First",
        rowOrder="key_a_to_z", colOrder="key_a_to_z", rowTotals=False, colTotals=False, rowSubTotals=False, colSubTotals=False, valueFormat="SMART_NUMBER", date_format="smart_date", row_limit=10000, order_desc=False, transposePivot=False, combineMetric=False)
def note(text): return ([(text, 12)], 13)
dashboard("vest-follow-one-result", "01. Follow One Result", ("""
## From the bill to the Objective, one Task at a time
Pick any TaskId in the filter and press Apply. An Outcome can cover hundreds of Tasks, so start from the work. Good ones to show: `sess_7005` (a chat that led to a booked, amended Outcome), `ticket_8018` (a parent with two sessions), `pr_544` (three levels: pull request, ticket, release), `rel_2026_11_b` (rolled back), `alert_3445` (a breach contained), `inc_520` (one alert failed, still handled), `outreach_623` (a lead that led nowhere), `clause_41` (pending), `catalog_enrichment_2026_11` (no claim), `checkout_fraud_2026_10` (booked).

The short version comes first. Below it is **every column of every dataset, in schema order**. Cost and telemetry cover this Task and everything under it. **The Outcome and its value belong to every Task that led to it, not to this one alone.** N/A means the field is empty.
""", 27), [
    ([(table("The short version", "trace", ["Dataset", "Record", "Detail", "Result", "Quantity", "USD"], None, (), ["Dataset", "Level", "RecordedAt", "Record"], page=10, fmt={"USD": "$,.4f"}), 12)], 58),
    note("### 1. What was billed\nThese charges are shared with other work. This Task's part of them is on the Telemetry lines of the short version."),
    ([(every_column("Cost and Usage", "CostAndUsage", "trace_charges", ["ChargePeriodStart", "ServiceName", "SkuId"]), 12)], 58),
    note("### 2. What used it\nJoined to the bill by provider, account, service, model or resource, and day. ActivityWeight sets the share."),
    ([(every_column("Telemetry", "Telemetry", "trace_telemetry", ["TelemetryPeriodStart", "TaskId", "ModelId"]), 12)], 58),
    note("### 3. What was attempted\nJoined to Telemetry by WorkloadId and TaskId. The first record is this Task. Any others are the Tasks above it, in order: each names its parent in ParentTaskId."),
    ([(every_field("Task"), 12)], 100),
    note("### 4. What changed in the business\nJoined to Task by WorkloadId and OutcomeId. Add the entries together to see where the result stands. ObjectiveId names the goal it supports."),
    ([(every_field("Outcome"), 12)], 118),
    note("### 5. What it was worth\nJoined to Outcome by WorkloadId and OutcomeId. Claims by different stakeholders are alternatives: never add them. An adjusting claim names the original in OriginalValueClaimId."),
    ([(every_field("Value"), 12)], 104)],
    [("Task", "trace", "FollowTask", "sess_7005", False)],
    css=".pvtTable tbody th:nth-child(2) { min-width: 340px; } .pvtTable td.pvtVal { color: inherit !important; text-align: left !important; } .pvtTable td.pvtVal a, .pvtTable td.pvtVal span { color: inherit !important; }")

from freshness import add_freshness  # noqa: E402
add_freshness(sys.modules[__name__])

# ---------------------------------------------------------------- 12. drill down
def named(col, label): return dict(label=label, sqlExpression=f'"{col}"', expressionType="SQL")      # pivot tables ignore a column's own label
def levels(name, ds, rows, metrics, cols=(), flt=(), totals=True, desc=None):
    """A pivot table with one row level per step, and a subtotal at each."""
    return chart(name, ds, "pivot_table_v2", None, flt, desc, groupbyRows=rows, groupbyColumns=list(cols), metrics=metrics, metricsLayout="COLUMNS", aggregateFunction="Sum", rowOrder="key_a_to_z", colOrder="key_a_to_z",
        rowTotals=False, colTotals=totals, rowSubTotals=True, rowSubtotalPosition=True, colSubTotals=False, valueFormat=USD, date_format="smart_date", row_limit=10000, order_desc=False, transposePivot=False, combineMetric=False)
dashboard("vest-drill-down", "12. Drill Down", ("""
## Open up a number, one level at a time
The filters depend on each other: pick a workload, and Outcome lists only its outcomes; pick an outcome, and Task lists only its tasks. Press Apply after each choice. A Task can hold others: a release holds tickets, and a ticket holds pull requests. Each table has a subtotal at every level, and an arrow beside it to close what is underneath.

The first four tables hold **the same dollars, cut four ways**, so their totals match. Value has a table of its own, because one claim covers a whole outcome and would repeat on every task.
""", 22), [
    ([(levels("Workload, Outcome, and three levels of Task", "drill_cost", [named("WorkloadName", "Workload"), named("OutcomeId", "Outcome"), named("TaskId", "Task"), named("ChildTaskId", "Child Task"), named("GrandchildTaskId", "Grandchild Task")], ["Cost", "Tasks"]), 12)], 90),
    ([(levels("Objective, Workload, Outcome", "drill_cost", [named("ObjectiveName", "Objective"), named("WorkloadName", "Workload"), named("OutcomeId", "Outcome")], ["Cost", "Tasks"]), 12)], 60),
    ([(levels("Month, day, by what the cost produced", "drill_cost", ["Month", named("DayLabel", "Day")], ["Cost"], [named("CostClass", "What it produced")]), 12)], 70),
    ([(levels("Provider, service, model or resource, by month", "drill_cost", [named("ServiceProviderName", "Provider"), named("ServiceName", "Service"), named("ModelOrResource", "Model or resource")], ["Cost"], ["Month"]), 12)], 50),
    ([(levels("Stakeholder role and unit, value category, by state", "value_detail", [named("LensAndUnit", "Stakeholder role"), named("ValueCategory", "Value category")], [m("SUM(Amount)", "Value")], [named("ValueState", "State")], totals=False), 8),
      ("### Read each role alone\nRoles are alternative views of the same result, so there is no grand total. Units differ too: dollars, hours, and risk points.\n\n**Estimated** claims are still inside their window. **Reported** and **Booked** are confirmed, and only Finance books.\n\nThe Task filter does not change this table.", 4)], 44)],
    [("Workload", "drill_cost", "WorkloadName", "AI Feature Dev Agent", True), ("Outcome", "drill_cost", "OutcomeId", None, True, 0), ("Task", "drill_cost", "TaskId", None, True, 0, 1), ("Objective", "drill_cost", "ObjectiveName", None, True)])

# ---------------------------------------------------------------- the Data Guide series
from data_guide import add_data_guide  # noqa: E402
add_data_guide(sys.modules[__name__])

# ---------------------------------------------------------------- saved queries for SQL Lab
QUERIES = {
 "1. Allocate the bill": "-- Each row's share of a billed pool is its share of ActivityWeight that day.\nSELECT Day, CostPool, WorkloadId, TaskId, ActivityWeight, PoolCost, AllocatedCost\nFROM mart.allocated_cost\nWHERE Day = TIMESTAMP '2026-11-18'\nORDER BY CostPool, AllocatedCost DESC",
 "2. Scrap by cause": "-- Failed work and unlinked work, kept apart. Failed is an estimate for cohorts.\nSELECT WorkloadId, ROUND(SUM(CostFailed), 2) AS CostFailed, ROUND(SUM(CostUnlinked), 2) AS CostUnlinked, ROUND(100 * SUM(CostFailed) / SUM(CostProduction), 1) AS FailedPct, ROUND(100 * SUM(CostUnlinked) / SUM(CostProduction), 1) AS UnlinkedPct\nFROM mart.kpi_summary GROUP BY 1 ORDER BY FailedPct + UnlinkedPct DESC",
 "3. What cohorts hide": "-- A cohort has one pass or fail. The counts inside it show how much of its cost to treat as failed.\nSELECT WorkloadId, TaskId, TaskResult, AttemptedTaskCount, QualifiedTaskCount, AttemptedTaskCount - QualifiedTaskCount AS FailedInside, ROUND(AllocatedCost * (AttemptedTaskCount - QualifiedTaskCount) / AttemptedTaskCount, 2) AS EstimatedFailedCost\nFROM mart.task_detail WHERE AttemptedTaskCount > 1 ORDER BY ALL",
 "4. Amended outcomes and their claims": "SELECT o.OutcomeId, o.OutcomeEntryNumber, o.NetOutcomeQuantity, o.OutcomeEntryNotes, v.ValueClaimId, v.ClaimType, v.Amount\nFROM mart.outcome_ledger o JOIN mart.value_detail v USING (WorkloadId, OutcomeId)\nWHERE o.OutcomeId IN (SELECT OutcomeId FROM vest.Outcome WHERE OutcomeEntryNumber > 1) AND (o.OutcomeEntryNumber > 1) = (v.ClaimType = 'Adjusting')\nORDER BY 1, 2, 5",
 "7. Claims net of their adjustments": "-- OriginalValueClaimId is empty on an original claim, so COALESCE puts each original in the same group as its adjustments.\nSELECT COALESCE(OriginalValueClaimId, ValueClaimId) AS ClaimGroup, COUNT(OriginalValueClaimId) AS Adjustments,\n       SUM(RealizedValue) FILTER (OriginalValueClaimId IS NULL) AS AsFirstClaimed,\n       SUM(RealizedValue) FILTER (OriginalValueClaimId IS NOT NULL) AS Adjusted, SUM(RealizedValue) AS NetValue, ANY_VALUE(ValueUnit) AS ValueUnit\nFROM vest.Value\nGROUP BY ClaimGroup HAVING COUNT(OriginalValueClaimId) > 0\nORDER BY Adjusted",
 "5. Cost and outcomes in the same period": "-- Only confirmed cost belongs beside confirmed outcomes, added up over the whole period before dividing. All three months of production cost over October's orders would give $5.80.\nSELECT WorkloadId, strftime(Month, '%Y-%m') AS Month, ROUND(CostProduction, 2) AS CostProduction, ROUND(CostPending, 2) AS CostPending, ROUND(CostConfirmed, 2) AS CostConfirmed, OutcomesQualified,\n       ROUND(CostConfirmed / NULLIF(OutcomesQualified, 0), 4) AS CostPerOutcomeQualified\nFROM mart.kpi_summary ORDER BY WorkloadId, Month",
 "6. Breaches that became code": "SELECT k.TaskId, k.TaskName, k.UpstreamOutcomeId, o.WorkloadId AS StartedBy, k.OutcomeId AS LedTo, r.OutcomeResult\nFROM mart.task_detail k JOIN mart.outcome_detail o ON o.OutcomeId = k.UpstreamOutcomeId\nJOIN mart.outcome_detail r ON r.OutcomeId = k.OutcomeId"}
for label, sql in QUERIES.items():
    con.execute(sql).fetchall()      # fail here, not in the demo
    put(f"queries/VEST/{''.join(c if c.isalnum() else '_' for c in label)}.yaml", dict(schema="mart", catalog=None, label=label, description=None, sql=sql, uuid=uid("q", label), version="1.0.0", database_uuid=DBU))

put("metadata.yaml", dict(version="1.0.0", type="assets", timestamp=STAMP))
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
    for path, text in files.items(): z.writestr("vest_assets/" + path, text)
print(f"Wrote {OUT}: {sum(p.startswith('dashboards') for p in files)} dashboards, {sum(p.startswith('charts') for p in files)} charts, {len(QUERIES)} saved queries")
