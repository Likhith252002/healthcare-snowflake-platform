# Elevator Pitch — Healthcare Provider Intelligence Platform

Two 60-second scripts, key metrics to lead with, and the questions you should expect to be asked.

---

## Version 1 — For a hiring manager (non-technical)

> "I built a platform that takes 25 million public records of pharma-to-physician payments and turns them into a competitive sales-intelligence tool for a medical aesthetics company like Revance Aesthetics.
>
> The problem it solves: companies like Revance spend $60K to $100K per quarter on third-party data vendors to find out which dermatologists are being paid by competitors like Allergan and Galderma. The data they're paying for is actually public — published by CMS under the Sunshine Act. The gap was the engineering to make it queryable at scale.
>
> Using that public data, the platform identifies **3,904 dermatologists and plastic surgeons** who got paid by Allergan **and** at least one other competitor in 2023. Those are the natural conversion targets for a Revance sales push. The platform also surfaces **$71.7 million in competitor dollars** flowing to that target audience that Revance currently isn't on. End-to-end, it costs about $2 in cloud credits per refresh, versus the $60K vendor price tag.
>
> My role was the business analysis piece — defining the requirements, mapping the data sources, writing the executive insights report, and translating the technical output into recommendations a sales team can act on Monday morning."

**Why this version works:** Leads with the dollar amount (always lead with the dollar amount). Frames the BA as the translator between raw data and business action. Avoids any technical jargon.

---

## Version 2 — For a technical BA lead

> "It's an end-to-end commercial-intelligence platform on CMS Open Payments and the NPI Registry — 25 million rows loaded into Snowflake, transformed with dbt, scored with Snowpark and scikit-learn, served through a Streamlit dashboard.
>
> The interesting part for a BA is the requirements modeling: I had to translate a fuzzy commercial question — *who should our sales team call this quarter* — into measurable acceptance criteria. The platform's six business requirements (BR-001 through BR-006) each have testable outputs: competitor exposure produces a 12,368-row table, KMeans segmentation labels 934K providers into four named segments, Isolation Forest flags the top 1% as anomalies. Every requirement is verified by a row count and a sample query.
>
> Stakeholder analysis covers four personas — sales leadership, territory reps, compliance, executive team — each with a different view into the same data. The dashboard exposes those views as filterable sections. There's also a 1,200-line data dictionary covering all 10 production tables and a business glossary that defines the terms — KOL, competitor exposure, anomaly score — that the dashboard uses.
>
> Outputs are paired with an executive insights report that translates the model output into prioritized actions: which 3,904 providers to call, which 3 states to focus on, which 20 anomalies to refer to compliance."

**Why this version works:** Demonstrates BA fluency (requirements traceability, stakeholder analysis, data dictionary, glossary). Shows you understand the difference between *building* something and *documenting* it well enough for another team to operate it. Sells the rigor.

---

## Key metrics to always mention

These five numbers should be at the front of your mouth in any conversation about this project. They are concrete, sourceable, and impressive in any order.

| Metric | Value | Why it matters |
|---|---|---|
| Source rows ingested | **25.4 million** | Demonstrates ability to operate at scale |
| Providers indexed | **9.6 million** | Full national coverage, no sampling |
| 2023 competitor dollars mapped | **$71.7 million** | The headline business number |
| Multi-competitor priority targets identified | **3,904** | Specific, actionable, "calls to make this quarter" |
| End-to-end refresh cost | **~$2 / $0.50 per run** | Quantifies the build's economic value vs. vendor pricing |

---

## Questions to expect

Most BA interviewers will pull from a small set of common angles. Here are the ones to be ready for.

### "Walk me through how you scoped the requirements."

> "I started from the stakeholder analysis — four personas, each with a different question. Sales leadership wants territory rankings; territory reps want a weekly call list; compliance wants anomaly flags; executives want the headline number. I translated each persona's question into a Must-have requirement (BR-001 through BR-005). Each requirement has explicit acceptance criteria — what data table satisfies it, what row count to expect, what filter behavior to verify. The whole list fits on a single page so the technical team can build to spec without ambiguity."

### "What's your acceptance criteria style?"

> "Bulleted, testable, traceable to a specific data artifact. For example, BR-001 (identify competitor-paid physicians) has AC-001.1 through AC-001.5, the last of which says 'system excludes providers whose NPI has been deactivated.' I can hand that to QA and they can write a SQL test for it: `SELECT COUNT(*) FROM ML.COMPETITOR_EXPOSURE WHERE PHYSICIAN_NPI IN (SELECT NPI FROM RAW.NPI_PROVIDERS WHERE NPI_DEACTIVATION_DATE IS NOT NULL)` should return zero."

### "How did you decide on the segmentation buckets?"

> "I didn't pick them arbitrarily. KMeans was run with k=4 on six standardized features, and the cluster centroids dictated the labels — the cluster with the highest payment volume and highest manufacturer breadth became KOL; the cluster with high volume but low breadth became Loyalist; lowest volume became Dormant; the remaining cluster became Growth. The point is the labels are derived from the *data*, not from a marketing taxonomy. That's a defensible analytic posture if anyone challenges the segment definitions in a strategy meeting."

### "What data sources did you use and why?"

> "Two — CMS Open Payments and the NPPES NPI Registry. Both public domain. Open Payments because it's the only authoritative source for physician-pharma payments (the Sunshine Act mandates it). NPI Registry because every US-licensed provider must have an NPI to bill Medicare, so the registry is the canonical provider master. They join cleanly on NPI. I documented the why-this-source decision in the business requirements doc."

### "What's not in scope?"

> "Real-time refresh, CRM write-back, non-US providers, specialties beyond derm and plastic surgery, multi-year time series. Each of those is a roadmap item, not a current-release feature. Documenting out-of-scope explicitly prevents scope creep when stakeholders ask 'can it also do X?' — I can point to the BRD and say no, that's roadmap, here's what we deliver in v1."

### "How do you handle data quality issues?"

> "Three layers of defense. First, the RAW load uses `ON_ERROR = CONTINUE` so a malformed row doesn't poison the load. In this build, zero rows were rejected across all four files. Second, the dbt staging layer casts using `TRY_TO_DATE` and `TRY_CAST` so non-conforming values become NULL rather than crash the model. Third, the analytics tables filter out NULLs in critical columns (payment amount, NPI). At every step, I track row count before and after — that's how I know dim_providers correctly excludes 365K deactivated NPIs out of the 9.6M raw rows."

### "How would you communicate findings to non-technical stakeholders?"

> "Two channels. First, the live dashboard, which encodes business language at every step — chart titles say 'Priority Sales Targets' not 'Top 50 Providers', the anomaly table is labeled 'Compliance Review Queue', and the headline number is always in dollars. Second, the executive insights report — a four-key-findings document built from the same data, with recommended actions numbered and prioritized for the next operating quarter. The dashboard is for daily ops; the report is for the quarterly executive review."

### "What did you learn from this project?"

> "Two things stand out. First, the most underrated BA skill is *post-hoc labeling* — KMeans gives you cluster IDs, not names; making those names defensible from the data, not from a marketing wishlist, is harder than it sounds. Second, the gap between 'the data exists in the public domain' and 'someone can use it to make a decision' is enormous — and that gap is exactly where a BA adds value. The engineering to make 25 million rows queryable is half the work; translating the output into 'call these 3,904 providers in this order' is the other half."

---

## What to avoid saying

- **"I built the entire platform."** You built the BA layer on top of an existing technical platform. Be precise about the scope of your contribution.
- **"I'm not a developer."** Even if true, this framing weakens you. Say "I focus on the business analysis side, but I'm comfortable reading SQL and Python well enough to verify model output."
- **"The numbers are illustrative."** They are not. Every metric in this project comes from a real run of the pipeline against real public CMS data. Cite the source table and let the row count speak for itself.
- **Vague action verbs** like "leveraged" or "synergized." Say what the platform *does* — "identifies 3,904 providers," "flags 9,346 anomalies," "maps $71.7M in competitor spend."

---

## Closing line for the conversation

Pick one of these to end with depending on the energy in the room:

- **Confident:** "I'd be happy to walk through the dashboard live. Five clicks gets you from the headline number to a downloadable CSV of priority targets."
- **Curious:** "I'd be interested to hear how your team currently handles competitor intelligence — I'm curious which of the four stakeholder personas in my BRD matches up to your sales-leadership workflow."
- **Collaborative:** "The platform is open on my GitHub if you want to look at the data dictionary or the requirements doc. It's all there."
