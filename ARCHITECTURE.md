# Architecture

This document describes how the Healthcare Provider Intelligence Platform turns two raw public datasets into a live enterprise dashboard — schema by schema, layer by layer.

---

## Design principles

1. **RAW is faithful to the source.** Every column in the four `HEALTHCARE_DB.RAW` tables is `VARCHAR`. Casting + cleaning + filtering all happen in dbt one layer up. This guarantees the load never rejects on a type-conversion error, which matters when CMS publishes a row with stray characters every 50,000 rows.
2. **Typing happens in dbt, not in the load.** `stg_*` views in `ANALYTICS` cast strings to `DATE` / `FLOAT` / `INT` via `TRY_TO_DATE` and `TRY_CAST`, so malformed cells become `NULL` rather than failing the model.
3. **Materialize where it pays.** Staging models are **views** (cheap, always-fresh). Analytics + ML models are **tables** (downstream consumers do random-access reads with predicate pushdown). The dashboard reads from materialized tables for sub-second response.
4. **Pre-compress before PUT.** The Snowflake Python connector compresses with a single thread — fine for a 100 MB file, glacial for a 10 GB one. `pigz -p 8` runs the gzip across all cores; the 10 GB NPI file compresses in **19 seconds** instead of an hour, then uploads as a pre-gzipped blob with `AUTO_COMPRESS=FALSE`.
5. **Brand the dashboard, don't theme-default it.** The Streamlit UI uses a fully custom dark-navy CSS injection (no Streamlit "dark theme" toggle), Plotly templates tuned to the same palette, and HTML/Markdown cards for the high-contrast tables. The same lessons learned on the prior Revance dashboard (translucent overlays + white text = unreadable on dark canvas) are encoded here.

---

## Data flow

```
        ┌────────────────────────┐          ┌────────────────────────┐
        │  CMS Open Payments     │          │  NPPES NPI Registry    │
        │  (manual download)     │          │  (manual download)     │
        └──────────┬─────────────┘          └─────────────┬──────────┘
                   │                                       │
                   ▼                                       ▼
                                ~/Downloads/
                                       │
                                       ▼
      ┌────────────────────────────────────────────────────────────┐
      │  Layer 1 — ingestion/download_data.py                      │
      │  ────────────────────────────────────────────────────────  │
      │   • Finds zips in ~/Downloads/                             │
      │   • Extracts into data/{npi_registry, cms_payments}/       │
      │   • Counts rows + previews columns                         │
      └─────────────────────────────┬──────────────────────────────┘
                                    ▼
      ┌────────────────────────────────────────────────────────────┐
      │  Layer 1 — ingestion/setup_database.py                     │
      │  ────────────────────────────────────────────────────────  │
      │   • CREATE WAREHOUSE COMPUTE_WH (idempotent)               │
      │   • CREATE DATABASE HEALTHCARE_DB                          │
      │   • CREATE SCHEMA {RAW, ANALYTICS, ML, SERVING}            │
      └─────────────────────────────┬──────────────────────────────┘
                                    ▼
      ┌────────────────────────────────────────────────────────────┐
      │  Layer 2 — ingestion/load_to_snowflake.py                  │
      │  ────────────────────────────────────────────────────────  │
      │   • pigz pre-compresses 4 CSVs in parallel                 │
      │   • PUT 'file://...' @RAW_STAGE AUTO_COMPRESS=FALSE        │
      │   • COPY INTO with column projection (NPI: 9 of 330)       │
      │   • ON_ERROR=CONTINUE so a bad row never poisons the load  │
      │   • 5 min 30 s for 25.4M rows                              │
      └─────────────────────────────┬──────────────────────────────┘
                                    ▼
      ┌────────────────────────────────────────────────────────────┐
      │  Layer 3 — dbt-snowflake                                   │
      │  ────────────────────────────────────────────────────────  │
      │   • dbt run --profiles-dir .                               │
      │   • 6 models, ~48 s wall clock on X-SMALL                  │
      │   • Materialization + schema baked into model SQL configs  │
      └─────────────────────────────┬──────────────────────────────┘
                                    ▼
      ┌────────────────────────────────────────────────────────────┐
      │  Layer 4 — Snowpark + scikit-learn                         │
      │  ────────────────────────────────────────────────────────  │
      │   • provider_segmentation.py    KMeans, k=4                │
      │   • competitor_analysis.py      SQL pivot + scoring CTAS   │
      │   • payment_anomaly.py          Isolation Forest, c=0.01   │
      └─────────────────────────────┬──────────────────────────────┘
                                    ▼
      ┌────────────────────────────────────────────────────────────┐
      │  Layer 5 — dashboard/app.py                                │
      │  ────────────────────────────────────────────────────────  │
      │   • Streamlit + Plotly                                     │
      │   • Live reads from Snowflake (cache_resource connection,  │
      │     cache_data loaders, 10-min TTL)                        │
      │   • Custom dark-navy theme with brand color accents        │
      └────────────────────────────────────────────────────────────┘
```

---

## Snowflake schemas

All objects live in `HEALTHCARE_DB`. Four schemas; PUBLIC is unused.

### `RAW` — source-faithful tables

| Table | Source CSV | Rows | Cols | Type policy |
|---|---|---:|---:|---|
| `NPI_PROVIDERS` | `npidata_pfile_*.csv` (10.7 GB) | 9,606,683 | 9 | VARCHAR — projected from 330 cols at load time |
| `CMS_GENERAL_PAYMENTS` | `OP_DTL_GNRL_PGYR2023_*.csv` (7.6 GB) | 14,700,786 | 91 | VARCHAR full schema |
| `CMS_RESEARCH_PAYMENTS` | `OP_DTL_RSRCH_PGYR2023_*.csv` (987 MB) | 1,079,799 | 252 | VARCHAR full schema |
| `CMS_OWNERSHIP_PAYMENTS` | `OP_DTL_OWNRSHP_PGYR2023_*.csv` (1.9 MB) | 4,316 | 30 | VARCHAR full schema |

Stage: `RAW_STAGE` (internal, holds gzipped uploads).
File format: `RAW_CSV_FORMAT` (skip-header, trim-spaces, empty=NULL).

### `ANALYTICS` — typed, modeled

dbt-managed. All `materialized='view'` for staging, `materialized='table'` for the dimensional models.

| Object | Type | Rows | Notes |
|---|---|---:|---|
| `stg_npi_providers` | view | (9.6M) | Trims + uppercases names, filters deactivated NPIs |
| `stg_general_payments` | view | (14.7M) | Casts dates + amounts, filters null NPIs |
| `stg_research_payments` | view | (1.08M) | Same shape as general; `nature_of_payment = 'Research Funding'` |
| `dim_providers` | table | **9,242,081** | NPI ⨯ payment summary ⨯ high-value flag (top 20% by payment $) |
| `fact_payments` | table | **14,685,770** | UNION ALL of general + research, joined to NPI master |

### `ML` — feature store + model outputs

| Object | Type | Rows | Produced by |
|---|---|---:|---|
| `feature_store` | table | 934,571 | dbt (`ml/feature_store.sql`) |
| `provider_segments` | table | 934,571 | `ml_models/provider_segmentation.py` |
| `competitor_exposure` | table | 12,368 | `ml_models/competitor_analysis.py` |
| `payment_anomalies` | table | 934,571 (9,346 flagged) | `ml_models/payment_anomaly.py` |

### `SERVING` — reserved

Currently unused. Reserved for materialized views that batch-precompute heavy dashboard queries when usage moves past a few users.

---

## Layer breakdown

### Layer 1 — Ingest

`ingestion/download_data.py`
- Scans `~/Downloads/` for `NPPES_Data_Dissemination_<Month>_<Year>.zip` and any `PGYR2023*.zip` / `OP_PGYR2023*.zip`
- Extracts into `data/{npi_registry, cms_payments}/`
- Counts rows via a 1 MB-buffered newline scan (~500 MB/s)
- Previews columns + first 3 rows using pandas
- Re-runnable: skips extraction if target already has CSVs

`ingestion/setup_database.py`
- Connects with `ACCOUNTADMIN`
- `CREATE WAREHOUSE IF NOT EXISTS COMPUTE_WH WITH WAREHOUSE_SIZE='X-SMALL' AUTO_SUSPEND=60 AUTO_RESUME=TRUE`
- `CREATE DATABASE IF NOT EXISTS HEALTHCARE_DB`
- `CREATE SCHEMA IF NOT EXISTS RAW / ANALYTICS / ML / SERVING`

### Layer 2 — Raw load

`ingestion/load_to_snowflake.py` uses a three-step pattern per source:

1. **CREATE OR REPLACE TABLE** with VARCHAR columns derived from the CSV header (Snowflake-safe name sanitization, de-duped on collision)
2. **PUT** the local `.csv.gz` to `@RAW_STAGE` with `AUTO_COMPRESS=FALSE` (pre-compressed externally)
3. **COPY INTO** with `ON_ERROR=CONTINUE FORCE=TRUE`, optionally with a `SELECT $col_index` projection (used for the NPI master where only 9 of 330 columns are needed)

| Step | NPI (10.7 GB) | General Payments (7.6 GB) | Research (987 MB) | Ownership (1.9 MB) |
|---|---:|---:|---:|---:|
| pigz pre-compression | 19 s | 13 s | 3 s | < 1 s |
| PUT (network upload of gzipped) | 54.7 s | 32.3 s | ~5 s | < 1 s |
| COPY INTO (X-SMALL warehouse) | 97.8 s | ~2 min | ~30 s | ~10 s |
| **End-to-end** | **~3 min** | **~3 min** | **~40 s** | **< 30 s** |

### Layer 3 — dbt models

`dbt_models/` is configured with `model-paths: ["staging", "analytics", "ml"]` so each subfolder is its own root.

Important gotcha encoded in the project: with that `model-paths` layout, dbt strips folder names from the FQN. So per-folder `+materialized` defaults set under `models.healthcare_intelligence.staging.*` silently never match. Instead, each model uses an explicit `{{ config(materialized='view') }}` or `{{ config(materialized='table', schema='ML') }}` block. The custom `macros/generate_schema_name.sql` overrides dbt's default schema name to use the configured schema verbatim (not `{target}_{custom}`).

Model dependency graph:

```
sources.raw.NPI_PROVIDERS  ──▶  stg_npi_providers ──┐
                                                    ├─▶  dim_providers
sources.raw.CMS_GENERAL_PAYMENTS ──▶  stg_general ─┼─▶  fact_payments
                                                    ├─▶  feature_store
sources.raw.CMS_RESEARCH_PAYMENTS ──▶  stg_research ┘
```

### Layer 4 — Snowpark ML

Three scripts, each connecting via `Session.builder.configs(SNOWFLAKE_CONFIG)`:

`provider_segmentation.py`
- Loads `ML.feature_store` to pandas via `Session.table(...).to_pandas()`
- Log-transforms skewed payment columns to dampen the heavy tail
- `StandardScaler().fit_transform(X)` → `KMeans(n_clusters=4, n_init=10, random_state=42)`
- Inspects centroids in original feature space; assigns business labels (KOL / Loyalist / Growth / Dormant) based on rank in `(LOG_TOTAL, UNIQUE_PAYING_COMPANIES)` space
- `session.write_pandas(df, "PROVIDER_SEGMENTS", database="HEALTHCARE_DB", schema="ML", auto_create_table=True, overwrite=True)`

`competitor_analysis.py`
- Pure SQL via `CREATE OR REPLACE TABLE COMPETITOR_EXPOSURE AS <CTE chain>`
- Pivots payment families (Allergan / AbbVie / Galderma / Merz / Evolus / Revance) into columns per provider
- Computes `competitor_exposure_score` and `multi_competitor_exposure` boolean
- Filters to derm + plastic surgery specialties

`payment_anomaly.py`
- Same Snowpark-to-pandas load pattern
- `IsolationForest(n_estimators=100, contamination=0.01, n_jobs=-1)` fit in **3.0 s** on 934K rows
- Writes back `IS_ANOMALY` boolean + `ANOMALY_SCORE`
- Joins to `dim_providers` for the top-20 print

### Layer 5 — Dashboard

`dashboard/app.py` (917 lines)

Connection: `@st.cache_resource get_connection()` returns one persistent `snowflake.connector` connection per Streamlit session. Queries go through a `run_query(sql) → DataFrame` helper.

Data loaders: each `@st.cache_data(ttl=600)` so a filter change re-renders sub-second from cache. Loaders:
- `load_kpis()` — 4 headline counts
- `load_competitor_exposure()` — full 12,368-row table joined with `provider_segments`
- `load_segment_summary()` — 4-row aggregate
- `load_top_anomalies(500)` — top anomalies joined with `dim_providers`
- `search_providers(query)` — name / NPI search against `dim_providers`
- `load_provider_detail(npi)` — profile + payment-by-company breakdown

Sections:
1. **Hero banner** with gradient text headline
2. **KPI strip** (4 cards) — totals + filtered scope
3. **Revance Opportunity Map** — top 10 states, bars colored by Allergan dominance
4. **Competitor Intelligence** — top 50 priority targets with opportunity score
5. **Provider Segments** — pie + bar with written-out insight
6. **Payment Anomaly Alerts** — IsolationForest flagged rows
7. **Provider Deep Dive** — search → profile card → per-company bar chart

Sidebar filters (state, specialty, segment, min competitor $) all flow through a single `ce_filt` DataFrame that every section reads from.

---

## Refresh cadence

The pipeline is one-shot today but `tasks/snowflake_tasks.sql` defines the scheduled refresh pattern:

| Task | Cadence | Why |
|---|---|---|
| RAW refresh | Daily 02:00 UTC | NPPES publishes weekly + monthly; daily check picks up changes |
| dbt model refresh | Weekly Sunday 04:00 UTC | Analytics tables only need refreshing after raw updates settle |
| Anomaly refresh | Daily 05:00 UTC | Once new payments land, re-score the population |

Tasks use Snowflake's native `CREATE TASK` (no external orchestrator). The anomaly refresh delegates to a Snowpark Python stored procedure since `sklearn` isn't natively expressible in SQL.

---

## Cost considerations

- **Storage:** 25.4 M rows × Snowflake's columnar compression = ~3 GB on disk. <$1/mo.
- **Compute:** End-to-end pipeline runs in **~10 minutes of X-SMALL warehouse time** (1 credit = 1 hour at X-SMALL → ~0.17 credits per full refresh). At list price (~$3/credit), that's **~$0.50 per refresh**.
- **Dashboard reads:** Cached server-side at 10 min TTL; expected warehouse cost is dominated by the bulk refresh, not the user reads.
- **Quarterly refresh estimate:** $2–3 in Snowflake credits.

Compare to typical pharma-commercial-intelligence vendors charging $60–100K per quarter for substantially similar reporting.

---

## Known limitations / future enhancements

- **Single-program-year coverage.** The pipeline only loads CMS Open Payments 2023. Adding 2022, 2021, 2020 is a load-script parameter change; the analytics model is already year-agnostic.
- **NPI master is the full national file.** No territory-based filtering at load time. For a real Revance deployment, you'd filter to states/regions a rep covers — cuts ANALYTICS table size 5-20x.
- **Competitor scoring is presence-only.** The score currently rewards any positive dollar amount from a competitor. A weighted version that accounts for *recency* (last 90 days vs last year) would be a 30-line addition to `feature_store.sql`.
- **No SCD-2 history on `dim_providers`.** A provider's specialty/state can change over time; today's model overwrites on rebuild.
- **No write-back to Salesforce / CRM.** A logical next step is a Streamlit "send to rep queue" button that pushes the top-50 priority providers to Salesforce via REST API.
