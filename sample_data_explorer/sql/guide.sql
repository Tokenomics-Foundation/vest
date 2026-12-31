-- Tables behind the Data Guide dashboards. They explain the five datasets and test them. loader.py runs this after marts.sql.
-- Where a table recalculates something, it starts from the vest schema and not from mart, so it can disagree with the dashboards.

-- Column by column: what it means, how full it is, and what is in it.
CREATE TABLE guide.data_dictionary AS
SELECT p.Dataset, p.Position, p.ColumnName, d.Role, d.Required, d.Meaning, p.DataType, p.FilledRows / p.RowCount AS FilledShare, p.DistinctValues, p.Lowest, p.Highest
FROM guide.profile p LEFT JOIN guide.dictionary d USING (Dataset, ColumnName);

-- The map: what one row is, and what makes it unique.
CREATE TABLE guide.table_map AS
SELECT * FROM (
  SELECT 1 AS Step, 'CostAndUsage' AS Dataset, 'One charge: one service, model, and token type, or one GPU, for one day' AS OneRowIs, 'Provider, account, service, resource, SKU, day' AS UniqueBy, 'What were we billed?' AS Answers,
         COUNT(*) AS RowCount, COUNT(DISTINCT (ServiceProviderName, SubAccountId, ServiceName, ResourceId, SkuPriceId, ChargePeriodStart)) AS UniqueRows FROM vest.CostAndUsage
  UNION ALL SELECT 2, 'Telemetry', 'One task''s use of one model or GPU, for one day', 'Provider, account, service, resource, model, workload, task, day', 'What work used it?',
         COUNT(*), COUNT(DISTINCT (ServiceProviderName, BillingAccountId, SubAccountId, ServiceName, ResourceId, ModelId, WorkloadId, TaskId, TelemetryPeriodStart)) FROM vest.Telemetry
  UNION ALL SELECT 3, 'Task', 'One piece of work with its own pass or fail, or one monthly cohort', 'WorkloadId, TaskId', 'Did the work pass?', COUNT(*), COUNT(DISTINCT (WorkloadId, TaskId)) FROM vest.Task
  UNION ALL SELECT 4, 'Outcome', 'One ledger entry for one business result', 'WorkloadId, OutcomeId, OutcomeEntryNumber', 'Did the result hold up?', COUNT(*), COUNT(DISTINCT (WorkloadId, OutcomeId, OutcomeEntryNumber)) FROM vest.Outcome
  UNION ALL SELECT 5, 'Value', 'One claim about what one outcome is worth, from one point of view', 'ValueClaimId', 'What was it worth?', COUNT(*), COUNT(DISTINCT ValueClaimId) FROM vest.Value);

-- Reserved values in the ID columns.
CREATE TABLE guide.reserved_ids AS
SELECT CASE WHEN WorkloadId = 'UNLINKED' THEN 'WorkloadId = UNLINKED' WHEN TaskId = 'NON_PRODUCTION_OVERHEAD' THEN 'TaskId = NON_PRODUCTION_OVERHEAD' WHEN TaskId = 'UNLINKED' THEN 'TaskId = UNLINKED'
            WHEN OutcomeId = 'UNLINKED' THEN 'OutcomeId = UNLINKED' ELSE 'A real ID in every column' END AS IdPattern,
       CASE WHEN WorkloadId = 'UNLINKED' THEN 'Nobody knows which workload this was' WHEN TaskId = 'NON_PRODUCTION_OVERHEAD' THEN 'Planned testing and evaluation' WHEN TaskId = 'UNLINKED' THEN 'Workload known, task never recorded'
            WHEN OutcomeId = 'UNLINKED' THEN 'Task known, no outcome yet or ever' ELSE 'Fully linked' END AS WhatItMeans,
       COUNT(*) AS TelemetryRows FROM vest.Telemetry GROUP BY ALL;

-- The running example: chat session sess_7005 and the Outcome it led to, two records from each dataset, turned on their side.
CREATE TABLE guide.example_rows AS
WITH c AS (SELECT 'CostAndUsage' AS Dataset, SkuMeter = 'Output Tokens' AS A, * FROM vest.CostAndUsage WHERE ServiceName = 'Claude API' AND SkuId IN ('claude-sonnet-5-5/output', 'claude-sonnet-5-5/cache-read')
             AND ChargePeriodStart = (SELECT MIN(TelemetryPeriodStart) FROM vest.Telemetry WHERE TaskId = 'sess_7005')),
t AS (SELECT 'Telemetry' AS Dataset, contains(ModelId, 'sonnet') AS A, * FROM vest.Telemetry WHERE TaskId = 'sess_7005'),
k AS (SELECT 'Task' AS Dataset, TaskQualityBarMet AS A, * FROM vest.Task WHERE TaskId = 'sess_7005' OR TaskId = (SELECT MIN(TaskId) FROM vest.Task WHERE WorkloadId = 'support_bot' AND NOT TaskQualityBarMet AND TaskId LIKE 'sess%')),
o AS (SELECT 'Outcome' AS Dataset, OutcomeEntryNumber = 1 AS A, * FROM vest.Outcome WHERE OutcomeId = 'support_cost_2026_11'),
v AS (SELECT 'Value' AS Dataset, OriginalValueClaimId IS NULL AS A, * FROM vest.Value WHERE OutcomeId = 'support_cost_2026_11'),
long AS (
  SELECT Dataset, A, ColumnName, Val FROM (UNPIVOT (SELECT Dataset, A, COLUMNS(* EXCLUDE (Dataset, A))::VARCHAR FROM c) ON COLUMNS(* EXCLUDE (Dataset, A)) INTO NAME ColumnName VALUE Val)
  UNION ALL SELECT Dataset, A, ColumnName, Val FROM (UNPIVOT (SELECT Dataset, A, COLUMNS(* EXCLUDE (Dataset, A))::VARCHAR FROM t) ON COLUMNS(* EXCLUDE (Dataset, A)) INTO NAME ColumnName VALUE Val)
  UNION ALL SELECT Dataset, A, ColumnName, Val FROM (UNPIVOT (SELECT Dataset, A, COLUMNS(* EXCLUDE (Dataset, A))::VARCHAR FROM k) ON COLUMNS(* EXCLUDE (Dataset, A)) INTO NAME ColumnName VALUE Val)
  UNION ALL SELECT Dataset, A, ColumnName, Val FROM (UNPIVOT (SELECT Dataset, A, COLUMNS(* EXCLUDE (Dataset, A))::VARCHAR FROM o) ON COLUMNS(* EXCLUDE (Dataset, A)) INTO NAME ColumnName VALUE Val)
  UNION ALL SELECT Dataset, A, ColumnName, Val FROM (UNPIVOT (SELECT Dataset, A, COLUMNS(* EXCLUDE (Dataset, A))::VARCHAR FROM v) ON COLUMNS(* EXCLUDE (Dataset, A)) INTO NAME ColumnName VALUE Val))
SELECT d.Dataset, d.Position, d.ColumnName, REPLACE(MAX(l.Val) FILTER (l.A), ',"', ', "') AS RecordA, REPLACE(MAX(l.Val) FILTER (NOT l.A), ',"', ', "') AS RecordB, d.Meaning
FROM guide.data_dictionary d LEFT JOIN long l ON l.Dataset = d.Dataset AND l.ColumnName = d.ColumnName GROUP BY ALL;

-- 1. Cost and Usage: each charge recalculated, and each price against the published one.
CREATE TABLE guide.charge_check AS
SELECT ChargePeriodStart AS Day, ServiceProviderName, ServiceName, SubAccountId, ResourceId, json_extract_string(SkuPriceDetails, '$.ModelId') AS ModelId, SkuId, SkuMeter, ConsumedQuantity, ConsumedUnit, PricingQuantity, PricingUnit,
       ListUnitPrice, PricingQuantity * ListUnitPrice AS Recalculated, EffectiveCost, EffectiveCost - PricingQuantity * ListUnitPrice AS Difference
FROM vest.CostAndUsage;

CREATE TABLE guide.price_check AS
WITH published(SkuId, PublishedPrice) AS (VALUES       -- Claude: platform.claude.com pricing page. AWS: g6.2xlarge, Linux, on demand, us-east-1. Read December 23, 2026.
 ('claude-opus-5-5/input', 4), ('claude-opus-5-5/cache-write-5m', 5), ('claude-opus-5-5/cache-write-1h', 8), ('claude-opus-5-5/cache-read', 0.20), ('claude-opus-5-5/output', 20),
 ('claude-sonnet-5-5/input', 2), ('claude-sonnet-5-5/cache-write-5m', 2.5), ('claude-sonnet-5-5/cache-write-1h', 4), ('claude-sonnet-5-5/cache-read', 0.10), ('claude-sonnet-5-5/output', 10),
 ('claude-haiku-5-5/input', 0.10), ('claude-haiku-5-5/cache-write-5m', 0.125), ('claude-haiku-5-5/cache-write-1h', 0.20), ('claude-haiku-5-5/cache-read', 0.01), ('claude-haiku-5-5/output', 0.50), ('synthetic-g6-2xlarge', 0.9776))
SELECT c.SkuId, ANY_VALUE(c.SkuMeter) AS SkuMeter, ANY_VALUE(c.PricingUnit) AS PricingUnit, COUNT(*) AS Charges, MIN(c.ListUnitPrice) AS LowestCharged, MAX(c.ListUnitPrice) AS HighestCharged, ANY_VALUE(p.PublishedPrice)::DOUBLE AS PublishedPrice,
       SUM(c.EffectiveCost) AS Cost, COALESCE(MIN(c.ListUnitPrice) = ANY_VALUE(p.PublishedPrice) AND MAX(c.ListUnitPrice) = ANY_VALUE(p.PublishedPrice), FALSE) AS MatchesPublished
FROM vest.CostAndUsage c LEFT JOIN published p USING (SkuId) GROUP BY c.SkuId;

-- 2. Telemetry: the shape of each source, and measured usage beside billed usage.
CREATE TABLE guide.telemetry_shape AS
SELECT WorkloadId, CASE WHEN ActivityUnit = 'GPU-Hours' THEN 'GPU engine' WHEN ActivityUnit = 'Tokens' THEN 'Application log, total only' WHEN InvocationCount IS NULL THEN 'Provider log, no calls' ELSE 'OpenTelemetry spans' END AS Source,
       COUNT(*) AS RowCount, COUNT(DISTINCT TaskId) AS TaskIds, MIN(TelemetryPeriodStart) AS FirstDay, MAX(TelemetryPeriodStart) AS LastDay,
       COUNT(InvocationCount) / COUNT(*) AS HasCalls, COUNT(InputTokenCount) / COUNT(*) AS HasTokens, COUNT(InvocationDurationMs) / COUNT(*) AS HasDuration, COUNT(ActivityQuantity) / COUNT(*) AS HasActivity
FROM vest.Telemetry GROUP BY ALL;

CREATE TABLE guide.token_mix AS
SELECT WorkloadId, ModelId, TelemetryPeriodStart AS Day, TaskId, UNNEST(['1 Cache read', '2 Cache write', '3 Uncached input', '4 Output']) AS TokenType,
       UNNEST([CacheReadTokenCount, CacheWriteTokenCount, InputTokenCount - CacheReadTokenCount - CacheWriteTokenCount, OutputTokenCount]) AS Tokens
FROM vest.Telemetry WHERE InputTokenCount IS NOT NULL;

CREATE TABLE guide.billed_vs_measured AS
WITH b AS (SELECT ServiceName || ', ' || COALESCE(ResourceId, json_extract_string(SkuPriceDetails, '$.ModelId')) AS PoolName, ChargePeriodStart AS Day, ANY_VALUE(ConsumedUnit) AS Unit, SUM(ConsumedQuantity) AS Billed FROM vest.CostAndUsage GROUP BY ALL),
t AS (SELECT ServiceName || ', ' || COALESCE(ResourceId, ModelId) AS PoolName, TelemetryPeriodStart AS Day,
             SUM(CASE WHEN ActivityUnit = 'GPU-Hours' THEN ActivityQuantity ELSE COALESCE(InputTokenCount, 0) + COALESCE(OutputTokenCount, 0) + COALESCE(ActivityQuantity, 0) END) AS Measured FROM vest.Telemetry GROUP BY ALL)
SELECT PoolName, Day, Unit, Billed, Measured, Billed - Measured AS Gap, (Billed - Measured) / Billed AS GapShare FROM b FULL JOIN t USING (PoolName, Day);

-- 3. Allocation, one telemetry row at a time. Weights are rebuilt from tokens and the prices on the bill.
CREATE TABLE guide.weight_walk AS
WITH p AS (
  SELECT ServiceName, json_extract_string(SkuPriceDetails, '$.ModelId') AS ModelId, MAX(ListUnitPrice) FILTER (SkuMeter = 'Uncached Input Tokens') AS PIn, MAX(ListUnitPrice) FILTER (contains(SkuMeter, 'Cache Write')) AS PWrite,
         MAX(ListUnitPrice) FILTER (contains(SkuMeter, 'Cache Read')) AS PRead, MAX(ListUnitPrice) FILTER (SkuMeter = 'Output Tokens') AS POut FROM vest.CostAndUsage WHERE ResourceId IS NULL GROUP BY ALL),
r AS (
  SELECT t.*, t.ServiceName || ', ' || COALESCE(t.ResourceId, t.ModelId) AS WalkPool, p.PIn, p.PWrite, p.PRead, p.POut, t.InputTokenCount - t.CacheReadTokenCount - t.CacheWriteTokenCount AS Uncached,
         CASE WHEN t.ActivityUnit = 'GPU-Hours' THEN t.ActivityQuantity WHEN t.ActivityUnit = 'Tokens' THEN t.ActivityQuantity * (0.8 + 0.2 * p.POut / p.PIn)
              ELSE t.InputTokenCount - t.CacheReadTokenCount - t.CacheWriteTokenCount + t.CacheWriteTokenCount * COALESCE(p.PWrite / p.PIn, 0) + t.CacheReadTokenCount * COALESCE(p.PRead / p.PIn, 0) + t.OutputTokenCount * p.POut / p.PIn END AS RebuiltWeight
  FROM vest.Telemetry t LEFT JOIN p ON p.ServiceName = t.ServiceName AND p.ModelId = t.ModelId AND t.ResourceId IS NULL),
c AS (SELECT ServiceName || ', ' || COALESCE(ResourceId, json_extract_string(SkuPriceDetails, '$.ModelId')) AS WalkPool, ChargePeriodStart AS Day, SUM(EffectiveCost) AS PoolCost FROM vest.CostAndUsage GROUP BY ALL)
SELECT r.WalkPool, strftime(r.TelemetryPeriodStart, '%Y-%m-%d') AS WalkDay, r.TelemetryPeriodStart AS Day, r.WorkloadId, r.TaskId, r.Uncached, r.CacheWriteTokenCount AS CacheWrite, r.CacheReadTokenCount AS CacheRead, r.OutputTokenCount AS Output, r.ActivityQuantity,
       r.RebuiltWeight, r.ActivityWeight, r.ActivityWeight / SUM(r.ActivityWeight) OVER w AS ShareOfPool, c.PoolCost, c.PoolCost * r.ActivityWeight / SUM(r.ActivityWeight) OVER w AS AllocatedCost,
       CASE WHEN r.PIn IS NOT NULL THEN r.RebuiltWeight * r.PIn / 1e6 END AS PricedDirectly
FROM r LEFT JOIN c ON c.WalkPool = r.WalkPool AND c.Day = r.TelemetryPeriodStart WINDOW w AS (PARTITION BY r.WalkPool, r.TelemetryPeriodStart);

CREATE TABLE guide.pool_summary AS
WITH d AS (SELECT WalkPool AS PoolName, Day, ANY_VALUE(PoolCost) AS Billed, SUM(AllocatedCost) AS Allocated, SUM(PricedDirectly) AS PricedDirectly, COUNT(DISTINCT WorkloadId) AS Workloads FROM guide.weight_walk GROUP BY ALL)
SELECT PoolName, COUNT(*) AS Days, MAX(Workloads) AS MostWorkloadsInADay, SUM(Billed) AS Billed, SUM(Allocated) AS Allocated, SUM(Billed) - SUM(Allocated) AS Difference, SUM(PricedDirectly) AS PricedDirectly, SUM(Billed) / SUM(PricedDirectly) - 1 AS BilledAbovePriced FROM d GROUP BY ALL;

-- 4 to 6. Task, Outcome, and Value with the arithmetic beside the recorded result.
-- What each unit measures decides its net formula. Add a row here for any new unit in your own data.
CREATE TABLE guide.unit_rule AS SELECT * FROM (VALUES
 ('Minutes', 'Reduce'), ('Hours', 'Reduce'), ('Assessments', 'Count'), ('Listings', 'Count'), ('Queries', 'Count'), ('Agent Contacts', 'Reduce'), ('Downtime Hours', 'Reduce'), ('Breaches', 'Count'), ('Opportunities', 'Count'), ('Orders', 'Count'), ('UNLINKED', 'Count')) t(Unit, Measures);

CREATE TABLE guide.task_check AS
SELECT WorkloadId, TaskId, TaskType, CASE WHEN TaskId = 'UNLINKED' THEN 'UNLINKED row' WHEN AttemptedTaskCount > 1 THEN 'Cohort' WHEN EXISTS (SELECT 1 FROM vest.Task c WHERE c.WorkloadId = k.WorkloadId AND c.ParentTaskId = k.TaskId) THEN 'Parent task' WHEN ParentTaskId IS NOT NULL THEN 'Child task' ELSE 'Single task' END AS RowKind,
       CASE WHEN TaskId = 'UNLINKED' THEN 'UNLINKED row' WHEN TaskQualityBarMet THEN 'Qualified' ELSE 'Failed' END AS TaskResult, COALESCE(TaskJudgedByRole, 'No single judge') AS JudgedBy, TaskPeriodStart, date_diff('second', TaskPeriodStart, TaskPeriodEnd) / 60.0 AS ElapsedMinutes,
       TaskUnit, Measures, BaselineTaskQuantity AS Baseline, ObservedTaskQuantity AS Observed, TaskFrictionQuantity AS Friction, TaskReworkPenaltyQuantity AS Rework,
       ROUND(CASE Measures WHEN 'Reduce' THEN BaselineTaskQuantity - ObservedTaskQuantity WHEN 'Count' THEN ObservedTaskQuantity END - TaskFrictionQuantity - TaskReworkPenaltyQuantity, 2) AS Recalculated, NetTaskQuantity AS Net, CAST(json_extract_string(TaskMetrics, '$.TurnCount') AS INTEGER) AS TurnCount
FROM vest.Task k LEFT JOIN guide.unit_rule ON Unit = TaskUnit;

CREATE TABLE guide.outcome_check AS
SELECT WorkloadId, OutcomeId, OutcomeEntryNumber, OutcomeType, CASE WHEN OutcomeId = 'UNLINKED' THEN 'UNLINKED row' WHEN OutcomeEntryNumber > 1 THEN 'Amendment' WHEN AttemptedOutcomeCount > 1 THEN 'Cohort' ELSE 'Single outcome' END AS RowKind,
       OutcomeStatus, OutcomeQualityBarMet, OutcomeStatus || CASE WHEN OutcomeQualityBarMet THEN ', bar met' ELSE ', bar not met' END AS StatusAndGate, OutcomePeriodEnd, OutcomeConfirmationDueDateTime, OutcomeConfirmedDateTime, date_diff('hour', OutcomePeriodEnd, OutcomeConfirmedDateTime) / 24.0 AS DaysToConfirm, OutcomeConfirmedByRole,
       OutcomeUnit, Measures, BaselineOutcomeQuantity AS Baseline, ObservedOutcomeQuantity AS Observed, OutcomeFrictionQuantity AS Friction, OutcomeReworkPenaltyQuantity AS Rework,
       ROUND(CASE Measures WHEN 'Reduce' THEN BaselineOutcomeQuantity - ObservedOutcomeQuantity WHEN 'Count' THEN ObservedOutcomeQuantity END - OutcomeFrictionQuantity - OutcomeReworkPenaltyQuantity, 2) AS Recalculated, NetOutcomeQuantity AS Net, QualifiedOutcomeCount, OutcomeEntryNotes
FROM vest.Outcome LEFT JOIN guide.unit_rule ON Unit = OutcomeUnit;

CREATE TABLE guide.value_check AS
WITH e AS (
  SELECT v.ValueClaimId, SUM(o.NetOutcomeQuantity) FILTER (o.OutcomeUpdatedDateTime <= v.ValueOutcomeCutoffDateTime) AS NetAtCutoff, SUM(o.NetOutcomeQuantity) FILTER (o.OutcomeEntryNumber > 1) AS NetAmended, SUM(o.NetOutcomeQuantity) AS NetNow
  FROM vest.Value v JOIN vest.Outcome o USING (WorkloadId, OutcomeId) GROUP BY ALL),
k AS (SELECT WorkloadId, OutcomeId, SUM(TaskFrictionQuantity) FILTER (TaskQualityBarMet) AS Friction FROM vest.Task GROUP BY ALL),
x AS (
  SELECT v.*, CASE WHEN v.OriginalValueClaimId IS NULL THEN CASE WHEN v.RealizedValue IS NULL THEN 'Original, still open' ELSE 'Original, confirmed' END WHEN e.NetAmended IS NOT NULL THEN 'Adjusts for an amended outcome'
              ELSE 'Adjusts for review minutes' END AS ClaimKind, e.NetAtCutoff, e.NetAmended, e.NetNow, k.Friction
  FROM vest.Value v LEFT JOIN e USING (ValueClaimId) LEFT JOIN k USING (WorkloadId, OutcomeId))
SELECT WorkloadId, OutcomeId, ValueClaimId, OriginalValueClaimId, COALESCE(OriginalValueClaimId, ValueClaimId) AS ClaimGroup, COUNT(*) OVER (PARTITION BY COALESCE(OriginalValueClaimId, ValueClaimId)) > 1 AS HasAdjustment, ClaimKind, StakeholderRole, ValueCategory, ValueUnit, ValueStatus, CASE WHEN RealizedValue IS NULL THEN 'Estimated' ELSE ValueStatus END AS ValueState, ValueReportedById, ValueAttestedById, ValueAttestedByRole,
       CASE ClaimKind WHEN 'Original, confirmed' THEN NetAtCutoff WHEN 'Original, still open' THEN NetNow WHEN 'Adjusts for an amended outcome' THEN NetAmended ELSE -Friction END AS Quantity, ConversionMultiplier,
       ROUND(Quantity * ConversionMultiplier, 2) AS Recalculated, COALESCE(RealizedValue, EstimatedValue) AS Recorded, PlannedValue, EstimatedValue, RealizedValue
FROM x;

-- Joins: how many rows find their partner, and why the rest do not.
CREATE TABLE guide.join_coverage AS
SELECT * FROM (
  SELECT 1 AS Step, 'Cost and Usage to Telemetry' AS JoinName, 'Provider, account, service, model or resource, day' AS JoinedOn, COUNT(*) AS RowsTested, COUNT(*) FILTER (Measured IS NULL) AS NoPartner, 'None expected. A miss is billed usage nobody measured.' AS WhyNoPartner FROM guide.billed_vs_measured WHERE Billed IS NOT NULL
  UNION ALL SELECT 2, 'Telemetry to Cost and Usage', 'The same, the other way', COUNT(*), COUNT(*) FILTER (PoolCost IS NULL), 'None expected. A miss is usage with no bill.' FROM guide.weight_walk
  UNION ALL SELECT 3, 'Telemetry to Task', 'WorkloadId, TaskId', COUNT(*), COUNT(*) FILTER (k.TaskId IS NULL), 'Running tasks, planned overhead, and the unknown workload have no Task row.' FROM vest.Telemetry t LEFT JOIN vest.Task k USING (WorkloadId, TaskId)
  UNION ALL SELECT 4, 'Task to Outcome', 'WorkloadId, OutcomeId', COUNT(*), COUNT(*) FILTER (o.OutcomeId IS NULL), 'None expected. Tasks without a result point to the UNLINKED outcome.' FROM vest.Task k LEFT JOIN (SELECT DISTINCT WorkloadId, OutcomeId FROM vest.Outcome) o USING (WorkloadId, OutcomeId)
  UNION ALL SELECT 5, 'Outcome to Value', 'WorkloadId, OutcomeId', COUNT(*), COUNT(*) FILTER (v.OutcomeId IS NULL), 'UNLINKED outcomes, and the catalog result nobody valued.' FROM (SELECT DISTINCT WorkloadId, OutcomeId FROM vest.Outcome) o LEFT JOIN (SELECT DISTINCT WorkloadId, OutcomeId FROM vest.Value) v USING (WorkloadId, OutcomeId)
  UNION ALL SELECT 6, 'Value to Outcome', 'WorkloadId, OutcomeId', COUNT(*), COUNT(*) FILTER (o.OutcomeId IS NULL), 'None expected. A miss is value with no result behind it.' FROM vest.Value v LEFT JOIN (SELECT DISTINCT WorkloadId, OutcomeId FROM vest.Outcome) o USING (WorkloadId, OutcomeId)
  UNION ALL SELECT 7, 'Child Task to parent Task', 'WorkloadId, ParentTaskId', COUNT(*), COUNT(*) FILTER (p.TaskId IS NULL), 'None expected.' FROM vest.Task k LEFT JOIN vest.Task p ON p.WorkloadId = k.WorkloadId AND p.TaskId = k.ParentTaskId WHERE k.ParentTaskId IS NOT NULL
  UNION ALL SELECT 8, 'Task to the outcome that started it', 'UpstreamOutcomeId', COUNT(*), COUNT(*) FILTER (o.OutcomeId IS NULL), 'None expected.' FROM vest.Task k LEFT JOIN (SELECT DISTINCT OutcomeId FROM vest.Outcome) o ON o.OutcomeId = k.UpstreamOutcomeId WHERE k.UpstreamOutcomeId IS NOT NULL);

-- 7. Every rule tested, one row per rule. A correct dataset shows zero failures throughout.
CREATE TABLE guide.checks AS
WITH snap AS (SELECT MAX(TelemetryPeriodEnd) AS T FROM vest.Telemetry), kids AS (SELECT v.*, o.ValueClaimId AS OrigId, o.StakeholderRole AS ORole, o.ValueCategory AS OCat, o.ValueUnit AS OUnit, o.OutcomeId AS OOut FROM vest.Value v LEFT JOIN vest.Value o ON o.ValueClaimId = v.OriginalValueClaimId WHERE v.OriginalValueClaimId IS NOT NULL),
list AS (
  SELECT 'All tables' AS Dataset, 'Every row is unique by its key' AS CheckName, 'Rows minus distinct keys, table by table' AS HowTested, SUM(RowCount) AS RowsTested, SUM(RowCount - UniqueRows) AS Failures, MIN(Dataset) FILTER (RowCount <> UniqueRows) AS Example FROM guide.table_map
  UNION ALL SELECT 'All tables', 'Required columns are always filled', 'Columns the schema marks NOT NULL', COUNT(*), COUNT(*) FILTER (FilledShare < 1), MIN(Dataset || '.' || ColumnName) FILTER (FilledShare < 1) FROM guide.data_dictionary WHERE Required = 'Yes'
  UNION ALL SELECT 'All tables', 'Every column is documented', 'Columns found in the files, against the dictionary', COUNT(*), COUNT(*) FILTER (Meaning IS NULL), MIN(Dataset || '.' || ColumnName) FILTER (Meaning IS NULL) FROM guide.data_dictionary
  UNION ALL SELECT 'CostAndUsage', 'Quantity times price equals cost', 'PricingQuantity x ListUnitPrice, to a millionth of a dollar', COUNT(*), COUNT(*) FILTER (ABS(Difference) > 1e-6), MIN(SkuId) FILTER (ABS(Difference) > 1e-6) FROM guide.charge_check
  UNION ALL SELECT 'CostAndUsage', 'Prices match the published list', 'Each SKU against the provider''s price page', COUNT(*), COUNT(*) FILTER (NOT MatchesPublished), MIN(SkuId) FILTER (NOT MatchesPublished) FROM guide.price_check
  UNION ALL SELECT 'CostAndUsage', 'All four costs agree', 'No discounts here, so list, contracted, billed, and effective are equal', COUNT(*), COUNT(*) FILTER (ListCost <> EffectiveCost OR BilledCost <> EffectiveCost OR ContractedCost <> EffectiveCost), MIN(SkuId) FILTER (ListCost <> EffectiveCost OR BilledCost <> EffectiveCost OR ContractedCost <> EffectiveCost) FROM vest.CostAndUsage
  UNION ALL SELECT 'CostAndUsage', 'Each charge covers one day', 'ChargePeriodEnd is one day after ChargePeriodStart', COUNT(*), COUNT(*) FILTER (ChargePeriodEnd <> ChargePeriodStart + INTERVAL 1 DAY), MIN(SkuId) FILTER (ChargePeriodEnd <> ChargePeriodStart + INTERVAL 1 DAY) FROM vest.CostAndUsage
  UNION ALL SELECT 'CostAndUsage', 'Each GPU is billed 24 hours a day', 'ConsumedQuantity on resource charges', COUNT(*), COUNT(*) FILTER (ConsumedQuantity <> 24), MIN(ResourceId) FILTER (ConsumedQuantity <> 24) FROM vest.CostAndUsage WHERE ResourceId IS NOT NULL
  UNION ALL SELECT 'Telemetry', 'Every billed pool and day was measured, and the reverse', 'Full join of the bill to telemetry', COUNT(*), COUNT(*) FILTER (Billed IS NULL OR Measured IS NULL), MIN(PoolName) FILTER (Billed IS NULL OR Measured IS NULL) FROM guide.billed_vs_measured
  UNION ALL SELECT 'Telemetry', 'Measured tokens never exceed billed tokens', 'Billed minus measured, by pool and day', COUNT(*), COUNT(*) FILTER (Gap < 0), MIN(PoolName) FILTER (Gap < 0) FROM guide.billed_vs_measured
  UNION ALL SELECT 'Telemetry', 'No more than 1.5 percent of tokens went unmeasured', 'The same gap, as a share of billed tokens', COUNT(*), COUNT(*) FILTER (GapShare > 0.015), MIN(PoolName) FILTER (GapShare > 0.015) FROM guide.billed_vs_measured WHERE Unit = 'Tokens'
  UNION ALL SELECT 'Telemetry', 'Cache tokens fit inside input tokens', 'Cache reads plus writes, against InputTokenCount', COUNT(*), COUNT(*) FILTER (CacheReadTokenCount + CacheWriteTokenCount > InputTokenCount), MIN(TaskId) FILTER (CacheReadTokenCount + CacheWriteTokenCount > InputTokenCount) FROM vest.Telemetry
  UNION ALL SELECT 'Telemetry', 'A quantity always has a unit', 'ActivityQuantity and ActivityUnit are both set or both empty', COUNT(*), COUNT(*) FILTER ((ActivityQuantity IS NULL) <> (ActivityUnit IS NULL)), MIN(TaskId) FILTER ((ActivityQuantity IS NULL) <> (ActivityUnit IS NULL)) FROM vest.Telemetry
  UNION ALL SELECT 'Telemetry', 'Telemetry and Task agree on the outcome', 'OutcomeId on both sides of the join', COUNT(*), COUNT(*) FILTER (t.OutcomeId <> k.OutcomeId), MIN(t.TaskId) FILTER (t.OutcomeId <> k.OutcomeId) FROM vest.Telemetry t JOIN vest.Task k USING (WorkloadId, TaskId)
  UNION ALL SELECT 'Telemetry', 'Usage falls on days the task was open', 'TelemetryPeriodStart against the task''s start and end days', COUNT(*), COUNT(*) FILTER (t.TelemetryPeriodStart < date_trunc('day', k.TaskPeriodStart) OR t.TelemetryPeriodStart > k.TaskPeriodEnd), MIN(t.TaskId) FILTER (t.TelemetryPeriodStart < date_trunc('day', k.TaskPeriodStart) OR t.TelemetryPeriodStart > k.TaskPeriodEnd) FROM vest.Telemetry t JOIN vest.Task k USING (WorkloadId, TaskId)
  UNION ALL SELECT 'Allocation', 'ActivityWeight can be rebuilt from tokens and prices', 'Within one part in ten thousand', COUNT(*), COUNT(*) FILTER (ABS(RebuiltWeight - ActivityWeight) > 0.0001 * ActivityWeight OR RebuiltWeight IS NULL), MIN(TaskId) FILTER (ABS(RebuiltWeight - ActivityWeight) > 0.0001 * ActivityWeight OR RebuiltWeight IS NULL) FROM guide.weight_walk
  UNION ALL SELECT 'Allocation', 'Every pool is shared out in full', 'Billed minus allocated, by pool', COUNT(*), COUNT(*) FILTER (ABS(Difference) > 0.0001), MIN(PoolName) FILTER (ABS(Difference) > 0.0001) FROM guide.pool_summary
  UNION ALL SELECT 'Allocation', 'Pricing tokens directly gives nearly the same cost', 'Tokens x list price, within 1.5 percent of the bill', COUNT(*), COUNT(*) FILTER (ABS(BilledAbovePriced) > 0.015), MIN(PoolName) FILTER (ABS(BilledAbovePriced) > 0.015) FROM guide.pool_summary WHERE PricedDirectly IS NOT NULL
  UNION ALL SELECT 'Task', 'Net quantity follows the formula', 'By what the unit measures. Time with no baseline has no net', COUNT(*), COUNT(*) FILTER (Measures IS NULL OR (Recalculated IS NULL) <> (Net IS NULL) OR ABS(Recalculated - Net) > 0.011), MIN(TaskId) FILTER (Measures IS NULL OR (Recalculated IS NULL) <> (Net IS NULL) OR ABS(Recalculated - Net) > 0.011) FROM guide.task_check
  UNION ALL SELECT 'Task', 'Counts carry no baseline', 'BaselineTaskQuantity on units that count results', COUNT(*), COUNT(*) FILTER (Baseline IS NOT NULL), MIN(TaskId) FILTER (Baseline IS NOT NULL) FROM guide.task_check WHERE Measures = 'Count' AND TaskId <> 'UNLINKED'
  UNION ALL SELECT 'Task', 'A parent and its children never both carry a baseline', 'BaselineTaskQuantity on tasks joined by ParentTaskId', COUNT(*), COUNT(*) FILTER (c.BaselineTaskQuantity > 0 AND p.BaselineTaskQuantity > 0), MIN(c.TaskId) FILTER (c.BaselineTaskQuantity > 0 AND p.BaselineTaskQuantity > 0) FROM vest.Task c JOIN vest.Task p ON p.WorkloadId = c.WorkloadId AND p.TaskId = c.ParentTaskId
  UNION ALL SELECT 'Task', 'UNLINKED rows use UNLINKED for type and unit', 'The Task and Outcome rows for unlinked work', COUNT(*), COUNT(*) FILTER (T <> 'UNLINKED' OR U <> 'UNLINKED'), MIN(W) FILTER (T <> 'UNLINKED' OR U <> 'UNLINKED') FROM (SELECT WorkloadId AS W, TaskType AS T, TaskUnit AS U FROM vest.Task WHERE TaskId = 'UNLINKED' UNION ALL SELECT WorkloadId, OutcomeType, OutcomeUnit FROM vest.Outcome WHERE OutcomeId = 'UNLINKED')
  UNION ALL SELECT 'Task', 'A retried support ticket credits one baseline', 'Sessions with a baseline above zero, per ticket', COUNT(*), COUNT(*) FILTER (Credited > 1), MIN(Ticket) FILTER (Credited > 1) FROM (SELECT ParentTaskId AS Ticket, COUNT(*) FILTER (BaselineTaskQuantity > 0) AS Credited FROM vest.Task WHERE WorkloadId = 'support_bot' AND ParentTaskId IS NOT NULL GROUP BY 1)
  UNION ALL SELECT 'Task', 'Every task used something', 'Tasks with telemetry. Parents that only group others are left out', COUNT(*), COUNT(*) FILTER (t.TaskId IS NULL), MIN(k.TaskId) FILTER (t.TaskId IS NULL) FROM vest.Task k LEFT JOIN (SELECT DISTINCT WorkloadId, TaskId FROM vest.Telemetry) t USING (WorkloadId, TaskId)
             WHERE t.TaskId IS NOT NULL OR NOT EXISTS (SELECT 1 FROM vest.Task c WHERE c.WorkloadId = k.WorkloadId AND c.ParentTaskId = k.TaskId)
  UNION ALL SELECT 'Task', 'Every OutcomeId exists', 'Task to Outcome', RowsTested, NoPartner, NULL FROM guide.join_coverage WHERE Step = 4
  UNION ALL SELECT 'Task', 'Every parent task exists', 'ParentTaskId in the same workload', RowsTested, NoPartner, NULL FROM guide.join_coverage WHERE Step = 7
  UNION ALL SELECT 'Task', 'Start, end, reported, and updated are in order', 'And nothing was reported after the snapshot', COUNT(*), COUNT(*) FILTER (NOT (TaskPeriodStart < TaskPeriodEnd AND TaskReportedDateTime <= TaskUpdatedDateTime AND TaskUpdatedDateTime <= T)), MIN(TaskId) FILTER (NOT (TaskPeriodStart < TaskPeriodEnd AND TaskReportedDateTime <= TaskUpdatedDateTime AND TaskUpdatedDateTime <= T)) FROM vest.Task, snap
  UNION ALL SELECT 'Task', 'A policy breach always fails the gate', 'x_PolicyBreach in TaskMetrics', COUNT(*), COUNT(*) FILTER (TaskQualityBarMet), MIN(TaskId) FILTER (TaskQualityBarMet) FROM mart.task_detail WHERE PolicyBreach
  UNION ALL SELECT 'Task', 'UNLINKED rows hold no work', 'Counts and quantities are zero, gate not met', COUNT(*), COUNT(*) FILTER (TaskQualityBarMet OR AttemptedTaskCount + QualifiedTaskCount + ABS(NetTaskQuantity) > 0), MIN(WorkloadId) FILTER (TaskQualityBarMet OR AttemptedTaskCount + QualifiedTaskCount + ABS(NetTaskQuantity) > 0) FROM vest.Task WHERE TaskId = 'UNLINKED'
  UNION ALL SELECT 'Outcome', 'Net quantity follows the formula', 'The same rule, entry by entry', COUNT(*), COUNT(*) FILTER (Recalculated IS NULL OR Net IS NULL OR ABS(Recalculated - Net) > 0.011), MIN(OutcomeId) FILTER (Recalculated IS NULL OR Net IS NULL OR ABS(Recalculated - Net) > 0.011) FROM guide.outcome_check
  UNION ALL SELECT 'Outcome', 'Something to reduce has a baseline, and counts do not', 'BaselineOutcomeQuantity against what the unit measures', COUNT(*), COUNT(*) FILTER ((Measures = 'Reduce') <> (Baseline IS NOT NULL)), MIN(OutcomeId) FILTER ((Measures = 'Reduce') <> (Baseline IS NOT NULL)) FROM guide.outcome_check WHERE OutcomeId <> 'UNLINKED'
  UNION ALL SELECT 'Outcome', 'Each OutcomeId belongs to one workload', 'Workloads per OutcomeId, UNLINKED left out', COUNT(*), COUNT(*) FILTER (W > 1), MIN(OutcomeId) FILTER (W > 1) FROM (SELECT OutcomeId, COUNT(DISTINCT WorkloadId) AS W FROM vest.Outcome WHERE OutcomeId <> 'UNLINKED' GROUP BY 1)
  UNION ALL SELECT 'Outcome', 'Confirmed entries are signed, Pending ones are not', 'OutcomeStatus against who confirmed it and when', COUNT(*), COUNT(*) FILTER ((OutcomeStatus = 'Confirmed') <> (OutcomeConfirmedDateTime IS NOT NULL) OR (OutcomeStatus = 'Confirmed') <> (OutcomeConfirmedById IS NOT NULL)), MIN(OutcomeId) FILTER ((OutcomeStatus = 'Confirmed') <> (OutcomeConfirmedDateTime IS NOT NULL) OR (OutcomeStatus = 'Confirmed') <> (OutcomeConfirmedById IS NOT NULL)) FROM vest.Outcome
  UNION ALL SELECT 'Outcome', 'Nothing is confirmed before its window closes', 'OutcomeConfirmedDateTime against OutcomeConfirmationDueDateTime', COUNT(*), COUNT(*) FILTER (OutcomeConfirmedDateTime < OutcomeConfirmationDueDateTime), MIN(OutcomeId) FILTER (OutcomeConfirmedDateTime < OutcomeConfirmationDueDateTime) FROM guide.outcome_check WHERE OutcomeStatus = 'Confirmed' AND RowKind <> 'Amendment'
  UNION ALL SELECT 'Outcome', 'Every pending Outcome has a due date', 'OutcomeConfirmationDueDateTime. Amendments and UNLINKED rows have none', COUNT(*), COUNT(*) FILTER (OutcomeConfirmationDueDateTime IS NULL), MIN(OutcomeId) FILTER (OutcomeConfirmationDueDateTime IS NULL) FROM guide.outcome_check WHERE OutcomeStatus = 'Pending' AND RowKind NOT IN ('Amendment', 'UNLINKED row')
  UNION ALL SELECT 'Outcome', 'Every ObjectiveId exists in the Objective list', 'And is the same on every entry', COUNT(*), COUNT(*) FILTER (g.ObjectiveId IS NULL OR o.Ids > 1), MIN(o.OutcomeId) FILTER (g.ObjectiveId IS NULL OR o.Ids > 1) FROM (SELECT OutcomeId, ANY_VALUE(ObjectiveId) AS ObjectiveId, COUNT(DISTINCT COALESCE(ObjectiveId, '')) AS Ids FROM vest.Outcome GROUP BY 1 HAVING ANY_VALUE(ObjectiveId) IS NOT NULL) o LEFT JOIN ref.Objective g USING (ObjectiveId)
  UNION ALL SELECT 'Outcome', 'Planned results are recorded before the work starts', 'First entries, contained breaches left out', COUNT(*), COUNT(*) FILTER (OutcomeReportedDateTime >= OutcomePeriodStart), MIN(OutcomeId) FILTER (OutcomeReportedDateTime >= OutcomePeriodStart) FROM vest.Outcome WHERE OutcomeEntryNumber = 1 AND OutcomeId <> 'UNLINKED' AND OutcomeType <> 'Breach Contained'
  UNION ALL SELECT 'Outcome', 'No agent confirms an outcome', 'OutcomeConfirmedByRole', COUNT(*), COUNT(*) FILTER (OutcomeConfirmedByRole = 'Agent'), MIN(OutcomeId) FILTER (OutcomeConfirmedByRole = 'Agent') FROM vest.Outcome WHERE OutcomeStatus = 'Confirmed'
  UNION ALL SELECT 'Outcome', 'Amendments follow a confirmed first entry', 'Entry numbers run 1, 2, and so on', COUNT(*), COUNT(*) FILTER (Prior IS NULL OR Prior <> 'Confirmed'), MIN(OutcomeId) FILTER (Prior IS NULL OR Prior <> 'Confirmed') FROM (SELECT *, LAG(OutcomeStatus) OVER (PARTITION BY WorkloadId, OutcomeId ORDER BY OutcomeEntryNumber) AS Prior FROM vest.Outcome) WHERE OutcomeEntryNumber > 1
  UNION ALL SELECT 'Outcome', 'Every outcome has a task behind it', 'Outcome back to Task', COUNT(*), COUNT(*) FILTER (k.OutcomeId IS NULL), MIN(o.OutcomeId) FILTER (k.OutcomeId IS NULL) FROM (SELECT DISTINCT WorkloadId, OutcomeId FROM vest.Outcome) o LEFT JOIN (SELECT DISTINCT WorkloadId, OutcomeId FROM vest.Task) k USING (WorkloadId, OutcomeId)
  UNION ALL SELECT 'Value', 'Recorded value follows the formula', 'Quantity x ConversionMultiplier, to the cent', COUNT(*), COUNT(*) FILTER (Recorded IS NULL OR ABS(Recalculated - Recorded) > 0.011), MIN(ValueClaimId) FILTER (Recorded IS NULL OR ABS(Recalculated - Recorded) > 0.011) FROM guide.value_check
  UNION ALL SELECT 'Value', 'Every claim points to an outcome', 'Value to Outcome', RowsTested, NoPartner, NULL FROM guide.join_coverage WHERE Step = 6
  UNION ALL SELECT 'Value', 'Only confirmed outcomes have realized value', 'RealizedValue against the first entry''s status', COUNT(*), COUNT(*) FILTER ((o.OutcomeStatus = 'Confirmed') <> (v.RealizedValue IS NOT NULL)), MIN(v.ValueClaimId) FILTER ((o.OutcomeStatus = 'Confirmed') <> (v.RealizedValue IS NOT NULL)) FROM vest.Value v JOIN vest.Outcome o ON o.WorkloadId = v.WorkloadId AND o.OutcomeId = v.OutcomeId AND o.OutcomeEntryNumber = 1
  UNION ALL SELECT 'Value', 'Booked claims are complete', 'Attestor, date, cutoff, destination, and evidence', COUNT(*), COUNT(*) FILTER (ValueReportedById IS NULL OR ValueAttestedById IS NULL OR ValueAttestedByRole IS NULL OR ValueAttestedDateTime IS NULL OR ValueOutcomeCutoffDateTime IS NULL OR ValueBookedDestination IS NULL OR EvidenceId IS NULL),
         MIN(ValueClaimId) FILTER (ValueReportedById IS NULL OR ValueAttestedById IS NULL OR ValueAttestedByRole IS NULL OR ValueAttestedDateTime IS NULL OR ValueOutcomeCutoffDateTime IS NULL OR ValueBookedDestination IS NULL OR EvidenceId IS NULL) FROM vest.Value WHERE ValueStatus = 'Booked'
  UNION ALL SELECT 'Value', 'Nobody attests their own claim', 'Different person, and different role', COUNT(*), COUNT(*) FILTER (ValueAttestedById = ValueReportedById OR ValueAttestedByRole = StakeholderRole), MIN(ValueClaimId) FILTER (ValueAttestedById = ValueReportedById OR ValueAttestedByRole = StakeholderRole) FROM vest.Value WHERE ValueAttestedById IS NOT NULL
  UNION ALL SELECT 'Value', 'Every adjustment names an original claim', 'The named claim exists, and is not itself an adjustment', COUNT(*), COUNT(*) FILTER (o.ValueClaimId IS NULL OR o.OriginalValueClaimId IS NOT NULL), MIN(v.ValueClaimId) FILTER (o.ValueClaimId IS NULL OR o.OriginalValueClaimId IS NOT NULL) FROM vest.Value v LEFT JOIN vest.Value o ON o.ValueClaimId = v.OriginalValueClaimId WHERE v.OriginalValueClaimId IS NOT NULL
  UNION ALL SELECT 'Value', 'Adjustments match the claim they adjust', 'Same outcome, role, category, and unit', COUNT(*), COUNT(*) FILTER (OrigId IS NULL OR ORole <> StakeholderRole OR OCat <> ValueCategory OR OUnit <> ValueUnit OR OOut <> OutcomeId), MIN(ValueClaimId) FILTER (OrigId IS NULL OR ORole <> StakeholderRole OR OCat <> ValueCategory OR OUnit <> ValueUnit OR OOut <> OutcomeId) FROM kids)
SELECT ROW_NUMBER() OVER () AS CheckNumber, Dataset, CheckName, HowTested, RowsTested::BIGINT AS RowsTested, Failures::BIGINT AS Failures, CASE WHEN Failures = 0 THEN 'Pass' ELSE 'Fail' END AS CheckResult, Example FROM list;

-- 8. The numbers on the workload dashboards, worked out a second time straight from the five datasets. Built another way: record by record, without the summary.
CREATE TABLE guide.tie_out AS
WITH first_entry AS (SELECT WorkloadId, OutcomeId, OutcomeStatus FROM vest.Outcome WHERE OutcomeEntryNumber = 1 AND OutcomeId <> 'UNLINKED'),
gpu AS (SELECT c.ResourceId, c.ChargePeriodStart AS Day, SUM(c.EffectiveCost) AS Cost, SUM(c.ConsumedQuantity) AS Billed, (SELECT SUM(t.ActivityQuantity) FROM vest.Telemetry t WHERE t.ResourceId = c.ResourceId AND t.TelemetryPeriodStart = c.ChargePeriodStart) AS Used
        FROM vest.CostAndUsage c WHERE c.ConsumedUnit = 'Hours' AND c.ResourceId IS NOT NULL GROUP BY ALL),
gpu_idle AS (SELECT t.WorkloadId, SUM(g.Cost * (g.Billed - g.Used) / g.Billed * t.ActivityQuantity / g.Used) AS Idle FROM vest.Telemetry t JOIN gpu g ON g.ResourceId = t.ResourceId AND g.Day = t.TelemetryPeriodStart GROUP BY 1),
a AS (
  SELECT w.WorkloadId, SUM(w.AllocatedCost) AS Production, SUM(CASE WHEN k.TaskId IS NOT NULL THEN w.AllocatedCost * (1 - k.QualifiedTaskCount / k.AttemptedTaskCount) ELSE 0 END) AS Failed,
         SUM(CASE WHEN k.TaskId IS NULL THEN w.AllocatedCost ELSE 0 END) AS Unlinked, SUM(CASE WHEN f.OutcomeStatus = 'Pending' THEN 0 ELSE w.AllocatedCost END) AS ConfirmedCost
  FROM guide.weight_walk w LEFT JOIN (SELECT * FROM vest.Task WHERE TaskId <> 'UNLINKED') k USING (WorkloadId, TaskId) LEFT JOIN first_entry f ON f.WorkloadId = k.WorkloadId AND f.OutcomeId = k.OutcomeId
  WHERE w.WorkloadId <> 'UNLINKED' AND w.TaskId <> 'NON_PRODUCTION_OVERHEAD' GROUP BY 1),
o AS (SELECT WorkloadId, COUNT(*) FILTER (OutcomeStatus = 'Confirmed') AS Confirmed, COUNT(*) FILTER (OutcomeStatus = 'Pending') AS Pending FROM first_entry GROUP BY 1),
q AS (SELECT WorkloadId, SUM(QualifiedOutcomeCount) AS Qualified, CASE WHEN MIN(OutcomeUnit) = MAX(OutcomeUnit) THEN SUM(NetOutcomeQuantity) END AS NetQuantity FROM vest.Outcome WHERE OutcomeStatus = 'Confirmed' GROUP BY 1),
v AS (SELECT v.WorkloadId, SUM(RealizedValue) FILTER (ValueStatus = 'Booked') AS Booked, SUM(RealizedValue) FILTER (ValueStatus = 'Reported') AS Reported, SUM(EstimatedValue) FILTER (RealizedValue IS NULL) AS Estimated
      FROM vest.Value v JOIN mart.dim_workload d ON d.WorkloadId = v.WorkloadId JOIN (SELECT WorkloadId, OutcomeId, OutcomeType FROM vest.Outcome WHERE OutcomeEntryNumber = 1) x ON x.WorkloadId = v.WorkloadId AND x.OutcomeId = v.OutcomeId
      WHERE v.ValueUnit = 'USD' AND v.StakeholderRole = CASE WHEN x.OutcomeType = 'Breach Contained' THEN 'CISO' ELSE d.Lens END GROUP BY 1),
names AS (SELECT ['01 Production cost', '02 Failed work', '03 Unlinked or running', '04 Outcomes confirmed', '05 Outcomes pending', '06 Booked value', '07 Reported value', '08 Estimated value', '09 Idle GPU cost', '10 Cost confirmed', '11 Cost per outcome', '12 ROI, booked', '13 ROI, reported', '14 Cost per net quantity'] AS n),
raw AS (SELECT a.WorkloadId, UNNEST(n) AS Figure, UNNEST([Production, Failed / Production, Unlinked / Production, Confirmed, Pending, Booked, Reported, Estimated, Idle, ConfirmedCost, ConfirmedCost / NULLIF(Qualified, 0), CASE WHEN Confirmed > 0 THEN Booked / ConfirmedCost - 1 END, CASE WHEN Confirmed > 0 THEN Reported / ConfirmedCost - 1 END, CASE WHEN NetQuantity > 0 THEN ConfirmedCost / NetQuantity END]) AS FromRawTables
        FROM a CROSS JOIN names LEFT JOIN o USING (WorkloadId) LEFT JOIN q USING (WorkloadId) LEFT JOIN v USING (WorkloadId) LEFT JOIN gpu_idle USING (WorkloadId)),
s AS (SELECT WorkloadId, SUM(COLUMNS('^(Cost|Value|Outcomes|OutcomeNet)')) FROM mart.kpi_summary GROUP BY 1),
dash AS (SELECT s.WorkloadId, UNNEST(n) AS Figure, UNNEST([CostProduction, CostFailed / CostProduction, CostUnlinked / CostProduction, w.OutcomesConfirmed, s.OutcomesPending, ValueBooked, ValueReported, ValueStillEstimated, NULLIF(CostIdleGpu, 0), CostConfirmed, CASE WHEN OutcomesAttempted > 0 THEN CostConfirmed / NULLIF(OutcomesQualified, 0) END,
                CASE WHEN OutcomesAttempted > 0 THEN (ValueBooked - CostConfirmed) / CostConfirmed END, CASE WHEN OutcomesAttempted > 0 THEN (ValueReported - CostConfirmed) / CostConfirmed END, CASE WHEN OutcomeNetQuantity > 0 THEN CostConfirmed / OutcomeNetQuantity END]) AS OnDashboard
         FROM s CROSS JOIN names JOIN mart.workload_summary w USING (WorkloadId))
SELECT WorkloadId, Figure, ROUND(FromRawTables, 4) AS FromRawTables, ROUND(OnDashboard, 4) AS OnDashboard, ROUND(COALESCE(FromRawTables, 0) - COALESCE(OnDashboard, 0), 4) AS Difference,
       CASE WHEN (FromRawTables IS NULL) = (OnDashboard IS NULL) AND ABS(FromRawTables - OnDashboard) < 0.001 THEN 'Match' ELSE 'Differs' END AS TieResult
FROM raw FULL JOIN dash USING (WorkloadId, Figure) WHERE FromRawTables IS NOT NULL OR OnDashboard IS NOT NULL;
