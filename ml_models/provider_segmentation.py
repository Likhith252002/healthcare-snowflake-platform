"""
Layer 4 — Provider segmentation via KMeans.

Clusters the ~934K providers in HEALTHCARE_DB.ML.FEATURE_STORE into four
commercial segments. The labels are not arbitrary — they come from how the
centroids actually sit in payment space:

  KOL       — high total payment AND high company diversity
              (the Key Opinion Leaders pharma pays widely)
  Loyalist  — high total payment but LOW company diversity
              (brand-anchored; hardest to flip)
  Growth    — moderate payments, moderate diversity
              (the expansion tier — easiest to grow with a new product)
  Dormant   — low across the board
              (need re-engagement before any commercial pitch)

For Revance specifically, the KOL + Growth segments are the dominant pitch
targets. Loyalists are usually locked into Allergan. Dormant providers are
re-engagement candidates rather than first-call targets.

Output table:
    HEALTHCARE_DB.ML.PROVIDER_SEGMENTS
        npi VARCHAR, cluster_id INT, segment VARCHAR,
        total_payment_amount FLOAT, unique_paying_companies NUMBER
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from snowflake.snowpark import Session  # noqa: E402

from config import SNOWFLAKE_CONFIG  # noqa: E402

FEATURE_COLS = [
    "LOG_GENERAL",
    "LOG_RESEARCH",
    "LOG_TOTAL",
    "UNIQUE_PAYING_COMPANIES",
    "PAYMENT_FREQUENCY_SCORE",
    "SPECIALTY_RISK_SCORE",
]


def label_clusters(centroids: pd.DataFrame) -> dict[int, str]:
    """
    Map raw KMeans cluster IDs (0-3) to business labels by reading centroids.

    KMeans returns clusters in arbitrary order. We don't trust the numeric ID
    to mean anything — instead we look at where each centroid sits in
    (LOG_TOTAL, UNIQUE_PAYING_COMPANIES) space and assign labels accordingly:

      1. Rank clusters by LOG_TOTAL (proxy for total payment dollars).
      2. Of the top 2 by dollars, the one with higher company diversity
         is the KOL; the lower-diversity one is the Loyalist.
      3. The lowest-dollar cluster is Dormant.
      4. The remaining middle cluster is Growth.
    """
    ranked = centroids.sort_values("LOG_TOTAL", ascending=False)
    top_two = list(ranked.head(2).index)
    diversities = centroids.loc[top_two, "UNIQUE_PAYING_COMPANIES"]
    kol_id = diversities.idxmax()
    loyalist_id = diversities.idxmin()
    dormant_id = ranked.tail(1).index[0]
    used = {kol_id, loyalist_id, dormant_id}
    growth_id = next(i for i in centroids.index if i not in used)
    return {
        int(kol_id): "KOL",
        int(loyalist_id): "Loyalist",
        int(dormant_id): "Dormant",
        int(growth_id): "Growth",
    }


def main() -> int:
    print("Connecting to Snowflake (Snowpark)...")
    session = Session.builder.configs(SNOWFLAKE_CONFIG).create()
    session.sql("USE WAREHOUSE COMPUTE_WH").collect()
    session.sql("USE DATABASE HEALTHCARE_DB").collect()

    print("Loading HEALTHCARE_DB.ML.FEATURE_STORE...")
    t0 = time.time()
    df = session.table("HEALTHCARE_DB.ML.FEATURE_STORE").to_pandas()
    print(f"  {len(df):,} providers loaded in {time.time()-t0:.1f}s, "
          f"{len(df.columns)} columns")

    # Log-scale skewed payment columns. Without this, KMeans is dominated by
    # the one $10M outlier and everyone else clusters into one giant blob.
    df["LOG_GENERAL"] = np.log1p(df["TOTAL_GENERAL_PAYMENTS"])
    df["LOG_RESEARCH"] = np.log1p(df["TOTAL_RESEARCH_PAYMENTS"])
    df["LOG_TOTAL"] = np.log1p(df["TOTAL_PAYMENT_AMOUNT"])

    X = df[FEATURE_COLS].fillna(0).astype(float).values

    print("Standardizing features...")
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    print("Fitting KMeans (n_clusters=4, n_init=10)...")
    t0 = time.time()
    km = KMeans(n_clusters=4, n_init=10, random_state=42)
    cluster_ids = km.fit_predict(X_scaled)
    print(f"  KMeans fit in {time.time()-t0:.1f}s, inertia={km.inertia_:.1f}")

    centroids_orig = scaler.inverse_transform(km.cluster_centers_)
    centroids_df = pd.DataFrame(centroids_orig, columns=FEATURE_COLS)
    centroids_df.index.name = "cluster_id"

    print("\nCluster centroids (original feature scale):")
    print(centroids_df.round(2).to_string())

    label_map = label_clusters(centroids_df)
    print("\nCluster → segment mapping:")
    for cid, label in sorted(label_map.items()):
        print(f"  cluster {cid} → {label}")

    df["CLUSTER_ID"] = cluster_ids.astype(int)
    df["SEGMENT"] = pd.Series(cluster_ids).map(label_map).values

    out = df[[
        "NPI", "CLUSTER_ID", "SEGMENT",
        "TOTAL_PAYMENT_AMOUNT", "UNIQUE_PAYING_COMPANIES",
    ]].copy()

    print("\nWriting HEALTHCARE_DB.ML.PROVIDER_SEGMENTS...")
    t0 = time.time()
    session.write_pandas(
        out,
        table_name="PROVIDER_SEGMENTS",
        database="HEALTHCARE_DB",
        schema="ML",
        auto_create_table=True,
        overwrite=True,
    )
    print(f"  wrote {len(out):,} rows in {time.time()-t0:.1f}s")

    summary = (
        df.groupby("SEGMENT")
        .agg(
            providers=("NPI", "count"),
            avg_payment=("TOTAL_PAYMENT_AMOUNT", "mean"),
            median_payment=("TOTAL_PAYMENT_AMOUNT", "median"),
            avg_companies=("UNIQUE_PAYING_COMPANIES", "mean"),
        )
        .round(2)
        .sort_values("avg_payment", ascending=False)
    )
    print("\nSegment summary:")
    print(summary.to_string())

    count = session.sql(
        "SELECT COUNT(*) FROM HEALTHCARE_DB.ML.PROVIDER_SEGMENTS"
    ).collect()[0][0]
    print(f"\nFinal row count in PROVIDER_SEGMENTS: {count:,}")

    session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
