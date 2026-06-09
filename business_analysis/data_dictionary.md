# Data Dictionary

**Source of truth:** `HEALTHCARE_DB` in Snowflake account `KWTWGSJ-UI80650`.
This dictionary documents every table in the platform with its business purpose, row count at last refresh, the key columns a non-technical user needs to know, and the relationships between tables.

---

## Quick reference

| Schema | Table | Purpose | Rows |
|---|---|---|---:|
| RAW | NPI_PROVIDERS | Source-faithful copy of NPPES provider master | 9,606,683 |
| RAW | CMS_GENERAL_PAYMENTS | Source-faithful copy of 2023 General Payments | 14,700,786 |
| RAW | CMS_RESEARCH_PAYMENTS | Source-faithful copy of 2023 Research Payments | 1,079,799 |
| RAW | CMS_OWNERSHIP_PAYMENTS | Source-faithful copy of 2023 Physician Ownership | 4,316 |
| ANALYTICS | dim_providers | Dimension — one row per active US provider, enriched with payment summary | 9,242,081 |
| ANALYTICS | fact_payments | Fact — one row per individual payment, joined to provider master | 14,685,770 |
| ML | feature_store | One row per payment-receiving provider with engineered features for ML | 934,571 |
| ML | PROVIDER_SEGMENTS | KMeans cluster + business segment label per provider | 934,571 |
| ML | COMPETITOR_EXPOSURE | Derm + plastic surgery providers paid by Revance competitors | 12,368 |
| ML | PAYMENT_ANOMALIES | Isolation Forest anomaly score + flag per provider | 934,571 (9,346 flagged) |

---

## RAW.NPI_PROVIDERS

**Purpose:** Source-faithful copy of the NPPES NPI Registry monthly file, projected to the 9 commercially relevant columns out of 330 available. Every column is stored as `VARCHAR` so the bulk load never rejects on a type-conversion error. Type-casting happens one layer up in `ANALYTICS.stg_npi_providers`.

**Row count:** 9,606,683 (June 2026 NPPES release)

**Refresh cadence:** Daily via `TASK_REFRESH_RAW_DAILY`

| Column | Business definition | Type | Notes |
|---|---|---|---|
| `NPI` | Unique 10-digit National Provider Identifier — the primary key for any US-licensed provider | VARCHAR | Join key to every payment table |
| `ENTITY_TYPE_CODE` | "1" = individual provider, "2" = organization (hospital, clinic, group) | VARCHAR | Most commercial analysis filters to type 1 |
| `PROVIDER_LAST_NAME` | Provider's last name as registered with NPPES | VARCHAR | Mixed case in source; uppercased downstream |
| `PROVIDER_FIRST_NAME` | Provider's first name as registered with NPPES | VARCHAR | Mixed case in source; uppercased downstream |
| `PROVIDER_CREDENTIAL_TEXT` | Self-reported credentials ("MD", "DO", "PA-C", "NP", etc.) | VARCHAR | Free text; non-standardized |
| `PRACTICE_STATE` | Two-letter US state code of provider's primary practice address | VARCHAR | Drives all territory analysis |
| `TAXONOMY_CODE_1` | First/primary specialty taxonomy code (e.g., 207N00000X = Dermatology) | VARCHAR | NUCC Healthcare Provider Taxonomy |
| `IS_SOLE_PROPRIETOR` | "Y", "N", or "X" (not applicable) — for sole proprietorship tax filing | VARCHAR | Rarely used commercially |
| `NPI_DEACTIVATION_DATE` | Date NPI was deactivated by CMS (if applicable) | VARCHAR | NULL means active; non-NULL means deactivated — excluded by dim_providers |

**Relationships:**
- `NPI` joins to `RAW.CMS_GENERAL_PAYMENTS.COVERED_RECIPIENT_NPI`
- `NPI` joins to `RAW.CMS_RESEARCH_PAYMENTS.COVERED_RECIPIENT_NPI`
- `NPI` is the surrogate key for `ANALYTICS.dim_providers`

---

## RAW.CMS_GENERAL_PAYMENTS

**Purpose:** Per-payment fact for CMS Open Payments Program Year 2023 General Payments (meals, consulting, speaking fees, travel, education). The largest table in the platform.

**Row count:** 14,700,786 (zero rejected during COPY INTO)

**Refresh cadence:** Daily via `TASK_REFRESH_RAW_DAILY`

| Column | Business definition | Type | Notes |
|---|---|---|---|
| `COVERED_RECIPIENT_NPI` | Recipient physician's NPI — join key to NPI_PROVIDERS | VARCHAR | Some payments go to teaching hospitals; NPI is then NULL |
| `COVERED_RECIPIENT_FIRST_NAME` | Recipient first name | VARCHAR | |
| `COVERED_RECIPIENT_LAST_NAME` | Recipient last name | VARCHAR | |
| `COVERED_RECIPIENT_SPECIALTY_1` | Primary specialty taxonomy (full string) | VARCHAR | Format: "Allopathic & Osteopathic Physicians\|Dermatology\|Procedural Dermatology" |
| `RECIPIENT_CITY` | Recipient practice city | VARCHAR | |
| `RECIPIENT_STATE` | Recipient practice state | VARCHAR | Two-letter US state code |
| `APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME` | Name of the manufacturer making the payment | VARCHAR | Used for all competitor matching via ILIKE |
| `TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS` | Dollar amount of the payment | VARCHAR | Cast to FLOAT in staging |
| `DATE_OF_PAYMENT` | Date the payment was made (MM/DD/YYYY format) | VARCHAR | Cast to DATE in staging via TRY_TO_DATE |
| `NATURE_OF_PAYMENT_OR_TRANSFER_OF_VALUE` | Category: Meal, Consulting Fee, Travel, Speaking, etc. | VARCHAR | Free text but constrained to known categories |
| `PRODUCT_CATEGORY_OR_THERAPEUTIC_AREA_1` | Therapeutic area associated with the payment | VARCHAR | E.g., "Neuromodulators", "Dermal Fillers" |
| `NAME_OF_DRUG_OR_BIOLOGICAL_OR_DEVICE_OR_MEDICAL_SUPPLY_1` | Specific product associated with the payment | VARCHAR | E.g., "BOTOX", "JUVEDERM" |
| _(78 additional columns)_ | Form of payment, indirect-payment indicators, dispute status, etc. | VARCHAR | Full schema preserved; rarely used downstream |

**Relationships:**
- `COVERED_RECIPIENT_NPI` → `RAW.NPI_PROVIDERS.NPI`
- All rows fed into `ANALYTICS.stg_general_payments` (cleaned + typed view)

---

## RAW.CMS_RESEARCH_PAYMENTS

**Purpose:** Per-payment fact for 2023 Research Payments — clinical-trial funding paid to physician investigators. Separated from General Payments because the disclosure rules and downstream commercial interpretation are different (research dollars are not commercial promotion).

**Row count:** 1,079,799

**Refresh cadence:** Daily via `TASK_REFRESH_RAW_DAILY`

| Column | Business definition | Type | Notes |
|---|---|---|---|
| `COVERED_RECIPIENT_NPI` | Investigator's NPI | VARCHAR | |
| `COVERED_RECIPIENT_SPECIALTY_1` | Investigator's specialty | VARCHAR | |
| `APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME` | Sponsoring manufacturer | VARCHAR | |
| `TOTAL_AMOUNT_OF_PAYMENT_USDOLLARS` | Dollar amount | VARCHAR | |
| `DATE_OF_PAYMENT` | Payment date | VARCHAR | |
| `NAME_OF_STUDY` | Clinical-trial study name | VARCHAR | |
| `CLINICAL_TRIALS_GOV_IDENTIFIER` | NCT identifier on clinicaltrials.gov | VARCHAR | |
| `PRINCIPAL_INVESTIGATOR_1_NPI` through `PRINCIPAL_INVESTIGATOR_5_NPI` | Up to 5 named investigators per payment | VARCHAR | The "investigator" relationship inflates the column count to 252 |
| _(~240 additional columns)_ | PI demographic / address fields, study-design indicators, etc. | VARCHAR | |

**Relationships:**
- `COVERED_RECIPIENT_NPI` → `RAW.NPI_PROVIDERS.NPI`
- Fed into `ANALYTICS.stg_research_payments` (cleaned + typed view) with synthetic `nature_of_payment = 'Research Funding'` for union-friendly downstream use

---

## RAW.CMS_OWNERSHIP_PAYMENTS

**Purpose:** Per-physician disclosure of ownership and investment interests in pharma manufacturers (e.g., a dermatologist holding equity in a topical-acne startup). Small table but commercially interesting — providers with manufacturer equity are extreme cases of vendor alignment.

**Row count:** 4,316

**Refresh cadence:** Daily via `TASK_REFRESH_RAW_DAILY`

| Column | Business definition | Type | Notes |
|---|---|---|---|
| `PHYSICIAN_NPI` | Owner physician's NPI | VARCHAR | |
| `PHYSICIAN_FIRST_NAME` | Owner first name | VARCHAR | |
| `PHYSICIAN_LAST_NAME` | Owner last name | VARCHAR | |
| `PHYSICIAN_PRIMARY_TYPE` | Physician type (M.D., D.O., etc.) | VARCHAR | |
| `PHYSICIAN_SPECIALTY` | Specialty | VARCHAR | |
| `APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME` | Manufacturer in which the equity is held | VARCHAR | |
| `TOTAL_AMOUNT_INVESTED_USDOLLARS` | Dollar value of the equity stake | VARCHAR | |
| `VALUE_OF_INTEREST` | Current valuation | VARCHAR | |
| `TERMS_OF_INTEREST` | Cash, stock options, partnership, etc. | VARCHAR | |

**Relationships:** `PHYSICIAN_NPI` → `RAW.NPI_PROVIDERS.NPI`. Not currently consumed by any analytics or ML layer; reserved for future compliance-overlay analysis.

---

## ANALYTICS.dim_providers

**Purpose:** The provider dimension table. One row per **active** US provider (deactivated NPIs filtered out), enriched with their payment-summary metrics from across both General and Research payments. This is the spine that every downstream analysis joins against.

**Row count:** 9,242,081 (active providers; ~365K deactivated NPIs excluded)

**Refresh cadence:** Weekly via `TASK_REFRESH_ANALYTICS_WEEKLY`

**Built by:** `dbt_models/analytics/dim_providers.sql`

| Column | Business definition | Type |
|---|---|---|
| `npi` | National Provider Identifier (10 digits) | VARCHAR |
| `entity_type` | "1" = individual, "2" = organization | VARCHAR |
| `last_name` | Provider last name (uppercased) | VARCHAR |
| `first_name` | Provider first name (uppercased) | VARCHAR |
| `credential` | Self-reported credential string | VARCHAR |
| `state` | Two-letter state of primary practice | VARCHAR |
| `taxonomy_code` | Primary NUCC specialty taxonomy | VARCHAR |
| `is_sole_proprietor` | Y / N / X | VARCHAR |
| `total_payments_received` | Count of distinct General + Research payments the provider received in 2023 | NUMBER |
| `total_payment_amount` | Sum (USD) of all 2023 payments the provider received | NUMBER(38,2) |
| `unique_companies` | Distinct manufacturers paying this provider in 2023 | NUMBER |
| `avg_payment_amount` | Mean payment value | NUMBER(38,2) |
| `high_value_provider` | TRUE if provider is in the top 20% by `total_payment_amount` across the population | BOOLEAN |

**Relationships:**
- Primary key: `npi`
- Joined by: `ANALYTICS.fact_payments` (FK `physician_npi`), `ML.PROVIDER_SEGMENTS` (FK `NPI`), `ML.PAYMENT_ANOMALIES` (FK `NPI`), `ML.COMPETITOR_EXPOSURE` (FK `PHYSICIAN_NPI`)

---

## ANALYTICS.fact_payments

**Purpose:** The unified payments fact table. One row per individual payment from either General Payments or Research Payments, tagged with a `payment_type` column ("General" or "Research"). This is the granular table the dashboard's Deep Dive uses when computing per-physician payment-by-company breakdowns.

**Row count:** 14,685,770 (after filtering rows where `payment_amount` is NULL or ≤ 0)

**Refresh cadence:** Weekly via `TASK_REFRESH_ANALYTICS_WEEKLY`

**Built by:** `dbt_models/analytics/fact_payments.sql`

| Column | Business definition | Type |
|---|---|---|
| `payment_type` | "General" or "Research" | VARCHAR(20) |
| `physician_npi` | Recipient physician's NPI | VARCHAR |
| `company_name` | Manufacturer making the payment | VARCHAR |
| `payment_amount` | Payment value in USD | FLOAT |
| `payment_date` | Date of the payment | DATE |
| `nature_of_payment` | Payment category ("Consulting Fee", "Travel", "Research Funding", etc.) | VARCHAR |
| `city` | Recipient city | VARCHAR |
| `recipient_state` | Recipient state at time of payment | VARCHAR |
| `physician_specialty` | Recipient's reported specialty for this payment | VARCHAR |
| `provider_last_name` | From `dim_providers` join | VARCHAR |
| `provider_first_name` | From `dim_providers` join | VARCHAR |
| `provider_credential` | From `dim_providers` join | VARCHAR |
| `provider_state` | Provider's *current* practice state (may differ from recipient_state on the payment row) | VARCHAR |

**Relationships:**
- `physician_npi` → `ANALYTICS.dim_providers.npi`
- One-to-many: a provider can appear thousands of times in fact_payments (one row per payment received)

---

## ML.feature_store

**Purpose:** Per-provider engineered feature set used as input to all downstream ML models. One row per provider who received at least one payment in 2023 (providers with zero payments are excluded — they have no learnable signal).

**Row count:** 934,571

**Refresh cadence:** Weekly via `TASK_REFRESH_ANALYTICS_WEEKLY`

**Built by:** `dbt_models/ml/feature_store.sql`

| Column | Business definition | Engineering note |
|---|---|---|
| `npi` | Physician NPI | Primary key |
| `total_general_payments` | Sum of General Payments dollars | Raw scale, log-transformed before ML use |
| `total_research_payments` | Sum of Research Payments dollars | Raw scale, log-transformed before ML use |
| `total_payment_amount` | total_general + total_research | Drives "high-value" thresholds |
| `unique_paying_companies` | Distinct manufacturers paying this provider | Used directly (no log) |
| `payment_frequency_score` | `LN(payment_count + 1)` | Log scale dampens the heavy tail |
| `specialty_risk_score` | `LN(avg payment in this provider's primary specialty + 1)` | Captures specialty-level competitive intensity |
| `state_density_score` | `LN(count of active providers in this provider's state + 1)` | Captures market density (CA / NY / TX score high) |
| `is_high_value` | Boolean, TRUE if `total_payment_amount` ≥ population 80th percentile | Direct ML target / business segmentation input |

**Relationships:** `npi` → `ANALYTICS.dim_providers.npi`

---

## ML.PROVIDER_SEGMENTS

**Purpose:** Output of the KMeans (k=4) clustering. Assigns each provider to one of four commercially actionable segments: KOL, Loyalist, Growth, Dormant. Segment labels are derived post-hoc from centroid characteristics, not from KMeans cluster IDs.

**Row count:** 934,571

**Refresh cadence:** Triggered by `TASK_REFRESH_ANALYTICS_WEEKLY` then `python ml_models/provider_segmentation.py`

**Built by:** `ml_models/provider_segmentation.py`

| Column | Business definition | Type |
|---|---|---|
| `NPI` | Physician NPI | VARCHAR |
| `CLUSTER_ID` | Raw KMeans cluster ID (0–3); use SEGMENT for human-facing labels | NUMBER |
| `SEGMENT` | Business label: "KOL" / "Loyalist" / "Growth" / "Dormant" | VARCHAR |
| `TOTAL_PAYMENT_AMOUNT` | Carried through from feature_store for convenience | FLOAT |
| `UNIQUE_PAYING_COMPANIES` | Carried through from feature_store for convenience | NUMBER |

**Relationships:** `NPI` → `ANALYTICS.dim_providers.npi`

---

## ML.COMPETITOR_EXPOSURE

**Purpose:** Per-provider competitor-payment summary, scoped to dermatologists and plastic surgeons. The headline table for the Revance commercial pitch. Built via a pure SQL pivot (no Python ML) for transparency.

**Row count:** 12,368 (providers who received ≥ $1 from at least one of Allergan/AbbVie, Galderma, Merz, or Evolus)

**Refresh cadence:** Triggered by `python ml_models/competitor_analysis.py` after the weekly analytics rebuild

**Built by:** `ml_models/competitor_analysis.py`

| Column | Business definition | Type |
|---|---|---|
| `PHYSICIAN_NPI` | Provider NPI | VARCHAR |
| `PROVIDER_FIRST_NAME` | Provider first name (from any payment row) | VARCHAR |
| `PROVIDER_LAST_NAME` | Provider last name | VARCHAR |
| `PROVIDER_STATE` | State at time of payment | VARCHAR |
| `PHYSICIAN_SPECIALTY` | Full specialty string (taxonomy format) | VARCHAR |
| `ALLERGAN_AMOUNT` | 2023 dollars from Allergan/AbbVie | NUMBER(38,2) |
| `GALDERMA_AMOUNT` | 2023 dollars from Galderma | NUMBER(38,2) |
| `MERZ_AMOUNT` | 2023 dollars from Merz | NUMBER(38,2) |
| `EVOLUS_AMOUNT` | 2023 dollars from Evolus | NUMBER(38,2) |
| `REVANCE_AMOUNT` | 2023 dollars from Revance | NUMBER(38,2) (0 in PY 2023) |
| `DISTINCT_COMPANIES` | Count of distinct competitor families paying this provider | NUMBER |
| `TOTAL_AESTHETIC_AMOUNT` | Sum of all family amounts | NUMBER(38,2) |
| `TOTAL_COMPETITOR_AMOUNT` | Sum of non-Revance amounts (= ALLERGAN + GALDERMA + MERZ + EVOLUS) | NUMBER(38,2) |
| `COMPETITOR_EXPOSURE_SCORE` | TOTAL_COMPETITOR_AMOUNT / TOTAL_AESTHETIC_AMOUNT × 100 | NUMBER(5,2) |
| `MULTI_COMPETITOR_EXPOSURE` | TRUE if Allergan ≥ $1 AND (Galderma ≥ $1 OR Merz ≥ $1 OR Evolus ≥ $1) | BOOLEAN |

**Relationships:** `PHYSICIAN_NPI` → `ANALYTICS.dim_providers.npi`. Reserved column `REVANCE_AMOUNT` will populate as Revance enters CMS reporting in future program years.

---

## ML.PAYMENT_ANOMALIES

**Purpose:** Output of unsupervised Isolation Forest anomaly detection over the feature store. Flags the top ~1% of providers whose payment patterns deviate from the population norm. Dual-purpose: compliance review (FCPA / anti-kickback signal) AND commercial gap analysis (high-engagement providers Revance is not yet reaching).

**Row count:** 934,571 (with 9,346 flagged via IS_ANOMALY = TRUE)

**Refresh cadence:** Daily via `TASK_REFRESH_ANOMALIES_DAILY` → `HEALTHCARE_DB.ML.REFRESH_PAYMENT_ANOMALIES()` stored procedure

**Built by:** `ml_models/payment_anomaly.py` (initial build) or the Snowpark-Python stored procedure (daily refresh)

| Column | Business definition | Type |
|---|---|---|
| `NPI` | Physician NPI | VARCHAR |
| `TOTAL_PAYMENT_AMOUNT` | Carried through from feature_store | FLOAT |
| `TOTAL_GENERAL_PAYMENTS` | Carried through from feature_store | FLOAT |
| `TOTAL_RESEARCH_PAYMENTS` | Carried through from feature_store | FLOAT |
| `UNIQUE_PAYING_COMPANIES` | Carried through from feature_store | NUMBER |
| `ANOMALY_SCORE` | Isolation Forest decision function; lower = more anomalous | FLOAT |
| `IS_ANOMALY` | TRUE if Isolation Forest predicts the provider is an outlier | BOOLEAN |

**Relationships:** `NPI` → `ANALYTICS.dim_providers.npi`

---

## Business glossary

Definitions of platform-specific terms used throughout the dashboard, reports, and documentation.

### KOL (Key Opinion Leader)

A physician with high payment volume from a *broad* set of manufacturers (the KMeans cluster centered around ~$13,500 average payment from ~15 distinct manufacturers). KOLs are commercially valuable because they have demonstrated willingness to engage with multiple manufacturers, making the marginal cost of adding one more relationship — i.e., Revance — comparatively low. There are **144,132 KOLs** in the 2023 segmentation.

### Loyalist

A physician with high *average* payment but concentrated to a small set of manufacturers (~7–8). Loyalists have the highest avg payment per provider (~$49,000) but are brand-anchored. They are the hardest segment to flip and most appropriate for long-game relationship development rather than near-term Q1 outreach. **5,943 Loyalists** in 2023.

### Growth

The mid-engagement majority — moderate payments (~$945 avg), 4–5 manufacturers, large population (324,983 providers). The natural bulk of an inside-sales weekly cadence. Commercial conversion economics are most favorable here.

### Dormant

Sub-$100 average payment, 1–2 manufacturers. Population of 459,513 — half the addressable universe. Excluded from the priority sales target list except in scenarios involving a major product news cycle that warrants broad re-engagement.

### Competitor exposure

The dollar amount a physician received in 2023 from manufacturers that compete with Revance in the medical-aesthetics category (Allergan/AbbVie, Galderma, Merz, Evolus). Summed across all competitor families per provider. The `TOTAL_COMPETITOR_AMOUNT` column in `ML.COMPETITOR_EXPOSURE`.

### Competitor exposure score

Percentage of a provider's tracked aesthetic-pharma payments that came from competitors rather than Revance:

> exposure_score = `TOTAL_COMPETITOR_AMOUNT` / `TOTAL_AESTHETIC_AMOUNT` × 100

In Program Year 2023, because Revance does not appear in the source data, this score is mathematically 100% for every provider in the table. The column is reserved to become commercially meaningful as Revance enters CMS reporting in future program years.

### Multi-competitor exposure

A boolean signal: TRUE if a provider received payments from Allergan/AbbVie **AND** at least one of Galderma, Merz, or Evolus. Multi-competitor providers have demonstrated willingness to engage with multiple manufacturers, making them the highest-conversion-rate population for a Revance commercial pitch. **3,904 multi-competitor providers** in the 2023 dataset.

### Anomaly score

The Isolation Forest decision function value. Lower scores indicate more anomalous behavior. Providers with `ANOMALY_SCORE` below the Isolation Forest decision boundary (set by the 1% contamination level) are flagged via `IS_ANOMALY = TRUE`. Score values typically range from **-0.15 (most anomalous)** to **+0.15 (most typical)**.

### Payment frequency score

Engineered feature in `ML.feature_store`:

> frequency_score = `LN(payment_count + 1)`

Log scale dampens the heavy tail. A provider receiving 100 payments scores about 4.6; one receiving 10 scores about 2.4; one receiving 1 scores about 0.7. Used as a primary input to both KMeans clustering and Isolation Forest anomaly detection.

### NPI (National Provider Identifier)

A unique 10-digit identifier assigned by CMS to every US-licensed healthcare provider. The primary key for joining NPPES and Open Payments data. NPI numbers begin with "1" for Type 1 (individual providers) and "2" for Type 2 (organizations).

### Open Payments

The dataset produced by CMS in compliance with section 6002 of the Affordable Care Act (the Physician Payments Sunshine Act), requiring applicable manufacturers and group purchasing organizations to publicly report any payment ≥ $10 to a covered physician or teaching hospital. Published annually with a ~3-month publication lag from the program year end.
