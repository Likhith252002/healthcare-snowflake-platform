/* =========================================================================
   Healthcare Provider Intelligence Platform — scheduled refresh tasks
   =========================================================================

   Three tasks: daily ingest refresh, weekly analytics refresh, daily anomaly
   refresh. All tasks live in HEALTHCARE_DB.RAW (the "control" schema for
   scheduling) and operate on objects across RAW / ANALYTICS / ML.

   Install once:
       snowsql -f tasks/snowflake_tasks.sql
   Or paste the whole file into a Snowflake worksheet.

   Pause / resume:
       ALTER TASK <name> SUSPEND;
       ALTER TASK <name> RESUME;
   Check next run:
       SELECT name, schedule, state, NEXT_SCHEDULED_TIME(name)
       FROM   INFORMATION_SCHEMA.TASKS
       WHERE  database_name = 'HEALTHCARE_DB';
   ========================================================================= */

USE ROLE ACCOUNTADMIN;
USE WAREHOUSE COMPUTE_WH;
USE DATABASE HEALTHCARE_DB;
USE SCHEMA RAW;


-- =========================================================================
-- 1) TASK_REFRESH_RAW_DAILY
--    Reloads RAW tables from whatever has landed on @RAW_STAGE.
--
--    Pattern: in production a Snowpipe + auto-ingest setup would
--    continuously land new files on the stage. This task is the catch-all
--    that picks up any file that auto-ingest missed (or that was uploaded
--    manually) and idempotently merges it in.
--
--    ON_ERROR = CONTINUE so one malformed row doesn't halt the refresh.
--    FORCE = TRUE so already-loaded files re-load (idempotent CTAS-style).
-- =========================================================================

CREATE OR REPLACE TASK TASK_REFRESH_RAW_DAILY
    WAREHOUSE = COMPUTE_WH
    SCHEDULE  = 'USING CRON 0 2 * * * UTC'    -- 02:00 UTC every day
    COMMENT   = 'Daily refresh of HEALTHCARE_DB.RAW from @RAW_STAGE'
AS
BEGIN
    -- NPI Registry --------------------------------------------------------
    COPY INTO HEALTHCARE_DB.RAW.NPI_PROVIDERS
        (NPI, ENTITY_TYPE_CODE, PROVIDER_LAST_NAME, PROVIDER_FIRST_NAME,
         PROVIDER_CREDENTIAL_TEXT, PRACTICE_STATE, TAXONOMY_CODE_1,
         IS_SOLE_PROPRIETOR, NPI_DEACTIVATION_DATE)
    FROM (
        SELECT $1, $2, $6, $7, $11, $32, $48, $308, $40
        FROM @HEALTHCARE_DB.RAW.RAW_STAGE
        (PATTERN => '.*npidata_pfile.*\\.csv\\.gz')
    )
    FILE_FORMAT = (FORMAT_NAME = 'HEALTHCARE_DB.RAW.RAW_CSV_FORMAT')
    ON_ERROR    = CONTINUE
    FORCE       = TRUE;

    -- CMS General Payments ------------------------------------------------
    COPY INTO HEALTHCARE_DB.RAW.CMS_GENERAL_PAYMENTS
    FROM   @HEALTHCARE_DB.RAW.RAW_STAGE
    PATTERN     = '.*OP_DTL_GNRL_PGYR.*\\.csv\\.gz'
    FILE_FORMAT = (FORMAT_NAME = 'HEALTHCARE_DB.RAW.RAW_CSV_FORMAT')
    ON_ERROR    = CONTINUE
    FORCE       = TRUE;

    -- CMS Research Payments -----------------------------------------------
    COPY INTO HEALTHCARE_DB.RAW.CMS_RESEARCH_PAYMENTS
    FROM   @HEALTHCARE_DB.RAW.RAW_STAGE
    PATTERN     = '.*OP_DTL_RSRCH_PGYR.*\\.csv\\.gz'
    FILE_FORMAT = (FORMAT_NAME = 'HEALTHCARE_DB.RAW.RAW_CSV_FORMAT')
    ON_ERROR    = CONTINUE
    FORCE       = TRUE;

    -- CMS Ownership -------------------------------------------------------
    COPY INTO HEALTHCARE_DB.RAW.CMS_OWNERSHIP_PAYMENTS
    FROM   @HEALTHCARE_DB.RAW.RAW_STAGE
    PATTERN     = '.*OP_DTL_OWNRSHP_PGYR.*\\.csv\\.gz'
    FILE_FORMAT = (FORMAT_NAME = 'HEALTHCARE_DB.RAW.RAW_CSV_FORMAT')
    ON_ERROR    = CONTINUE
    FORCE       = TRUE;
END;


-- =========================================================================
-- 2) TASK_REFRESH_ANALYTICS_WEEKLY
--    Rebuilds the dbt-managed analytics + ml tables on a weekly schedule.
--
--    In a real deployment, dbt itself would run on an external schedule
--    (dbt Cloud / Airflow). To run the same logic *natively* in Snowflake,
--    we mirror the dbt SQL as CTAS statements. The materialized models
--    here stay in lockstep with dbt_models/*.sql — update both when you
--    change a transformation.
-- =========================================================================

CREATE OR REPLACE TASK TASK_REFRESH_ANALYTICS_WEEKLY
    WAREHOUSE = COMPUTE_WH
    SCHEDULE  = 'USING CRON 0 4 * * SUN UTC'   -- Sunday 04:00 UTC
    AFTER     = TASK_REFRESH_RAW_DAILY          -- run after the latest RAW finishes
    COMMENT   = 'Weekly rebuild of ANALYTICS.dim_providers, fact_payments, ML.feature_store'
AS
BEGIN
    -- dim_providers -------------------------------------------------------
    CREATE OR REPLACE TABLE HEALTHCARE_DB.ANALYTICS.DIM_PROVIDERS AS
    WITH stg_providers AS (
        SELECT
            TRIM(NPI)                                  AS npi,
            TRIM(ENTITY_TYPE_CODE)                     AS entity_type,
            UPPER(TRIM(PROVIDER_LAST_NAME))            AS last_name,
            UPPER(TRIM(PROVIDER_FIRST_NAME))           AS first_name,
            UPPER(TRIM(PROVIDER_CREDENTIAL_TEXT))      AS credential,
            UPPER(TRIM(PRACTICE_STATE))                AS state,
            TRIM(TAXONOMY_CODE_1)                      AS taxonomy_code,
            UPPER(TRIM(IS_SOLE_PROPRIETOR))            AS is_sole_proprietor
        FROM HEALTHCARE_DB.RAW.NPI_PROVIDERS
        WHERE NPI IS NOT NULL
          AND LENGTH(TRIM(NPI)) > 0
          AND (NPI_DEACTIVATION_DATE IS NULL OR TRIM(NPI_DEACTIVATION_DATE) = '')
    ),
    payments_combined AS (
        SELECT TRIM(COVERED_RECIPIENT_NPI) AS physician_npi,
               TRY_CAST(TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS AS FLOAT) AS payment_amount,
               TRIM(APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME) AS company_name
        FROM HEALTHCARE_DB.RAW.CMS_GENERAL_PAYMENTS
        WHERE COVERED_RECIPIENT_NPI IS NOT NULL
        UNION ALL
        SELECT TRIM(COVERED_RECIPIENT_NPI),
               TRY_CAST(TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS AS FLOAT),
               TRIM(APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME)
        FROM HEALTHCARE_DB.RAW.CMS_RESEARCH_PAYMENTS
        WHERE COVERED_RECIPIENT_NPI IS NOT NULL
    ),
    payment_summary AS (
        SELECT physician_npi,
               COUNT(*)                              AS total_payments_received,
               SUM(payment_amount)                   AS total_payment_amount,
               COUNT(DISTINCT company_name)          AS unique_companies,
               AVG(payment_amount)                   AS avg_payment_amount
        FROM payments_combined
        WHERE payment_amount > 0
        GROUP BY physician_npi
    ),
    ranked AS (
        SELECT p.*,
               COALESCE(ps.total_payments_received, 0) AS total_payments_received,
               COALESCE(ps.total_payment_amount, 0)    AS total_payment_amount,
               COALESCE(ps.unique_companies, 0)        AS unique_companies,
               COALESCE(ps.avg_payment_amount, 0)      AS avg_payment_amount,
               PERCENT_RANK() OVER (ORDER BY COALESCE(ps.total_payment_amount, 0))
                                                       AS payment_percentile
        FROM   stg_providers p
        LEFT   JOIN payment_summary ps ON p.npi = ps.physician_npi
    )
    SELECT
        npi, entity_type, last_name, first_name, credential, state,
        taxonomy_code, is_sole_proprietor,
        total_payments_received, total_payment_amount,
        unique_companies, avg_payment_amount,
        IFF(payment_percentile >= 0.80, TRUE, FALSE) AS high_value_provider
    FROM ranked;

    -- fact_payments -------------------------------------------------------
    CREATE OR REPLACE TABLE HEALTHCARE_DB.ANALYTICS.FACT_PAYMENTS AS
    WITH general AS (
        SELECT
            'General'                                            AS payment_type,
            TRIM(COVERED_RECIPIENT_NPI)                          AS physician_npi,
            TRIM(APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME) AS company_name,
            TRY_CAST(TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS AS FLOAT) AS payment_amount,
            TRY_TO_DATE(DATE_OF_PAYMENT, 'MM/DD/YYYY')           AS payment_date,
            TRIM(NATURE_OF_PAYMENT_OR_TRANSFER_OF_VALUE)         AS nature_of_payment,
            UPPER(TRIM(RECIPIENT_CITY))                          AS city,
            UPPER(TRIM(RECIPIENT_STATE))                         AS recipient_state,
            TRIM(COVERED_RECIPIENT_SPECIALTY_1)                  AS physician_specialty
        FROM HEALTHCARE_DB.RAW.CMS_GENERAL_PAYMENTS
        WHERE COVERED_RECIPIENT_NPI IS NOT NULL
          AND TRY_CAST(TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS AS FLOAT) > 0
    ),
    research AS (
        SELECT
            'Research',
            TRIM(COVERED_RECIPIENT_NPI),
            TRIM(APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME),
            TRY_CAST(TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS AS FLOAT),
            TRY_TO_DATE(DATE_OF_PAYMENT, 'MM/DD/YYYY'),
            'Research Funding',
            UPPER(TRIM(RECIPIENT_CITY)),
            UPPER(TRIM(RECIPIENT_STATE)),
            TRIM(COVERED_RECIPIENT_SPECIALTY_1)
        FROM HEALTHCARE_DB.RAW.CMS_RESEARCH_PAYMENTS
        WHERE COVERED_RECIPIENT_NPI IS NOT NULL
          AND TRY_CAST(TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS AS FLOAT) > 0
    ),
    unioned AS (
        SELECT * FROM general UNION ALL SELECT * FROM research
    )
    SELECT
        u.payment_type, u.physician_npi, u.company_name, u.payment_amount,
        u.payment_date, u.nature_of_payment, u.city, u.recipient_state,
        u.physician_specialty,
        p.last_name        AS provider_last_name,
        p.first_name       AS provider_first_name,
        p.credential       AS provider_credential,
        p.taxonomy_code    AS provider_taxonomy_code,
        p.state            AS provider_state
    FROM unioned u
    LEFT JOIN HEALTHCARE_DB.ANALYTICS.DIM_PROVIDERS p
      ON u.physician_npi = p.npi;
END;


-- =========================================================================
-- 3) Stored procedure + task for anomaly detection
--
--    Snowflake Tasks can't run sklearn directly, but they can call a
--    Python stored procedure that imports sklearn from Snowflake's
--    Anaconda channel. The proc loads HEALTHCARE_DB.ML.FEATURE_STORE,
--    fits IsolationForest, and writes back PAYMENT_ANOMALIES.
--
--    Requirements: ACCEPT the Snowflake Anaconda Terms once per account
--    (one-time UI click), and the COMPUTE_WH warehouse must be unsuspended
--    when the task fires.
-- =========================================================================

CREATE OR REPLACE PROCEDURE HEALTHCARE_DB.ML.REFRESH_PAYMENT_ANOMALIES()
    RETURNS STRING
    LANGUAGE PYTHON
    RUNTIME_VERSION = '3.11'
    PACKAGES = ('snowflake-snowpark-python', 'scikit-learn', 'pandas', 'numpy')
    HANDLER = 'main'
AS
$$
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

def main(session):
    df = session.table("HEALTHCARE_DB.ML.FEATURE_STORE").to_pandas()
    df["LOG_GENERAL"]      = np.log1p(df["TOTAL_GENERAL_PAYMENTS"])
    df["LOG_RESEARCH"]     = np.log1p(df["TOTAL_RESEARCH_PAYMENTS"])
    df["LOG_TOTAL_PAYMENT"] = np.log1p(df["TOTAL_PAYMENT_AMOUNT"])

    feature_cols = [
        "LOG_TOTAL_PAYMENT", "LOG_GENERAL", "LOG_RESEARCH",
        "UNIQUE_PAYING_COMPANIES", "PAYMENT_FREQUENCY_SCORE",
        "SPECIALTY_RISK_SCORE",
    ]
    X = df[feature_cols].fillna(0).astype(float).values
    iso = IsolationForest(n_estimators=100, contamination=0.01,
                          random_state=42, n_jobs=-1).fit(X)
    df["ANOMALY_SCORE"] = iso.decision_function(X)
    df["IS_ANOMALY"]    = iso.predict(X) == -1

    out = df[[
        "NPI", "TOTAL_PAYMENT_AMOUNT", "TOTAL_GENERAL_PAYMENTS",
        "TOTAL_RESEARCH_PAYMENTS", "UNIQUE_PAYING_COMPANIES",
        "ANOMALY_SCORE", "IS_ANOMALY",
    ]]
    sdf = session.create_dataframe(out)
    sdf.write.mode("overwrite").save_as_table("HEALTHCARE_DB.ML.PAYMENT_ANOMALIES")

    flagged = int(out["IS_ANOMALY"].sum())
    return f"Refreshed: {len(out):,} rows, {flagged:,} anomalies flagged"
$$;


CREATE OR REPLACE TASK TASK_REFRESH_ANOMALIES_DAILY
    WAREHOUSE = COMPUTE_WH
    SCHEDULE  = 'USING CRON 0 5 * * * UTC'        -- 05:00 UTC every day
    AFTER     = TASK_REFRESH_ANALYTICS_WEEKLY     -- chain after analytics on Sundays
    COMMENT   = 'Daily Isolation Forest refresh of HEALTHCARE_DB.ML.PAYMENT_ANOMALIES'
AS
    CALL HEALTHCARE_DB.ML.REFRESH_PAYMENT_ANOMALIES();


-- =========================================================================
-- Activation
-- =========================================================================
--
-- Tasks are CREATED in a SUSPENDED state. Resume the *root* task first; any
-- AFTER-chained children inherit and run when the parent finishes.

ALTER TASK TASK_REFRESH_RAW_DAILY            RESUME;
ALTER TASK TASK_REFRESH_ANALYTICS_WEEKLY     RESUME;
ALTER TASK TASK_REFRESH_ANOMALIES_DAILY      RESUME;

-- Verify:
SHOW TASKS IN DATABASE HEALTHCARE_DB;
