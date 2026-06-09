# Process Flow

End-to-end description of how raw public data becomes a Revance commercial-team action queue. Written for a business audience: technical details belong in [ARCHITECTURE.md](../ARCHITECTURE.md).

---

## At a glance

```
   CMS publishes      Operator                 Snowflake performs           Commercial team
   public data    ─▶  downloads zips      ─▶   the heavy lifting       ─▶  sees the result
   (annual /          (manual, ~1 min)         (~10 min, automated)        (live dashboard,
    monthly)                                                                CSV export)
```

There are **five operational stages** end to end:

1. **Acquire** — operator downloads source zips from CMS to local disk.
2. **Ingest** — Python loads the raw files into Snowflake `RAW` tables.
3. **Transform** — dbt produces typed, joined `ANALYTICS` tables.
4. **Score** — Snowpark / scikit-learn models produce `ML` outputs.
5. **Serve** — Streamlit dashboard reads live from Snowflake; rep teams act on the output.

---

## Stage 1 — Acquire

**What happens:** The operator downloads two public files from CMS into the `~/Downloads/` folder:

- The 2023 CMS Open Payments Detailed Dataset (a ~700 MB zip containing General Payments, Research Payments, and Ownership Interests).
- The most recent NPPES Data Dissemination file (a ~1 GB zip containing the full national NPI Registry).

**Why this stage is manual:** CMS gates the Open Payments bulk download behind a click-through agreement that requires session cookies. It cannot be scripted without violating the click-through.

**Decision points:**

- _Has CMS published a 2024 program year file?_ If yes, swap the file selection. The platform is year-agnostic.
- _Does the operator already have the same NPPES file on disk?_ If yes, the script will skip extraction and proceed directly to row counting.

**Business rules applied:** None. This stage is data acquisition only.

**Time:** ~1 minute of operator clicks, ~10 minutes of download time on a typical home connection.

---

## Stage 2 — Ingest

**What happens:** `ingestion/download_data.py` finds the zip files in `~/Downloads/` and extracts the relevant CSVs into the project's `data/` folder. `ingestion/load_to_snowflake.py` then pre-compresses each CSV with `pigz` (multi-threaded gzip), uploads the gzipped file to a Snowflake internal stage, and runs `COPY INTO` to load it into the matching `RAW` table.

**Why pre-compression matters:** The Snowflake Python connector compresses with a single thread by default. For the 10 GB NPI file this would take roughly 40 minutes. `pigz` uses all 8 CPU cores and compresses the same file in 19 seconds.

**Decision points:**

- _Has a row already loaded?_ `COPY INTO` runs with `FORCE = TRUE` so re-runs reload the same file (idempotent rebuilds).
- _Does a row have a malformed value?_ `ON_ERROR = CONTINUE` skips bad rows rather than aborting the load. The COPY result reports `errors_seen`. In this build, **zero** rows were rejected across all four files.
- _Is the NPI file's 330 columns more than we need?_ Yes. The load applies a column projection in the `COPY INTO ... FROM (SELECT $1, $2, $6, ...)` syntax to keep only 9 of 330 columns. Saves ~95% on storage and downstream query cost.

**Business rules applied:**

- **All columns stored as `VARCHAR`** at this stage. The RAW layer is meant to be source-faithful — no casting, no filtering, no rejection. Typing happens in the next stage.

**Time:** ~5 minutes and 30 seconds total for all 25.4 million rows.

---

## Stage 3 — Transform

**What happens:** dbt (`dbt run`) compiles and executes six SQL models in dependency order:

1. **Three staging views** (`stg_npi_providers`, `stg_general_payments`, `stg_research_payments`) cast the raw VARCHAR columns to proper types (DATE, FLOAT, INT), trim whitespace, uppercase names for consistent joins, and filter out null NPIs and deactivated providers.
2. **Two analytics tables** (`dim_providers` and `fact_payments`) join the staging views into the dimensional model the dashboard reads from.
3. **One ML feature table** (`feature_store`) aggregates provider-level payment statistics and engineers the six features the downstream ML models consume.

**Decision points:**

- _Is a date in MM/DD/YYYY format, as expected?_ `TRY_TO_DATE(..., 'MM/DD/YYYY')` returns NULL if the format doesn't match, so malformed dates degrade gracefully rather than crashing the model.
- _Is a payment amount numeric?_ `TRY_CAST(...)` returns NULL on failure. Rows with non-numeric amounts are excluded from financial aggregations downstream.
- _Is a provider deactivated?_ Providers with a non-null `NPI_DEACTIVATION_DATE` are excluded from `dim_providers`. **9,242,081** active providers remain from the 9,606,683 raw rows.

**Business rules applied:**

- **High-value provider flag:** A provider is `high_value_provider = TRUE` if their `total_payment_amount` is in the top 20% of the population (computed via `PERCENT_RANK() OVER (ORDER BY total_payment_amount)`).
- **Single-provider specialty:** Each provider's primary specialty is captured via `ANY_VALUE(physician_specialty)` from their payment rows. Providers reporting multiple specialties across different payments have their first one captured.
- **Active universe definition:** The ML `feature_store` includes only providers who received at least one payment in 2023 — providers with zero payments have no learnable signal. This cuts the population from 9.24M dim_providers rows to **934,571 ML-relevant rows**.

**Time:** 48 seconds total (`dbt run` wall clock on Snowflake X-SMALL).

---

## Stage 4 — Score

**What happens:** Three Python scripts run sequentially against `HEALTHCARE_DB.ML.feature_store`, producing three output tables:

### 4a — Provider segmentation (KMeans)

`ml_models/provider_segmentation.py` runs KMeans clustering with k=4 on six log-scaled features. The cluster centroids are then inspected to assign business labels:

- The cluster with the highest payment volume **and** highest manufacturer breadth → **KOL**
- The cluster with high payment volume but **low** breadth → **Loyalist**
- The cluster with the lowest payment volume → **Dormant**
- The remaining cluster → **Growth**

**Why post-hoc labeling:** KMeans cluster IDs are non-deterministic across runs. Labels assigned at cluster ID level would break on re-train. Centroid-based labeling stabilizes the business names.

### 4b — Competitor exposure (pure SQL)

`ml_models/competitor_analysis.py` runs a single `CREATE OR REPLACE TABLE ... AS WITH ... SELECT` query. No machine learning involved — this is a deterministic SQL pivot that:

- Filters `fact_payments` to dermatology and plastic surgery providers only.
- Tags each payment with its competitor family via case-insensitive name matching.
- Pivots the payment dollars by family into columns per provider.
- Computes `competitor_exposure_score` and `multi_competitor_exposure` boolean.

**Business rules applied:**

- **Competitor family matching:** Substring matching with `ILIKE` on the manufacturer name column. Allergan payments are captured under both "Allergan" and "AbbVie" patterns (the 2020 acquirer).
- **Specialty restriction:** Only providers whose primary CMS specialty taxonomy contains "Dermatology" or "Plastic Surgery" are included. This is the in-scope population for Revance's commercial team.

### 4c — Payment anomaly detection (Isolation Forest)

`ml_models/payment_anomaly.py` fits an Isolation Forest with 100 estimators and a contamination parameter of 1%, then writes back the anomaly score and a boolean flag for every provider. The 1% contamination level is intentional — it produces a manageable ~9,346-provider review queue rather than a flood.

**Decision points:**

- _What contamination level to use?_ Anything between 0.5% and 2% is defensible. 1% balances coverage with reviewer bandwidth.
- _Should anomalies be re-scored daily or weekly?_ Daily, because anomalies are most useful to compliance teams when fresh. The Snowflake Task `TASK_REFRESH_ANOMALIES_DAILY` handles this via a Snowpark stored procedure that wraps the same Python logic.

**Time:** ~3 minutes for all three scoring stages combined.

---

## Stage 5 — Serve

**What happens:** The Streamlit dashboard (`dashboard/app.py`) connects to Snowflake on first user request and serves a live, filterable enterprise interface that any commercial team member can use without writing SQL.

**Decision points encoded in the dashboard:**

- _Which providers should rank highest?_ A composite opportunity score:
  > opportunity_score = `percent_rank(total_competitor_$)` × 60 + (multi_competitor flag) × 25 + (≥ 2 competitor companies) × 15

  Scores ≥ 80 are colored red (immediate priority), 60–79 amber, < 60 green.
- _Which territory to highlight?_ The Opportunity Map ranks the top 10 states by total competitor dollars. Bars are colored red if Allergan ≥ 70 % of state competitor spend (high concentration = highest opportunity if a Revance pitch lands), amber for 40–70 %, green for < 40 % (more competitive parity).
- _Who should the compliance team look at?_ The Payment Anomaly Alerts panel shows the top 20 IsolationForest anomalies, joined back to provider names and credentials. The reviewer sees both the score and the breadth (#-manufacturers-paying) signal that triggered the flag.
- _Where does an individual provider sit?_ The Provider Deep Dive section accepts a name or NPI search, returns up to 25 matches, and renders a full per-provider profile (segment, anomaly flag, payment history by company, badges for high-value / multi-competitor / anomaly).

**Business rules applied:**

- **Filters AND together:** Multiple filter selections narrow the result set. Specifically: state ∩ specialty ∩ segment ∩ payment threshold.
- **Specialty cleanup:** CMS specialty values like "Allopathic & Osteopathic Physicians|Dermatology|Procedural Dermatology" are stripped of the "Allopathic & Osteopathic Physicians|" prefix in the filter dropdown (otherwise every option looks identical when truncated).
- **CSV export respects filters:** The "Download Priority Target List" button exports whatever rows are currently visible after filters apply.

**Time:** First load takes ~5 seconds (Snowflake cold queries). Filter changes re-render in under 1 second thanks to Streamlit's `@st.cache_data` (10-minute TTL).

---

## Refresh cadence

Once stood up, the platform refreshes itself on a fixed schedule via Snowflake Tasks. No human intervention required.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                                                                         │
│  02:00 UTC daily        TASK_REFRESH_RAW_DAILY                          │
│                         (re-runs COPY INTO from @RAW_STAGE)             │
│                                                                         │
│                              ▼                                          │
│                                                                         │
│  04:00 UTC Sundays      TASK_REFRESH_ANALYTICS_WEEKLY                   │
│                         (CTAS rebuilds dim_providers, fact_payments,    │
│                          feature_store — mirrors the dbt logic)         │
│                                                                         │
│                              ▼                                          │
│                                                                         │
│  05:00 UTC daily        TASK_REFRESH_ANOMALIES_DAILY                    │
│                         (calls REFRESH_PAYMENT_ANOMALIES() — a Python   │
│                          stored procedure that re-runs Isolation Forest)│
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

Provider segmentation (KMeans) and competitor exposure (SQL pivot) are re-run manually after major data refreshes. They are not on a daily schedule because they do not need to be: segment membership shifts slowly, and competitor exposure changes only as fast as new CMS payments are published (annual).

---

## Why this matters to a business stakeholder

The point of this five-stage process is that every transformation — every join, every filter, every score — is **auditable, reproducible, and cost-bounded**.

- **Auditable:** Every line of business logic lives in a versioned SQL or Python file. A compliance officer asking "Why was this provider flagged?" can trace the answer to a specific line of `payment_anomaly.py`.
- **Reproducible:** The full pipeline re-runs from raw CMS data with two Python commands and a `dbt run`. There is no manual data manipulation in the middle.
- **Cost-bounded:** End-to-end refresh consumes roughly **$0.50 of Snowflake credits per run**. Quarterly refreshes cost about **$2–$3**.

The traditional pharma-commercial-intelligence model assumes a $60K–$100K quarterly subscription to a black-box vendor. This pipeline produces the same intelligence in a glass-box pattern at 0.005% of the cost.
