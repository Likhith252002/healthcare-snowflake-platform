"""
Layer 4 — Competitor exposure analysis for Revance.

Finds dermatologists and plastic surgeons in fact_payments who received
2023 Open Payments dollars from Allergan/AbbVie (Botox, Juvederm) or any
of Revance's competitive neuromodulator / dermal filler peers (Galderma,
Merz, Evolus). For each provider, computes:

  - Total $ from each competitor family
  - Total competitor exposure (sum across all competitors)
  - Competitor exposure score (% of aesthetic dollars that came from
    competitors vs. Revance itself)
  - Multi-competitor flag (paid by Allergan AND ≥ 1 other competitor)

The output table is sorted-ready for a Revance commercial team:
multi-competitor providers with high exposure are the highest-priority
flip targets — they're already paid to evaluate competitive products,
and they've shown willingness to engage with multiple manufacturers.

Output table:
    HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE
        physician_npi, provider_first_name, provider_last_name,
        provider_state, physician_specialty,
        allergan_amount, galderma_amount, merz_amount, evolus_amount,
        revance_amount, distinct_companies, total_aesthetic_amount,
        total_competitor_amount, competitor_exposure_score (%),
        multi_competitor_exposure (bool)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from snowflake.snowpark import Session  # noqa: E402

from config import SNOWFLAKE_CONFIG  # noqa: E402


# Competitor families — case-insensitive substring match on company_name.
# AbbVie acquired Allergan in 2020 so payments may appear under either name.
COMPETITOR_FAMILY_SQL = """
    CASE
        WHEN company_name ILIKE '%ALLERGAN%' OR company_name ILIKE '%ABBVIE%'
            THEN 'Allergan/AbbVie'
        WHEN company_name ILIKE '%GALDERMA%' THEN 'Galderma'
        WHEN company_name ILIKE '%MERZ%'     THEN 'Merz'
        WHEN company_name ILIKE '%EVOLUS%'   THEN 'Evolus'
        WHEN company_name ILIKE '%REVANCE%'  THEN 'Revance'
        ELSE NULL
    END
"""


def main() -> int:
    print("Connecting to Snowflake (Snowpark)...")
    session = Session.builder.configs(SNOWFLAKE_CONFIG).create()
    session.sql("USE WAREHOUSE COMPUTE_WH").collect()
    session.sql("USE DATABASE HEALTHCARE_DB").collect()

    create_sql = f"""
    CREATE OR REPLACE TABLE HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE AS
    WITH aesthetic_payments AS (
        SELECT
            physician_npi,
            provider_first_name,
            provider_last_name,
            provider_state,
            physician_specialty,
            company_name,
            payment_amount,
            {COMPETITOR_FAMILY_SQL} AS competitor_family
        FROM HEALTHCARE_DB.ANALYTICS.fact_payments
        WHERE (physician_specialty ILIKE '%DERMATOLOGY%'
               OR physician_specialty ILIKE '%PLASTIC SURGERY%')
          AND payment_amount IS NOT NULL
          AND payment_amount > 0
    ),
    filtered AS (
        SELECT * FROM aesthetic_payments WHERE competitor_family IS NOT NULL
    ),
    provider_family AS (
        SELECT
            physician_npi,
            ANY_VALUE(provider_first_name)  AS provider_first_name,
            ANY_VALUE(provider_last_name)   AS provider_last_name,
            ANY_VALUE(provider_state)       AS provider_state,
            ANY_VALUE(physician_specialty)  AS physician_specialty,
            competitor_family,
            SUM(payment_amount)             AS family_amount
        FROM filtered
        GROUP BY physician_npi, competitor_family
    ),
    pivoted AS (
        SELECT
            physician_npi,
            MAX(provider_first_name)  AS provider_first_name,
            MAX(provider_last_name)   AS provider_last_name,
            MAX(provider_state)       AS provider_state,
            MAX(physician_specialty)  AS physician_specialty,
            SUM(IFF(competitor_family = 'Allergan/AbbVie', family_amount, 0)) AS allergan_amount,
            SUM(IFF(competitor_family = 'Galderma',        family_amount, 0)) AS galderma_amount,
            SUM(IFF(competitor_family = 'Merz',            family_amount, 0)) AS merz_amount,
            SUM(IFF(competitor_family = 'Evolus',          family_amount, 0)) AS evolus_amount,
            SUM(IFF(competitor_family = 'Revance',         family_amount, 0)) AS revance_amount,
            COUNT(DISTINCT competitor_family)               AS distinct_companies,
            SUM(family_amount)                              AS total_aesthetic_amount
        FROM provider_family
        GROUP BY physician_npi
    )
    SELECT
        physician_npi,
        provider_first_name,
        provider_last_name,
        provider_state,
        physician_specialty,
        allergan_amount,
        galderma_amount,
        merz_amount,
        evolus_amount,
        revance_amount,
        distinct_companies,
        total_aesthetic_amount,
        (allergan_amount + galderma_amount + merz_amount + evolus_amount)
            AS total_competitor_amount,
        CASE WHEN total_aesthetic_amount > 0
             THEN ROUND(
                 (allergan_amount + galderma_amount + merz_amount + evolus_amount)
                 / total_aesthetic_amount * 100, 2)
             ELSE 0 END                                  AS competitor_exposure_score,
        IFF(allergan_amount > 0
            AND (galderma_amount > 0 OR merz_amount > 0 OR evolus_amount > 0),
            TRUE, FALSE)                                AS multi_competitor_exposure
    FROM pivoted
    WHERE (allergan_amount + galderma_amount + merz_amount + evolus_amount) > 0
    """

    print("Running competitor pivot + scoring query (CREATE TABLE AS)...")
    t0 = time.time()
    session.sql(create_sql).collect()
    print(f"  table built in {time.time()-t0:.1f}s")

    count = session.sql(
        "SELECT COUNT(*) FROM HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE"
    ).collect()[0][0]
    print(f"COMPETITOR_EXPOSURE row count: {count:,}")

    # Summary by family + multi-competitor cohort
    breakdown = session.sql("""
        SELECT
            COUNT(*)                                                AS providers,
            SUM(IFF(allergan_amount > 0, 1, 0))                     AS paid_by_allergan,
            SUM(IFF(galderma_amount > 0, 1, 0))                     AS paid_by_galderma,
            SUM(IFF(merz_amount > 0, 1, 0))                         AS paid_by_merz,
            SUM(IFF(evolus_amount > 0, 1, 0))                       AS paid_by_evolus,
            SUM(IFF(revance_amount > 0, 1, 0))                      AS paid_by_revance,
            SUM(IFF(multi_competitor_exposure, 1, 0))               AS multi_competitor_providers,
            ROUND(SUM(total_competitor_amount), 0)                  AS total_competitor_$,
            ROUND(AVG(competitor_exposure_score), 2)                AS avg_exposure_score
        FROM HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE
    """).collect()[0]
    print("\nCohort breakdown:")
    print(f"  providers receiving competitor money : {breakdown[0]:,}")
    print(f"  paid by Allergan/AbbVie               : {breakdown[1]:,}")
    print(f"  paid by Galderma                      : {breakdown[2]:,}")
    print(f"  paid by Merz                          : {breakdown[3]:,}")
    print(f"  paid by Evolus                        : {breakdown[4]:,}")
    print(f"  also paid by Revance                  : {breakdown[5]:,}")
    print(f"  multi-competitor (Allergan + other)   : {breakdown[6]:,}")
    print(f"  total competitor $ tracked            : ${int(breakdown[7]):,}")
    print(f"  avg competitor exposure score         : {breakdown[8]:.2f}%")

    print("\nTop 20 Revance sales targets (multi-competitor, by $ exposure):")
    top = session.sql("""
        SELECT
            provider_first_name || ' ' || provider_last_name AS provider,
            provider_state AS state,
            physician_specialty AS specialty,
            ROUND(allergan_amount, 0)                         AS allergan,
            ROUND(galderma_amount + merz_amount + evolus_amount, 0) AS other,
            ROUND(total_competitor_amount, 0)                 AS total,
            competitor_exposure_score                         AS exposure_pct
        FROM HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE
        WHERE multi_competitor_exposure = TRUE
        ORDER BY total_competitor_amount DESC
        LIMIT 20
    """).collect()
    for row in top:
        prov = (row[0] or "<unknown>").strip()
        state = row[1] or "--"
        spec = (row[2] or "")[:30]
        print(
            f"  {prov[:30]:<30} {state:<4} {spec:<30} "
            f"Allergan ${int(row[3]):>10,}  Other ${int(row[4]):>10,}  "
            f"Total ${int(row[5]):>10,}  exposure={row[6]}%"
        )

    session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
