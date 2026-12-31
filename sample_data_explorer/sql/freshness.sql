-- Data freshness and coverage. Replays how the data arrived, one row per dataset per "as of" day, at noon UTC.
-- The five VEST tables hold the finished picture. data/freshness/ adds arrival times and a few deliberate gaps on top; nothing here changes vest, mart, or guide.
CREATE TABLE fresh.snapshots AS
SELECT strftime(d, '%Y-%m-%d') AS Snapshot, d::TIMESTAMP AS SnapshotDate, d + INTERVAL 12 HOUR AS SnapshotAt
FROM (SELECT MAX(TelemetryPeriodEnd)::TIMESTAMP AS T FROM vest.Telemetry), UNNEST(generate_series(T - INTERVAL 20 DAY, T + INTERVAL 7 DAY, INTERVAL 1 DAY)) u(d);

-- Every charge, with the time of its first and final delivery.
CREATE TABLE fresh.charge AS
WITH u AS (SELECT *, NULL AS x_GapType, NULL::TIMESTAMP AS x_DeliveredDateTime FROM vest.CostAndUsage UNION ALL BY NAME SELECT * FROM fresh.ExtraCharges)
SELECT row_number() OVER () AS ChargeNumber, u.ServiceProviderName, u.ServiceName, u.SubAccountId, json_extract_string(u.SkuPriceDetails, '$.ModelId') AS ModelId,
       u.ServiceProviderName || '|' || COALESCE(u.ResourceId, COALESCE(u.SubAccountId, u.BillingAccountId) || '|' || u.ServiceName || COALESCE('|' || json_extract_string(u.SkuPriceDetails, '$.ModelId'), '')) AS CostPool,
       u.ChargePeriodStart AS Day, u.ChargePeriodEnd AS PeriodEnd, u.EffectiveCost, u.ConsumedQuantity, u.ConsumedUnit, u.ChargeClass, u.ChargeDescription, u.InvoiceIssuerName, u.x_GapType AS GapType,
       COALESCE(u.x_DeliveredDateTime, u.ChargePeriodEnd + s.FirstDeliveryHours * INTERVAL 1 HOUR) AS FirstAt, CASE WHEN u.x_DeliveredDateTime IS NULL THEN s.FirstDeliveryShare ELSE 1 END AS FirstShare,
       COALESCE(u.x_DeliveredDateTime, u.ChargePeriodEnd + s.FinalDeliveryHours * INTERVAL 1 HOUR) AS FinalAt, s.CutoffDays, COALESCE(e.TelemetryExpected, TRUE) AS TelemetryExpected
FROM u LEFT JOIN fresh.SourceSchedule s ON s.Dataset = 'CostAndUsage' AND s.ServiceProviderName = u.ServiceProviderName LEFT JOIN fresh.TelemetryExpected e ON e.ServiceName = u.ServiceName;

-- Every telemetry row, with the time it arrived.
CREATE TABLE fresh.usage AS
WITH u AS (SELECT *, FALSE AS IsExtra FROM vest.Telemetry UNION ALL BY NAME SELECT *, TRUE AS IsExtra FROM fresh.ExtraTelemetry)
SELECT row_number() OVER () AS UsageNumber, u.WorkloadId, u.TaskId, u.OutcomeId, u.ServiceProviderName, u.ServiceName, u.SubAccountId, u.ModelId, u.TelemetryPeriodStart AS Day, u.TelemetryPeriodEnd AS PeriodEnd, u.IsExtra,
       u.ServiceProviderName || '|' || COALESCE(u.ResourceId, COALESCE(u.SubAccountId, u.BillingAccountId) || '|' || u.ServiceName || COALESCE('|' || u.ModelId, '')) AS CostPool,
       COALESCE(u.InputTokenCount, 0) + COALESCE(u.OutputTokenCount, 0) + CASE WHEN u.ActivityUnit = 'Tokens' THEN u.ActivityQuantity ELSE 0 END AS Tokens, u.ActivityWeight,
       COALESCE(l.DeliveredDateTime, u.TelemetryPeriodEnd + s.FirstDeliveryHours * INTERVAL 1 HOUR) AS ArrivedAt, l.Reason AS LateReason, s.CutoffDays
FROM u CROSS JOIN (SELECT * FROM fresh.SourceSchedule WHERE Dataset = 'Telemetry') s
LEFT JOIN fresh.LateTelemetry l ON l.WorkloadId = u.WorkloadId AND u.TelemetryPeriodStart >= l.PeriodFrom AND u.TelemetryPeriodStart < l.PeriodTo;

-- Cost each pool had received by each day, and what it came to in the end.
CREATE TABLE fresh.pool_cost AS
SELECT a.Snapshot, a.SnapshotDate, a.SnapshotAt, c.CostPool, c.Day, ANY_VALUE(c.ServiceProviderName) AS ServiceProviderName, ANY_VALUE(c.ServiceName) AS ServiceName, ANY_VALUE(c.SubAccountId) AS SubAccountId, ANY_VALUE(c.ModelId) AS ModelId, MAX(c.PeriodEnd) AS PeriodEnd,
       MAX(c.CutoffDays) AS CutoffDays, BOOL_AND(c.TelemetryExpected) AS TelemetryExpected, BOOL_AND(c.FinalAt <= a.SnapshotAt) AS IsComplete, SUM(CASE WHEN c.FinalAt <= a.SnapshotAt THEN c.EffectiveCost WHEN c.FirstAt <= a.SnapshotAt THEN c.EffectiveCost * c.FirstShare ELSE 0 END) AS CostSoFar,
       SUM(c.EffectiveCost) AS FinalCost, SUM(c.ConsumedQuantity) FILTER (c.ConsumedUnit = 'Tokens') AS BilledTokens, BOOL_OR(c.FirstAt <= a.SnapshotAt) AS HasCost
FROM fresh.snapshots a JOIN fresh.charge c ON c.Day < a.SnapshotDate GROUP BY ALL;

-- Allocation as it stood on each day: cost received, shared across the telemetry received.
CREATE TABLE fresh.allocated AS
WITH u AS (SELECT a.Snapshot, a.SnapshotDate, a.SnapshotAt, u.*, SUM(u.ActivityWeight) OVER (PARTITION BY a.Snapshot, u.CostPool, u.Day) AS PoolWeight FROM fresh.snapshots a JOIN fresh.usage u ON u.ArrivedAt <= a.SnapshotAt),
task AS (SELECT WorkloadId, TaskId, OutcomeId, TaskReportedDateTime FROM vest.Task WHERE TaskId <> 'UNLINKED'),
outc AS (SELECT WorkloadId, OutcomeId, MIN(OutcomeReportedDateTime) AS ReportedAt, MIN(OutcomeConfirmedDateTime) AS ConfirmedAt FROM vest.Outcome WHERE OutcomeId <> 'UNLINKED' GROUP BY ALL)
SELECT u.Snapshot, u.SnapshotDate, u.Day, u.PeriodEnd, u.CostPool, u.ServiceProviderName, u.ServiceName, u.SubAccountId, u.ModelId, u.WorkloadId, u.TaskId, u.Tokens, u.ActivityWeight, COALESCE(p.HasCost, FALSE) AS HasCost, COALESCE(p.IsComplete, FALSE) AS IsComplete,
       COALESCE(p.CostSoFar, 0) * u.ActivityWeight / u.PoolWeight AS Cost,
       CASE WHEN u.TaskId = 'NON_PRODUCTION_OVERHEAD' THEN '6 Planned overhead' WHEN u.TaskId = 'UNLINKED' THEN '5 Not linked to a task'
            WHEN t.TaskReportedDateTime IS NULL OR t.TaskReportedDateTime > u.SnapshotAt THEN '4 Task not recorded yet' WHEN o.ReportedAt IS NULL OR o.ReportedAt > u.SnapshotAt THEN '3 Task, no outcome yet'
            WHEN o.ConfirmedAt <= u.SnapshotAt THEN '1 Outcome confirmed' ELSE '2 Outcome pending' END AS CostState
FROM u LEFT JOIN fresh.pool_cost p ON p.Snapshot = u.Snapshot AND p.CostPool = u.CostPool AND p.Day = u.Day
LEFT JOIN task t ON t.WorkloadId = u.WorkloadId AND t.TaskId = u.TaskId LEFT JOIN outc o ON o.WorkloadId = t.WorkloadId AND o.OutcomeId = t.OutcomeId;

-- 1. The cost bridge: every dollar received by each day, in one state.
CREATE TABLE fresh.cost_bridge AS
SELECT Snapshot, SnapshotDate, CostState, SUM(Cost) AS Cost, COUNT(*) AS SourceRows FROM fresh.allocated WHERE HasCost GROUP BY ALL
UNION ALL
SELECT p.Snapshot, p.SnapshotDate, CASE WHEN NOT p.TelemetryExpected THEN '7 No telemetry expected' WHEN epoch(p.SnapshotAt - p.PeriodEnd) / 86400 <= s.CutoffDays THEN '8 Telemetry awaited' ELSE '9 Telemetry missing' END, SUM(p.CostSoFar), COUNT(*)
FROM fresh.pool_cost p CROSS JOIN (SELECT CutoffDays FROM fresh.SourceSchedule WHERE Dataset = 'Telemetry') s
WHERE p.HasCost AND NOT EXISTS (SELECT 1 FROM fresh.usage u WHERE u.CostPool = p.CostPool AND u.Day = p.Day AND u.ArrivedAt <= p.SnapshotAt) GROUP BY ALL;

-- 2. The freshness strip. Telemetry can only be called late for work that runs every day, so only those workloads are listed.
CREATE TABLE fresh.strip AS
WITH span AS (SELECT UNNEST(generate_series(MAX(Day) - INTERVAL 19 DAY, MAX(Day), INTERVAL 1 DAY)) AS Day FROM fresh.usage),
daily AS (SELECT WorkloadId FROM fresh.usage JOIN span USING (Day) WHERE NOT IsExtra GROUP BY 1 HAVING COUNT(DISTINCT Day) = 20),
days AS (
  SELECT a.Snapshot, a.SnapshotDate, a.SnapshotAt, 'Cost: ' || s.ServiceProviderName AS SourceName, d.Day, s.CutoffDays,
         d.Day + INTERVAL 1 DAY + s.FinalDeliveryHours * INTERVAL 1 HOUR <= a.SnapshotAt AS IsFinal, d.Day + INTERVAL 1 DAY + s.FirstDeliveryHours * INTERVAL 1 HOUR <= a.SnapshotAt AS Started
  FROM fresh.snapshots a JOIN span d ON d.Day < a.SnapshotDate CROSS JOIN fresh.SourceSchedule s WHERE s.Dataset = 'CostAndUsage'
  UNION ALL
  SELECT a.Snapshot, a.SnapshotDate, a.SnapshotAt, 'Telemetry: ' || w.WorkloadId, d.Day, s.CutoffDays, x.ArrivedAt <= a.SnapshotAt, x.ArrivedAt <= a.SnapshotAt
  FROM fresh.snapshots a JOIN span d ON d.Day < a.SnapshotDate CROSS JOIN daily w CROSS JOIN fresh.SourceSchedule s
  JOIN (SELECT WorkloadId, Day, MAX(ArrivedAt) AS ArrivedAt FROM fresh.usage WHERE NOT IsExtra GROUP BY ALL) x ON x.WorkloadId = w.WorkloadId AND x.Day = d.Day WHERE s.Dataset = 'Telemetry'),
c AS (SELECT *, CASE WHEN IsFinal THEN 3 WHEN Started THEN 2 WHEN epoch(SnapshotAt - Day) / 86400 - 1 <= CutoffDays THEN 1 ELSE 0 END AS StatusCode FROM days)
SELECT Snapshot, SnapshotDate, SourceName, Day, strftime(Day, '%m-%d') AS DayLabel, StatusCode, ['Overdue', 'Awaited', 'Provisional', 'Complete'][StatusCode + 1] AS Status FROM c;

-- 3. The last day safe to report: every source complete for it and every day before it.
CREATE TABLE fresh.safe_through AS
WITH s AS (SELECT Snapshot, SnapshotDate, SourceName, COALESCE(MIN(Day) FILTER (StatusCode < 3) - INTERVAL 1 DAY, MAX(Day)) AS CompleteThrough, MAX(Day) AS LatestDay FROM fresh.strip GROUP BY ALL)
SELECT *, date_diff('day', CompleteThrough, LatestDay) AS DaysBehind,
       DaysBehind > 0 AND CompleteThrough = MIN(CompleteThrough) OVER (PARTITION BY Snapshot) AS HoldsBackReporting FROM s;

-- 4. Billed against measured, in dollars at list price, for complete days of pools that some telemetry reached.
CREATE TABLE fresh.pool_coverage AS
WITH price AS (SELECT DISTINCT ServiceName, json_extract_string(SkuPriceDetails, '$.ModelId') AS ModelId, ListUnitPrice FROM vest.CostAndUsage WHERE SkuMeter = 'Uncached Input Tokens')
SELECT a.Snapshot, a.SnapshotDate, a.Day, a.CostPool, a.ServiceName, a.ModelId, a.ServiceName || ', ' || a.ModelId AS PoolName, ANY_VALUE(p.CostSoFar) AS BilledCost, LEAST(SUM(a.ActivityWeight) * ANY_VALUE(price.ListUnitPrice) / 1e6, ANY_VALUE(p.CostSoFar)) AS MeasuredCost,
       ANY_VALUE(p.CostSoFar) - MeasuredCost AS UnmeasuredCost, ANY_VALUE(p.BilledTokens) AS BilledTokens, SUM(a.Tokens) AS MeasuredTokens, MeasuredCost / NULLIF(ANY_VALUE(p.CostSoFar), 0) AS MeasuredShare
FROM fresh.allocated a JOIN fresh.pool_cost p ON p.Snapshot = a.Snapshot AND p.CostPool = a.CostPool AND p.Day = a.Day JOIN price ON price.ServiceName = a.ServiceName AND price.ModelId = a.ModelId
WHERE p.IsComplete AND p.BilledTokens > 0 AND a.Day >= (SELECT MIN(Day) FROM fresh.strip) GROUP BY ALL;

-- 5. The aging list: what is unmatched, how long it has waited, and what to do.
CREATE TABLE fresh.aging AS
WITH i AS (
  SELECT Snapshot, 'Usage without cost' AS Item, u.ServiceName || COALESCE(', ' || u.SubAccountId, '') || COALESCE(', ' || u.ModelId, '') AS Source, u.Day, u.PeriodEnd, c.CutoffDays, TRUE AS Expected, COUNT(*) AS SourceRows, SUM(u.Tokens) AS Tokens, NULL::DOUBLE AS Cost
  FROM fresh.allocated u JOIN fresh.SourceSchedule c ON c.Dataset = 'CostAndUsage' AND c.ServiceProviderName = u.ServiceProviderName WHERE NOT u.HasCost GROUP BY ALL
  UNION ALL
  SELECT p.Snapshot, 'Cost without usage', p.ServiceName || COALESCE(', ' || p.SubAccountId, '') || COALESCE(', ' || p.ModelId, ''), p.Day, p.PeriodEnd, s.CutoffDays, p.TelemetryExpected, COUNT(*), SUM(p.BilledTokens), SUM(p.CostSoFar)
  FROM fresh.pool_cost p CROSS JOIN (SELECT CutoffDays FROM fresh.SourceSchedule WHERE Dataset = 'Telemetry') s
  WHERE p.HasCost AND NOT EXISTS (SELECT 1 FROM fresh.usage u WHERE u.CostPool = p.CostPool AND u.Day = p.Day AND u.ArrivedAt <= p.SnapshotAt) GROUP BY ALL
  UNION ALL
  SELECT Snapshot, 'Cost partly measured', PoolName, Day, Day + INTERVAL 1 DAY, 0, TRUE, 1, (BilledTokens - MeasuredTokens)::BIGINT, UnmeasuredCost FROM fresh.pool_coverage WHERE MeasuredShare < 0.98),
j AS (SELECT i.*, GREATEST(floor(epoch(a.SnapshotAt - i.PeriodEnd) / 86400), 0)::INTEGER AS Age, a.SnapshotDate FROM i JOIN fresh.snapshots a USING (Snapshot)),
k AS (SELECT *, CASE WHEN NOT Expected THEN 'Report apart' WHEN Item = 'Cost partly measured' THEN 'Investigate' WHEN epoch(SnapshotDate + INTERVAL 12 HOUR - PeriodEnd) / 86400 <= CutoffDays THEN 'Wait' ELSE 'Investigate' END AS Action FROM j)
SELECT Snapshot, SnapshotDate, Action, Item, Source, strftime(MIN(Day), '%b %-d') AS FirstDay, strftime(MAX(Day), '%b %-d') AS LastDay, COUNT(DISTINCT Day) AS Days, MAX(Age) AS OldestDays, MAX(CutoffDays) AS CutoffDays, SUM(Tokens) AS Tokens, SUM(Cost) AS Cost FROM k GROUP BY Snapshot, SnapshotDate, Action, Item, Source;

-- 6. The replay. No Snapshot column here, so the dashboard's day filter leaves these charts whole. Timing gaps are valued at the charge that arrived later, which you would not know on the day.
CREATE TABLE fresh.open_gaps AS
WITH g AS (
  SELECT Snapshot, SnapshotDate, 'Timing' AS GapKind, 'Cost not arrived' AS Gap, SUM(FinalCost) AS Cost FROM fresh.pool_cost WHERE NOT HasCost AND TelemetryExpected AND SnapshotAt >= PeriodEnd GROUP BY ALL
  UNION ALL SELECT Snapshot, SnapshotDate, 'Timing', 'Cost still provisional', SUM(FinalCost - CostSoFar) FROM fresh.pool_cost WHERE HasCost AND NOT IsComplete GROUP BY ALL
  UNION ALL SELECT a.Snapshot, a.SnapshotDate, 'Timing', 'Telemetry late', SUM(f.FinalShare) FROM fresh.snapshots a JOIN (
      SELECT u.*, p.FinalCost * u.ActivityWeight / SUM(u.ActivityWeight) OVER (PARTITION BY u.CostPool, u.Day) AS FinalShare FROM fresh.usage u JOIN (SELECT DISTINCT CostPool, Day, FinalCost FROM fresh.pool_cost) p USING (CostPool, Day)) f
      ON f.PeriodEnd + f.CutoffDays * INTERVAL 1 DAY <= a.SnapshotAt AND f.ArrivedAt > a.SnapshotAt GROUP BY ALL
  UNION ALL SELECT Snapshot, SnapshotDate, 'Coverage', 'No telemetry expected', Cost FROM fresh.cost_bridge WHERE CostState = '7 No telemetry expected'
  UNION ALL SELECT p.Snapshot, p.SnapshotDate, 'Coverage', 'Account never instrumented', SUM(p.CostSoFar) FROM fresh.pool_cost p WHERE p.HasCost AND p.TelemetryExpected AND p.CostPool NOT IN (SELECT CostPool FROM fresh.usage) GROUP BY ALL
  UNION ALL SELECT Snapshot, SnapshotDate, 'Coverage', 'Shared pool partly measured', SUM(UnmeasuredCost) FROM fresh.pool_coverage c WHERE MeasuredShare < 0.98 AND NOT EXISTS (SELECT 1 FROM fresh.usage u JOIN fresh.snapshots a ON a.Snapshot = c.Snapshot WHERE u.CostPool = c.CostPool AND u.Day = c.Day AND u.ArrivedAt > a.SnapshotAt) GROUP BY ALL)
SELECT a.SnapshotDate, k.GapKind, k.Gap, COALESCE(g.Cost, 0) AS Cost FROM fresh.snapshots a CROSS JOIN (SELECT DISTINCT GapKind, Gap FROM g) k LEFT JOIN g ON g.Snapshot = a.Snapshot AND g.Gap = k.Gap;

-- 7. Two effects on a KPI. Late telemetry moves cost between workloads; missing cost makes recent work look free.
CREATE TABLE fresh.late_batch AS
SELECT SnapshotDate, WorkloadId, SUM(Cost) AS Cost FROM fresh.allocated WHERE CostPool IN (SELECT CostPool FROM fresh.usage WHERE LateReason IS NOT NULL) AND ModelId = 'claude-sonnet-5-5'
  AND Day IN (SELECT DISTINCT Day FROM fresh.usage WHERE LateReason IS NOT NULL) AND HasCost GROUP BY ALL;
-- Planned overhead, such as the regression test every Friday, is left out: it is not part of what a session costs.
CREATE TABLE fresh.early_kpi AS
SELECT x.Snapshot, x.SnapshotDate, x.Day, strftime(x.Day, '%b %-d') AS DayLabel, x.Tasks, x.Cost, x.Cost / x.Tasks AS CostPerTask, CASE WHEN x.Complete THEN 'Complete' WHEN x.HasCost THEN 'Provisional' ELSE 'Awaited' END AS CostStatus
FROM (SELECT Snapshot, SnapshotDate, Day, COUNT(DISTINCT TaskId) FILTER (TaskId NOT IN ('UNLINKED', 'NON_PRODUCTION_OVERHEAD')) AS Tasks, SUM(Cost) AS Cost, BOOL_AND(IsComplete) AS Complete, BOOL_OR(HasCost) AS HasCost
      FROM fresh.allocated WHERE WorkloadId = 'support_bot' AND SubAccountId = 'synthetic-prod-apps' AND TaskId <> 'NON_PRODUCTION_OVERHEAD' GROUP BY ALL) x WHERE x.Day > LEAST(x.SnapshotDate - INTERVAL 1 DAY, (SELECT MAX(Day) FROM fresh.usage)) - INTERVAL 7 DAY;

-- 8. Charges that changed a month after it closed.
CREATE TABLE fresh.closed_month_changes AS
SELECT c.InvoiceIssuerName, c.Day AS UsageDay, b.ClosedDateTime AS MonthClosed, c.FinalAt AS Delivered, c.ChargeDescription, c.EffectiveCost AS Amount, (SELECT COUNT(DISTINCT u.TaskId) FROM fresh.usage u WHERE u.CostPool = c.CostPool AND u.Day = c.Day) AS TasksRepriced
FROM fresh.charge c JOIN fresh.BillingPeriodClose b ON b.InvoiceIssuerName = c.InvoiceIssuerName AND c.Day >= b.BillingPeriodStart AND c.Day < b.BillingPeriodEnd WHERE c.FinalAt > b.ClosedDateTime;

CREATE TABLE fresh.checks AS
SELECT 'Every dollar received is in one state' AS CheckName, COUNT(*) FILTER (ABS(b.Cost - p.Cost) > 0.01) AS Failures FROM (SELECT Snapshot, SUM(Cost) AS Cost FROM fresh.cost_bridge GROUP BY 1) b JOIN (SELECT Snapshot, SUM(CostSoFar) AS Cost FROM fresh.pool_cost GROUP BY 1) p USING (Snapshot)
UNION ALL SELECT 'After the last delivery, the total is the bill plus the added gaps', CASE WHEN ABS((SELECT SUM(Cost) FROM fresh.cost_bridge WHERE Snapshot = (SELECT MAX(Snapshot) FROM fresh.snapshots)) - (SELECT SUM(EffectiveCost) FROM vest.CostAndUsage) - (SELECT SUM(EffectiveCost) FROM fresh.ExtraCharges)) > 0.01 THEN 1 ELSE 0 END
UNION ALL SELECT 'Every timing gap closes', COUNT(*) FROM fresh.open_gaps WHERE GapKind = 'Timing' AND ABS(Cost) > 0.005 AND SnapshotDate = (SELECT MAX(SnapshotDate) FROM fresh.snapshots)
UNION ALL SELECT 'Every provider has a delivery schedule', COUNT(*) FROM fresh.charge WHERE FinalAt IS NULL OR CutoffDays IS NULL
UNION ALL SELECT 'The safe day never moves back', COUNT(*) FROM (SELECT CompleteThrough, LAG(CompleteThrough) OVER (PARTITION BY SourceName ORDER BY Snapshot) AS Prev FROM fresh.safe_through WHERE SourceName LIKE 'Cost:%') WHERE CompleteThrough < Prev;

-- Billed cost of the Claude API sonnet pool after the last delivery, split into measured and not.
CREATE TABLE fresh.pool_split AS
SELECT Day, UNNEST(['Cost explained by telemetry', 'Cost nobody measured']) AS Part, UNNEST([MeasuredCost, UnmeasuredCost]) AS Cost
FROM fresh.pool_coverage WHERE Snapshot = (SELECT MAX(Snapshot) FROM fresh.snapshots) AND ServiceName = 'Claude API' AND ModelId = 'claude-sonnet-5-5';
