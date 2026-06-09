"""
Layer 2 — bulk-load the four core source CSVs into HEALTHCARE_DB.RAW.

Strategy
--------
PUT each file to a single named internal stage with AUTO_COMPRESS=TRUE (so the
Python connector gzips the file on the way up, saving network time), then run
COPY INTO with ON_ERROR=CONTINUE so a few malformed rows don't poison the
load.

Why every column is VARCHAR in RAW
-----------------------------------
The RAW layer is supposed to mirror the source faithfully, including its
quirks. Typing happens in dbt (Layer 3). Keeping RAW columns as VARCHAR means
the COPY INTO never rejects a row on a date or numeric parse error — we get
all 14.7M general-payment rows in even if a handful have stray characters.

Tables created
--------------
    RAW.NPI_PROVIDERS           — 9-column projection of npidata_pfile
    RAW.CMS_GENERAL_PAYMENTS    — full 91 cols
    RAW.CMS_RESEARCH_PAYMENTS   — full 252 cols
    RAW.CMS_OWNERSHIP_PAYMENTS  — full 30 cols
"""

from __future__ import annotations

import csv
import re
import sys
import time
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import snowflake.connector  # noqa: E402

from config import SNOWFLAKE_CONFIG  # noqa: E402

DATA_DIR = PROJECT_ROOT / "data"
DATABASE = "HEALTHCARE_DB"
SCHEMA = "RAW"
STAGE_NAME = "RAW_STAGE"
FILE_FORMAT = "RAW_CSV_FORMAT"

NPI_CSV          = DATA_DIR / "npi_registry" / "npidata_pfile_20050523-20260607.csv"
CMS_GENERAL_CSV  = DATA_DIR / "cms_payments"  / "OP_DTL_GNRL_PGYR2023_P01232026_01102026.csv"
CMS_RESEARCH_CSV = DATA_DIR / "cms_payments"  / "OP_DTL_RSRCH_PGYR2023_P01232026_01102026.csv"
CMS_OWNERSHIP_CSV = DATA_DIR / "cms_payments" / "OP_DTL_OWNRSHP_PGYR2023_P01232026_01102026.csv"


# --- NPI column projection ---------------------------------------------------
# Source column names exactly as they appear in the NPPES file header.
NPI_SOURCE_COLUMNS = [
    "NPI",
    "Entity Type Code",
    "Provider Last Name (Legal Name)",
    "Provider First Name",
    "Provider Credential Text",
    "Provider Business Practice Location Address State Name",
    "Healthcare Provider Taxonomy Code_1",
    "Is Sole Proprietor",
    "NPI Deactivation Date",
]
# Target column names in Snowflake.
NPI_TARGET_COLUMNS = [
    "NPI",
    "ENTITY_TYPE_CODE",
    "PROVIDER_LAST_NAME",
    "PROVIDER_FIRST_NAME",
    "PROVIDER_CREDENTIAL_TEXT",
    "PRACTICE_STATE",
    "TAXONOMY_CODE_1",
    "IS_SOLE_PROPRIETOR",
    "NPI_DEACTIVATION_DATE",
]


# ---------------------------------------------------------------------------

def log(msg: str = "") -> None:
    print(msg, flush=True)


def snake_upper(name: str) -> str:
    """Sanitize a free-text header into a Snowflake-safe identifier."""
    s = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").upper()
    if s and s[0].isdigit():
        s = "_" + s
    return s


def read_header(csv_path: Path) -> list[str]:
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
        return next(csv.reader(fh))


def varchar_ddl(headers: list[str]) -> str:
    """Build a VARCHAR-only column list from a CSV header, de-duping collisions."""
    seen: set[str] = set()
    cols: list[str] = []
    for h in headers:
        base = snake_upper(h)
        name = base
        suffix = 2
        while name in seen:
            name = f"{base}_{suffix}"
            suffix += 1
        seen.add(name)
        cols.append(f"{name} VARCHAR")
    return ",\n    ".join(cols)


def positions_of(headers: list[str], wanted: list[str]) -> list[int]:
    """1-indexed positions of wanted in headers (raises if any are missing)."""
    out: list[int] = []
    for col in wanted:
        try:
            out.append(headers.index(col) + 1)
        except ValueError:
            raise RuntimeError(
                f"Column not found in CSV header: {col!r}\n"
                f"First 10 headers: {headers[:10]}"
            )
    return out


# ---------------------------------------------------------------------------

def setup_stage_and_format(cur) -> None:
    log("Creating file format and stage...")
    cur.execute(
        f"""
        CREATE OR REPLACE FILE FORMAT {FILE_FORMAT}
            TYPE = CSV
            FIELD_DELIMITER = ','
            SKIP_HEADER = 1
            FIELD_OPTIONALLY_ENCLOSED_BY = '"'
            TRIM_SPACE = TRUE
            NULL_IF = ('')
            EMPTY_FIELD_AS_NULL = TRUE
            ENCODING = 'UTF8'
            REPLACE_INVALID_CHARACTERS = TRUE
            ESCAPE_UNENCLOSED_FIELD = NONE
        """
    )
    cur.execute(
        f"CREATE STAGE IF NOT EXISTS {STAGE_NAME} FILE_FORMAT = {FILE_FORMAT}"
    )
    log(f"  Stage {DATABASE}.{SCHEMA}.{STAGE_NAME} ready")


def put_file(cur, csv_path: Path) -> str:
    """
    PUT a local file to the stage. If a pre-gzipped sibling (<csv>.csv.gz)
    exists, upload that instead with AUTO_COMPRESS=FALSE — the Snowflake
    connector's single-thread compression is the bottleneck for files >1 GB,
    so pre-compressing with multi-threaded pigz is dramatically faster.

    Returns the staged filename (always ends with .gz).
    """
    gz_path = csv_path.parent / (csv_path.name + ".gz")
    if gz_path.exists():
        upload_path = gz_path
        auto_compress = "FALSE"
        staged_name = gz_path.name
        note = "pre-compressed"
    else:
        upload_path = csv_path
        auto_compress = "TRUE"
        staged_name = f"{csv_path.name}.gz"
        note = "compressing on upload"

    size_gb = upload_path.stat().st_size / (1024 ** 3)
    log(f"  PUT {upload_path.name} ({size_gb:.2f} GB) to @{STAGE_NAME}/ "
        f"[{note}, AUTO_COMPRESS={auto_compress}]...")
    t0 = time.time()
    cur.execute(
        f"PUT 'file://{upload_path}' @{STAGE_NAME}/ "
        f"AUTO_COMPRESS={auto_compress} OVERWRITE=TRUE PARALLEL=8"
    )
    rows = cur.fetchall()
    dt = time.time() - t0
    for row in rows:
        src, tgt, src_size, tgt_size, *_, status, _enc, _msg = (list(row) + [""])[:9]
        try:
            tgt_gb = float(tgt_size) / (1024 ** 3)
        except (TypeError, ValueError):
            tgt_gb = 0.0
        log(f"    PUT {src} -> {tgt}  ({tgt_gb:.2f} GB on stage)  status={status}  {dt:.1f}s")
    return staged_name


def copy_into(
    cur, *, table: str, staged_file: str,
    select_expr: str | None = None,
    target_columns: list[str] | None = None,
) -> int:
    """Run COPY INTO. Returns rows_loaded reported by Snowflake."""
    log(f"  COPY INTO {table} (ON_ERROR=CONTINUE)...")
    t0 = time.time()
    if select_expr is not None:
        cols = ", ".join(target_columns or [])
        sql = f"""
            COPY INTO {table} ({cols})
            FROM (
                SELECT {select_expr}
                FROM @{STAGE_NAME}/{staged_file}
            )
            FILE_FORMAT = (FORMAT_NAME = '{FILE_FORMAT}')
            ON_ERROR = CONTINUE
            FORCE = TRUE
        """
    else:
        sql = f"""
            COPY INTO {table}
            FROM @{STAGE_NAME}/{staged_file}
            FILE_FORMAT = (FORMAT_NAME = '{FILE_FORMAT}')
            ON_ERROR = CONTINUE
            FORCE = TRUE
        """
    cur.execute(sql)
    result = cur.fetchall()
    dt = time.time() - t0
    log(f"  COPY done in {dt:.1f}s")
    rows_loaded_total = 0
    for row in result:
        # COPY result columns:
        #   0 file, 1 status, 2 rows_parsed, 3 rows_loaded,
        #   4 error_limit, 5 errors_seen, 6 first_error, ...
        file_, status, parsed, loaded, _err_limit, errors_seen, first_error = row[:7]
        try:
            rows_loaded_total += int(loaded or 0)
        except (TypeError, ValueError):
            pass
        log(
            f"    file={file_} status={status} parsed={int(parsed or 0):,} "
            f"loaded={int(loaded or 0):,} errors_seen={int(errors_seen or 0):,}"
        )
        if errors_seen and first_error:
            log(f"    first_error: {first_error}")
    return rows_loaded_total


def load_table(
    cur, *, label: str, table: str, csv_path: Path, ddl: str,
    select_expr: str | None = None,
    target_columns: list[str] | None = None,
) -> int:
    log("")
    log("=" * 72)
    log(f">>> START: {table}")
    log("=" * 72)
    log(f"  {label}")
    log(f"  Source: {csv_path.name}")

    if not csv_path.exists():
        log(f">>> ERROR: {table} — source file missing: {csv_path}")
        return 0

    try:
        log(f"  Creating table {DATABASE}.{SCHEMA}.{table}...")
        cur.execute(f"CREATE OR REPLACE TABLE {table} (\n    {ddl}\n)")
        staged = put_file(cur, csv_path)
        copy_into(
            cur,
            table=table,
            staged_file=staged,
            select_expr=select_expr,
            target_columns=target_columns,
        )
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        total = int(cur.fetchone()[0])
        log(f">>> DONE: {table} — {total:,} rows")
        return total
    except Exception as exc:
        log(f">>> ERROR: {table} — {type(exc).__name__}: {exc}")
        traceback.print_exc()
        return 0


# ---------------------------------------------------------------------------

def main() -> int:
    log(f"Connecting to Snowflake account {SNOWFLAKE_CONFIG['account']}...")
    conn = snowflake.connector.connect(**SNOWFLAKE_CONFIG)
    cur = conn.cursor()

    try:
        cur.execute("USE ROLE ACCOUNTADMIN")
        cur.execute(f"USE WAREHOUSE {SNOWFLAKE_CONFIG['warehouse']}")
        cur.execute(f"USE DATABASE {DATABASE}")
        cur.execute(f"USE SCHEMA {SCHEMA}")
        log(f"Context: ROLE=ACCOUNTADMIN WH={SNOWFLAKE_CONFIG['warehouse']} "
            f"DB={DATABASE} SCHEMA={SCHEMA}")

        setup_stage_and_format(cur)

        results: dict[str, int] = {}

        # --- 1. NPI Providers (column projection) ----------------------
        npi_headers = read_header(NPI_CSV)
        npi_positions = positions_of(npi_headers, NPI_SOURCE_COLUMNS)
        npi_select = ", ".join(f"${p}" for p in npi_positions)
        npi_ddl = ",\n    ".join(f"{c} VARCHAR" for c in NPI_TARGET_COLUMNS)
        log("")
        log(f"NPI column projection: {dict(zip(NPI_SOURCE_COLUMNS, npi_positions))}")
        results["NPI_PROVIDERS"] = load_table(
            cur,
            label="NPI Registry — provider master (9 columns projected from 330)",
            table="NPI_PROVIDERS",
            csv_path=NPI_CSV,
            ddl=npi_ddl,
            select_expr=npi_select,
            target_columns=NPI_TARGET_COLUMNS,
        )

        # --- 2. CMS General Payments ----------------------------------
        gen_headers = read_header(CMS_GENERAL_CSV)
        results["CMS_GENERAL_PAYMENTS"] = load_table(
            cur,
            label="CMS Open Payments 2023 — General Payments (full 91 cols)",
            table="CMS_GENERAL_PAYMENTS",
            csv_path=CMS_GENERAL_CSV,
            ddl=varchar_ddl(gen_headers),
        )

        # --- 3. CMS Research Payments ---------------------------------
        rsr_headers = read_header(CMS_RESEARCH_CSV)
        results["CMS_RESEARCH_PAYMENTS"] = load_table(
            cur,
            label="CMS Open Payments 2023 — Research Payments (full 252 cols)",
            table="CMS_RESEARCH_PAYMENTS",
            csv_path=CMS_RESEARCH_CSV,
            ddl=varchar_ddl(rsr_headers),
        )

        # --- 4. CMS Ownership Payments --------------------------------
        own_headers = read_header(CMS_OWNERSHIP_CSV)
        results["CMS_OWNERSHIP_PAYMENTS"] = load_table(
            cur,
            label="CMS Open Payments 2023 — Ownership / Investment Interests (full 30 cols)",
            table="CMS_OWNERSHIP_PAYMENTS",
            csv_path=CMS_OWNERSHIP_CSV,
            ddl=varchar_ddl(own_headers),
        )

        # --- Final summary --------------------------------------------
        log("")
        log("=" * 72)
        log(">>> ALL DONE")
        log("=" * 72)
        for table, total in results.items():
            log(f"  {table:<28} {total:>15,} rows")
        return 0

    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
