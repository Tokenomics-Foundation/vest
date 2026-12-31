-- VEST Schema 0.5 joins and KPIs over the sample. DuckDB syntax; run from sample_data_explorer:
--   duckdb < scripts/kpis.sql
CREATE OR REPLACE TABLE cu        AS SELECT *, json_extract_string(SkuPriceDetails, '$.ModelId') AS ModelId FROM read_csv('../sample_data/CostAndUsage.csv', header=true, sample_size=-1);
CREATE OR REPLACE TABLE telemetry AS SELECT * FROM read_csv('../sample_data/Telemetry.csv', header=true, sample_size=-1);
CREATE OR REPLACE TABLE task      AS SELECT * FROM read_csv('../sample_data/Task.csv',      header=true, sample_size=-1);
CREATE OR REPLACE TABLE outcome   AS SELECT * FROM read_csv('../sample_data/Outcome.csv',   header=true, sample_size=-1);
CREATE OR REPLACE TABLE value     AS SELECT * FROM read_csv('../sample_data/Value.csv',     header=true, sample_size=-1);

-- 1. Cost and Usage to Telemetry. Resource completes the scope when there is one; otherwise account, service, and model.
CREATE OR REPLACE VIEW scope_cost AS
SELECT ServiceProviderName || '|' || COALESCE(ResourceId, COALESCE(SubAccountId, BillingAccountId) || '|' || ServiceName || '|' || ModelId) AS Scope,
       ChargePeriodStart AS PeriodStart, SUM(EffectiveCost) AS ScopeCost
FROM cu GROUP BY ALL;

CREATE OR REPLACE VIEW allocated AS
WITH t AS (
  SELECT *, ServiceProviderName || '|' || COALESCE(ResourceId, COALESCE(SubAccountId, BillingAccountId) || '|' || ServiceName || '|' || ModelId) AS Scope
  FROM telemetry)
SELECT t.*, c.ScopeCost * t.ActivityWeight / SUM(t.ActivityWeight) OVER (PARTITION BY t.Scope, t.TelemetryPeriodStart) AS AllocatedCost
FROM t LEFT JOIN scope_cost c ON c.Scope = t.Scope AND c.PeriodStart = t.TelemetryPeriodStart;

-- 2. Classify every allocated dollar once. The left join keeps cost whose TaskId matches no Task.
CREATE OR REPLACE VIEW classified AS
SELECT a.*, CASE WHEN a.WorkloadId = 'UNLINKED' THEN 'Unlinked Workload'
                 WHEN a.TaskId = 'NON_PRODUCTION_OVERHEAD' THEN 'Planned Overhead'
                 WHEN a.TaskId = 'UNLINKED' THEN 'Unlinked'
                 WHEN k.TaskId IS NULL THEN 'Stamped, No Task Yet'
                 WHEN k.TaskQualityBarMet THEN 'Qualified Task' ELSE 'Failed Task' END AS CostClass
FROM allocated a LEFT JOIN task k USING (WorkloadId, TaskId);

-- 3. One row per workload, with the Schema 0.5 formulas. Cost is added up before it meets Outcome or Value, so nothing repeats.
--    Cost Confirmed = Cost Production - Cost Pending, over the whole period, including months with no confirmed Outcome.
--    Everything built on it is blank until an Outcome is confirmed.
--    Cost Failed is an estimate for a cohort: the share of its attempts that failed.
CREATE OR REPLACE VIEW workload_kpis AS
WITH c AS (
  SELECT c.WorkloadId, SUM(AllocatedCost) FILTER (CostClass <> 'Planned Overhead') AS ProductionCost,
         COALESCE(SUM(AllocatedCost) FILTER (CostClass = 'Planned Overhead'), 0) AS OverheadCost,
         COALESCE(SUM(AllocatedCost * (k.AttemptedTaskCount - k.QualifiedTaskCount) / NULLIF(k.AttemptedTaskCount, 0)), 0) AS FailedTaskCost,
         COALESCE(SUM(AllocatedCost) FILTER (e.OutcomeStatus = 'Pending'), 0) AS PendingCost,
         COALESCE(SUM(AllocatedCost) FILTER (CostClass = 'Unlinked'), 0) AS UnlinkedCost,
         COALESCE(SUM(AllocatedCost) FILTER (CostClass = 'Stamped, No Task Yet'), 0) AS NoTaskYetCost
  FROM classified c LEFT JOIN task k ON k.WorkloadId = c.WorkloadId AND k.TaskId = c.TaskId AND k.TaskId <> 'UNLINKED'
  LEFT JOIN outcome e ON e.WorkloadId = k.WorkloadId AND e.OutcomeId = k.OutcomeId AND e.OutcomeEntryNumber = 1 AND e.OutcomeId <> 'UNLINKED'
  WHERE c.WorkloadId <> 'UNLINKED' GROUP BY 1),
k AS (SELECT WorkloadId, SUM(AttemptedTaskCount) AS Attempted, SUM(QualifiedTaskCount) AS Qualified FROM task GROUP BY 1),
o AS (
  SELECT WorkloadId, COUNT(*) FILTER (OutcomeStatus = 'Confirmed' AND OutcomeEntryNumber = 1) AS ConfirmedOutcomes,
         COUNT(*) FILTER (OutcomeStatus = 'Pending' AND OutcomeId <> 'UNLINKED') AS PendingOutcomes,
         COUNT(*) FILTER (OutcomeEntryNumber > 1) AS Amendments,
         SUM(AttemptedOutcomeCount) FILTER (OutcomeStatus = 'Confirmed') AS ConfirmedAttempted,
         SUM(QualifiedOutcomeCount) FILTER (OutcomeStatus = 'Confirmed') AS ConfirmedQualified,
         CASE WHEN COUNT(DISTINCT OutcomeUnit) FILTER (OutcomeStatus = 'Confirmed') = 1 THEN SUM(NetOutcomeQuantity) FILTER (OutcomeStatus = 'Confirmed') END AS ConfirmedNetQuantity   -- never added across units
  FROM outcome GROUP BY 1),
lens(WorkloadId, Lens) AS (VALUES          -- one designated claim for each Outcome: the workload's role, or the CISO for a contained breach, which has no other claim in dollars
  ('support_bot', 'CCO'), ('workforce_assistant', 'COO'), ('coding_agent', 'CPO'), ('soc_triage', 'COO'), ('sales_outreach_agent', 'CRO'),
  ('contract_review', 'General Counsel'), ('checkout_fraud', 'CRO'), ('product_search', 'CRO')),
v AS (
  SELECT WorkloadId, STRING_AGG(DISTINCT StakeholderRole, ', ' ORDER BY StakeholderRole) AS Lens, SUM(RealizedValue) FILTER (ValueStatus = 'Booked') AS BookedValue,
         SUM(RealizedValue) FILTER (ValueStatus = 'Reported') AS ReportedValue, SUM(EstimatedValue) FILTER (RealizedValue IS NULL) AS OpenEstimatedValue
  FROM value JOIN lens USING (WorkloadId) JOIN (SELECT WorkloadId, OutcomeId, OutcomeType FROM outcome WHERE OutcomeEntryNumber = 1) USING (WorkloadId, OutcomeId)
  WHERE ValueUnit = 'USD' AND StakeholderRole = CASE WHEN OutcomeType = 'Breach Contained' THEN 'CISO' ELSE lens.Lens END GROUP BY 1),
k2 AS (SELECT *, CASE WHEN ConfirmedAttempted > 0 THEN ProductionCost - PendingCost END AS MatchedCost FROM c LEFT JOIN o USING (WorkloadId))
SELECT WorkloadId, ROUND(ProductionCost, 2) AS ProductionCost, ROUND(OverheadCost, 2) AS OverheadCost,
       ROUND(100.0 * Qualified / NULLIF(Attempted, 0), 1) AS TaskYieldPct,
       ROUND(100 * (FailedTaskCost + UnlinkedCost + NoTaskYetCost) / ProductionCost, 1) AS ScrapRatePct,
       ROUND(100 * FailedTaskCost / ProductionCost, 1) AS FailedTaskPct, ROUND(100 * UnlinkedCost / ProductionCost, 1) AS UnlinkedPct,
       ROUND(100 * NoTaskYetCost / ProductionCost, 1) AS NoTaskYetPct,
       ConfirmedOutcomes, PendingOutcomes, Amendments, ROUND(100.0 * ConfirmedQualified / NULLIF(ConfirmedAttempted, 0), 1) AS ConfirmedSurvivalPct,
       ROUND(PendingCost, 2) AS CostPending, ROUND(ProductionCost - PendingCost, 2) AS CostConfirmed, ROUND(MatchedCost / NULLIF(ConfirmedQualified, 0), 4) AS CostPerOutcomeQualified,
       ROUND(MatchedCost / NULLIF(GREATEST(ConfirmedNetQuantity, 0), 0), 4) AS CostPerOutcomeNetQuantity,
       Lens, ROUND(BookedValue, 2) AS BookedValue, ROUND(ReportedValue, 2) AS ReportedValue, ROUND(OpenEstimatedValue, 2) AS OpenEstimatedValue,
       ROUND(BookedValue - MatchedCost, 2) AS MarginNetBooked, ROUND(100 * (BookedValue - MatchedCost) / MatchedCost, 0) AS ROIBookedPct,
       ROUND(ReportedValue - MatchedCost, 2) AS MarginNetReported, ROUND(100 * (ReportedValue - MatchedCost) / MatchedCost, 0) AS ROIReportedPct
FROM k2 LEFT JOIN k USING (WorkloadId) LEFT JOIN v USING (WorkloadId) ORDER BY WorkloadId;

SELECT * FROM workload_kpis;

-- 4. Where every billed dollar went.
SELECT CostClass, ROUND(SUM(AllocatedCost), 2) AS Cost FROM classified GROUP BY 1 ORDER BY 2 DESC;

-- 5. Value by lens. Read each row alone.
SELECT WorkloadId, StakeholderRole, ValueUnit, ValueStatus, COUNT(*) AS Claims, ROUND(SUM(PlannedValue) FILTER (RealizedValue IS NOT NULL), 2) AS PlannedOnClosed,
       ROUND(SUM(RealizedValue), 2) AS Realized, ROUND(SUM(EstimatedValue) FILTER (RealizedValue IS NULL), 2) AS StillEstimated
FROM value GROUP BY ALL ORDER BY ALL;

-- 6. By Objective. Every billed dollar once, with cost that has no Objective or no Outcome on lines of its own.
--    Value uses one designated claim for each Outcome: the workload's lens, or the CISO for a contained breach.
CREATE OR REPLACE TABLE objective AS SELECT * FROM read_csv('supporting_data/Objective.csv', header=true);
WITH o AS (SELECT * FROM outcome WHERE OutcomeEntryNumber = 1 AND OutcomeId <> 'UNLINKED'),
c AS (SELECT CASE WHEN o.OutcomeId IS NULL THEN '(no Outcome)' ELSE COALESCE(o.ObjectiveId, '(no Objective)') END AS Objective, SUM(AllocatedCost) AS Cost, SUM(AllocatedCost) FILTER (o.OutcomeStatus = 'Pending') AS CostPending
      FROM classified a LEFT JOIN task k USING (WorkloadId, TaskId) LEFT JOIN o ON o.WorkloadId = k.WorkloadId AND o.OutcomeId = k.OutcomeId GROUP BY 1),
lens(WorkloadId, Lens) AS (VALUES ('support_bot', 'CCO'), ('workforce_assistant', 'COO'), ('coding_agent', 'CPO'), ('soc_triage', 'COO'), ('sales_outreach_agent', 'CRO'), ('contract_review', 'General Counsel'), ('checkout_fraud', 'CRO'), ('product_search', 'CRO')),
v AS (SELECT COALESCE(o.ObjectiveId, '(no Objective)') AS Objective, SUM(RealizedValue) FILTER (ValueStatus = 'Booked') AS Booked, SUM(RealizedValue) FILTER (ValueStatus = 'Reported') AS Reported, SUM(EstimatedValue) FILTER (RealizedValue IS NULL) AS StillEstimated
      FROM value v JOIN o USING (WorkloadId, OutcomeId) LEFT JOIN lens USING (WorkloadId) WHERE ValueUnit = 'USD' AND StakeholderRole = CASE WHEN OutcomeType = 'Breach Contained' THEN 'CISO' ELSE Lens END GROUP BY 1)
SELECT Objective, ObjectiveName, ROUND(Cost, 2) AS Cost, ROUND(CostPending, 2) AS CostPending, ROUND(Booked, 2) AS Booked, ROUND(Reported, 2) AS Reported, ROUND(StillEstimated, 2) AS StillEstimated FROM c LEFT JOIN v USING (Objective) LEFT JOIN objective ON objective.ObjectiveId = c.Objective ORDER BY Cost DESC;

-- 7. Chained stages: development tickets started by a contained breach.
SELECT k.WorkloadId, k.TaskId, k.OutcomeId, k.UpstreamOutcomeId, o.WorkloadId AS UpstreamWorkloadId
FROM task k JOIN outcome o ON o.OutcomeId = k.UpstreamOutcomeId AND o.OutcomeEntryNumber = 1;
