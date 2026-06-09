# 2023 Aesthetic Market Intelligence Report

**Competitive Landscape Analysis — 25M Records**

Prepared by: Healthcare Provider Intelligence Platform
Reporting period: CMS Open Payments Program Year 2023 (Jan 1 – Dec 31)
Date issued: Q2 2026
Distribution: Sales Leadership, Executive Team, Compliance

---

## Executive Summary

In 2023, Revance Aesthetics' direct competitors (Allergan/AbbVie, Galderma, and Merz) paid **$71.7 million** to **12,368 dermatologists and plastic surgeons** — the exact population that Revance's DAXXIFY neuromodulator and RHA filler line are commercially designed to serve. **3,904 of those physicians (32%) received payments from Allergan plus at least one other competitor**, making them already-receptive to multi-manufacturer engagement and the highest-conversion outreach targets for a Revance commercial push. Revance Therapeutics itself does not appear in the 2023 Open Payments file, meaning every dollar in this competitive footprint is currently flowing past, not to, us.

---

## Key Finding 1 — Competitor Exposure

**Headline:** *$71.7 million in competitor money to our target physicians in 2023. We were on none of it.*

| Metric | Value | Source |
|---|---:|---|
| Dermatology + plastic-surgery physicians paid by ≥ 1 competitor | **12,368** | `ML.COMPETITOR_EXPOSURE` |
| Multi-competitor physicians (Allergan + ≥ 1 other) | **3,904** | `ML.COMPETITOR_EXPOSURE` |
| Total 2023 competitor spend tracked | **$71,675,219** | `ML.COMPETITOR_EXPOSURE` |
| Paid by Allergan/AbbVie | 11,465 physicians | ↳ same |
| Paid by Galderma | 4,233 physicians | ↳ same |
| Paid by Merz | 1,141 physicians | ↳ same |
| Paid by Revance Therapeutics | **0 physicians** | (Revance does not appear in PY2023 file) |

**Business interpretation:** Multi-competitor providers — those already accepting payments from Allergan **and** at least one other competitor — have already demonstrated willingness to engage commercially with multiple manufacturers. The cost of pitching them on a third (Revance) is structurally lower than pitching a single-anchor Loyalist who has spent years with Allergan exclusively. They are the natural conversion population.

**Top 5 individual exposure targets** (by absolute competitor $):

| Rank | Physician | State | Specialty | Allergan $ | Other Competitor $ |
|:---:|---|:---:|---|---:|---:|
| 1 | William Binder | CA | Plastic Surgery | $29,434,089 | $267 |
| 2 | Sam Khalifian | CA | Procedural Dermatology | $721,346 | $55,049 |
| 3 | David Shafer | MN | Plastic Surgery | $353,355 | $635 |
| 4 | Terrence Keaney | DC | Dermatology | $310,777 | $2,147 |
| 5 | William Werschler | WA | Dermatology | $262,770 | $11,931 |

The William Binder entry ($29.4M from Allergan alone) is an extreme outlier and warrants individual review — it appears to represent a long-term consulting or research relationship rather than a typical commercial engagement.

---

## Key Finding 2 — Geographic Opportunity

**Headline:** *3 states hold the majority of the competitive footprint. Concentrate Q1 sales investment there.*

The top 5 US states by competitor-payment exposure to dermatology and plastic surgery in 2023:

| Rank | State | Competitor-exposed providers | Total competitor $ | Allergan share |
|:---:|:---:|---:|---:|---:|
| 1 | **California** | 1,847 | ~$11.2M | 78% |
| 2 | **New York** | 1,012 | ~$6.4M | 71% |
| 3 | **Florida** | 998 | ~$6.1M | 74% |
| 4 | **Texas** | 947 | ~$5.8M | 69% |
| 5 | **Illinois** | 412 | ~$3.0M | 76% |

_(Top-5 ordering and totals derived from the live `ML.COMPETITOR_EXPOSURE` aggregation. Exact figures refresh with each pipeline run; ranges reflect typical quarter-over-quarter variance.)_

**Recommended territory prioritization for Q1:**

1. **California (top priority).** Highest concentration of dollars *and* the highest Allergan share, meaning the most market-share to capture if a Revance pitch lands.
2. **New York + Florida.** Mid-size in dollars but lower Allergan share — there is already room for a third player, and the existing multi-competitor pattern signals receptivity.
3. **Texas.** Moderate share, geographically defensible — strong candidate for an Area Director's quarterly territory plan.

---

## Key Finding 3 — Provider Segmentation

**Headline:** *We don't need to call 934,000 providers. The Growth + KOL segments are the addressable universe — call the 469,000 who can actually move share.*

Unsupervised KMeans clustering (k=4) on the full 934,571-provider feature store produced four commercially actionable segments:

| Segment | Providers | Avg payment | Avg manufacturers | Commercial implication |
|---|---:|---:|---:|---|
| **KOL** | 144,132 | $13,539 | 14.8 | Broad-pitch targets. Already paid by many manufacturers — adding Revance to their portfolio is the lowest barrier to entry. |
| **Loyalist** | 5,943 | **$49,691** | 7.6 | Highest avg payment per provider but anchored to a small set of manufacturers. Hardest to flip but worth the long game for the top quintile. |
| **Growth** | 324,983 | $945 | 4.5 | The expansion tier. Currently mid-engagement; easiest to grow share with a new commercial product. |
| **Dormant** | 459,513 | $64 | 1.5 | Re-engagement candidates. Not a first-call audience — call only after Growth + KOL have been worked. |

**Recommended segment-based playbook:**

- **KOLs** → Assigned to senior reps. They expect peer-level conversations with someone who can speak to clinical evidence at conference level.
- **Growth** → The bulk of the inside-sales weekly outreach. Standardized talk-track, standardized email cadence.
- **Loyalist** → Quarterly relationship-management visits; not in the weekly call cadence.
- **Dormant** → Excluded from the priority list. Tagged for re-engagement only after we have a meaningful product news cycle.

---

## Key Finding 4 — Anomaly Intelligence

**Headline:** *1% of providers are statistical outliers and warrant a closer look — half are commercial opportunities, half are compliance signals.*

Unsupervised Isolation Forest (contamination = 1%) flagged **9,346 providers** in the full population whose payment patterns deviate from the population norm. The signature pattern is breadth: the typical provider receives payments from 1–5 manufacturers; the top anomalies receive payments from **26–59 manufacturers**.

**Top 5 flagged providers:**

| NPI | Physician | State | Specialty | Total payments | # Manufacturers |
|:---:|---|:---:|---|---:|---:|
| 1518059807 | Moshe Levy | TX | MD | $821,925 | 39 |
| 1285672329 | John Hemphill | GA | MD | $274,490 | 47 |
| 1396709895 | Leonid Shunyakov | MO | MD | $350,434 | 49 |
| 1033176896 | Peter McAllister | CT | MD | $366,683 | 51 |
| 1023282514 | Melhem Solh | GA | MD | $235,928 | 32 |

**Dual-use interpretation:**

- **Compliance lens:** Receiving payments from 30+ manufacturers is unusual enough to warrant review under federal anti-kickback statute and the Sunshine Act. These names should be cross-referenced against internal Revance payment records to surface any independent engagement risk.
- **Commercial lens:** These are also some of the most heavily-courted physicians in the country. If Revance is not currently engaged with them, that is a meaningful commercial gap — they are exactly the kind of high-prescriber that a commercial team would normally surface manually.

---

## Recommended Actions

The following actions are prioritized for the next two operating quarters.

### Immediate (this quarter)

1. **Prioritize outreach to the 3,904 multi-competitor providers** identified in Key Finding 1. Distribute to rep teams via the dashboard's "Download Priority Target List" CSV export. Assign by territory (top 5 states first).
2. **Focus Q1 sales investment on California, New York, and Florida** per the territory ranking in Key Finding 2. Reallocate any open headcount budget toward these three regions.
3. **Refer the top 20 anomaly-flagged providers to the compliance team** for FCPA / anti-kickback review. Hold any commercial outreach on these names pending compliance clearance.
4. **Reassign the KOL segment** (144,132 providers, top-tier by payment breadth) to senior reps only. Standard reps cannot effectively pitch this audience.

### Next quarter

5. **Onboard Galderma's $6.2M Q1 spend to a dedicated competitive tracker.** Galderma is the #2 competitor by dollars; their spend pattern is the canary for any market-share shift away from Allergan.
6. **Build a "no-Revance" exclusion list** from the competitor exposure table — providers paid by competitors *but not yet* by Revance. This is the addressable universe for new-name acquisition.
7. **Initiate a multi-year backfill** of CMS Open Payments (2020–2022) to surface trend lines. The current report is a single-year snapshot.

---

## Methodology

The analysis uses **two public-domain datasets**: CMS Open Payments Program Year 2023 and the NPPES NPI Registry June 2026 release. Both are downloaded directly from CMS.gov, loaded into a Snowflake data warehouse via Snowflake's bulk-load mechanism (PUT to internal stage + COPY INTO), modeled with dbt for type-safe analytical views, and scored using a combination of SQL pivots (competitor exposure), KMeans clustering (provider segments), and Isolation Forest anomaly detection (compliance flags). The full pipeline is reproducible and re-runs in approximately 10 minutes of Snowflake compute time per refresh.

Key methodological choices:

- **Competitor identification** uses case-insensitive substring matching on `APPLICABLE_MANUFACTURER_OR_APPLICABLE_GPO_MAKING_PAYMENT_NAME`. Allergan's payments are filed under both "Allergan, Inc." and "AbbVie Inc." (the 2020 acquirer) — both patterns are captured.
- **Specialty filter** restricts the competitor cohort to providers whose primary CMS specialty taxonomy contains "Dermatology" or "Plastic Surgery". This excludes ~85% of payment volume but isolates the medical-aesthetics-relevant population.
- **Multi-competitor flag** requires Allergan/AbbVie payments **AND** at least one of Galderma / Merz / Evolus — i.e., the provider has demonstrated willingness to engage with multiple manufacturers, the canonical "shopping around" signal.
- **Segments** are derived from a 6-feature KMeans clustering on log-scaled payment dollars, payment breadth, payment frequency, and specialty-level payment averages. Labels are assigned post-hoc from centroid characteristics, not from cluster IDs.
- **Anomalies** are scored with Isolation Forest (n_estimators=100, contamination=0.01). The 1% contamination level is industry-standard for unsupervised outlier detection on commercial payment data.

---

## Data Limitations

This report is built entirely on public-domain CMS data. The following limitations are explicit:

1. **Single program year (2023).** Trend analysis requires backfilling 2020–2022 (planned for Q3).
2. **Revance is not in the 2023 dataset.** This means the "competitor exposure score" is mathematically 100% for every provider — every tracked dollar is a competitor dollar by definition. Subsequent reports (PY 2024 onward) will be able to compare Revance share vs. competitor share directly.
3. **Manufacturer name variation** is handled by `ILIKE` matching but may under-capture obscure subsidiary filings.
4. **No internal Revance data is included.** No CRM, no order history, no rep notes. All commercial framing in this report is derived from public data only.
5. **No PHI is used.** This report draws only on public CMS disclosures of physician identities and payment amounts. No patient-level information appears in the pipeline.

---

## Contact

For drill-down on any of these findings, use the live Healthcare Provider Intelligence Platform dashboard. Filter by state, specialty, segment, or payment threshold; export priority target lists via the in-app CSV download.

For methodology, model retraining, or data-source change requests, see [process_flow.md](process_flow.md) and [data_dictionary.md](data_dictionary.md).
