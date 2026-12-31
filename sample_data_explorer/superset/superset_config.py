"""Superset settings for a small, single-machine demo."""
import os
from pathlib import Path

HOME = Path(os.environ["SUPERSET_HOME"])
SECRET_KEY = (HOME / "secret_key").read_text().strip()          # made on first start, kept in the volume
SQLALCHEMY_DATABASE_URI = f"sqlite:///{HOME}/superset.db?check_same_thread=false"
APP_NAME = "VEST Explorer"
ROW_LIMIT = SAMPLES_ROW_LIMIT = 10000
SQL_MAX_ROW = 100000
PREVENT_UNSAFE_DB_CONNECTIONS = False                            # DuckDB is a local file
FEATURE_FLAGS = {"DASHBOARD_RBAC": False, "ALERT_REPORTS": False}
WTF_CSRF_TIME_LIMIT = None

# Superset loads an analytics pixel from a third party. Block it in the browser.
from superset.config import TALISMAN_CONFIG  # noqa: E402
TALISMAN_CONFIG["content_security_policy"]["img-src"] = [s for s in TALISMAN_CONFIG["content_security_policy"]["img-src"] if "scarf" not in s]

RATELIMIT_STORAGE_URI = "memory://"
EXTRA_CATEGORICAL_COLOR_SCHEMES = [{"id": "vest", "description": "", "label": "VEST", "isDefault": True,
    "colors": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]}]
EXTRA_SEQUENTIAL_COLOR_SCHEMES = [{"id": "vest_status", "description": "Overdue, awaited, provisional, complete", "label": "VEST status", "isDefault": False,
    "isDiverging": False, "colors": ["#dc3c3d", "#d9d9d9", "#f2a600", "#257de0"]}]
