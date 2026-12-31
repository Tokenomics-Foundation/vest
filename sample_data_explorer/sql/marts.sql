-- Reporting tables built from the five VEST datasets. loader.py loads the CSVs into the vest schema first.
CREATE SCHEMA mart;

-- One row per workload: labels, and the value lens each dashboard uses.
CREATE TABLE mart.dim_workload AS SELECT t.*, (SELECT ANY_VALUE(WorkloadName) FROM vest.Outcome o WHERE o.WorkloadId = t.WorkloadId) AS WorkloadName FROM (VALUES
 ('support_bot',          'Customer chat sessions',            'Atomic', 'November booked, December open',   'CCO'),
 ('workforce_assistant',  'Employee chat sessions',            'Cohort', 'November valued, December open',   'COO'),
 ('coding_agent',         'Agentic coding',                    'Atomic', 'Three features judged, one open',  'CPO'),
 ('soc_triage',           'Autonomous multi-agent',            'Atomic', 'Breaches contained, December open',   'COO'),
 ('sales_outreach_agent', 'Agentic outreach',                  'Atomic', 'Retired, negative value',          'CRO'),
 ('contract_review',      'Document agent',                    'Atomic', 'Pending',                          'General Counsel'),
 ('catalog_enrichment',   'Application API, batch',            'Cohort', 'Complete, no value claim',         NULL),
 ('checkout_fraud',       'Application API, self-hosted model','Cohort', 'October booked, rest pending',     'CRO'),
 ('product_search',       'Application API, self-hosted model','Cohort', 'Live experiment, pending',         'CRO')
) t(WorkloadId, Kind, AttributionMode, Stage, Lens);

-- Every Task with itself and everything beneath it, and with itself and everything above it. Three levels in this sample: release, ticket, pull request.
CREATE TABLE mart.task_below AS
WITH RECURSIVE f AS (SELECT WorkloadId, TaskId AS FollowTask, TaskId, 0 AS Steps FROM vest.Task WHERE TaskId <> 'UNLINKED'
  UNION ALL SELECT f.WorkloadId, f.FollowTask, k.TaskId, Steps + 1 FROM f JOIN vest.Task k ON k.WorkloadId = f.WorkloadId AND k.ParentTaskId = f.TaskId) SELECT * FROM f;
CREATE TABLE mart.task_above AS SELECT WorkloadId, TaskId AS FollowTask, FollowTask AS TaskId, Steps FROM mart.task_below;

-- 1. Cost and Usage to Telemetry: share each pool of billed cost by ActivityWeight, then classify every dollar once.
CREATE TABLE mart.allocated_cost AS
WITH c AS (
  SELECT ServiceProviderName || '|' || COALESCE(ResourceId, COALESCE(SubAccountId, BillingAccountId) || '|' || ServiceName || '|' || json_extract_string(SkuPriceDetails, '$.ModelId')) AS CostPool,
         ChargePeriodStart AS Day, SUM(EffectiveCost) AS PoolCost FROM vest.CostAndUsage GROUP BY ALL),
t AS (
  SELECT *, ServiceProviderName || '|' || COALESCE(ResourceId, COALESCE(SubAccountId, BillingAccountId) || '|' || ServiceName || '|' || ModelId) AS CostPool FROM vest.Telemetry)
SELECT t.TelemetryPeriodStart AS Day, t.WorkloadId, t.TaskId, t.OutcomeId, k.TaskType, t.ServiceProviderName, t.ServiceName, t.ResourceId, t.ModelId, t.CostPool,
       CASE WHEN t.WorkloadId = 'UNLINKED' THEN 'Unlinked Workload' WHEN t.TaskId = 'NON_PRODUCTION_OVERHEAD' THEN 'Planned Overhead'
            WHEN t.TaskId = 'UNLINKED' THEN 'Unlinked' WHEN k.TaskId IS NULL THEN 'Running Task'
            WHEN k.TaskQualityBarMet THEN 'Qualified Task' ELSE 'Failed Task' END AS CostClass,
       t.InvocationCount, t.InputTokenCount, t.OutputTokenCount, t.CacheReadTokenCount, t.CacheWriteTokenCount, t.ActivityQuantity, t.ActivityUnit, t.ActivityWeight, c.PoolCost,
       c.PoolCost * t.ActivityWeight / SUM(t.ActivityWeight) OVER (PARTITION BY t.CostPool, t.TelemetryPeriodStart) AS AllocatedCost
FROM t LEFT JOIN c ON c.CostPool = t.CostPool AND c.Day = t.TelemetryPeriodStart
LEFT JOIN vest.Task k ON k.WorkloadId = t.WorkloadId AND k.TaskId = t.TaskId;

-- The same dollars, split by what they bought. Two shares are worked out inside a row:
--   Idle GPU: hours billed on a GPU that nobody used that day. Taken out first. This is the explorer's own figure, not a VEST measure.
--   Failed, Estimated: for a cohort, which has one pass or fail, the share of its attempts that failed (Schema 4.3.2).
CREATE TABLE mart.cost_by_class AS
WITH billed AS (SELECT ChargePeriodStart AS Day, ResourceId, SUM(ConsumedQuantity) AS Hours FROM vest.CostAndUsage WHERE ResourceId IS NOT NULL AND ConsumedUnit = 'Hours' GROUP BY ALL),
used AS (SELECT Day, ResourceId, SUM(ActivityQuantity) AS Hours FROM mart.allocated_cost WHERE ActivityUnit = 'GPU-Hours' GROUP BY ALL),
idle AS (SELECT Day, ResourceId, GREATEST(1 - used.Hours / billed.Hours, 0) AS IdleShare FROM billed JOIN used USING (Day, ResourceId)),
r AS (
  SELECT a.*, COALESCE(k.OutcomeId, a.OutcomeId) AS LinkedOutcomeId, COALESCE(i.IdleShare, 0) AS IdleShare, k.AttemptedTaskCount > 1 AS IsCohort,
         CASE WHEN a.CostClass IN ('Qualified Task', 'Failed Task') THEN COALESCE((k.AttemptedTaskCount - k.QualifiedTaskCount) / NULLIF(k.AttemptedTaskCount, 0), 0) ELSE 0 END AS FailedShare
  FROM mart.allocated_cost a LEFT JOIN vest.Task k USING (WorkloadId, TaskId) LEFT JOIN idle i USING (Day, ResourceId)),
parts AS (
  SELECT * EXCLUDE (CostClass), AllocatedCost * IdleShare AS Cost, 'Idle GPU' AS CostClass FROM r
  UNION ALL BY NAME SELECT * EXCLUDE (CostClass), AllocatedCost * (1 - IdleShare) * FailedShare AS Cost, CASE WHEN IsCohort THEN 'Failed, Estimated' ELSE 'Failed Task' END AS CostClass FROM r
  UNION ALL BY NAME SELECT * EXCLUDE (CostClass), AllocatedCost * (1 - IdleShare) * (1 - FailedShare) AS Cost, CostClass FROM r WHERE FailedShare < 1)
SELECT Day, p.WorkloadId, COALESCE(d.WorkloadName, 'Unlinked') AS WorkloadName, TaskId, LinkedOutcomeId AS OutcomeId, TaskType, ServiceProviderName, ServiceName, ResourceId, ModelId, CostClass, Cost
FROM parts p LEFT JOIN mart.dim_workload d USING (WorkloadId) WHERE Cost <> 0;

-- The same cost with every level someone might open: Objective, workload, outcome, and up to three levels of Task; month, day; provider, service, model or resource.
-- It holds cost only. An outcome or a value claim would repeat on every task beneath it.
CREATE TABLE mart.drill_cost AS
WITH p AS (                                     -- the Tasks from the top one down to this one
  SELECT WorkloadId, FollowTask, LIST(TaskId ORDER BY Steps DESC) AS Path FROM mart.task_above GROUP BY ALL)
SELECT CASE WHEN o.OutcomeId IS NULL THEN '(no Outcome)' ELSE COALESCE(g.ObjectiveName, '(no Objective)') END AS ObjectiveName, c.WorkloadName, c.WorkloadId, c.OutcomeId, COALESCE(p.Path[1], c.TaskId) AS TaskId, COALESCE(p.Path[2], '(this Task itself)') AS ChildTaskId, COALESCE(p.Path[3], '(this Task itself)') AS GrandchildTaskId,
       CASE WHEN k.TaskId IS NOT NULL THEN c.TaskId END AS CountedTaskId, strftime(c.Day, '%Y-%m') AS Month, strftime(c.Day, '%Y-%m-%d') AS DayLabel, c.Day,
       c.ServiceProviderName, c.ServiceName, COALESCE(c.ResourceId, c.ModelId) AS ModelOrResource, c.CostClass, c.Cost
FROM mart.cost_by_class c LEFT JOIN vest.Task k ON k.WorkloadId = c.WorkloadId AND k.TaskId = c.TaskId AND k.TaskId <> 'UNLINKED' LEFT JOIN p ON p.WorkloadId = k.WorkloadId AND p.FollowTask = k.TaskId
LEFT JOIN vest.Outcome o ON o.WorkloadId = c.WorkloadId AND o.OutcomeId = c.OutcomeId AND o.OutcomeEntryNumber = 1 AND o.OutcomeId <> 'UNLINKED' LEFT JOIN ref.Objective g USING (ObjectiveId);

-- 2. One row per task, with its own cost.
CREATE TABLE mart.task_detail AS
SELECT k.*, CASE WHEN k.TaskQualityBarMet THEN 'Qualified' ELSE 'Failed' END AS TaskResult, CASE WHEN k.TaskType = 'Pull Request' THEN k.ParentTaskId ELSE k.TaskId END AS TicketId, EXISTS (SELECT 1 FROM vest.Task c WHERE c.WorkloadId = k.WorkloadId AND c.ParentTaskId = k.TaskId) AS IsParent,
       COALESCE(json_extract_string(k.TaskMetrics, '$.x_BecameOpportunity') = 'true', FALSE) AS BecameOpportunity,
       COALESCE(json_extract_string(k.TaskMetrics, '$.x_PolicyBreach') = 'true', FALSE) AS PolicyBreach,
       CAST(json_extract_string(k.TaskMetrics, '$.TurnCount') AS INTEGER) AS TurnCount, COALESCE(a.Cost, 0) AS AllocatedCost
FROM vest.Task k LEFT JOIN (SELECT WorkloadId, TaskId, SUM(AllocatedCost) AS Cost FROM mart.allocated_cost GROUP BY ALL) a USING (WorkloadId, TaskId)
WHERE k.TaskId <> 'UNLINKED';

-- 3. One row per outcome: ledger entries summed, cost of all its tasks added before any value join.
CREATE TABLE mart.outcome_detail AS
WITH o AS (
  SELECT WorkloadId, OutcomeId, MIN(OutcomePeriodStart) AS PeriodStart, MIN(OutcomePeriodEnd) AS PeriodEnd, MIN(OutcomeConfirmationDueDateTime) AS WindowCloses, ANY_VALUE(OutcomeName) AS OutcomeName, ANY_VALUE(ObjectiveId) AS ObjectiveId, ANY_VALUE(OutcomeType) AS OutcomeType, ANY_VALUE(OutcomeUnit) AS OutcomeUnit,
         COUNT(*) AS Entries, ARG_MIN(OutcomeStatus, OutcomeEntryNumber) AS OutcomeStatus, ARG_MIN(OutcomeQualityBarMet, OutcomeEntryNumber) AS FirstBar,
         ARG_MAX(OutcomeQualityBarMet, OutcomeEntryNumber) AS QualityBarMet, SUM(AttemptedOutcomeCount) AS Attempted, SUM(QualifiedOutcomeCount) AS Qualified,
         SUM(NetOutcomeQuantity) AS NetQuantity, STRING_AGG(OutcomeEntryNotes, '; ' ORDER BY OutcomeEntryNumber) AS Notes, MIN(OutcomeConfirmedDateTime) AS ConfirmedAt
  FROM vest.Outcome WHERE OutcomeId <> 'UNLINKED' GROUP BY ALL),
t AS (SELECT WorkloadId, OutcomeId, COUNT(*) AS Tasks, SUM(AllocatedCost) AS Cost FROM mart.task_detail GROUP BY ALL)
SELECT o.*, CASE WHEN o.OutcomeStatus = 'Pending' THEN 'Pending' WHEN o.FirstBar AND NOT o.QualityBarMet THEN 'Recalled After Confirmation'
                 WHEN o.QualityBarMet THEN 'Qualified' ELSE 'Failed' END AS OutcomeResult,
       t.Tasks, t.Cost AS AllocatedCost
FROM o LEFT JOIN t USING (WorkloadId, OutcomeId);

-- Each parent Task beside the work inside it: how many Tasks it groups, how many of those failed, and what they all cost together.
CREATE TABLE mart.parent_task AS
SELECT p.WorkloadId, p.TaskId, p.TaskName, p.TaskType, p.TaskPeriodStart, p.TaskResult, p.OutcomeId, COUNT(*) AS Children, COUNT(*) FILTER (NOT c.TaskQualityBarMet) AS FailedChildren,
       (SELECT SUM(x.AllocatedCost) FROM mart.task_below b JOIN mart.task_detail x ON x.WorkloadId = b.WorkloadId AND x.TaskId = b.TaskId WHERE b.WorkloadId = p.WorkloadId AND b.FollowTask = p.TaskId) AS CostWithChildren
FROM mart.task_detail p JOIN vest.Task c ON c.WorkloadId = p.WorkloadId AND c.ParentTaskId = p.TaskId GROUP BY ALL;

-- Amended marks every entry of an outcome that was changed after it confirmed.
CREATE TABLE mart.outcome_ledger AS
SELECT *, COUNT(*) OVER (PARTITION BY WorkloadId, OutcomeId) > 1 AS Amended FROM vest.Outcome WHERE OutcomeId <> 'UNLINKED';

-- Baseline, observed, friction, rework, and net as rows, for side-by-side bars.
CREATE TABLE mart.outcome_quantities AS
SELECT WorkloadId, OutcomeId, OutcomeUnit, Measure, SUM(Quantity) AS Quantity FROM (
  SELECT WorkloadId, OutcomeId, OutcomeUnit, UNNEST(['1 Baseline', '2 Observed', '3 Friction', '4 Rework', '5 Net']) AS Measure,
         UNNEST([BaselineOutcomeQuantity, ObservedOutcomeQuantity, OutcomeFrictionQuantity, OutcomeReworkPenaltyQuantity, NetOutcomeQuantity]) AS Quantity
  FROM mart.outcome_ledger) WHERE Quantity IS NOT NULL GROUP BY ALL;

-- 4. Claims. Roles are alternative views of one result: IsDesignated marks the one claim per Outcome that may be totaled.
CREATE TABLE mart.value_detail AS
SELECT v.*, d.WorkloadName, CASE WHEN v.OriginalValueClaimId IS NOT NULL THEN 'Adjusting' ELSE 'Original' END AS ClaimType,
       CASE WHEN v.RealizedValue IS NULL THEN 'Estimated' ELSE v.ValueStatus END AS ValueState, COALESCE(v.RealizedValue, v.EstimatedValue) AS Amount,
       v.StakeholderRole || ' (' || v.ValueUnit || ')' AS LensAndUnit, o.Entries > 1 AS Amended,
       -- The one claim to use for each Outcome when adding up value: the workload's lens, or the CISO for a contained breach, which has no other claim in dollars.
       COALESCE(v.StakeholderRole = CASE WHEN o.OutcomeType = 'Breach Contained' THEN 'CISO' ELSE d.Lens END AND v.ValueUnit = 'USD', FALSE) AS IsDesignated, o.OutcomeName, o.ObjectiveId
FROM vest.Value v LEFT JOIN mart.dim_workload d USING (WorkloadId) LEFT JOIN mart.outcome_detail o USING (WorkloadId, OutcomeId);

CREATE TABLE mart.plan_vs_actual AS
SELECT * FROM (
  SELECT WorkloadId, OutcomeId, ValuePeriodStart, LensAndUnit, IsDesignated, ValueUnit, UNNEST(['1 Planned', '2 Realized']) AS Measure, UNNEST([PlannedValue, RealizedValue]) AS Amount
  FROM mart.value_detail WHERE RealizedValue IS NOT NULL) WHERE Amount IS NOT NULL;

-- 5. The KPI summary: one row per workload and month. Totals only. The ratios are metrics in Superset, so they recalculate for any period.
-- Cost, tasks, and value sit in the month their outcome began. Work with no outcome sits in the month it happened.
-- Cost Confirmed is stored for every month, with or without a confirmed outcome. Add the months first, then work out the ratio, then apply the blank rule (Schema section 4).
-- Value is one designated claim for each Outcome, in USD, with booked and reported apart. The WithPlan columns leave out Outcomes nobody planned, such as a contained breach. Cost nobody could match to a workload is left out.
CREATE TABLE mart.kpi_summary AS
WITH o AS (                                     -- each outcome once, with the status of its first entry
  SELECT WorkloadId, OutcomeId, date_trunc('month', ARG_MIN(OutcomePeriodStart, OutcomeEntryNumber))::TIMESTAMP AS Month, ARG_MIN(OutcomeStatus, OutcomeEntryNumber) AS FirstStatus,
         SUM(AttemptedOutcomeCount) FILTER (OutcomeStatus = 'Confirmed') AS Attempted, SUM(QualifiedOutcomeCount) FILTER (OutcomeStatus = 'Confirmed') AS Qualified, SUM(NetOutcomeQuantity) FILTER (OutcomeStatus = 'Confirmed') AS NetQuantity, BOOL_OR(OutcomeStatus = 'Pending') AS IsPending,
         BOOL_OR(OutcomeStatus = 'Pending' AND OutcomeConfirmationDueDateTime < (SELECT MAX(TelemetryPeriodEnd) FROM vest.Telemetry)) AS IsOverdue,
         EXISTS (SELECT 1 FROM vest.Value v WHERE v.WorkloadId = x.WorkloadId AND v.OutcomeId = x.OutcomeId) AS HasValue, EXISTS (SELECT 1 FROM vest.Task k WHERE k.WorkloadId = x.WorkloadId AND k.OutcomeId = x.OutcomeId) AS HasTask
  FROM vest.Outcome x WHERE OutcomeId <> 'UNLINKED' GROUP BY WorkloadId, OutcomeId),
cost AS (
  SELECT a.WorkloadId, COALESCE(o.Month, date_trunc('month', a.Day)::TIMESTAMP) AS Month,
         SUM(AllocatedCost) FILTER (a.TaskId <> 'NON_PRODUCTION_OVERHEAD') AS CostProduction,
         SUM(AllocatedCost) FILTER (a.TaskId = 'NON_PRODUCTION_OVERHEAD') AS CostNonProduction,
         SUM(AllocatedCost * (k.AttemptedTaskCount - k.QualifiedTaskCount) / NULLIF(k.AttemptedTaskCount, 0)) FILTER (k.TaskId <> 'UNLINKED') AS CostFailed,
         SUM(AllocatedCost) FILTER (a.CostClass IN ('Unlinked', 'Running Task')) AS CostUnlinked, SUM(AllocatedCost) FILTER (a.CostClass = 'Running Task') AS CostAwaitingTask,
         SUM(AllocatedCost) FILTER (o.FirstStatus = 'Pending') AS CostPending,
         SUM(AllocatedCost) FILTER (o.FirstStatus = 'Confirmed' AND NOT o.HasValue) AS CostWithoutValue
  FROM mart.allocated_cost a LEFT JOIN vest.Task k USING (WorkloadId, TaskId) LEFT JOIN o ON o.WorkloadId = a.WorkloadId AND o.OutcomeId = COALESCE(k.OutcomeId, a.OutcomeId)
  WHERE a.WorkloadId <> 'UNLINKED' GROUP BY ALL),
idle AS (SELECT c.WorkloadId, COALESCE(o.Month, date_trunc('month', c.Day)::TIMESTAMP) AS Month, SUM(c.Cost) AS CostIdleGpu FROM mart.cost_by_class c LEFT JOIN o USING (WorkloadId, OutcomeId) WHERE c.CostClass = 'Idle GPU' GROUP BY ALL),
activity AS (
  SELECT t.WorkloadId, COALESCE(o.Month, date_trunc('month', t.Day)::TIMESTAMP) AS Month, ANY_VALUE(COALESCE(t.ActivityUnit, 'Tokens')) AS ActivityUnit,
         SUM(COALESCE(t.ActivityQuantity, t.InputTokenCount + t.OutputTokenCount)) AS ActivityQuantity, SUM(COALESCE(t.ActivityQuantity, t.InputTokenCount + t.OutputTokenCount)) FILTER (t.AllocatedCost IS NULL) AS ActivityWithoutCost
  FROM mart.allocated_cost t LEFT JOIN vest.Task k USING (WorkloadId, TaskId) LEFT JOIN o ON o.WorkloadId = t.WorkloadId AND o.OutcomeId = COALESCE(k.OutcomeId, t.OutcomeId) WHERE t.WorkloadId <> 'UNLINKED' GROUP BY ALL),
work AS (
  SELECT k.WorkloadId, COALESCE(o.Month, date_trunc('month', k.TaskPeriodStart)::TIMESTAMP) AS Month, ANY_VALUE(k.TaskUnit) AS TaskUnit, SUM(k.AttemptedTaskCount) AS TasksAttempted, SUM(k.QualifiedTaskCount) AS TasksQualified,
         SUM(k.AttemptedTaskCount) FILTER (k.OutcomeId = 'UNLINKED') AS TasksWithoutOutcome,
         SUM(k.AttemptedTaskCount) FILTER (NOT EXISTS (SELECT 1 FROM vest.Telemetry t WHERE t.WorkloadId = k.WorkloadId AND t.TaskId = k.TaskId)
             AND NOT EXISTS (SELECT 1 FROM vest.Task c WHERE c.WorkloadId = k.WorkloadId AND c.ParentTaskId = k.TaskId)) AS TasksWithoutActivity,      -- a parent that only groups other Tasks has no activity of its own
         SUM(k.ObservedTaskQuantity) AS TaskObservedQuantity, SUM(k.TaskFrictionQuantity) AS TaskFrictionQuantity, SUM(k.TaskReworkPenaltyQuantity) AS TaskReworkQuantity
  FROM vest.Task k LEFT JOIN o USING (WorkloadId, OutcomeId) WHERE k.TaskId <> 'UNLINKED' GROUP BY ALL),
result AS (
  SELECT WorkloadId, Month, SUM(Attempted) AS OutcomesAttempted, SUM(Qualified) AS OutcomesQualified, SUM(NetQuantity) AS OutcomeNetQuantity, COUNT(*) FILTER (IsPending) AS OutcomesPending, COUNT(*) FILTER (IsOverdue) AS OutcomesPendingOverdue,
         SUM(Qualified) FILTER (NOT HasValue) AS OutcomesWithoutValue, SUM(Qualified) FILTER (NOT HasTask) AS OutcomesWithoutTask FROM o GROUP BY ALL),
worth AS (
  SELECT v.WorkloadId, o.Month, SUM(RealizedValue) FILTER (ValueStatus = 'Booked') AS ValueBooked, SUM(RealizedValue) FILTER (ValueStatus = 'Reported') AS ValueReported,
         SUM(PlannedValue) FILTER (ValueStatus = 'Booked' AND RealizedValue IS NOT NULL) AS ValuePlannedBooked, SUM(PlannedValue) FILTER (ValueStatus = 'Reported' AND RealizedValue IS NOT NULL) AS ValuePlannedReported,
         SUM(RealizedValue) FILTER (ValueStatus = 'Booked' AND HasPlan) AS ValueBookedWithPlan, SUM(RealizedValue) FILTER (ValueStatus = 'Reported' AND HasPlan) AS ValueReportedWithPlan,
         SUM(EstimatedValue) AS ValueEstimated, SUM(EstimatedValue) FILTER (RealizedValue IS NULL) AS ValueStillEstimated
  FROM (SELECT *, BOOL_OR(PlannedValue IS NOT NULL) OVER (PARTITION BY WorkloadId, OutcomeId) AS HasPlan FROM mart.value_detail WHERE IsDesignated) v JOIN o USING (WorkloadId, OutcomeId) GROUP BY v.WorkloadId, o.Month),
roles AS (SELECT WorkloadId, STRING_AGG(DISTINCT StakeholderRole, ', ' ORDER BY StakeholderRole) AS StakeholderRole FROM mart.value_detail WHERE IsDesignated GROUP BY 1),
grid AS (SELECT WorkloadId, Month FROM cost UNION SELECT WorkloadId, Month FROM work UNION SELECT WorkloadId, Month FROM result)
SELECT g.WorkloadId, n.WorkloadName, d.AttributionMode, roles.StakeholderRole, g.Month, g.Month = MAX(g.Month) OVER (PARTITION BY g.WorkloadId) AS IsLatestMonth,
       COALESCE(CostProduction, 0) AS CostProduction, COALESCE(CostNonProduction, 0) AS CostNonProduction, COALESCE(CostFailed, 0) AS CostFailed, COALESCE(CostUnlinked, 0) AS CostUnlinked, COALESCE(CostAwaitingTask, 0) AS CostAwaitingTask,
       COALESCE(CostPending, 0) AS CostPending, COALESCE(CostProduction, 0) - COALESCE(CostPending, 0) AS CostConfirmed, COALESCE(CostWithoutValue, 0) AS CostWithoutValue, COALESCE(CostIdleGpu, 0) AS CostIdleGpu,
       ActivityUnit, ActivityQuantity, COALESCE(ActivityWithoutCost, 0) AS ActivityWithoutCost,
       TaskUnit, COALESCE(TasksAttempted, 0) AS TasksAttempted, COALESCE(TasksQualified, 0) AS TasksQualified, COALESCE(TasksWithoutOutcome, 0) AS TasksWithoutOutcome, COALESCE(TasksWithoutActivity, 0) AS TasksWithoutActivity,
       TaskObservedQuantity, TaskFrictionQuantity, TaskReworkQuantity,
       COALESCE(OutcomesAttempted, 0) AS OutcomesAttempted, COALESCE(OutcomesQualified, 0) AS OutcomesQualified, n.OutcomeUnit, CASE WHEN n.ConfirmedUnits = 1 THEN OutcomeNetQuantity END AS OutcomeNetQuantity, COALESCE(OutcomesPending, 0) AS OutcomesPending, COALESCE(OutcomesPendingOverdue, 0) AS OutcomesPendingOverdue,
       COALESCE(OutcomesWithoutValue, 0) AS OutcomesWithoutValue, COALESCE(OutcomesWithoutTask, 0) AS OutcomesWithoutTask,
       ValueBooked, ValueReported, ValuePlannedBooked, ValuePlannedReported, ValueBookedWithPlan, ValueReportedWithPlan, ValueEstimated, ValueStillEstimated
FROM grid g JOIN mart.dim_workload d USING (WorkloadId) LEFT JOIN roles USING (WorkloadId) LEFT JOIN (SELECT WorkloadId, ANY_VALUE(WorkloadName) AS WorkloadName, COUNT(DISTINCT OutcomeUnit) FILTER (OutcomeStatus = 'Confirmed') AS ConfirmedUnits, CASE WHEN COUNT(DISTINCT OutcomeUnit) FILTER (OutcomeId <> 'UNLINKED') > 1 THEN 'Mixed' ELSE ANY_VALUE(OutcomeUnit) FILTER (OutcomeId <> 'UNLINKED') END AS OutcomeUnit FROM vest.Outcome GROUP BY 1) n USING (WorkloadId)
LEFT JOIN cost USING (WorkloadId, Month) LEFT JOIN idle USING (WorkloadId, Month) LEFT JOIN activity USING (WorkloadId, Month) LEFT JOIN work USING (WorkloadId, Month) LEFT JOIN result USING (WorkloadId, Month) LEFT JOIN worth USING (WorkloadId, Month);

-- Billed cost with no recorded activity behind it, one row per cost pool and day. It belongs to a pool, not a workload, so it sits apart from the summary.
CREATE TABLE mart.cost_coverage AS
WITH b AS (
  SELECT ServiceProviderName || '|' || COALESCE(ResourceId, COALESCE(SubAccountId, BillingAccountId) || '|' || ServiceName || '|' || json_extract_string(SkuPriceDetails, '$.ModelId')) AS CostPool,
         ServiceProviderName, ServiceName, ResourceId, ChargePeriodStart AS Day, ANY_VALUE(ConsumedUnit) AS ConsumedUnit, SUM(ConsumedQuantity) AS ConsumedQuantity, SUM(EffectiveCost) AS CostEffective FROM vest.CostAndUsage GROUP BY ALL),
u AS (SELECT CostPool, Day, SUM(COALESCE(ActivityQuantity, InputTokenCount + OutputTokenCount)) AS ActivityQuantity FROM mart.allocated_cost GROUP BY ALL)
SELECT b.*, COALESCE(u.ActivityQuantity, 0) AS ActivityQuantity, b.CostEffective * (1 - COALESCE(u.ActivityQuantity, 0) / b.ConsumedQuantity) AS CostWithoutActivity FROM b LEFT JOIN u USING (CostPool, Day);

-- One row per workload, all months: the plain totals behind the tiles.
CREATE TABLE mart.workload_summary AS
WITH k AS (
  SELECT WorkloadId, SUM(CostProduction) AS ProductionCost, SUM(CostNonProduction) AS OverheadCost, SUM(TasksAttempted) AS TasksAttempted, SUM(TasksQualified) AS TasksQualified, SUM(OutcomesPending) AS OutcomesPending,
         NULLIF(SUM(OutcomesAttempted), 0) AS ConfirmedAttempted, CASE WHEN SUM(OutcomesAttempted) > 0 THEN SUM(OutcomesQualified) END AS ConfirmedQualified,
         SUM(ValueBooked) AS BookedValue, SUM(ValueReported) AS ReportedValue, SUM(ValueStillEstimated) AS EstimatedValue FROM mart.kpi_summary GROUP BY 1)
SELECT d.*, k.* EXCLUDE (WorkloadId), (SELECT COUNT(*) FROM mart.outcome_detail o WHERE o.WorkloadId = d.WorkloadId AND o.OutcomeStatus = 'Confirmed') AS OutcomesConfirmed,
       (SELECT COUNT(*) FROM vest.Value x WHERE x.WorkloadId = d.WorkloadId) AS ValueClaims
FROM mart.dim_workload d LEFT JOIN k USING (WorkloadId);

CREATE TABLE mart.workload_funnel AS
SELECT WorkloadId, UNNEST(['1 Tasks attempted', '2 Tasks qualified', '3 Outcomes confirmed', '4 Outcomes qualified']) AS Step,
       UNNEST([TasksAttempted, TasksQualified, ConfirmedAttempted, ConfirmedQualified]) AS Quantity FROM mart.workload_summary WHERE WorkloadId <> 'sales_outreach_agent'
UNION ALL SELECT WorkloadId, UNNEST(['1 Drafts written', '2 Accepted as leads', '3 Became real opportunities']), UNNEST([COUNT(*), COUNT(*) FILTER (TaskQualityBarMet), COUNT(*) FILTER (BecameOpportunity)]) FROM mart.task_detail WHERE WorkloadId = 'sales_outreach_agent' GROUP BY 1;

-- 6. Hours on the two GPUs: what each workload used, and what was billed but idle.
CREATE TABLE mart.gpu_hours AS
WITH used AS (SELECT Day, ResourceId, WorkloadId AS UsedBy, ActivityQuantity AS Hours, AllocatedCost FROM mart.allocated_cost WHERE ActivityUnit = 'GPU-Hours'),
billed AS (SELECT ChargePeriodStart AS Day, ResourceId, SUM(ConsumedQuantity) AS Hours FROM vest.CostAndUsage WHERE ResourceId IS NOT NULL GROUP BY ALL)
SELECT * FROM used UNION ALL
SELECT b.Day, b.ResourceId, 'Idle', b.Hours - u.Hours, 0 FROM billed b JOIN (SELECT Day, ResourceId, SUM(Hours) AS Hours FROM used GROUP BY ALL) u USING (Day, ResourceId);

-- 7. One Task followed through all five datasets, one readable row per record. An Outcome can cover hundreds of Tasks, so the Task is where to start.
-- Cost and telemetry include the Tasks beneath it. The Outcome and its claims cover every other Task that led to it, too.
CREATE TABLE mart.trace AS
WITH a AS (SELECT b.FollowTask, a.* FROM mart.task_below b JOIN mart.allocated_cost a USING (WorkloadId, TaskId)),
pools AS (SELECT DISTINCT FollowTask, ServiceProviderName, ServiceName, ResourceId, CASE WHEN ResourceId IS NULL THEN ModelId END AS BilledModel, Day, PoolCost FROM a),
self AS (SELECT WorkloadId, TaskId AS FollowTask, OutcomeId FROM vest.Task WHERE TaskId <> 'UNLINKED' AND OutcomeId <> 'UNLINKED'),
near AS (SELECT WorkloadId, FollowTask, TaskId, -Steps AS Level FROM mart.task_above UNION SELECT WorkloadId, FollowTask, TaskId, Steps FROM mart.task_below)
SELECT FollowTask, '1 Cost and Usage' AS Dataset, 0 AS Level, ServiceProviderName || ', ' || ServiceName AS Record, COALESCE(ResourceId, BilledModel) AS Detail,
       'Billed on ' || COUNT(*) || CASE WHEN COUNT(*) = 1 THEN ' day' ELSE ' days' END || ', shared with other work' AS Result, NULL AS Quantity, SUM(PoolCost) AS USD, MIN(Day) AS RecordedAt FROM pools GROUP BY ALL
UNION ALL
SELECT FollowTask, '2 Telemetry', 0, TaskId, ModelId, 'Allocated by ActivityWeight',
       CASE WHEN SUM(InputTokenCount) IS NULL THEN format('{:,.0f} tokens from logs', SUM(ActivityQuantity)) WHEN ANY_VALUE(ActivityUnit) = 'GPU-Hours' THEN format('{:,.1f} GPU-hours', SUM(ActivityQuantity))
            ELSE format('{:,.0f} in, {:,.0f} out', SUM(InputTokenCount)::DOUBLE, SUM(OutputTokenCount)::DOUBLE) END, SUM(AllocatedCost), MIN(Day) FROM a GROUP BY FollowTask, TaskId, ModelId
UNION ALL
SELECT n.FollowTask, '3 Task', n.Level, d.TaskId, CASE WHEN n.Level < 0 THEN 'Above it: ' WHEN n.Level > 0 THEN 'Beneath it: ' ELSE '' END || d.TaskType || COALESCE(', ' || d.TaskName, '') || COALESCE(', started by ' || d.UpstreamOutcomeId, ''), d.TaskResult || COALESCE(', judged by ' || d.TaskJudgedByRole, ''),
       COALESCE(format('Net {:,.2f} {}', d.NetTaskQuantity::DOUBLE, d.TaskUnit), 'No task baseline, so no net'), NULL, d.TaskPeriodStart FROM near n JOIN mart.task_detail d USING (WorkloadId, TaskId)
UNION ALL
SELECT s.FollowTask, '4 Outcome', 0, o.OutcomeId || ', entry ' || o.OutcomeEntryNumber, COALESCE(o.OutcomeName, o.OutcomeType), o.OutcomeStatus || CASE WHEN o.OutcomeQualityBarMet THEN ', bar met' ELSE ', bar not met' END,
       format('Net {:,.2f} {}', o.NetOutcomeQuantity::DOUBLE, o.OutcomeUnit), NULL, o.OutcomeReportedDateTime FROM self s JOIN mart.outcome_ledger o USING (WorkloadId, OutcomeId)
UNION ALL
SELECT s.FollowTask, '5 Value', 0, v.ValueClaimId, v.StakeholderRole || ', ' || v.ValueCategory || COALESCE(', ' || v.ValueBookedDestination, ''), v.ValueState || ', for the whole Outcome' || COALESCE(', attested by ' || v.ValueAttestedByRole, ''),
       CASE WHEN v.ValueUnit <> 'USD' THEN format('{:,.2f} {}', v.Amount::DOUBLE, v.ValueUnit) END, CASE WHEN v.ValueUnit = 'USD' THEN v.Amount END, v.ValueReportedDateTime FROM self s JOIN mart.value_detail v USING (WorkloadId, OutcomeId)
UNION ALL
SELECT s.FollowTask, '6 Objective (company system)', 0, g.ObjectiveName, g.MeasureName, g.ObjectiveStatus, format('{:,.2f} now, {:,.2f} target', g.CurrentValue::DOUBLE, g.TargetValue::DOUBLE), NULL, g.ObjectiveUpdatedDateTime
FROM self s JOIN mart.outcome_detail o USING (WorkloadId, OutcomeId) JOIN ref.Objective g USING (ObjectiveId);

-- The charge and telemetry rows behind each Task, with every column. A charge serves many Tasks, so it repeats here once per Task: never total these tables.
CREATE TABLE mart.trace_charges AS
WITH need AS (SELECT DISTINCT b.FollowTask, a.CostPool, a.Day FROM mart.task_below b JOIN mart.allocated_cost a USING (WorkloadId, TaskId))
SELECT n.FollowTask, c.* FROM need n JOIN vest.CostAndUsage c ON c.ChargePeriodStart = n.Day
 AND c.ServiceProviderName || '|' || COALESCE(c.ResourceId, COALESCE(c.SubAccountId, c.BillingAccountId) || '|' || c.ServiceName || '|' || json_extract_string(c.SkuPriceDetails, '$.ModelId')) = n.CostPool;
CREATE TABLE mart.trace_telemetry AS SELECT b.FollowTask, t.* FROM mart.task_below b JOIN vest.Telemetry t USING (WorkloadId, TaskId);

-- Task, Outcome, and Value turned on their side: one line per column per record, so a whole record fits on the page.
CREATE TABLE mart.trace_fields AS
WITH long AS (
  SELECT 'Task' AS Dataset, WorkloadKey, RecordId, ColumnName, Value FROM (SELECT WorkloadId AS WorkloadKey, TaskId AS RecordId, COLUMNS(*)::VARCHAR FROM vest.Task WHERE TaskId <> 'UNLINKED') UNPIVOT INCLUDE NULLS (Value FOR ColumnName IN (COLUMNS(* EXCLUDE (WorkloadKey, RecordId))))
  UNION ALL
  SELECT 'Outcome', WorkloadKey, RecordId, ColumnName, Value FROM (SELECT WorkloadId AS WorkloadKey, OutcomeId || '|Entry ' || OutcomeEntryNumber AS RecordId, COLUMNS(*)::VARCHAR FROM vest.Outcome WHERE OutcomeId <> 'UNLINKED') UNPIVOT INCLUDE NULLS (Value FOR ColumnName IN (COLUMNS(* EXCLUDE (WorkloadKey, RecordId))))
  UNION ALL
  SELECT 'Value', WorkloadKey, RecordId, ColumnName, Value FROM (SELECT WorkloadId AS WorkloadKey, OutcomeId || '|' || ValueClaimId AS RecordId, COLUMNS(*)::VARCHAR FROM vest.Value) UNPIVOT INCLUDE NULLS (Value FOR ColumnName IN (COLUMNS(* EXCLUDE (WorkloadKey, RecordId))))),
f AS (
  SELECT n.FollowTask, l.Dataset, (n.Steps + 1) || ' ' || n.TaskId AS RecordId, l.ColumnName, l.Value FROM mart.task_above n JOIN long l ON l.Dataset = 'Task' AND l.WorkloadKey = n.WorkloadId AND l.RecordId = n.TaskId
  UNION ALL
  SELECT k.TaskId, l.Dataset, split_part(l.RecordId, '|', 2), l.ColumnName, l.Value FROM vest.Task k JOIN long l ON l.Dataset <> 'Task' AND l.WorkloadKey = k.WorkloadId AND split_part(l.RecordId, '|', 1) = k.OutcomeId WHERE k.TaskId <> 'UNLINKED')
SELECT f.FollowTask, f.Dataset, f.RecordId, c.ordinal_position AS Position, format('{:02d} ', c.ordinal_position::INTEGER) || f.ColumnName AS Field, d.Meaning,
       CASE WHEN f.Value IS NULL THEN 'N/A' WHEN c.data_type = 'TIMESTAMP' THEN strftime(f.Value::TIMESTAMP, '%Y-%m-%d %H:%M') ELSE f.Value END AS Value
FROM f JOIN information_schema.columns c ON c.table_schema = 'vest' AND c.table_name = f.Dataset AND c.column_name = f.ColumnName LEFT JOIN guide.dictionary d ON d.Dataset = f.Dataset AND d.ColumnName = f.ColumnName;

-- 8. Open estimates by the date each outcome's window closes.
CREATE TABLE mart.outcome_value AS
SELECT o.WorkloadId, o.OutcomeId, o.WindowCloses, o.AllocatedCost, SUM(v.Amount) AS EstimatedValue
FROM mart.outcome_detail o JOIN mart.value_detail v USING (WorkloadId, OutcomeId) WHERE v.IsDesignated AND v.ValueState = 'Estimated' GROUP BY ALL;

-- 9. The executive view. One row per Objective, plus one for Outcomes with no Objective and one for cost that reached no Outcome, so cost adds up to the bill.
-- Value counts one designated claim for each Outcome, with its adjustments, in USD. Booked and reported stay apart (Schema section 4, Report by Objective).
-- Cost Confirmed is Cost Production less Cost Pending, as in the Schema, so unlinked work counts as confirmed on the (no Outcome) line. Planned tests are in neither.
-- The Ai columns are in the goal's own unit, for the same month as CurrentValue. A goal in USD is a rate, so value is divided by that month's volume.
CREATE TABLE mart.objective_summary AS
WITH line AS (SELECT ObjectiveId, ObjectiveName, 1 AS LineOrder FROM ref.Objective WHERE ParentObjectiveId IS NOT NULL UNION ALL SELECT '(none)', '(no Objective)', 2 UNION ALL SELECT '(no outcome)', '(no Outcome)', 3),
c AS (
  SELECT CASE WHEN o.OutcomeId IS NULL THEN '(no outcome)' ELSE COALESCE(o.ObjectiveId, '(none)') END AS ObjectiveId, SUM(c.Cost) AS Cost, SUM(c.Cost) FILTER (o.OutcomeStatus = 'Pending') AS CostPending, SUM(c.Cost) FILTER (c.TaskId = 'NON_PRODUCTION_OVERHEAD') AS CostNonProduction
  FROM mart.cost_by_class c LEFT JOIN mart.outcome_detail o USING (WorkloadId, OutcomeId) GROUP BY 1),
r AS (SELECT COALESCE(ObjectiveId, '(none)') AS ObjectiveId, COUNT(*) AS Outcomes, COUNT(*) FILTER (OutcomeResult = 'Qualified') AS OutcomesHeld, COUNT(*) FILTER (OutcomeResult IN ('Failed', 'Recalled After Confirmation')) AS OutcomesMissed, COUNT(*) FILTER (OutcomeResult = 'Pending') AS OutcomesPending FROM mart.outcome_detail GROUP BY 1),
d AS (SELECT v.*, o.OutcomeUnit, o.OutcomeStatus, o.PeriodStart, BOOL_OR(v.PlannedValue IS NOT NULL) OVER (PARTITION BY v.WorkloadId, v.OutcomeId) AS HasPlan FROM mart.value_detail v JOIN mart.outcome_detail o USING (WorkloadId, OutcomeId) WHERE v.IsDesignated),
v AS (SELECT COALESCE(ObjectiveId, '(none)') AS ObjectiveId, SUM(Amount) FILTER (ValueState = 'Booked') AS ValueBooked, SUM(Amount) FILTER (ValueState = 'Reported') AS ValueReported, SUM(Amount) FILTER (ValueState = 'Estimated') AS ValueStillEstimated,
             SUM(Amount) FILTER (ValueState = 'Booked' AND HasPlan) AS ValueBookedWithPlan, SUM(PlannedValue) FILTER (ValueState = 'Booked') AS ValuePlannedBooked,
             SUM(Amount) FILTER (ValueState = 'Reported' AND HasPlan) AS ValueReportedWithPlan, SUM(PlannedValue) FILTER (ValueState = 'Reported') AS ValuePlannedReported,
             SUM(PlannedValue) FILTER (ValueState = 'Estimated') AS ValuePlannedPending, SUM(Amount) FILTER (ValueState = 'Reported' AND OutcomeUnit = 'Hours') AS ValueReportedHours FROM d GROUP BY 1),
ai AS (
  SELECT g.ObjectiveId, SUM(CASE WHEN g.MeasureUnit = 'USD' THEN w.Realized / g.MeasureVolume WHEN o.OutcomeUnit = g.MeasureUnit THEN o.NetQuantity END) FILTER (o.OutcomeStatus = 'Confirmed') AS AiConfirmed,
         SUM(CASE WHEN g.MeasureUnit = 'USD' THEN w.Estimated / g.MeasureVolume WHEN o.OutcomeUnit = g.MeasureUnit THEN o.NetQuantity END) FILTER (o.OutcomeStatus = 'Pending') AS AiPending
  FROM ref.Objective g JOIN mart.outcome_detail o ON o.ObjectiveId = g.ObjectiveId AND date_trunc('month', o.PeriodStart) = g.MeasureMonth
  LEFT JOIN (SELECT WorkloadId, OutcomeId, SUM(RealizedValue) AS Realized, SUM(EstimatedValue) FILTER (RealizedValue IS NULL) AS Estimated FROM mart.value_detail WHERE IsDesignated GROUP BY ALL) w USING (WorkloadId, OutcomeId) GROUP BY 1)
SELECT l.ObjectiveId, l.ObjectiveName, l.LineOrder, g.ObjectiveOwnerRole, g.MeasureName, g.MeasureUnit, g.MeasureMonth, g.BaselineValue, g.TargetValue, g.CurrentValue, (g.CurrentValue - g.BaselineValue) / (g.TargetValue - g.BaselineValue) AS Progress, g.ObjectiveStatus,
       ai.AiConfirmed, ai.AiPending, ai.AiConfirmed / ABS(g.CurrentValue - g.BaselineValue) AS AiShare,
       COALESCE(c.Cost, 0) AS Cost, COALESCE(c.Cost, 0) - COALESCE(c.CostNonProduction, 0) - COALESCE(c.CostPending, 0) AS CostConfirmed, COALESCE(c.CostPending, 0) AS CostPending, COALESCE(c.CostNonProduction, 0) AS CostNonProduction,
       v.* EXCLUDE (ObjectiveId), COALESCE(r.Outcomes, 0) AS Outcomes, COALESCE(r.OutcomesHeld, 0) AS OutcomesHeld, COALESCE(r.OutcomesMissed, 0) AS OutcomesMissed, COALESCE(r.OutcomesPending, 0) AS OutcomesPending
FROM line l LEFT JOIN ref.Objective g USING (ObjectiveId) LEFT JOIN c USING (ObjectiveId) LEFT JOIN r USING (ObjectiveId) LEFT JOIN v USING (ObjectiveId) LEFT JOIN ai USING (ObjectiveId);

-- Value beside the plan for the same Outcomes, one line for each state. An Outcome with no plan, such as a contained breach, counts in Value and not in the share.
CREATE TABLE mart.objective_value_plan AS
SELECT ObjectiveId, ObjectiveName, UNNEST(['1 Booked', '2 Reported', '3 Estimated, not final']) AS ValueState, UNNEST([ValueBooked, ValueReported, ValueStillEstimated]) AS Value,
       UNNEST([ValueBookedWithPlan, ValueReportedWithPlan, ValueStillEstimated]) AS ValueWithPlan, UNNEST([ValuePlannedBooked, ValuePlannedReported, ValuePlannedPending]) AS ValuePlanned FROM mart.objective_summary;

-- Every Outcome in plain words, with its cost, its value, and what someone has to decide.
-- A decision is needed when a large result is due within three weeks, or a result missed, was recalled, or has no agreed value. Retired work needs none.
-- Dollars at stake: the estimate for a pending result, and the shortfall against plan for one that missed or was recalled.
CREATE TABLE mart.outcome_brief AS
WITH v AS (SELECT WorkloadId, OutcomeId, SUM(PlannedValue) AS ValuePlanned, SUM(Amount) FILTER (ValueState = 'Booked') AS ValueBooked, SUM(Amount) FILTER (ValueState = 'Reported') AS ValueReported, SUM(Amount) FILTER (ValueState = 'Estimated') AS ValueStillEstimated FROM mart.value_detail WHERE IsDesignated GROUP BY ALL),
b AS (
  SELECT COALESCE(g.ObjectiveName, '(no Objective)') AS ObjectiveName, o.OutcomeName, d.WorkloadName, o.WorkloadId, o.OutcomeId, o.PeriodStart, d.Stage LIKE 'Retired%' AS IsRetired,
         CASE o.OutcomeResult WHEN 'Qualified' THEN 'Held' WHEN 'Failed' THEN 'Missed' WHEN 'Recalled After Confirmation' THEN 'Recalled' ELSE 'Pending' END AS Result, o.WindowCloses, o.AllocatedCost AS Cost, v.ValuePlanned, v.ValueBooked, v.ValueReported, v.ValueStillEstimated, o.Notes, v.OutcomeId IS NOT NULL AS HasValue
  FROM mart.outcome_detail o JOIN mart.dim_workload d USING (WorkloadId) LEFT JOIN ref.Objective g USING (ObjectiveId) LEFT JOIN v USING (WorkloadId, OutcomeId))
SELECT b.* EXCLUDE (IsRetired, HasValue),
       CASE WHEN IsRetired THEN NULL WHEN Result = 'Pending' AND ValueStillEstimated >= 1000 AND WindowCloses <= (SELECT MAX(TelemetryPeriodEnd) FROM vest.Telemetry) + INTERVAL 21 DAY THEN 'Confirm the result, or extend the date'
            WHEN Result = 'Recalled' THEN 'Fix it, or drop it' WHEN Result = 'Missed' THEN 'Stop, or try again' WHEN Result = 'Held' AND NOT HasValue THEN 'Agree what it is worth' END AS Decision,
       CASE WHEN Result = 'Pending' THEN ValueStillEstimated WHEN Result IN ('Missed', 'Recalled') THEN ValuePlanned - COALESCE(ValueReported, 0) - COALESCE(ValueBooked, 0) END AS DollarsAtStake
FROM b;
