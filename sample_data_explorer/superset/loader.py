"""Build explorer.duckdb from the five VEST CSVs and the Objective helper file. Superset opens the file read only, so the new file replaces the old one in one move."""
import os, duckdb
from pathlib import Path
DATA, SUPPORT, SQL, DB = Path(os.getenv("CSV_DIR", "/csv")), Path(os.getenv("SUPPORT_DIR", "/support")), Path(os.getenv("SQL_DIR", "/sql")), Path(os.getenv("DUCKDB_FILE", "/warehouse/explorer.duckdb"))
TABLES = ("CostAndUsage", "Telemetry", "Task", "Outcome", "Value")
tmp = DB.with_suffix(".new"); tmp.unlink(missing_ok=True)
con = duckdb.connect(str(tmp)); con.execute("SET TimeZone = 'UTC'; CREATE SCHEMA vest; CREATE SCHEMA ref; CREATE SCHEMA guide; CREATE SCHEMA fresh")
con.execute("CREATE TABLE guide.profile (Dataset VARCHAR, Position INTEGER, ColumnName VARCHAR, DataType VARCHAR, RowCount BIGINT, FilledRows BIGINT, DistinctValues BIGINT, Lowest VARCHAR, Highest VARCHAR)")
for t in TABLES:
    con.execute(f"CREATE TABLE vest.{t} AS SELECT * FROM read_csv('{DATA / t}.csv', header = true, sample_size = -1)")
    # Store times as plain UTC timestamps, which charts handle without conversion.
    cols = con.execute("SELECT column_name, data_type, ordinal_position FROM information_schema.columns WHERE table_schema = 'vest' AND table_name = ? ORDER BY 3", [t]).fetchall()
    for name, typ, pos in cols:
        if typ == "TIMESTAMP WITH TIME ZONE": con.execute(f'ALTER TABLE vest.{t} ALTER "{name}" TYPE TIMESTAMP')
    for name, typ, pos in cols:      # profile every column for the Data Guide
        con.execute(f"""INSERT INTO guide.profile SELECT '{t}', {pos}, '{name}', '{typ.replace(" WITH TIME ZONE", "").title()}', COUNT(*), COUNT("{name}"), COUNT(DISTINCT "{name}"),
                        LEFT(CAST(MIN("{name}") AS VARCHAR), 60), LEFT(CAST(MAX("{name}") AS VARCHAR), 60) FROM vest.{t}""")
    print(f"vest.{t}: {con.execute(f'SELECT count(*) FROM vest.{t}').fetchone()[0]:,} rows")
con.execute(f"CREATE TABLE guide.dictionary AS SELECT * FROM read_csv('{SQL}/data_dictionary.csv', header = true, delim = '|', all_varchar = true)")
con.execute(f"CREATE TABLE ref.Objective AS SELECT * REPLACE (ObjectivePeriodStart::TIMESTAMP AS ObjectivePeriodStart, ObjectivePeriodEnd::TIMESTAMP AS ObjectivePeriodEnd, MeasureMonth::TIMESTAMP AS MeasureMonth, MeasureVolume::DOUBLE AS MeasureVolume, ObjectiveUpdatedDateTime::TIMESTAMP AS ObjectiveUpdatedDateTime) FROM read_csv('{SUPPORT / 'Objective.csv'}', header = true, sample_size = -1)")   # the company's goal-tracking system, not a VEST dataset
con.execute((SQL / "marts.sql").read_text())
billed, allocated = con.execute("SELECT (SELECT sum(EffectiveCost) FROM vest.CostAndUsage), (SELECT sum(AllocatedCost) FROM mart.allocated_cost)").fetchone()
if abs(billed - allocated) > 0.01: raise SystemExit(f"Allocated cost {allocated:.2f} does not match billed cost {billed:.2f}")
by_objective = con.execute("SELECT sum(Cost) FROM mart.objective_summary").fetchone()[0]
if abs(billed - by_objective) > 0.01: raise SystemExit(f"Cost by Objective {by_objective:.2f} does not match billed cost {billed:.2f}")
split, summary = con.execute("SELECT (SELECT sum(Cost) FROM mart.cost_by_class), (SELECT sum(CostProduction + CostNonProduction) FROM mart.kpi_summary) + (SELECT coalesce(sum(AllocatedCost), 0) FROM mart.allocated_cost WHERE WorkloadId = 'UNLINKED')").fetchone()
if max(abs(billed - split), abs(billed - summary)) > 0.01: raise SystemExit(f"Cost by class {split:.2f} or the KPI summary {summary:.2f} does not match billed cost {billed:.2f}")
con.execute((SQL / "guide.sql").read_text())
checks = con.execute("SELECT Dataset, CheckName, Failures, Example FROM guide.checks").fetchall()
for d, name, n, example in checks:
    if n: print(f"CHECK FAILED  {d}: {name}. {n:,} rows, such as {example}")
for f in sorted((SUPPORT / "freshness").glob("*.csv")):      # arrival times and deliberate gaps, kept apart from the five datasets
    like = {"ExtraCharges": "CostAndUsage", "ExtraTelemetry": "Telemetry"}.get(f.stem)
    types = {n: t for n, t in con.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = 'vest' AND table_name = ?", [like]).fetchall()} if like else {}
    con.execute(f"CREATE TABLE fresh.{f.stem} AS SELECT * FROM read_csv('{f}', header = true, sample_size = -1, all_varchar = {bool(like)})")
    for name, typ in con.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = 'fresh' AND table_name = ?", [f.stem]).fetchall():
        want = types.get(name) or ("TIMESTAMP" if typ == "TIMESTAMP WITH TIME ZONE" or name == "x_DeliveredDateTime" else typ)
        if want != typ: con.execute(f'ALTER TABLE fresh.{f.stem} ALTER "{name}" TYPE {want}')
con.execute((SQL / "freshness.sql").read_text())
late = con.execute("SELECT * FROM fresh.checks").fetchall()
for name, n in late:
    if n: print(f"CHECK FAILED  Freshness: {name}. {n:,} failures")
print(f"Freshness checks passed: {sum(not n for _, n in late)} of {len(late)}")
con.close(); tmp.replace(DB)
print(f"Data checks passed: {sum(not c[2] for c in checks)} of {len(checks)}\nAllocated cost matches the bill: {billed:,.2f}. Wrote {DB}")
