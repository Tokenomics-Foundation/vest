"""Measures from VEST Schema 0.5, section 4, saved as Superset metrics. Names and formulas follow the Schema.
Superset metrics cannot use each other, so each formula is written out. A measure built from others keeps their filters."""
USD, USD3, PCT, INT, QTY = "$,.2f", "$,.3f", ",.1%", ",.0f", ",.2f"
ROUND = "$,.0f"      # sums of cost and value, to the nearest dollar. Unit costs keep their decimals. Superset's own currency setting would show a negative as "$ -405"
def when(x, cond): return f"SUM(CASE WHEN {cond} THEN {x} END)"
def ratio(a, b): return f"({a}) * 1.0 / NULLIF({b}, 0)"
S = lambda c: f"SUM({c})"

ONE_UNIT_T, ONE_UNIT_O = "Add only within one TaskUnit.", "Add only within one OutcomeUnit. Counts confirmed Outcomes only."
LENS = "Never add across ValueUnit, or across StakeholderRole unless each Outcome has one designated claim."
C = "OutcomeStatus = 'Confirmed'"
fr_t, fr_o = "SUM(TaskFrictionQuantity) + SUM(TaskReworkPenaltyQuantity)", f"COALESCE({when('OutcomeFrictionQuantity', C)}, 0) + COALESCE({when('OutcomeReworkPenaltyQuantity', C)}, 0)"
UNL_T = when('AttemptedTaskCount', "OutcomeId = 'UNLINKED'")
tokens = "SUM(InputTokenCount) + SUM(OutputTokenCount)"

def by_status(name, sql, fmt, text):
    """One measure for all realized value, and one each for booked and reported. sql takes the extra condition."""
    return [(name, sql(""), fmt, text + " Mixes booked and reported value: show them apart when you report. " + LENS)] + [
        (f"{name} {s}", sql(f" AND ValueStatus = '{s}'"), fmt, f"{text} {s} value only. " + LENS) for s in ("Booked", "Reported")]
R = lambda x, extra: when(x, "RealizedValue IS NOT NULL" + extra)

MEASURES = {
 "CostAndUsage": [("Cost Effective", S("EffectiveCost"), USD, "Billed cost after discounts. Use one BillingCurrency at a time.")],
 "Telemetry": [
  ("Activity Quantity", S("ActivityQuantity"), QTY, "Measured activity from sources that report no token counts. Add only within one ActivityUnit."),
  ("Activity Weight", S("ActivityWeight"), QTY, "The share key used to allocate cost. Add only within one cost pool."),
  ("Invocation Duration Ms", S("InvocationDurationMs"), INT, "Total time spent in model and tool calls. Calls overlap, so this is not elapsed time."),
  ("Invocation Duration Ms Avg", ratio(S("InvocationDurationMs"), S("InvocationCount")), INT, "Average time per call. Recalculate for each group; never average it."),
  ("Invocations", S("InvocationCount"), INT, "Model and tool calls."),
  ("Tokens", tokens, INT, "Input plus output tokens. Input already includes cache tokens."),
  ("Tokens Cache Read", S("CacheReadTokenCount"), INT, "Input tokens served from cache. Already inside Tokens Input: do not add the two."),
  ("Tokens Cache Read Rate", ratio(S("CacheReadTokenCount"), S("InputTokenCount")), PCT, "Share of input tokens served from cache. Recalculate for each group; never average it."),
  ("Tokens Cache Write", S("CacheWriteTokenCount"), INT, "Input tokens written to cache. Already inside Tokens Input: do not add the two."),
  ("Tokens Input", S("InputTokenCount"), INT, "All input tokens, cache reads and writes included."),
  ("Tokens Output", S("OutputTokenCount"), INT, "Tokens generated.")],
 "Task": [
  ("Task Baseline Quantity", S("BaselineTaskQuantity"), QTY, "What the work would have taken without AI. " + ONE_UNIT_T),
  ("Task Friction and Rework Rate", ratio(fr_t, S("ObservedTaskQuantity")), PCT, "Review and repair as a share of observed work. Compare only within one TaskUnit."),
  ("Task Friction Quantity", S("TaskFrictionQuantity"), QTY, "Time or volume lost to review. " + ONE_UNIT_T),
  ("Task Net Quantity", S("NetTaskQuantity"), QTY, "What the Tasks gained after friction and rework. " + ONE_UNIT_T),
  ("Task Observed Quantity", S("ObservedTaskQuantity"), QTY, "What was measured on the Tasks. " + ONE_UNIT_T),
  ("Task Rework Quantity", S("TaskReworkPenaltyQuantity"), QTY, "Time or volume lost to repair. " + ONE_UNIT_T),
  ("Tasks Attempted", S("AttemptedTaskCount"), INT, "Tasks tried. A cohort row counts every attempt inside it."),
  ("Tasks Qualified", S("QualifiedTaskCount"), INT, "Tasks that passed the first quality gate."),
  ("Tasks Qualified Rate", ratio(S("QualifiedTaskCount"), S("AttemptedTaskCount")), PCT, "KPI. Share of Tasks that passed. Compare only within one TaskType."),
  ("Tasks without Outcome", when("AttemptedTaskCount", "OutcomeId = 'UNLINKED'"), INT, "Tasks not linked to an Outcome, yet or ever."),
  ("Tasks without Outcome Rate", ratio(f"COALESCE({UNL_T}, 0)", S("AttemptedTaskCount")), PCT, "Completeness check. Share of Tasks with no Outcome.")],
 "Outcome": [
  ("Outcome Baseline Quantity", when("BaselineOutcomeQuantity", C), QTY, "What the result would have taken without AI. " + ONE_UNIT_O),
  ("Outcome Friction and Rework Rate", ratio(fr_o, when("ObservedOutcomeQuantity", C)), PCT, "Friction and repair after delivery, as a share of the observed result. Compare only within one OutcomeUnit. Counts confirmed Outcomes only."),
  ("Outcome Friction Quantity", when("OutcomeFrictionQuantity", C), QTY, "Lost to friction after delivery. " + ONE_UNIT_O),
  ("Outcome Net Quantity", when("NetOutcomeQuantity", C), QTY, "The result after friction and rework, every ledger entry added. " + ONE_UNIT_O),
  ("Outcome Observed Quantity", when("ObservedOutcomeQuantity", C), QTY, "What was measured on the results. " + ONE_UNIT_O),
  ("Outcome Rework Quantity", when("OutcomeReworkPenaltyQuantity", C), QTY, "Lost to repair after delivery. " + ONE_UNIT_O),
  ("Outcomes Attempted", when("AttemptedOutcomeCount", C), INT, "Confirmed Outcomes tried. A cohort row counts every attempt inside it."),
  ("Outcomes Pending", "COUNT(DISTINCT CASE WHEN OutcomeStatus = 'Pending' AND OutcomeId <> 'UNLINKED' THEN OutcomeId END)", INT, "Outcomes still inside their confirmation window. A cohort counts as one."),
  ("Outcomes Qualified", when("QualifiedOutcomeCount", C), INT, "Confirmed Outcomes that held up. Include every ledger entry, because a later one can take a result back."),
  ("Outcomes Qualified Rate", ratio(when("QualifiedOutcomeCount", C), when("AttemptedOutcomeCount", C)), PCT, "KPI. Share of confirmed Outcomes that held up. Compare only within one OutcomeType.")],
 "Value": [
  ("Value Booked", when("RealizedValue", "ValueStatus = 'Booked'"), QTY, "Realized value that Finance has booked. " + LENS),
  ("Value Booked Rate", ratio(when("RealizedValue", "ValueStatus = 'Booked'"), S("RealizedValue")), PCT, "Share of realized value that is booked. Use one StakeholderRole and ValueUnit."),
  ("Value Estimated", S("EstimatedValue"), QTY, "Estimated value of every claim, open or closed. " + LENS),
  ("Value Estimated Confirmed", when("EstimatedValue", "RealizedValue IS NOT NULL"), QTY, "Estimates for claims that now have realized value. " + LENS),
  ("Value Estimated Pending", when("EstimatedValue", "RealizedValue IS NULL"), QTY, "Estimates for Outcomes that are not confirmed yet. " + LENS),
  *by_status("Value Estimated v Realized", lambda e: f"{R('RealizedValue', e)} - {R('EstimatedValue', e)}", QTY, "Realized minus estimated. Negative means the estimate was too high."),
  ("Value Planned", S("PlannedValue"), QTY, "Planned value of every claim, open or closed. " + LENS),
  ("Value Planned Confirmed", when("PlannedValue", "RealizedValue IS NOT NULL"), QTY, "Plans for claims that now have realized value. " + LENS),
  ("Value Planned Pending", when("PlannedValue", "RealizedValue IS NULL"), QTY, "Plans for Outcomes that are not confirmed yet. " + LENS),
  ("Value Planned v Estimated", f"{S('EstimatedValue')} - {S('PlannedValue')}", QTY, "Estimated minus planned. " + LENS),
  *by_status("Value Planned v Realized", lambda e: f"{R('RealizedValue', e)} - {R('PlannedValue', e)}", QTY, "Realized minus planned. Negative means it fell short of the plan."),
  ("Value Realized", S("RealizedValue"), QTY, "Value of confirmed Outcomes, adjustments included. Mixes booked and reported value: show them apart when you report. " + LENS),
  *by_status("Value Realized Rate", lambda e: ratio(R("RealizedValue", e), R("PlannedValue", e)), PCT, "KPI. Realized value as a share of the plan."),
  ("Value Reported", when("RealizedValue", "ValueStatus = 'Reported'"), QTY, "Realized value that is reported and not booked. " + LENS)]}

# The summary dataset holds totals. These recalculate for any month, workload, or group of them.
CONF = "SUM(OutcomesAttempted) > 0"
def matched(x): return f"CASE WHEN {CONF} THEN {x} END"          # blank until something is confirmed
NOTE = "Worked out from the totals for every month in view. Blank only when no Outcome is confirmed in any of them."
ROLE = "One designated claim for each Outcome, in USD."
NO_PLAN = "Outcomes with no plan, such as contained breaches, are left out of both sides."
def change(name, num, den, short, down_is_good=True, positive=False):
    """Latest month against the months before it, as a share of the earlier figure. The Schema's limits are relative too."""
    part = lambda flag: ratio(when(num, flag), f"GREATEST({when(den, flag)}, 0)" if positive else when(den, flag))
    return (f"{name} Change", f"({part('IsLatestMonth')}) / NULLIF({part('NOT IsLatestMonth')}, 0) - 1", "+,.1%",
            f"{name} in the workload's latest month, against its earlier months together. The Schema says to act when it is more than " + ("10% above." if down_is_good else "5% below.") + " Blank when either side has nothing to compare. Read one workload at a time.", short)
MEASURES["kpi_summary"] = [
  change("Tasks Qualified Rate", "TasksQualified", "TasksAttempted", "Tasks change", False),
  change("Outcomes Qualified Rate", "OutcomesQualified", "OutcomesAttempted", "Outcomes change", False),
  change("Cost Scrap Rate", "CostFailed + CostUnlinked", "CostProduction", "Scrap change"),
  change("Task Friction and Rework Rate", "TaskFrictionQuantity + TaskReworkQuantity", "TaskObservedQuantity", "Friction change"),
  change("Cost per Task Qualified", "CostProduction - CostUnlinked", "TasksQualified", "Task cost change"),
  change("Cost per Outcome Net Quantity", "CostConfirmed", "OutcomeNetQuantity", "Net quantity cost change", positive=True),
  change("Cost per Outcome Qualified", "CostConfirmed", "OutcomesQualified", "Outcome cost change"),
  ("Cost per Outcome Net Quantity", matched(ratio(S("CostConfirmed"), f"GREATEST({S('OutcomeNetQuantity')}, 0)")), USD3, f"KPI. Cost Confirmed for each net unit of the result, in OutcomeUnit. {NOTE} Also blank when the net result is zero or negative. Compare only within one OutcomeUnit."),
  ("Outcome Net Quantity", S("OutcomeNetQuantity"), QTY, "Confirmed result after friction and rework. Add only within one OutcomeUnit."),
  ("Activity without Cost Rate", ratio(S("ActivityWithoutCost"), S("ActivityQuantity")), PCT, "Completeness check. Share of measured activity with no charge. Use one ActivityUnit."),
  ("Cost Confirmed", S("CostConfirmed"), ROUND, "Production cost, less the cost of pending Outcomes, unlinked cost included. Covers every month in view, with or without a confirmed Outcome, so Cost Confirmed and Cost Pending add up to Cost Production."),
  ("Cost Awaiting Task", S("CostAwaitingTask"), ROUND, "The part of Cost Unlinked that already has a Task ID but no Task row, such as work still running."),
  ("Cost Failed", S("CostFailed"), ROUND, "Cost of Tasks that failed. An estimate for cohorts: it assumes passed and failed attempts cost about the same."),
  ("Cost Failed Rate", ratio(S("CostFailed"), S("CostProduction")), PCT, "Share of production cost spent on failed Tasks. An estimate for cohorts."),
  ("Cost Idle GPU", S("CostIdleGpu"), ROUND, "GPU hours billed that nobody used. The explorer's own figure, not a VEST measure. Already inside Cost Production."),
  ("Cost Linked", "SUM(CostProduction) - SUM(CostUnlinked)", ROUND, "Production cost traced to a Task."),
  ("Cost Non-Production", S("CostNonProduction"), ROUND, "Planned testing and evaluation. Not part of Cost Production."),
  ("Cost Pending", S("CostPending"), ROUND, "Cost already spent on Outcomes still inside their window."),
  ("Cost per Outcome Qualified", matched(ratio(S("CostConfirmed"), S("OutcomesQualified"))), USD3, f"KPI. Cost Confirmed for each Outcome that held up. {NOTE} Compare only within one OutcomeType."),
  ("Cost per Task Qualified", ratio("SUM(CostProduction) - SUM(CostUnlinked)", S("TasksQualified")), USD3, "KPI. Linked cost for each Task that passed. Compare only within one TaskType."),
  ("Cost Production", S("CostProduction"), ROUND, "All cost allocated to the workload, planned testing left out."),
  ("Cost Scrap", "SUM(CostFailed) + SUM(CostUnlinked)", ROUND, "Cost of work that failed or was never linked to a Task."),
  ("Cost Scrap Rate", ratio("SUM(CostFailed) + SUM(CostUnlinked)", S("CostProduction")), PCT, "KPI. Cost Failed Rate plus Cost Unlinked Rate. An estimate for cohorts."),
  ("Cost Unlinked", S("CostUnlinked"), ROUND, "Cost not traced to a Task yet, tasks still running included."),
  ("Cost Unlinked Rate", ratio(S("CostUnlinked"), S("CostProduction")), PCT, "Completeness check. Share of production cost not traced to a Task yet, tasks still running included."),
  ("Cost without Value", S("CostWithoutValue"), ROUND, "Cost of confirmed Outcomes that nobody has made a value claim for."),
  ("Cost without Value Rate", matched(ratio(S("CostWithoutValue"), S("CostConfirmed"))), PCT, f"Share of Cost Confirmed with no value claim. {NOTE}"),
  *[x for s in ("Booked", "Reported") for x in (
     (f"Cost per Value Realized {s}", matched(ratio(S("CostConfirmed"), S("Value" + s))), USD3, f"Cost Confirmed for each dollar of {s.lower()} value. {NOTE} {ROLE}"),
     (f"Margin Net {s}", matched(f"SUM(Value{s}) - SUM(CostConfirmed)"), ROUND, f"{s} value minus Cost Confirmed. {NOTE} Never add the booked and reported margins: each subtracts the same cost. {ROLE}"),
     (f"ROI {s}", matched(ratio(f"SUM(Value{s}) - SUM(CostConfirmed)", S("CostConfirmed"))), ",.0%", f"KPI. {s} value minus Cost Confirmed, as a share of Cost Confirmed. {NOTE} Billed cost only, not labor. Never add the booked and reported ROI: each uses the same cost. {ROLE}"),
     (f"Value Realized Rate {s}", ratio(S(f"Value{s}WithPlan"), S("ValuePlanned" + s)), PCT, f"KPI. {s} value as a share of the plan for the same claims. {NO_PLAN} {ROLE}"),
     (f"Value {s}", S("Value" + s), ROUND, f"{s} value, adjustments included. {ROLE}"))],
  ("Outcomes Attempted", S("OutcomesAttempted"), INT, "Confirmed Outcomes tried. A cohort counts every attempt inside it."),
  ("Outcomes Pending", S("OutcomesPending"), INT, "Outcomes still inside their window. A cohort counts as one."),
  ("Outcomes Pending Overdue", S("OutcomesPendingOverdue"), INT, "Outcomes that should have been confirmed by the snapshot, going by OutcomeConfirmationDueDateTime."),
  ("Outcomes Pending Overdue Rate", ratio(S("OutcomesPendingOverdue"), S("OutcomesPending")), PCT, "Completeness check. Share of pending Outcomes that should have been confirmed by now. Blank when nothing is pending."),
  ("Outcomes Qualified", S("OutcomesQualified"), INT, "Confirmed Outcomes that held up."),
  ("Outcomes Qualified Rate", ratio(S("OutcomesQualified"), S("OutcomesAttempted")), PCT, "KPI. Share of confirmed Outcomes that held up. Compare only within one OutcomeType."),
  ("Outcomes without Task Rate", ratio(S("OutcomesWithoutTask"), S("OutcomesQualified")), PCT, "Completeness check. Share of qualified Outcomes with no Task behind them."),
  ("Outcomes without Value Rate", ratio(S("OutcomesWithoutValue"), S("OutcomesQualified")), PCT, "KPI. Share of qualified Outcomes nobody has made a value claim for."),
  ("Task Friction and Rework Rate", ratio("SUM(TaskFrictionQuantity) + SUM(TaskReworkQuantity)", S("TaskObservedQuantity")), PCT, "KPI. Review and repair as a share of observed work. Use one TaskUnit."),
  ("Tasks Attempted", S("TasksAttempted"), INT, "Tasks tried. A cohort counts every attempt inside it."),
  ("Tasks Qualified", S("TasksQualified"), INT, "Tasks that passed the first quality gate."),
  ("Tasks Qualified Rate", ratio(S("TasksQualified"), S("TasksAttempted")), PCT, "KPI. Share of Tasks that passed. Compare only within one TaskType."),
  ("Tasks without Activity Rate", ratio(S("TasksWithoutActivity"), S("TasksAttempted")), PCT, "Completeness check. Share of Tasks with no telemetry."),
  ("Tasks without Outcome Rate", ratio(S("TasksWithoutOutcome"), S("TasksAttempted")), PCT, "Completeness check. Share of Tasks with no Outcome, yet or ever.")]
MEASURES["cost_coverage"] = [
  ("Cost Effective", S("CostEffective"), USD, "Billed cost after discounts."),
  ("Cost without Activity", S("CostWithoutActivity"), USD, "Billed cost with no recorded activity behind it, worked out one cost pool at a time. Idle time and missing telemetry look the same here."),
  ("Cost without Activity Rate", ratio(S("CostWithoutActivity"), S("CostEffective")), PCT, "Completeness check. Share of billed cost with no recorded activity behind it.")]
MEASURES["drill_cost"] = [
  ("Cost", S("Cost"), USD, "Every billed dollar once, whichever levels you open."),
  ("Tasks", "COUNT(DISTINCT CountedTaskId)", INT, "Tasks with cost behind them. Unlinked cost and running tasks are not counted.")]
OBJECTIVE_NOTE = "One designated claim for each Outcome, with its adjustments, in USD. Value can be added across stakeholder roles this way, because each claim values a different Outcome."
MEASURES["objective_summary"] = [
  ("Cost", S("Cost"), ROUND, "Every billed dollar once: under its Objective, under no Objective, or under no Outcome."),
  ("Cost Confirmed", S("CostConfirmed"), ROUND, "Cost Production less Cost Pending. Unlinked production cost counts as confirmed, on the (no Outcome) line."),
  ("Cost Pending", S("CostPending"), ROUND, "Cost already spent on Outcomes whose result is not final."),
  ("Value Booked", S("ValueBooked"), ROUND, "Realized value that Finance has booked. " + OBJECTIVE_NOTE),
  ("Value Reported", S("ValueReported"), ROUND, "Realized value that is reported and not booked. " + OBJECTIVE_NOTE),
  ("Value Estimated Pending", S("ValueStillEstimated"), ROUND, "Estimates for Outcomes whose result is not final. " + OBJECTIVE_NOTE),
  ("Value Planned Confirmed Booked", S("ValuePlannedBooked"), ROUND, "The plan for the same Outcomes as Value Booked."),
  ("Value Planned Confirmed Reported", S("ValuePlannedReported"), ROUND, "The plan for the same Outcomes as Value Reported."),
  ("Value Planned Pending", S("ValuePlannedPending"), ROUND, "The plan for the same Outcomes as Value Estimated Pending."),
  ("Value Realized Rate Booked", ratio(S("ValueBookedWithPlan"), S("ValuePlannedBooked")), ".0%", "Booked value as a share of its plan. " + NO_PLAN),
  ("Value Realized Rate Reported", ratio(S("ValueReportedWithPlan"), S("ValuePlannedReported")), ".0%", "Reported value as a share of its plan. " + NO_PLAN),
  ("Outcomes Held", S("OutcomesHeld"), INT, "Confirmed Outcomes that met their target and held."),
  ("Outcomes Missed", S("OutcomesMissed"), INT, "Confirmed Outcomes that missed their target, or were recalled."),
  ("Outcomes Pending", S("OutcomesPending"), INT, "Outcomes whose result is not final."),
  ("Held Rate Text", "CASE WHEN SUM(OutcomesHeld) + SUM(OutcomesMissed) > 0 THEN CAST(ROUND(100.0 * SUM(OutcomesHeld) / (SUM(OutcomesHeld) + SUM(OutcomesMissed))) AS INTEGER) || '%' ELSE 'N/A' END", "", "Share of Outcomes with a final result that held, as text."),
  ("Held Count Text", "CASE WHEN SUM(OutcomesHeld) + SUM(OutcomesMissed) > 0 THEN SUM(OutcomesHeld)::INTEGER || ' of ' || (SUM(OutcomesHeld) + SUM(OutcomesMissed))::INTEGER || ' with a final result' ELSE 'Nothing is final yet' END", "", "The count behind the rate."),
  ("Value Reported Text", "CASE WHEN COUNT(ValueReported) = 0 THEN 'N/A' ELSE CASE WHEN SUM(ValueReported) < 0 THEN '-' ELSE '' END || '$' || format('{:,}', ABS(ROUND(SUM(ValueReported)))::BIGINT) END", "", "Value Reported, as text."),
  ("Value Reported Note", "CASE WHEN SUM(ValueReportedHours) > 0.5 * SUM(ValueReported) THEN 'Mostly hours returned, valued at $62 an hour' ELSE 'Confirmed, not booked' END", "", "What most of the reported value is.")]
MEASURES["objective_value_plan"] = [
  ("Value", S("Value"), ROUND, OBJECTIVE_NOTE),
  ("Value Planned", S("ValuePlanned"), ROUND, "The plan approved at funding, for the same Outcomes."),
  ("Value with no plan", "SUM(Value) - SUM(ValueWithPlan)", ROUND, "Value nobody planned for, such as contained breaches. It is in Value and not in the share."),
  ("Share of plan", ratio(S("ValueWithPlan"), S("ValuePlanned")), ".0%", "Value Realized Rate for booked and reported value, and estimate against plan for the rest. " + NO_PLAN)]
DESCRIPTIONS = {"Objective": "Stands in for the company's own goal-tracking system. Made up.", "objective_summary": "One row per Objective, plus one for Outcomes with no Objective and one for cost that reached no Outcome.", "outcome_brief": "Every Outcome in plain words, with what someone has to decide.",
                "kpi_summary": "One row per workload and month. Columns hold totals; use the metrics for ratios. Cost, tasks, and value sit in the month their Outcome began.",
                "drill_cost": "Cost at every level someone might open. It leaves out value, which would repeat on every task.",
                "cost_coverage": "One row per cost pool and day: what was billed, and how much of it has recorded activity."}
