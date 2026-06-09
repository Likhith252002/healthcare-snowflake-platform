"""
Layer 4 — Payment anomaly detection (Isolation Forest).

Fits an unsupervised Isolation Forest over the provider feature_store to
flag NPIs whose payment-from-pharma footprint sits in the tails of the
distribution. These aren't fraud calls — they're providers whose payment
patterns diverge sharply from the population norm, which is exactly what
a commercial team or a compliance team wants surfaced.

Use cases:
  - Commercial: an unusually high-paid dermatologist who isn't on the
    Revance radar — worth a call.
  - Compliance: an unusually-frequent payment recipient relative to their
    specialty average — worth a closer look.

Output table:
    HEALTHCARE_DB.ML.PAYMENT_ANOMALIES
        npi VARCHAR, total_payment_amount FLOAT,
        total_general_payments FLOAT, total_research_payments FLOAT,
        unique_paying_companies NUMBER, anomaly_score FLOAT, is_anomaly BOOL
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from snowflake.snowpark import Session  # noqa: E402

from config import SNOWFLAKE_CONFIG  # noqa: E402

FEATURE_COLS = [
    "LOG_TOTAL_PAYMENT",
    "LOG_GENERAL",
    "LOG_RESEARCH",
    "UNIQUE_PAYING_COMPANIES",
    "PAYMENT_FREQUENCY_SCORE",
    "SPECIALTY_RISK_SCORE",
]


def main() -> int:
    print("Connecting to Snowflake (Snowpark)...")
    session = Session.builder.configs(SNOWFLAKE_CONFIG).create()
    session.sql("USE WAREHOUSE COMPUTE_WH").collect()
    session.sql("USE DATABASE HEALTHCARE_DB").collect()

    print("Loading HEALTHCARE_DB.ML.FEATURE_STORE...")
    t0 = time.time()
    df = session.table("HEALTHCARE_DB.ML.FEATURE_STORE").to_pandas()
    print(f"  {len(df):,} providers loaded in {time.time()-t0:.1f}s")

    # Log-scale heavy-tailed payment columns so the forest sees structure,
    # not just one cluster of zeros + extreme outliers.
    df["LOG_GENERAL"] = np.log1p(df["TOTAL_GENERAL_PAYMENTS"])
    df["LOG_RESEARCH"] = np.log1p(df["TOTAL_RESEARCH_PAYMENTS"])
    df["LOG_TOTAL_PAYMENT"] = np.log1p(df["TOTAL_PAYMENT_AMOUNT"])

    X = df[FEATURE_COLS].fillna(0).astype(float).values

    # contamination=0.01 → expect ~1% of providers to be flagged. Tunable.
    print("Fitting IsolationForest (n_estimators=100, contamination=0.01)...")
    t0 = time.time()
    iso = IsolationForest(
        n_estimators=100,
        contamination=0.01,
        random_state=42,
        n_jobs=-1,
    )
    iso.fit(X)
    print(f"  fit in {time.time()-t0:.1f}s")

    df["ANOMALY_SCORE"] = iso.decision_function(X)
    df["IS_ANOMALY"] = iso.predict(X) == -1

    n_anomaly = int(df["IS_ANOMALY"].sum())
    print(f"Anomalies flagged: {n_anomaly:,} of {len(df):,} "
          f"({n_anomaly/len(df)*100:.2f}%)")

    out = df[[
        "NPI", "TOTAL_PAYMENT_AMOUNT", "TOTAL_GENERAL_PAYMENTS",
        "TOTAL_RESEARCH_PAYMENTS", "UNIQUE_PAYING_COMPANIES",
        "ANOMALY_SCORE", "IS_ANOMALY",
    ]].copy()

    print("Writing HEALTHCARE_DB.ML.PAYMENT_ANOMALIES...")
    t0 = time.time()
    session.write_pandas(
        out,
        table_name="PAYMENT_ANOMALIES",
        database="HEALTHCARE_DB",
        schema="ML",
        auto_create_table=True,
        overwrite=True,
    )
    print(f"  wrote {len(out):,} rows in {time.time()-t0:.1f}s")

    print("\nTop 20 anomalies (lowest anomaly_score) with provider details:")
    top = session.sql("""
        SELECT
            a.NPI,
            p.FIRST_NAME || ' ' || p.LAST_NAME              AS provider,
            p.STATE                                         AS state,
            COALESCE(p.CREDENTIAL, '')                      AS credential,
            ROUND(a.TOTAL_PAYMENT_AMOUNT, 0)                AS total_payment,
            a.UNIQUE_PAYING_COMPANIES                       AS companies,
            ROUND(a.ANOMALY_SCORE, 4)                       AS anomaly_score
        FROM HEALTHCARE_DB.ML.PAYMENT_ANOMALIES a
        LEFT JOIN HEALTHCARE_DB.ANALYTICS.DIM_PROVIDERS p ON a.NPI = p.NPI
        WHERE a.IS_ANOMALY = TRUE
        ORDER BY a.ANOMALY_SCORE ASC
        LIMIT 20
    """).collect()
    for row in top:
        prov = (row[1] or "<unknown>").strip()
        state = row[2] or "--"
        cred = (row[3] or "")[:15]
        print(
            f"  NPI {row[0]:<12} {prov[:28]:<28} {state:<4} {cred:<15} "
            f"total=${int(row[4] or 0):>12,}  companies={int(row[5] or 0):>4}  "
            f"score={row[6]}"
        )

    count = session.sql(
        "SELECT COUNT(*) FROM HEALTHCARE_DB.ML.PAYMENT_ANOMALIES"
    ).collect()[0][0]
    print(f"\nFinal row count in PAYMENT_ANOMALIES: {count:,}")

    session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
