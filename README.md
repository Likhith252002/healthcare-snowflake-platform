# Healthcare Provider Intelligence Platform

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Snowflake](https://img.shields.io/badge/Snowflake-Snowpark%20%2B%20ML-29B5E8?logo=snowflake&logoColor=white)](https://www.snowflake.com/)
[![dbt](https://img.shields.io/badge/dbt-Snowflake-FF694B?logo=dbt&logoColor=white)](https://www.getdbt.com/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-KMeans%20%2B%20IsolationForest-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Enterprise%20Dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)

> **A platform that transforms 25 million public healthcare records into competitive sales intelligence for the medical aesthetics industry.**

---

## Business Value

### What this platform does

Medical aesthetics manufacturers — Revance Aesthetics, Allergan/AbbVie, Galderma, Merz, Evolus — compete for the same finite population of US dermatologists and plastic surgeons. The largest player paid **$63 million** to those specialties in 2023 alone. Today, manufacturers acquire visibility into that competitive footprint through third-party data vendors charging $60K–$250K per quarter for black-box scoring on data that is, in fact, public.

This platform closes that gap. It takes two public-domain datasets — **CMS Open Payments** and the **NPPES NPI Registry** — and turns them into a queryable, filterable, action-ready commercial intelligence layer for a sales team. Full pipeline refresh runs in **under 10 minutes on a Snowflake X-SMALL warehouse** at a cost of **~$0.50 per refresh** vs. $60K+ per quarter for the equivalent vendor product.

### Real production numbers

| Metric | Value | Business meaning |
|---|---:|---|
| **Providers indexed** | **9,606,683** | Every active US-licensed healthcare provider |
| **Payment transactions analyzed** | **14,700,786** | Every 2023 General Payment ≥ $10 to a physician |
| **Competitor-exposed priority targets identified** | **3,904** | Dermatologists / plastic surgeons paid by Allergan **and** ≥1 other competitor — Revance's natural conversion population |
| **Competitor spend mapped** | **$71.7 M** | Total 2023 dollars from Allergan, Galderma, Merz, Evolus flowing to the in-scope specialties |
| **Compliance anomalies flagged** | **9,346** | Providers with statistically unusual payment patterns (top 1% by Isolation Forest score) |
| **Provider segments built** | **4** (KOL / Loyalist / Growth / Dormant) | KMeans clustering across the full 934 K-provider payment-receiving population |
| **End-to-end refresh time** | **~10 min** | Per-quarter operational cost; ~$0.50 in Snowflake credits |

### Who this platform serves

- **Sales Leadership** — Quarterly territory health rankings and addressable competitor revenue per region.
- **Territory Reps** — A weekly call list of competitor-exposed physicians in their territory, with the latest payment context.
- **Compliance Team** — Flagged providers with anomalous payment patterns (the top 1% by Isolation Forest score).
- **Executive Team** — The headline number on competitive exposure ("$71.7M flowing past us") for strategic narrative.

---

## Business Analysis Documentation

The full business analysis layer lives in [`business_analysis/`](business_analysis/):

| Document | What's in it |
|---|---|
| 📋 [Business Requirements](business_analysis/business_requirements.md) | Formal BRD — executive summary, stakeholder analysis, six numbered requirements with acceptance criteria, data-source justification, out-of-scope, assumptions, constraints |
| 📊 [Executive Insights Report](business_analysis/executive_insights_report.md) | "2023 Aesthetic Market Intelligence Report" — four key findings, recommended actions, methodology, data limitations |
| 📖 [Data Dictionary](business_analysis/data_dictionary.md) | Every table in `HEALTHCARE_DB` — purpose, row count, key columns with business definitions, relationships, plus a business glossary |
| 🔄 [Process Flow](business_analysis/process_flow.md) | End-to-end data flow in plain English; five operational stages from CMS download to dashboard insight |
| 🎤 [Elevator Pitch](business_analysis/elevator_pitch.md) | Two 60-second interview scripts (non-technical + technical BA lead), key metrics, expected questions and how to answer them |

---

## Screenshots

> Drop screenshots into `docs/screenshots/` and update these paths.

### Executive summary + KPI strip
[ADD SCREENSHOT HERE]

### Competitor Exposure by Territory — top 10 states ranked by competitor $
[ADD SCREENSHOT HERE]

### Priority Sales Targets — top 50 multi-competitor providers
[ADD SCREENSHOT HERE]

### Provider Segmentation — KMeans clusters with avg-payment breakdown
[ADD SCREENSHOT HERE]

### Compliance Review Queue — Isolation Forest flagged providers
[ADD SCREENSHOT HERE]

### Provider Profile — full per-physician deep dive
[ADD SCREENSHOT HERE]

---

## Technical Architecture

```
┌────────────────────────┐          ┌────────────────────────┐
│   CMS Open Payments    │          │   NPPES NPI Registry   │
│   2023 General + R&D   │          │   ~10 GB monthly dump  │
│   ~8 GB / 14.7M rows   │          │   ~11 GB / 9.6M rows   │
└──────────┬─────────────┘          └─────────────┬──────────┘
           │                                       │
           ▼                                       ▼
     ┌─────────────────────────────────────────────────┐
     │  ingestion/download_data.py                     │
     │   • pigz pre-compresses (10x)                   │
     │   • finds zips in ~/Downloads, unzips           │
     │   • previews columns + counts rows              │
     └────────────────────────┬────────────────────────┘
                              ▼
     ┌─────────────────────────────────────────────────┐
     │  ingestion/load_to_snowflake.py                 │
     │   • PUT to @RAW.RAW_STAGE (gzipped)             │
     │   • COPY INTO with ON_ERROR=CONTINUE            │
     │   • column projection on NPI (9/330)            │
     └────────────────────────┬────────────────────────┘
                              ▼
   ┌─────────────────────────────────────────────────────┐
   │   ❄  Snowflake: HEALTHCARE_DB                       │
   │                                                     │
   │   RAW                                               │
   │   ├─ NPI_PROVIDERS               9,606,683 rows    │
   │   ├─ CMS_GENERAL_PAYMENTS       14,700,786 rows    │
   │   ├─ CMS_RESEARCH_PAYMENTS       1,079,799 rows    │
   │   └─ CMS_OWNERSHIP_PAYMENTS          4,316 rows    │
   │                                                     │
   │                 ▼  dbt run                          │
   │                                                     │
   │   ANALYTICS                                         │
   │   ├─ stg_npi_providers          (view)             │
   │   ├─ stg_general_payments       (view)             │
   │   ├─ stg_research_payments      (view)             │
   │   ├─ dim_providers              9,242,081 rows    │
   │   └─ fact_payments             14,685,770 rows    │
   │                                                     │
   │                 ▼  Snowpark ML                      │
   │                                                     │
   │   ML                                                │
   │   ├─ feature_store                934,571 rows    │
   │   ├─ provider_segments            934,571 rows    │
   │   ├─ competitor_exposure           12,368 rows    │
   │   └─ payment_anomalies            934,571 rows    │
   └─────────────────────┬───────────────────────────────┘
                         ▼
              ┌───────────────────────┐
              │  dashboard/app.py     │
              │  Streamlit · Plotly   │
              │  live Snowflake reads │
              └───────────────────────┘
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full per-layer breakdown, schema definitions, and refresh cadence.

---

## Tech stack

| Layer | Tool | What it does here |
|---|---|---|
| ❄ Warehouse | **Snowflake** (X-SMALL) | Single source of truth — RAW / ANALYTICS / ML schemas |
| 🐍 Ingest compute | **Python + `snowflake-connector-python`** | PUT to internal stage + COPY INTO |
| 📦 Compression | **pigz** | Multi-threaded gzip — 10 GB NPI file in 19 s |
| 🔀 Transform | **dbt-snowflake** | Staging views + analytics tables |
| 🧠 ML | **Snowpark + scikit-learn** | KMeans segmentation, Isolation Forest anomaly detection |
| 📊 Dashboard | **Streamlit + Plotly** | Live enterprise UI with custom dark-navy theme |
| ⏱ Orchestration | **Snowflake Tasks** (see `tasks/snowflake_tasks.sql`) | Scheduled refresh jobs |

---

## Project structure

```
healthcare-snowflake-platform/
├── business_analysis/                 # ← business-first layer (BA artifacts)
│   ├── business_requirements.md       # Formal BRD with numbered requirements
│   ├── executive_insights_report.md   # 2023 Aesthetic Market Intelligence Report
│   ├── data_dictionary.md             # All 10 tables documented + glossary
│   ├── process_flow.md                # End-to-end flow in plain English
│   └── elevator_pitch.md              # 60-second interview scripts
├── data/                              # raw downloaded files (git-ignored)
├── ingestion/
│   ├── download_data.py
│   ├── setup_database.py
│   └── load_to_snowflake.py
├── dbt_models/
│   ├── dbt_project.yml
│   ├── profiles.yml                   # git-ignored
│   ├── macros/
│   ├── staging/
│   ├── analytics/
│   └── ml/
├── ml_models/
│   ├── provider_segmentation.py
│   ├── competitor_analysis.py
│   └── payment_anomaly.py
├── dashboard/
│   └── app.py
├── tasks/
│   └── snowflake_tasks.sql
├── config.py                          # Snowflake credentials (git-ignored)
├── requirements.txt
├── .gitignore
├── README.md                          # ← you are here
└── ARCHITECTURE.md
```

---

## Setup

### 1. Clone + install

```bash
git clone https://github.com/Likhith252002/healthcare-snowflake-platform.git
cd healthcare-snowflake-platform
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
brew install pigz   # multi-threaded gzip for the 10 GB NPI file
```

### 2. Configure Snowflake credentials

Create `config.py` in the project root (git-ignored):

```python
SNOWFLAKE_CONFIG = {
    "account":   "<your-account-locator>",
    "user":      "<your-user>",
    "password":  "<your-password>",
    "warehouse": "COMPUTE_WH",
    "database":  "HEALTHCARE_DB",
    "schema":    "RAW",
    "role":      "ACCOUNTADMIN",
}
```

### 3. Download source data

CMS gates the bulk Open Payments file behind a click-through, so the source download is manual:

- **NPPES NPI Registry**: <https://download.cms.gov/nppes/NPI_Files.html> — `NPPES_Data_Dissemination_<Month>_<Year>.zip` (~1 GB)
- **CMS Open Payments 2023 Detailed Dataset**: <https://www.cms.gov/openpayments/data> — `PGYR2023_*.zip` (~700 MB)

Drop both zips into `~/Downloads/` then run:

```bash
python ingestion/download_data.py     # unzips into data/, prints row counts + previews
```

### 4. Run the pipeline, layer by layer

```bash
# Layer 1 — provision Snowflake (idempotent)
python ingestion/setup_database.py

# Layer 2 — pre-compress + bulk load (~5 min)
pigz -k -c data/npi_registry/npidata_pfile_*.csv > data/npi_registry/npidata_pfile_*.csv.gz
pigz -k -c data/cms_payments/OP_DTL_GNRL_*.csv     > data/cms_payments/OP_DTL_GNRL_*.csv.gz
pigz -k -c data/cms_payments/OP_DTL_RSRCH_*.csv    > data/cms_payments/OP_DTL_RSRCH_*.csv.gz
pigz -k -c data/cms_payments/OP_DTL_OWNRSHP_*.csv  > data/cms_payments/OP_DTL_OWNRSHP_*.csv.gz
python ingestion/load_to_snowflake.py

# Layer 3 — dbt transformations (~48 s)
cd dbt_models
dbt debug --profiles-dir .
dbt run   --profiles-dir .
cd ..

# Layer 4 — Snowpark ML (~3 min total)
python ml_models/provider_segmentation.py
python ml_models/competitor_analysis.py
python ml_models/payment_anomaly.py

# Layer 5 — enterprise dashboard
streamlit run dashboard/app.py        # opens at http://localhost:8501
```

### 5. (Optional) Install the scheduled tasks

```bash
snowsql -f tasks/snowflake_tasks.sql
```

---

## License & data sources

This is a **demonstration / portfolio project** built on public datasets:

- [CMS Open Payments](https://www.cms.gov/openpayments) — Sunshine Act disclosures, public domain
- [NPPES NPI Registry](https://download.cms.gov/nppes/NPI_Files.html) — public domain

Any business framing referencing specific companies is illustrative; no internal Revance (or any other company's) data is used or implied.
