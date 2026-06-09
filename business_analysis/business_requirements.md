# Business Requirements Document

**Project:** Healthcare Provider Intelligence Platform
**Sponsor:** Commercial Operations, Medical Aesthetics Division (illustrative — modeled on Revance Aesthetics)
**Document type:** Business Requirements Document (BRD)
**Status:** Approved for build
**Version:** 1.0

---

## 1. Executive Summary

The Healthcare Provider Intelligence Platform answers a single commercial question that no off-the-shelf tool answers for a medical-aesthetics manufacturer: **"Which physicians in our target specialties are being paid by our competitors right now, and which of those are the highest-value outreach targets?"**

The platform is built entirely on public-domain data (CMS Open Payments + the NPPES NPI Registry — 25.4 million rows combined) and converts that data into a ranked, filterable, action-ready intelligence layer for a commercial sales team. End-to-end refresh runs in under ten minutes of Snowflake warehouse time per quarter, at an operating cost in the order of **$2–3 in cloud credits** vs. the **$60,000–$100,000 per quarter** that comparable third-party pharma commercial-intelligence subscriptions charge.

---

## 2. Business Problem Statement

### 2.1 The problem

Medical-aesthetics manufacturers (Revance Aesthetics, Galderma, Merz, Allergan/AbbVie, Evolus) compete for the same finite population of US dermatologists and plastic surgeons. The largest player — Allergan/AbbVie — paid **$63 million** to these specialties in 2023 alone, primarily through speaking, consulting, and product-training payments tied to Botox and the Juvederm filler line. Smaller manufacturers competing for the same physicians have no systematic way to know:

1. **Who** Allergan and other competitors are paying.
2. **How much** is flowing where, by state and specialty.
3. **Which** physicians are paid by *multiple* competitors (and are therefore already shopping around).
4. **Whether** anyone in their target audience is showing unusual payment patterns that warrant a closer commercial or compliance look.

Today, this intelligence is acquired through one of three high-cost channels:

| Channel | Cost | Drawback |
|---|---|---|
| Third-party data vendors (Definitive Healthcare, IQVIA) | $60K–$250K/yr | Black-box scoring, no transparency, can't filter on demand |
| Consultancy projects (ZS Associates, Trinity) | $150K–$500K/project | Stale within a quarter, lengthy delivery |
| Internal manual research | ~1 FTE | Doesn't scale beyond top 50 providers, no anomaly detection |

### 2.2 Why this matters now

CMS Open Payments was created by the Sunshine Act (Affordable Care Act, 2010) specifically to make this data transparent and public. The full national dataset has been freely downloadable since 2014. **The commercial value of cross-referencing it with the NPI Registry has been latent in the public domain for over a decade — what was missing was the engineering work to make it queryable at scale.** That gap is what this platform closes.

### 2.3 Business impact of not solving

Without this platform, a manufacturer like Revance making a competitive entry against Allergan's Botox:

- Cannot identify which 3,904 multi-competitor physicians are the highest-conversion targets.
- Cannot geographically prioritize Q1 sales push (currently allocated by rep gut-feel).
- Cannot quantify the addressable competitive footprint ($71.7M in 2023, this platform reveals).
- Cannot surface unusual payment patterns for compliance review (industry baseline: ~1% of providers warrant a second look).

---

## 3. Stakeholder Analysis

| Stakeholder | Role | What they need from the platform | Why it matters to them |
|---|---|---|---|
| **Sales Leadership** | VP / SVP Commercial | Quarterly territory health rankings, addressable competitor revenue per region, named priority targets | Sets quota allocation; presents to executive team and the board on competitive position |
| **Territory Reps** | Field sales reps | A weekly call list of competitor-exposed physicians in their territory, with the recent payment context | Their day-to-day workflow — they need to walk into Monday with the next ten calls already prioritized |
| **Compliance Team** | VP Compliance / RAQA | Flagged providers with anomalous payment patterns (e.g., receiving from 30+ distinct manufacturers) | Internal compliance + SOX-style audit posture; FCPA risk surface for high-volume payment recipients |
| **Executive Team** | C-suite, Board | Quarterly headline number on competitive exposure (the "$71.7M flowing past us" framing) | Strategic narrative for analyst calls, M&A discussions, product-launch business cases |
| **Data Science / IT** | Data platform team | A reproducible, version-controlled pipeline with clear ownership of each layer (RAW → ANALYTICS → ML) | Operates the platform, owns the on-call rotation, integrates with downstream systems |
| **Field Marketing** | Marketing ops | Audience definitions for targeted programs (e.g., "all dermatologists in CA paid >$10K by Allergan") | Builds list-based campaigns (events, webinars, dimensional mail) on quantitative criteria |

---

## 4. Business Requirements

Each requirement is uniquely numbered (`BR-NNN`), tagged with a priority (Must / Should / Could / Won't, MoSCoW), and has explicit acceptance criteria.

### BR-001 — Identify physicians receiving payments from aesthetic-pharma competitors

**Priority:** Must
**Description:** The system shall identify every physician in the US who received a 2023 CMS Open Payments transaction from at least one Revance commercial competitor (Allergan/AbbVie, Galderma, Merz, Evolus), partitioned by competitor family.

**Acceptance criteria:**
- AC-001.1 — System produces a queryable table containing one row per physician × competitor-family combination.
- AC-001.2 — The table includes the total payment amount, payment count, and most-recent payment date per family.
- AC-001.3 — Physician identity is resolved via NPI; results are joined to the NPPES NPI Registry to surface provider name, specialty, and practice state.
- AC-001.4 — Filter is restricted to physicians in dermatology or plastic surgery (CMS specialty taxonomy strings beginning with "Dermatology" or "Plastic Surgery").
- AC-001.5 — System excludes providers whose NPI has been deactivated (NPPES `NPI_DEACTIVATION_DATE` is not null).

**Verified by:** `HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE` table. **12,368** rows produced in the 2023 dataset.

---

### BR-002 — Segment providers by commercial engagement level

**Priority:** Must
**Description:** The system shall partition all 934,000+ payment-receiving providers into four commercially actionable segments — **KOL**, **Loyalist**, **Growth**, and **Dormant** — based on payment volume, payment breadth (distinct manufacturers), and engagement frequency.

**Acceptance criteria:**
- AC-002.1 — Each provider is assigned exactly one segment label.
- AC-002.2 — Segment assignment is derived from a clustering algorithm (KMeans, k=4) on standardized payment features.
- AC-002.3 — Segment labels are derived from centroid characteristics, not from cluster IDs (KMeans cluster IDs are non-deterministic across runs).
- AC-002.4 — Each segment is internally documented with its business definition, expected size, and recommended commercial action.

**Verified by:** `HEALTHCARE_DB.ML.PROVIDER_SEGMENTS` table. **934,571** rows produced.

| Segment | Definition | Size (2023) | Recommended action |
|---|---|---:|---|
| KOL | High payment volume, paid by 10+ distinct manufacturers | 144,132 | Broad-pitch outreach; competitive products on a level playing field |
| Loyalist | High average payment, low breadth (~7 manufacturers) | 5,943 | Brand-anchored; long-game relationship development |
| Growth | Moderate payment volume, 4–5 manufacturers | 324,983 | Expansion targets; easiest segment to grow share |
| Dormant | < $100 average payment, 1–2 manufacturers | 459,513 | Re-engagement; not a first-call audience |

---

### BR-003 — Flag anomalous payment patterns for compliance review

**Priority:** Must
**Description:** The system shall flag the top 1% of providers whose payment patterns are statistically anomalous (outliers in payment volume, breadth, or frequency relative to the population) and produce a list ranked by anomaly severity for review by the compliance team.

**Acceptance criteria:**
- AC-003.1 — Anomaly detection runs unsupervised (no labelled training data required).
- AC-003.2 — Contamination level is configurable; default is 1% (≈ 9,346 providers in the 2023 population).
- AC-003.3 — Each flagged provider has a numeric anomaly score (lower = more anomalous) and a binary IS_ANOMALY flag.
- AC-003.4 — Top 20 anomalies are joined to provider names for direct compliance review.

**Verified by:** `HEALTHCARE_DB.ML.PAYMENT_ANOMALIES` table. **9,346 / 934,571** flagged (= 1.00% target met).

**Compliance signal validated:** Top anomalies are providers paid by 26–59 distinct manufacturers (typical population: 1–5). This breadth of pharma engagement is the canonical pattern that warrants a closer look under federal anti-kickback statute and Sunshine Act review.

---

### BR-004 — Surface territory-level opportunity scores

**Priority:** Must
**Description:** The system shall rank US states by total competitor-payment exposure within the in-scope specialties, supporting commercial leadership's quarterly territory-investment decisions.

**Acceptance criteria:**
- AC-004.1 — Output is sorted by total competitor $ descending.
- AC-004.2 — Each state's metrics include: total competitor $, distinct competitor-exposed providers, Allergan share (% of state competitor $ flowing to Allergan), most recent payment date.
- AC-004.3 — Top 10 states are visually distinguished from the long tail.
- AC-004.4 — Color encoding flags Allergan-dominated states (≥ 70 % Allergan share = high competitive concentration).

**Verified by:** Dashboard section "Competitor Exposure by Territory".

---

### BR-005 — Enable filtering by state, specialty, payment threshold, and segment

**Priority:** Must
**Description:** The dashboard shall provide global filters for state, specialty, provider segment, and minimum payment threshold. All charts and tables update consistently in response to filter changes.

**Acceptance criteria:**
- AC-005.1 — Sidebar exposes four filters: State (multiselect), Specialty (multiselect), Segment (multiselect KOL/Loyalist/Growth/Dormant), Min Competitor $ (numeric slider).
- AC-005.2 — Filter combinations are AND-ed (more filters = narrower result set).
- AC-005.3 — Specialty filter displays distinguishable values (CMS taxonomy prefixes like "Allopathic & Osteopathic Physicians|" are stripped from display).
- AC-005.4 — Dashboard re-renders all sections within 1 second of a filter change (cached data).
- AC-005.5 — Filter selections persist within a single Streamlit session; reset on page reload.

**Verified by:** Dashboard sidebar.

---

### BR-006 — Export priority target list (added during build)

**Priority:** Should
**Description:** Users shall be able to download the filtered priority sales-target list as a CSV file for distribution to rep teams via existing email / CRM workflows.

**Acceptance criteria:**
- AC-006.1 — A "Download Priority Target List" button is visible on the dashboard.
- AC-006.2 — The exported CSV contains: physician NPI, full name, state, specialty, total competitor $, Allergan $, other competitor $, segment, opportunity score.
- AC-006.3 — Export respects the active sidebar filters.

**Verified by:** Dashboard footer.

---

## 5. Data Sources

### 5.1 CMS Open Payments (Centers for Medicare & Medicaid Services)

**Source:** <https://www.cms.gov/openpayments/data>
**File used:** Detailed Dataset, Program Year 2023, all payment types (`OP_DTL_GNRL_PGYR2023_*.csv`, `OP_DTL_RSRCH_PGYR2023_*.csv`, `OP_DTL_OWNRSHP_PGYR2023_*.csv`)
**Size:** ~700 MB compressed; ~8 GB uncompressed; 15.8 million row total
**Refresh cadence:** CMS publishes annual program years and applies revisions for ~2 years after the initial release.

**Why chosen:**
- **Legally mandated:** The Sunshine Act (ACA §6002) compels every applicable manufacturer to report any payment ≥ $10 to a covered physician. There is no more authoritative source for this data.
- **Public domain:** No licensing, no quota, no vendor lock-in.
- **Granular:** Per-payment grain with payment date, amount, nature, product association, and recipient NPI.
- **Covers the in-scope specialties:** Dermatologists and plastic surgeons receive payments under their CMS-tracked specialty codes.

**Known limitations:**
- A ~3-month lag between transaction date and publication.
- Some smaller manufacturers (incl. Revance Therapeutics in PY 2023) do not appear if reporting thresholds aren't met or filings are delayed.
- Free-text fields (manufacturer names) have minor variation (e.g., "Allergan, Inc." vs "ALLERGAN USA, INC." vs "AbbVie Inc.") — addressed by `ILIKE` matching in the competitor analysis.

### 5.2 NPPES NPI Registry (National Plan and Provider Enumeration System)

**Source:** <https://download.cms.gov/nppes/NPI_Files.html>
**File used:** Full monthly dump (`NPPES_Data_Dissemination_<Month>_<Year>.zip`)
**Size:** ~1 GB compressed; ~11 GB uncompressed; 9.6 million row provider master
**Refresh cadence:** CMS publishes a full monthly file and weekly incremental updates.

**Why chosen:**
- **Authoritative provider master:** Every US-licensed healthcare provider must have an NPI to bill Medicare/Medicaid. There is no more complete source.
- **Public domain:** Same legal posture as Open Payments.
- **Joins cleanly to Open Payments:** Both datasets use NPI as the primary key for physicians, so the cross-reference is a direct equi-join.
- **Includes commercially relevant attributes:** State, specialty taxonomy, entity type (individual vs organization), credentials.

**Known limitations:**
- The full file is 330 columns wide; only ~9 are commercially relevant. Column projection at load time is therefore a non-negotiable cost optimization (the platform loads only the 9 relevant columns).
- Specialty taxonomies use a structured but verbose format ("Allopathic & Osteopathic Physicians|Dermatology|Procedural Dermatology") that must be normalized for human display.

---

## 6. Out of Scope

The following are explicitly **out of scope** for the current platform release. They are documented here to prevent scope creep and to inform a future-state roadmap.

- **CRM integration.** No automatic write-back to Salesforce / Veeva. Export is CSV-only.
- **Real-time refresh.** Refresh is scheduled (daily for raw, weekly for analytics, daily for anomalies). No streaming ingest.
- **Multi-year time series.** Only Program Year 2023 is loaded. The model is year-agnostic and supports additional years with a load-script parameter change.
- **Non-US providers.** NPI Registry only covers US providers. International expansion is out of scope.
- **Specialties beyond dermatology and plastic surgery.** Competitor analysis is scoped to medical aesthetics. Expanding to other specialties (oncology, cardiology) is a SQL filter change.
- **Provider-level PII beyond NPPES public attributes.** No augmentation with email, phone, or other contact data.
- **SCD-2 history on dim_providers.** A provider's specialty / state can change; current model overwrites on rebuild.
- **Compensation reasonableness scoring.** Anomaly detection flags unusual *patterns*, not unusual *prices*.

---

## 7. Assumptions

- CMS Open Payments and NPPES will continue to be published in their current format and cadence.
- Anonymized public data is sufficient for commercial intelligence; no HIPAA-protected PHI is used.
- The Snowflake platform is the system of record for both raw and modeled data.
- Streamlit is acceptable as the presentation layer for internal commercial users (< 50 concurrent).
- One commercial year of data is sufficient for a Q1 push; multi-year trending is a future enhancement.

---

## 8. Constraints

| Constraint | Impact on solution |
|---|---|
| Total infrastructure budget ≤ $500/quarter | Drove the choice of an X-SMALL Snowflake warehouse and 5-minute auto-suspend |
| CMS bulk download is gated behind a click-through agreement | Cannot fully automate the source download; user must drop files into `~/Downloads/` |
| Anaconda packages must be pre-approved before in-Snowflake Snowpark Python procs run | Anomaly refresh stored procedure depends on the Snowflake Anaconda terms being accepted |
| The NPI master file is 10 GB uncompressed | Required column projection at load time and external pre-compression with `pigz` |
| Dashboard must run on a single user's machine for the portfolio demo | Streamlit chosen over a multi-tenant BI tool like Looker or Tableau |

---

## 9. Glossary

See [data_dictionary.md](data_dictionary.md#business-glossary) for full term definitions:

- **KOL** (Key Opinion Leader)
- **Competitor exposure**
- **Anomaly score**
- **Payment frequency score**
- **NPI** (National Provider Identifier)
- **Open Payments** (CMS Sunshine Act dataset)

---

## 10. Approval

| Role | Name | Approval | Date |
|---|---|---|---|
| Project Sponsor | Commercial Operations | ☐ | _ |
| Business Owner | Sales Leadership | ☐ | _ |
| Technical Lead | Data Platform | ☐ | _ |
| Compliance Officer | RAQA | ☐ | _ |

_(Illustrative — this is a portfolio project, not a production deployment.)_
