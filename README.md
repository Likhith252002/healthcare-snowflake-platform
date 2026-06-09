# Healthcare Provider Intelligence Platform

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Snowflake](https://img.shields.io/badge/Snowflake-Snowpark%20%2B%20ML-29B5E8?logo=snowflake&logoColor=white)](https://www.snowflake.com/)
[![dbt](https://img.shields.io/badge/dbt-Snowflake-FF694B?logo=dbt&logoColor=white)](https://www.getdbt.com/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-KMeans%20%2B%20IsolationForest-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Enterprise%20Dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)

> End-to-end pharmaceutical commercial-intelligence platform built on **25.4 million rows** of real public data. Ingests CMS Open Payments + the full NPI Registry into Snowflake, transforms with dbt, scores with Snowpark + scikit-learn, and serves a live enterprise dashboard. Built to demonstrate how a medical-aesthetics company like **Revance** can identify dermatologists and plastic surgeons receiving competitor (Allergan / Galderma / Merz) dollars as priority commercial outreach.

---

## The problem

The US pharmaceutical industry publicly discloses every payment it makes to a physician via CMS Open Payments. The NPI Registry publicly lists every licensed US provider. Cross-referenced, these two datasets answer questions that a commercial team currently pays consultants six figures to answer:

- *Which dermatologists in our territory are getting paid the most by competitors right now?*
- *Where is competitor money concentrated geographically?*
- *Which physicians are paid by **both** Allergan and Galderma — already shopping around, ripe for a third option?*
- *Which providers warrant a closer commercial or compliance look?*

This project builds the data + ML + dashboard stack that answers those questions in production-grade Snowflake.

---

## Architecture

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
| 🔀 Transform | **dbt-snowflake** | Staging views + analytics tables (`dim_providers`, `fact_payments`) |
| 🧠 ML | **Snowpark + scikit-learn** | KMeans segmentation, Isolation Forest anomaly detection |
| 📊 Dashboard | **Streamlit + Plotly** | Live enterprise UI with custom dark theme |
| ⏱ Orchestration | **Snowflake Tasks** (see `tasks/snowflake_tasks.sql`) | Scheduled refresh jobs |

---

## Real numbers from this build

| Metric | Value |
|---|---:|
| Total source rows ingested | **25,391,584** |
| Active US providers (NPPES) | 9,606,683 |
| CMS 2023 General Payments | 14,700,786 |
| CMS 2023 Research Payments | 1,079,799 |
| CMS 2023 Ownership Interests | 4,316 |
| **Layer 2 load time** (all 4 tables) | **5 min 30 s** |
| Provider feature rows (FEATURE_STORE) | 934,571 |
| Provider segments built (KMeans, k=4) | 934,571 |
| Derm/plastic surgery providers exposed to competitors | 12,368 |
| Multi-competitor providers (Allergan + ≥1 other) | 3,904 |
| Total competitor $ tracked in 2023 | **$71.7 M** |
| Anomalies flagged (Isolation Forest, contamination=1%) | 9,346 |
| Total Snowflake tables / views | 12 |
| **dbt run wall clock** | 48 s |
| **Anomaly model fit on 934K × 6 features** | 3.0 s |

---

## Project structure

```
healthcare-snowflake-platform/
├── data/                              # raw downloaded files (git-ignored)
│   ├── npi_registry/
│   └── cms_payments/
├── ingestion/
│   ├── download_data.py               # finds zips in ~/Downloads, unzips, previews
│   ├── setup_database.py              # creates HEALTHCARE_DB + 4 schemas + warehouse
│   └── load_to_snowflake.py           # PUT + COPY INTO with column projection
├── dbt_models/
│   ├── dbt_project.yml
│   ├── profiles.yml                   # git-ignored
│   ├── macros/generate_schema_name.sql
│   ├── staging/
│   │   ├── sources.yml
│   │   ├── stg_npi_providers.sql
│   │   ├── stg_general_payments.sql
│   │   └── stg_research_payments.sql
│   ├── analytics/
│   │   ├── dim_providers.sql
│   │   └── fact_payments.sql
│   └── ml/
│       └── feature_store.sql
├── ml_models/
│   ├── provider_segmentation.py       # KMeans → KOL / Loyalist / Growth / Dormant
│   ├── competitor_analysis.py         # Allergan + Galderma + Merz cohort + exposure score
│   └── payment_anomaly.py             # Isolation Forest
├── dashboard/
│   └── app.py                         # Streamlit enterprise dashboard
├── tasks/
│   └── snowflake_tasks.sql            # scheduled refresh tasks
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

Create `config.py` in the project root (git-ignored). Mirror the structure of `.env.example` if you prefer env-style values:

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

Manually download (CMS gates the bulk Open Payments file behind a click-through agreement):

- **NPPES NPI Registry**: <https://download.cms.gov/nppes/NPI_Files.html> — the full monthly `NPPES_Data_Dissemination_<Month>_<Year>.zip` (~1 GB)
- **CMS Open Payments 2023 Detailed Dataset**: <https://www.cms.gov/openpayments/data> — `PGYR2023_*.zip` (~700 MB)

Drop both zips into `~/Downloads/` then run:

```bash
python ingestion/download_data.py     # unzips into data/, prints row counts + previews
```

### 4. Run the pipeline, layer by layer

```bash
# Layer 1 — provision Snowflake (idempotent)
python ingestion/setup_database.py

# Layer 2 — pre-compress + bulk load (~5 min on a typical home connection)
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
# Run from a Snowflake worksheet, or via SnowSQL:
snowsql -f tasks/snowflake_tasks.sql
```

---

## Screenshots

> Drop screenshots into `docs/screenshots/` and update these paths.

### Executive summary + KPI strip
[ADD SCREENSHOT HERE]

### Revance Opportunity Map — top 10 states by competitor exposure
[ADD SCREENSHOT HERE]

### Competitor Intelligence — top 50 priority targets
[ADD SCREENSHOT HERE]

### Provider Segments — KMeans clusters with payment analysis
[ADD SCREENSHOT HERE]

### Payment Anomaly Alerts — Isolation Forest flagged providers
[ADD SCREENSHOT HERE]

### Provider Deep Dive — full per-physician profile
[ADD SCREENSHOT HERE]

---

## Business impact for Revance

For a Revance commercial team prepping a DAXXIFY / RHA-filler outreach plan, this platform produces directly actionable output:

- **Geographic prioritization** — The Opportunity Map ranks all 5 US territories by competitor-dollar concentration. **California, Texas, Florida** are the top-3 states by Allergan + Galderma + Merz spend on dermatologists / plastic surgeons.
- **Named priority targets** — Competitor Intelligence surfaces **3,904 multi-competitor providers** (paid by Allergan **and** at least one other). These are the highest-conversion targets: they've already shown willingness to engage multiple manufacturers, so the cost of pitching a third (Revance) is low.
- **$71.7 M competitive footprint** quantified — Instead of a gut estimate of "we should target Botox-prescribing derms", the team gets a hard dollar figure for revenue currently flowing to competitors among Revance's exact target specialties.
- **Segment-based playbooks** — The KMeans output bucketing 934 K providers into KOL / Loyalist / Growth / Dormant gives the field reps a per-account playbook: KOLs are the broad-pitch targets; Loyalists need long-game relationship work; Growth providers are easiest to flip; Dormant providers should be re-engaged not pitched.
- **Compliance + commercial dual-use anomaly list** — The Isolation Forest flags **9,346 providers** with statistically unusual payment patterns (e.g., receiving from 30–59 distinct manufacturers). Half go to compliance review, half become "why isn't this name on our radar?" commercial follow-ups.
- **One critical data finding** — Revance Therapeutics itself does not appear in the 2023 CMS Open Payments file. The competitive map is literally "$71 M flowing past us." That alone reframes the year-over-year priorities for the commercial team.

The full pipeline runs end-to-end on an X-SMALL warehouse in well under 10 minutes of warehouse time per refresh — meaning quarterly intelligence updates cost on the order of **$2–3 in Snowflake credits**, not the $60-100K an external pharma-commercial-intelligence vendor charges.

---

## License & data sources

This is a **demonstration / portfolio project** built on public datasets:

- [CMS Open Payments](https://www.cms.gov/openpayments) — Sunshine Act disclosures, public domain
- [NPPES NPI Registry](https://download.cms.gov/nppes/NPI_Files.html) — public domain

Any business-impact framing is illustrative; no Revance internal data is used or implied.
