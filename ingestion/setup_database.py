"""
Provision the Snowflake database, schemas, and warehouse for the platform.

Creates the four-schema architecture the rest of the project depends on:

    HEALTHCARE_DB
        RAW         — landed source data (NPI rows, CMS payment rows)
        ANALYTICS   — dbt-built dimensional + reporting models
        ML          — feature tables, training data, model artifacts
        SERVING     — denormalized tables the Streamlit dashboard reads

Idempotent: every CREATE uses IF NOT EXISTS so you can re-run safely.
Uses ACCOUNTADMIN because we touch warehouse + database DDL.

Usage:
    python ingestion/setup_database.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the project root importable so `from config import ...` works
# regardless of where the script is invoked from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import snowflake.connector  # noqa: E402

from config import SNOWFLAKE_CONFIG  # noqa: E402

DATABASE = "HEALTHCARE_DB"
SCHEMAS = ["RAW", "ANALYTICS", "ML", "SERVING"]
WAREHOUSE = "COMPUTE_WH"
WAREHOUSE_SIZE = "X-SMALL"


def main() -> int:
    print(f"Connecting to Snowflake account {SNOWFLAKE_CONFIG['account']}...")
    # Override database/schema in the bootstrap connection — they may not
    # exist yet. We connect bare and let the DDL below create them.
    bootstrap_config = {
        k: v for k, v in SNOWFLAKE_CONFIG.items()
        if k not in ("database", "schema")
    }
    conn = snowflake.connector.connect(**bootstrap_config)
    cur = conn.cursor()

    try:
        cur.execute("USE ROLE ACCOUNTADMIN")
        print("Using role ACCOUNTADMIN")

        # --- Warehouse -----------------------------------------------------
        cur.execute(
            f"""
            CREATE WAREHOUSE IF NOT EXISTS {WAREHOUSE}
                WITH WAREHOUSE_SIZE = '{WAREHOUSE_SIZE}'
                AUTO_SUSPEND = 60
                AUTO_RESUME = TRUE
                INITIALLY_SUSPENDED = TRUE
                COMMENT = 'Healthcare Provider Intelligence Platform — default compute'
            """
        )
        print(f"Warehouse {WAREHOUSE} ready ({WAREHOUSE_SIZE}, 60s auto-suspend)")
        cur.execute(f"USE WAREHOUSE {WAREHOUSE}")

        # --- Database ------------------------------------------------------
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS {DATABASE} "
            "COMMENT = 'Healthcare Provider Intelligence Platform'"
        )
        print(f"Database {DATABASE} ready")
        cur.execute(f"USE DATABASE {DATABASE}")

        # --- Schemas -------------------------------------------------------
        schema_comments = {
            "RAW":       "Landed source data — NPI Registry, CMS Open Payments",
            "ANALYTICS": "dbt-built dimensional + reporting models",
            "ML":        "Feature tables, training sets, model artifacts",
            "SERVING":   "Denormalized tables the dashboard reads from",
        }
        for schema in SCHEMAS:
            cur.execute(
                f"CREATE SCHEMA IF NOT EXISTS {schema} "
                f"COMMENT = '{schema_comments[schema]}'"
            )
            print(f"  Schema {DATABASE}.{schema} ready")

        # --- Summary -------------------------------------------------------
        print("\nObject summary")
        print("-" * 60)
        cur.execute(f"SHOW SCHEMAS IN DATABASE {DATABASE}")
        rows = cur.fetchall()
        # SHOW SCHEMAS columns: created_on, name, ..., comment
        name_col = [d[0] for d in cur.description].index("name")
        comment_col = [d[0] for d in cur.description].index("comment")
        for row in rows:
            print(f"  {row[name_col]:<14} — {row[comment_col]}")

        cur.execute("SHOW WAREHOUSES LIKE %s", (WAREHOUSE,))
        wh_rows = cur.fetchall()
        if wh_rows:
            wh_name_col = [d[0] for d in cur.description].index("name")
            wh_size_col = [d[0] for d in cur.description].index("size")
            wh_state_col = [d[0] for d in cur.description].index("state")
            r = wh_rows[0]
            print(
                f"\n  Warehouse {r[wh_name_col]} "
                f"size={r[wh_size_col]} state={r[wh_state_col]}"
            )

        print("\nSetup complete.")
        return 0

    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
