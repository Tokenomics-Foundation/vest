"""Import the asset bundle as the admin user. With --new-only, add what is missing and leave existing dashboards alone."""
import sys
from zipfile import ZipFile
import yaml
from flask import g
from superset.app import create_app

RETIRED_CHARTS = ["OKR, Workload, Outcome"]
path, username, new_only = sys.argv[1], sys.argv[2], "--new-only" in sys.argv
app = create_app()
with app.app_context():
    from superset import db, security_manager
    from superset.commands.importers.v1.assets import ImportAssetsCommand
    from superset.commands.importers.v1.utils import get_contents_from_bundle
    from superset.models.dashboard import Dashboard
    from superset.models.sql_lab import SavedQuery
    g.user = security_manager.find_user(username=username)
    with ZipFile(path) as z: files = get_contents_from_bundle(z)
    if new_only:
        have = {str(u) for model in (Dashboard, SavedQuery) for (u,) in db.session.query(model.uuid)}
        parsed = {k: yaml.safe_load(v) for k, v in files.items()}
        keep = {k for k, v in parsed.items() if k.split("/")[0] in ("dashboards", "queries") and v["uuid"] not in have}
        charts = {c["meta"]["uuid"] for k in keep if k.startswith("dashboards/") for c in parsed[k]["position"].values() if isinstance(c, dict) and c.get("type") == "CHART"}
        keep |= {k for k, v in parsed.items() if k.startswith("charts/") and v["uuid"] in charts}
        tables = {parsed[k]["dataset_uuid"] for k in keep if k.startswith("charts/")}
        # Filters name their own table, which no chart may use.
        tables |= {t["datasetUuid"] for k in keep if k.startswith("dashboards/") for f in parsed[k]["metadata"]["native_filter_configuration"] for t in f["targets"]}
        keep |= {k for k, v in parsed.items() if k.startswith("datasets/") and v["uuid"] in tables}
        files = {k: v for k, v in files.items() if k in keep or k.startswith("databases/") or k == "metadata.yaml"}
    n = sum(k.startswith("dashboards/") for k in files)
    if n or not new_only: ImportAssetsCommand(files).run()
    if not new_only:      # clear what an earlier version shipped and this one renamed. Anything a chart or dashboard still uses is left alone.
        import os, duckdb
        from superset.connectors.sqla.models import SqlaTable
        from superset.models.slice import Slice
        for c in db.session.query(Slice).filter(Slice.slice_name.in_(RETIRED_CHARTS)):
            if not c.dashboards: db.session.delete(c)
        db.session.flush()
        with duckdb.connect(os.getenv("DUCKDB_FILE", "/warehouse/explorer.duckdb"), read_only=True) as con: have = set(con.execute("SELECT table_schema, table_name FROM information_schema.tables").fetchall())
        used = {i for (i,) in db.session.query(Slice.datasource_id)}
        for d in db.session.query(SqlaTable).all():
            if d.database.database_name == "VEST" and not d.sql and (d.schema, d.table_name) not in have and d.id not in used: db.session.delete(d)
        db.session.commit()
print(f"Dashboards imported: {n}")
