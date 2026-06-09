"""
Process the raw source files for the Healthcare Provider Intelligence Platform.

This script does NOT download anything. Both source files are large and CMS
gates the bulk Open Payments download behind a click-through form, so the
user downloads them manually into ~/Downloads/ and this script:

  1. Finds the NPI Registry zip and the CMS Open Payments zip in ~/Downloads/
  2. Extracts them into data/npi_registry/ and data/cms_payments/
  3. Prints each CSV that lands, its size, and an approximate row count

Re-runnable: if the target directory already contains CSVs, extraction is
skipped and only the row-count summary runs. If a source zip is missing,
the script reports what it didn't find and moves on instead of crashing.

Usage:
    python ingestion/download_data.py
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pandas as pd
from tqdm import tqdm

PREVIEW_ROWS = 3
PREVIEW_COLS = 8   # number of columns to show inline per row in the preview

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
NPI_DIR = DATA_DIR / "npi_registry"
CMS_DIR = DATA_DIR / "cms_payments"

DOWNLOADS = Path.home() / "Downloads"

# NPI: exact filename the user is downloading.
NPI_ZIP_NAME = "NPPES_Data_Dissemination_June_2026_V2.zip"

# CMS Open Payments: filename varies by publication date, so search for the
# 2023 program-year archives in any of CMS's recent naming conventions.
CMS_ZIP_GLOBS = [
    "PGYR2023*.zip",
    "OP_PGYR2023*.zip",
    "OpenPaymentsData*PGYR2023*.zip",
    "OpenPayments*2023*.zip",
]


# ---------------------------------------------------------------------------

def find_in_downloads(pattern: str) -> list[Path]:
    """Return matching files in ~/Downloads sorted by mtime (newest first)."""
    return sorted(DOWNLOADS.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)


def unzip_into(zip_path: Path, target_dir: Path) -> list[Path]:
    """Extract `zip_path` into `target_dir` with a progress bar over members."""
    target_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    with zipfile.ZipFile(zip_path) as zf:
        members = zf.namelist()
        for m in tqdm(members, desc=f"Unzipping {zip_path.name}", unit="file"):
            zf.extract(m, target_dir)
            extracted.append(target_dir / m)
    return extracted


def fast_line_count(path: Path) -> int:
    """
    Count newlines in `path` with a 1 MB buffered byte scan — about 500 MB/s
    on a modern laptop, fast enough for the 10 GB NPI dump.
    """
    count = 0
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(1024 * 1024)
            if not buf:
                break
            count += buf.count(b"\n")
    return count


def list_csvs(target_dir: Path) -> list[Path]:
    """Find CSVs at the root of `target_dir` and one level deep."""
    direct = list(target_dir.glob("*.csv"))
    if direct:
        return sorted(direct)
    return sorted(target_dir.rglob("*.csv"))


def preview_csv(csv_path: Path) -> None:
    """
    Print column headers and the first PREVIEW_ROWS data rows for `csv_path`.
    Uses pandas only on the first few rows so this is fast even for the 10 GB
    NPI dump.
    """
    try:
        df = pd.read_csv(
            csv_path,
            nrows=PREVIEW_ROWS,
            dtype=str,
            low_memory=False,
            encoding_errors="replace",
        )
    except Exception as exc:
        print(f"      (preview failed: {exc})")
        return

    cols = list(df.columns)
    print(f"      Columns ({len(cols)} total):")
    # Wrap the column list at ~110 chars so it stays readable.
    line = "        "
    for i, c in enumerate(cols):
        token = c if i == 0 else f", {c}"
        if len(line) + len(token) > 110:
            print(line)
            line = "        " + c
        else:
            line += token
    if line.strip():
        print(line)

    print(f"      First {len(df)} rows (showing first {min(PREVIEW_COLS, len(cols))} columns):")
    shown_cols = cols[:PREVIEW_COLS]
    for ridx, (_, row) in enumerate(df.iterrows(), start=1):
        print(f"        Row {ridx}:")
        for c in shown_cols:
            val = row[c]
            if pd.isna(val):
                val_disp = "<NULL>"
            else:
                val_disp = str(val)
                if len(val_disp) > 60:
                    val_disp = val_disp[:57] + "..."
            print(f"          {c} = {val_disp}")
        if len(cols) > PREVIEW_COLS:
            print(f"          ... (+{len(cols) - PREVIEW_COLS} more columns)")


def summarize_csvs(target_dir: Path, label: str) -> None:
    csvs = list_csvs(target_dir)
    print(f"\n  {label} CSVs:")
    if not csvs:
        print("    (none found)")
        return
    for csv_path in csvs:
        size_mb = csv_path.stat().st_size / (1024 * 1024)
        print(f"\n    {'-' * 68}")
        print(f"    {csv_path.name}  ({size_mb:,.1f} MB)")
        print(f"    {'-' * 68}")
        print(f"    Counting rows ...", flush=True)
        rows = fast_line_count(csv_path)
        data_rows = max(rows - 1, 0)
        print(f"      Total: {data_rows:,} data rows ({rows:,} lines incl. header)")
        preview_csv(csv_path)


# ---------------------------------------------------------------------------

def process_archive(
    label: str,
    target_dir: Path,
    *,
    exact_name: str | None = None,
    globs: list[str] | None = None,
) -> bool:
    """
    Look for the archive in ~/Downloads, extract into `target_dir` (unless
    already extracted), then print the CSV summary. Returns True if there
    are CSVs in `target_dir` by the end, False otherwise.
    """
    target_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n[{label}]")

    # If the target already has CSVs, we don't need the zip at all.
    if list_csvs(target_dir):
        print(f"  Target {target_dir.relative_to(PROJECT_ROOT)} already populated — skipping extraction")
        summarize_csvs(target_dir, label)
        return True

    # Otherwise we need the zip.
    candidates: list[Path] = []
    if exact_name:
        p = DOWNLOADS / exact_name
        if p.exists():
            candidates.append(p)
    if globs:
        for g in globs:
            candidates.extend(find_in_downloads(g))

    if not candidates:
        looked = exact_name or " | ".join(globs or [])
        print(f"  Not found in {DOWNLOADS}: {looked}")
        print(f"  Place the zip there and re-run.")
        return False

    zip_path = candidates[0]
    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"  Found {zip_path.name} ({size_mb:,.1f} MB)")
    print(f"  Extracting into {target_dir.relative_to(PROJECT_ROOT)}")
    unzip_into(zip_path, target_dir)

    summarize_csvs(target_dir, label)
    return True


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Project data root : {DATA_DIR.relative_to(PROJECT_ROOT)}")
    print(f"Source folder     : {DOWNLOADS}")

    npi_ok = process_archive(
        "NPI Registry",
        NPI_DIR,
        exact_name=NPI_ZIP_NAME,
    )
    cms_ok = process_archive(
        "CMS Open Payments 2023",
        CMS_DIR,
        globs=CMS_ZIP_GLOBS,
    )

    print()
    if npi_ok and cms_ok:
        print("Both datasets are extracted and ready for ingestion.")
        return 0
    missing = []
    if not npi_ok:
        missing.append("NPI Registry")
    if not cms_ok:
        missing.append("CMS Open Payments")
    print(f"Still waiting on: {', '.join(missing)}. Re-run once downloads finish.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
