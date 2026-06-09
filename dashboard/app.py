"""
Healthcare Provider Intelligence Platform — enterprise dashboard.

Read-side of the pipeline. Lands on three questions for a Revance commercial
leader, in order of priority:

  1. Where (which states + specialties) is the most competitor money flowing
     to my target physicians?
  2. Which specific providers does the rep team need to engage this quarter
     to flip Allergan/Galderma/Merz spend toward DAXXIFY + the RHA fillers?
  3. Which providers warrant a closer look — anomalous payment patterns,
     unusual breadth of pharma engagement, or out-of-segment behavior?

Reads from HEALTHCARE_DB live via Snowflake's Python connector. All loaders
are @st.cache_data so a session-wide filter change is sub-second.
"""

from __future__ import annotations

import html as _html
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import snowflake.connector
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import SNOWFLAKE_CONFIG  # noqa: E402


# ---------------------------------------------------------------------------
# Brand palette + plotly defaults
# ---------------------------------------------------------------------------

REVANCE_RED = "#C8102E"
REVANCE_RED_DEEP = "#7A0A1B"
DARK_BG = "#0A0F1E"
PANEL_BG = "#111A2E"
CARD_BG = "#152037"
CARD_BG_RAISED = "#1B2845"
BORDER = "#1F2D4D"
TEXT_PRIMARY = "#F5F7FA"
TEXT_MUTED = "#9CA3AF"
SUCCESS = "#00C853"
WARNING = "#FFB300"
DANGER = "#EF4444"

PLOTLY_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(color="#E5E7EB", family="Inter, -apple-system, sans-serif", size=13),
    margin=dict(l=10, r=10, t=50, b=10),
    title=dict(font=dict(size=15, color="#FFFFFF")),
    legend=dict(bgcolor="rgba(0,0,0,0)"),
)

SEGMENT_COLORS = {
    "KOL": REVANCE_RED,
    "Loyalist": "#7A2632",
    "Growth": SUCCESS,
    "Dormant": "#4B5563",
}


st.set_page_config(
    page_title="Healthcare Provider Intelligence Platform",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ---------------------------------------------------------------------------
# Custom CSS — enterprise dark navy theme
# ---------------------------------------------------------------------------

st.markdown(
    f"""
    <style>
        .stApp {{
            background-color: {DARK_BG};
            color: {TEXT_PRIMARY};
        }}
        section[data-testid="stSidebar"] {{
            background-color: #060B1A;
            border-right: 1px solid {BORDER};
        }}
        section[data-testid="stSidebar"] * {{ color: #E5E7EB !important; }}
        h1, h2, h3, h4 {{
            color: #FFFFFF !important;
            font-family: Inter, -apple-system, sans-serif;
            letter-spacing: -0.01em;
        }}
        .block-container {{ padding-top: 1.5rem !important; max-width: 1500px; }}

        /* Header banner */
        .hero {{
            background: linear-gradient(135deg, #0E1A36 0%, #1B0F1F 60%, #3A0B14 100%);
            border: 1px solid #25325A;
            border-radius: 16px;
            padding: 1.8rem 2.25rem 1.6rem 2.25rem;
            margin-bottom: 1.5rem;
            box-shadow: 0 8px 28px rgba(200, 16, 46, 0.15);
        }}
        .hero h1 {{
            font-size: 2.2rem; font-weight: 800; margin: 0;
            color: #FFFFFF;
            background: linear-gradient(90deg, #FFFFFF 0%, #FCA5A5 100%);
            -webkit-background-clip: text; -webkit-text-fill-color: transparent;
        }}
        .hero p {{ color: #B8C5E0; font-size: 1.02rem; margin: 0.4rem 0 0 0; }}
        .hero .timestamp {{ color: rgba(255,255,255,0.45); font-size: 0.78rem; margin-top: 0.6rem; }}

        /* Section header */
        .section-header {{
            border-left: 4px solid {REVANCE_RED};
            padding: 0 0 0 1rem;
            margin: 2.25rem 0 1.1rem 0;
        }}
        .section-header h2 {{
            margin: 0; font-size: 1.4rem; font-weight: 700;
        }}
        .section-header p {{
            margin: 0.3rem 0 0 0; color: {TEXT_MUTED}; font-size: 0.9rem;
        }}

        /* KPI / metric cards */
        .kpi {{
            background-color: {CARD_BG};
            border: 1px solid {BORDER};
            border-radius: 10px;
            padding: 1.1rem 1.3rem 1.15rem 1.3rem;
            min-height: 124px;
            box-shadow: 0 2px 6px rgba(0,0,0,0.25);
        }}
        .kpi.high   {{ border-left: 4px solid {DANGER}; }}
        .kpi.medium {{ border-left: 4px solid {WARNING}; }}
        .kpi.low    {{ border-left: 4px solid {SUCCESS}; }}
        .kpi.brand  {{ border-left: 4px solid {REVANCE_RED}; }}
        .kpi-label {{
            color: {TEXT_MUTED}; font-size: 0.72rem;
            text-transform: uppercase; letter-spacing: 0.1em; margin-bottom: 0.5rem;
        }}
        .kpi-value {{
            color: #FFFFFF; font-size: 1.95rem; font-weight: 800; line-height: 1;
        }}
        .kpi-sub {{ color: {TEXT_MUTED}; font-size: 0.82rem; margin-top: 0.5rem; }}

        /* Insight callout */
        .insight-card {{
            background: {PANEL_BG};
            border: 1px solid {BORDER};
            border-left: 3px solid {REVANCE_RED};
            border-radius: 8px;
            padding: 0.95rem 1.15rem;
            color: #E5E7EB;
            margin: 0.75rem 0;
            font-size: 0.93rem;
        }}
        .insight-card.warn {{ border-left-color: {WARNING}; }}
        .insight-card.danger {{ border-left-color: {DANGER}; }}
        .insight-card.success {{ border-left-color: {SUCCESS}; }}

        /* Provider profile card */
        .profile-card {{
            background: {CARD_BG_RAISED};
            border: 1px solid {BORDER};
            border-radius: 12px;
            padding: 1.5rem 1.75rem;
            margin: 0.75rem 0;
        }}
        .profile-name {{
            font-size: 1.5rem; font-weight: 700; color: #FFFFFF; margin: 0;
        }}
        .profile-sub {{
            color: {TEXT_MUTED}; font-size: 0.85rem; margin-top: 0.25rem;
        }}
        .badge {{
            display: inline-block; padding: 0.25rem 0.7rem; border-radius: 999px;
            font-weight: 700; font-size: 0.72rem; letter-spacing: 0.05em;
            text-transform: uppercase; margin-right: 0.4rem; margin-top: 0.45rem;
        }}

        /* Data tables */
        div[data-testid="stDataFrame"] {{
            border: 1px solid {BORDER};
            border-radius: 8px;
            overflow: hidden;
        }}

        /* Sidebar slider track */
        div[data-baseweb="slider"] {{ padding: 0.5rem 0; }}

        /* Business Intelligence Summary panel — three cards under hero */
        .bi-card {{
            background: {CARD_BG};
            border: 1px solid {BORDER};
            border-radius: 12px;
            padding: 1.15rem 1.35rem 1.25rem 1.35rem;
            height: 100%;
            min-height: 215px;
        }}
        .bi-card.insights {{ border-left: 4px solid {REVANCE_RED}; }}
        .bi-card.actions  {{ border-left: 4px solid {SUCCESS}; }}
        .bi-card.refresh  {{ border-left: 4px solid {WARNING}; }}
        .bi-card-title {{
            color: {TEXT_MUTED}; font-size: 0.7rem;
            text-transform: uppercase; letter-spacing: 0.12em;
            margin: 0 0 0.75rem 0; font-weight: 700;
        }}
        .bi-card ul {{
            margin: 0; padding-left: 1.15rem; color: #E5E7EB;
            font-size: 0.93rem; line-height: 1.55;
        }}
        .bi-card ul li {{ margin-bottom: 0.55rem; }}
        .bi-card ul li b {{ color: #FFFFFF; }}
        .bi-card .stamp-big {{
            color: #FFFFFF; font-size: 1.5rem; font-weight: 700;
            margin: 0.25rem 0 0.1rem 0; line-height: 1.1;
        }}
        .bi-card .stamp-sub {{
            color: {TEXT_MUTED}; font-size: 0.85rem; margin-top: 0.4rem; line-height: 1.5;
        }}

        /* Footer */
        .footer {{
            border-top: 1px solid {BORDER};
            margin-top: 3rem;
            padding-top: 1.25rem;
            color: {TEXT_MUTED}; font-size: 0.82rem;
            display: flex; justify-content: space-between; align-items: center;
        }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Snowflake connection (resource-cached so we reuse one connection)
# ---------------------------------------------------------------------------

@st.cache_resource(show_spinner=False)
def get_connection():
    # client_session_keep_alive sends a periodic no-op so the auth token
    # doesn't time out while the dashboard sits open overnight. Without it
    # the cached resource turns into a 390114 "token expired" error after
    # ~4 hours of idle.
    cfg = dict(SNOWFLAKE_CONFIG)
    cfg["client_session_keep_alive"] = True
    conn = snowflake.connector.connect(**cfg)
    cur = conn.cursor()
    cur.execute("USE WAREHOUSE COMPUTE_WH")
    cur.execute("USE DATABASE HEALTHCARE_DB")
    cur.close()
    return conn


def run_query(sql: str) -> pd.DataFrame:
    """
    Execute SQL with a single auto-reconnect if the session token has expired.
    Snowflake error 390114 means the cached connection's auth token timed out
    — clear the cached resource, get a fresh connection, retry exactly once.
    """
    for attempt in (1, 2):
        try:
            cur = get_connection().cursor()
            try:
                cur.execute(sql)
                cols = [d[0] for d in cur.description]
                return pd.DataFrame(cur.fetchall(), columns=cols)
            finally:
                cur.close()
        except snowflake.connector.errors.ProgrammingError as exc:
            if attempt == 1 and getattr(exc, "errno", None) == 390114:
                # Token expired — drop the cached connection and any cached
                # query results, then loop to retry.
                get_connection.clear()
                st.cache_data.clear()
                continue
            raise


# ---------------------------------------------------------------------------
# Cached data loaders
# ---------------------------------------------------------------------------

@st.cache_data(ttl=600, show_spinner="Loading competitor exposure...")
def load_competitor_exposure() -> pd.DataFrame:
    df = run_query(
        """
        SELECT
            ce.PHYSICIAN_NPI,
            ce.PROVIDER_FIRST_NAME,
            ce.PROVIDER_LAST_NAME,
            ce.PROVIDER_STATE,
            ce.PHYSICIAN_SPECIALTY,
            ce.ALLERGAN_AMOUNT,
            ce.GALDERMA_AMOUNT,
            ce.MERZ_AMOUNT,
            ce.EVOLUS_AMOUNT,
            ce.REVANCE_AMOUNT,
            ce.DISTINCT_COMPANIES,
            ce.TOTAL_AESTHETIC_AMOUNT,
            ce.TOTAL_COMPETITOR_AMOUNT,
            ce.COMPETITOR_EXPOSURE_SCORE,
            ce.MULTI_COMPETITOR_EXPOSURE,
            ps.SEGMENT
        FROM HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE ce
        LEFT JOIN HEALTHCARE_DB.ML.PROVIDER_SEGMENTS ps
          ON ce.PHYSICIAN_NPI = ps.NPI
        """
    )
    for col in ["ALLERGAN_AMOUNT", "GALDERMA_AMOUNT", "MERZ_AMOUNT", "EVOLUS_AMOUNT",
                "REVANCE_AMOUNT", "TOTAL_AESTHETIC_AMOUNT", "TOTAL_COMPETITOR_AMOUNT",
                "COMPETITOR_EXPOSURE_SCORE"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    df["DISTINCT_COMPANIES"] = pd.to_numeric(df["DISTINCT_COMPANIES"], errors="coerce").fillna(0).astype(int)
    df["OTHER_COMPETITOR_AMOUNT"] = df["GALDERMA_AMOUNT"] + df["MERZ_AMOUNT"] + df["EVOLUS_AMOUNT"]
    df["OPPORTUNITY_SCORE"] = (
        df["TOTAL_COMPETITOR_AMOUNT"].rank(pct=True) * 60
        + df["MULTI_COMPETITOR_EXPOSURE"].astype(int) * 25
        + (df["DISTINCT_COMPANIES"] >= 2).astype(int) * 15
    ).round(0).astype(int)
    # Short specialty: CMS specialties look like
    #   "Allopathic & Osteopathic Physicians|Dermatology|Procedural Dermatology"
    # The first segment is the same taxonomy-group prefix for every MD, so it
    # truncates the dropdown to identical-looking strings. Strip it so we show
    # just the part that actually distinguishes specialties.
    df["SPECIALTY_DISPLAY"] = (
        df["PHYSICIAN_SPECIALTY"].fillna("")
        .str.replace("Allopathic & Osteopathic Physicians", "", regex=False)
        .str.strip("|")
        .str.strip()
        .replace("", "(unspecified)")
    )
    return df


@st.cache_data(ttl=600, show_spinner="Loading segment summary...")
def load_segment_summary() -> pd.DataFrame:
    df = run_query(
        """
        SELECT
            SEGMENT,
            COUNT(*)                            AS PROVIDERS,
            AVG(TOTAL_PAYMENT_AMOUNT)           AS AVG_PAYMENT,
            MEDIAN(TOTAL_PAYMENT_AMOUNT)        AS MEDIAN_PAYMENT,
            SUM(TOTAL_PAYMENT_AMOUNT)           AS TOTAL_PAYMENT,
            AVG(UNIQUE_PAYING_COMPANIES)        AS AVG_COMPANIES
        FROM HEALTHCARE_DB.ML.PROVIDER_SEGMENTS
        GROUP BY SEGMENT
        """
    )
    for col in ["PROVIDERS", "AVG_PAYMENT", "MEDIAN_PAYMENT", "TOTAL_PAYMENT", "AVG_COMPANIES"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    df["PROVIDERS"] = df["PROVIDERS"].astype(int)
    return df


@st.cache_data(ttl=600, show_spinner="Loading anomaly alerts...")
def load_top_anomalies(limit: int = 500) -> pd.DataFrame:
    df = run_query(
        f"""
        SELECT
            a.NPI,
            COALESCE(NULLIF(TRIM(p.FIRST_NAME), ''), '<unknown>') AS FIRST_NAME,
            COALESCE(NULLIF(TRIM(p.LAST_NAME),  ''), '')          AS LAST_NAME,
            p.STATE,
            p.CREDENTIAL,
            a.TOTAL_PAYMENT_AMOUNT,
            a.TOTAL_GENERAL_PAYMENTS,
            a.TOTAL_RESEARCH_PAYMENTS,
            a.UNIQUE_PAYING_COMPANIES,
            a.ANOMALY_SCORE
        FROM HEALTHCARE_DB.ML.PAYMENT_ANOMALIES a
        LEFT JOIN HEALTHCARE_DB.ANALYTICS.DIM_PROVIDERS p ON a.NPI = p.NPI
        WHERE a.IS_ANOMALY = TRUE
        ORDER BY a.ANOMALY_SCORE ASC
        LIMIT {limit}
        """
    )
    for col in ["TOTAL_PAYMENT_AMOUNT", "TOTAL_GENERAL_PAYMENTS", "TOTAL_RESEARCH_PAYMENTS",
                "ANOMALY_SCORE"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    df["UNIQUE_PAYING_COMPANIES"] = pd.to_numeric(df["UNIQUE_PAYING_COMPANIES"], errors="coerce").fillna(0).astype(int)
    df["PROVIDER"] = (df["FIRST_NAME"].fillna("") + " " + df["LAST_NAME"].fillna("")).str.strip()
    return df


@st.cache_data(ttl=600, show_spinner="Loading headline KPIs...")
def load_kpis() -> dict:
    df = run_query(
        """
        SELECT
            (SELECT COUNT(*) FROM HEALTHCARE_DB.ANALYTICS.DIM_PROVIDERS)
                AS TOTAL_PROVIDERS,
            (SELECT COUNT(*) FROM HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE)
                AS COMPETITOR_EXPOSED,
            (SELECT SUM(TOTAL_COMPETITOR_AMOUNT) FROM HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE)
                AS TOTAL_COMPETITOR_USD,
            (SELECT COUNT(*) FROM HEALTHCARE_DB.ML.PAYMENT_ANOMALIES WHERE IS_ANOMALY = TRUE)
                AS ANOMALIES_FLAGGED
        """
    )
    row = df.iloc[0]
    return {
        "TOTAL_PROVIDERS": int(row["TOTAL_PROVIDERS"] or 0),
        "COMPETITOR_EXPOSED": int(row["COMPETITOR_EXPOSED"] or 0),
        "TOTAL_COMPETITOR_USD": float(row["TOTAL_COMPETITOR_USD"] or 0),
        "ANOMALIES_FLAGGED": int(row["ANOMALIES_FLAGGED"] or 0),
    }


@st.cache_data(ttl=600, show_spinner=False)
def search_providers(query: str, limit: int = 25) -> pd.DataFrame:
    if not query or not query.strip():
        return pd.DataFrame()
    q = query.strip().upper().replace("'", "''")
    where = (
        f"WHERE NPI = '{q}' OR LAST_NAME LIKE '%{q}%' OR FIRST_NAME LIKE '%{q}%'"
    )
    return run_query(
        f"""
        SELECT NPI, FIRST_NAME, LAST_NAME, STATE, CREDENTIAL,
               TOTAL_PAYMENT_AMOUNT, UNIQUE_COMPANIES, HIGH_VALUE_PROVIDER
        FROM HEALTHCARE_DB.ANALYTICS.DIM_PROVIDERS
        {where}
        ORDER BY TOTAL_PAYMENT_AMOUNT DESC NULLS LAST
        LIMIT {limit}
        """
    )


@st.cache_data(ttl=600, show_spinner="Loading provider details...")
def load_provider_detail(npi: str) -> dict:
    npi_safe = npi.replace("'", "''")
    profile = run_query(
        f"""
        SELECT p.NPI, p.FIRST_NAME, p.LAST_NAME, p.STATE, p.CREDENTIAL,
               p.TAXONOMY_CODE, p.IS_SOLE_PROPRIETOR,
               p.TOTAL_PAYMENT_AMOUNT, p.TOTAL_PAYMENTS_RECEIVED,
               p.UNIQUE_COMPANIES, p.AVG_PAYMENT_AMOUNT, p.HIGH_VALUE_PROVIDER,
               ps.SEGMENT,
               a.IS_ANOMALY, a.ANOMALY_SCORE,
               ce.TOTAL_COMPETITOR_AMOUNT, ce.ALLERGAN_AMOUNT,
               ce.GALDERMA_AMOUNT, ce.MERZ_AMOUNT, ce.EVOLUS_AMOUNT,
               ce.COMPETITOR_EXPOSURE_SCORE, ce.MULTI_COMPETITOR_EXPOSURE
        FROM HEALTHCARE_DB.ANALYTICS.DIM_PROVIDERS p
        LEFT JOIN HEALTHCARE_DB.ML.PROVIDER_SEGMENTS ps ON p.NPI = ps.NPI
        LEFT JOIN HEALTHCARE_DB.ML.PAYMENT_ANOMALIES a ON p.NPI = a.NPI
        LEFT JOIN HEALTHCARE_DB.ML.COMPETITOR_EXPOSURE ce ON p.NPI = ce.PHYSICIAN_NPI
        WHERE p.NPI = '{npi_safe}'
        LIMIT 1
        """
    )
    by_company = run_query(
        f"""
        SELECT COMPANY_NAME,
               SUM(PAYMENT_AMOUNT) AS TOTAL_USD,
               COUNT(*)             AS PAYMENTS
        FROM HEALTHCARE_DB.ANALYTICS.FACT_PAYMENTS
        WHERE PHYSICIAN_NPI = '{npi_safe}' AND PAYMENT_AMOUNT > 0
        GROUP BY COMPANY_NAME
        ORDER BY TOTAL_USD DESC
        LIMIT 20
        """
    )
    return {"profile": profile, "by_company": by_company}


# ---------------------------------------------------------------------------
# Load core data (cached)
# ---------------------------------------------------------------------------

kpis = load_kpis()
ce = load_competitor_exposure()
seg = load_segment_summary()
anom = load_top_anomalies(limit=500)


# ---------------------------------------------------------------------------
# Sidebar filters
# ---------------------------------------------------------------------------

with st.sidebar:
    st.markdown(
        f"<h2 style='color:{REVANCE_RED};margin-top:0;'>HPI Platform</h2>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<p style='color:#9CA3AF;margin-top:-12px;font-size:0.78rem;letter-spacing:0.1em;'>"
        "PROVIDER INTELLIGENCE</p>",
        unsafe_allow_html=True,
    )
    st.markdown("---")
    st.markdown("### Filters")

    state_options = sorted([s for s in ce["PROVIDER_STATE"].dropna().unique() if s])
    sel_states = st.multiselect("State", state_options, default=[])

    specialty_options = sorted(
        [s for s in ce["SPECIALTY_DISPLAY"].dropna().unique() if s and s != "(unspecified)"]
    )
    sel_specialties = st.multiselect("Specialty", specialty_options, default=[])

    segment_options = ["KOL", "Loyalist", "Growth", "Dormant"]
    sel_segments = st.multiselect("Segment", segment_options, default=segment_options)

    rev_min = int(ce["TOTAL_COMPETITOR_AMOUNT"].min() or 0)
    rev_max = int(ce["TOTAL_COMPETITOR_AMOUNT"].max() or 1)
    sel_min_pay = st.slider(
        "Min total competitor $",
        min_value=0,
        max_value=max(rev_max, 1),
        value=0,
        step=max(rev_max // 50, 1),
    )

    st.markdown("---")
    st.markdown(
        f"<p style='color:{TEXT_MUTED};font-size:0.75rem;'>Filters apply to every chart and table on the page.</p>",
        unsafe_allow_html=True,
    )


# Apply filters to the competitor exposure DataFrame.
ce_filt = ce.copy()
if sel_states:
    ce_filt = ce_filt[ce_filt["PROVIDER_STATE"].isin(sel_states)]
if sel_specialties:
    ce_filt = ce_filt[ce_filt["SPECIALTY_DISPLAY"].isin(sel_specialties)]
if sel_segments:
    ce_filt = ce_filt[ce_filt["SEGMENT"].isin(sel_segments) | ce_filt["SEGMENT"].isna()]
ce_filt = ce_filt[ce_filt["TOTAL_COMPETITOR_AMOUNT"] >= sel_min_pay]


def section_header(title: str, subtitle: str = ""):
    sub_html = f"<p>{_html.escape(subtitle)}</p>" if subtitle else ""
    st.markdown(
        f"<div class='section-header'><h2>{_html.escape(title)}</h2>{sub_html}</div>",
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: str, sub: str = "", variant: str = "brand") -> str:
    return f"""
    <div class='kpi {variant}'>
        <div class='kpi-label'>{_html.escape(label)}</div>
        <div class='kpi-value'>{value}</div>
        <div class='kpi-sub'>{_html.escape(sub)}</div>
    </div>
    """


# ---------------------------------------------------------------------------
# 1) HEADER
# ---------------------------------------------------------------------------

st.markdown(
    f"""
    <div class='hero'>
        <h1>Healthcare Provider Intelligence Platform</h1>
        <p>Powered by <b>Snowflake</b> + <b style='color:{REVANCE_RED};'>ML</b> · 25M+ Real Records</p>
        <p class='timestamp'>Last refreshed {datetime.now().strftime('%b %d, %Y · %I:%M %p')}</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# Filter-aware counts for the KPI strip.
exposed_count = len(ce_filt)
total_comp = ce_filt["TOTAL_COMPETITOR_AMOUNT"].sum()
multi_comp = int(ce_filt["MULTI_COMPETITOR_EXPOSURE"].astype(bool).sum()) if not ce_filt.empty else 0
anom_in_scope = 0
if not anom.empty:
    mask = pd.Series(True, index=anom.index)
    if sel_states:
        mask &= anom["STATE"].isin(sel_states)
    anom_in_scope = int(mask.sum())

# Top state by competitor dollars (for the recommended-actions card).
if not ce_filt.empty:
    _by_state = ce_filt.groupby("PROVIDER_STATE")["TOTAL_COMPETITOR_AMOUNT"].sum()
    top_state_name = _by_state.idxmax() if len(_by_state) else "—"
    top_state_dollars = float(_by_state.max() or 0)
else:
    top_state_name = "—"
    top_state_dollars = 0.0


# ---------------------------------------------------------------------------
# Business Intelligence Summary — three at-a-glance cards under the hero
# ---------------------------------------------------------------------------
section_header(
    "Business Intelligence Summary",
    "What the data says, what to do this week, and when it was last refreshed.",
)

bi1, bi2, bi3 = st.columns(3)

bi1.markdown(
    f"""
    <div class='bi-card insights'>
        <p class='bi-card-title'>What this tells us</p>
        <ul>
            <li><b>${kpis['TOTAL_COMPETITOR_USD']/1_000_000:.1f}M</b> in 2023 competitor money is flowing
                to your target audience of dermatologists and plastic surgeons.</li>
            <li><b>{exposed_count:,}</b> physicians in the current filter window are receiving
                competitor payments — the addressable universe for a Revance pitch.</li>
            <li><b>{multi_comp:,}</b> are multi-competitor (paid by Allergan <em>and</em> another) —
                statistically the easiest segment to convert.</li>
        </ul>
    </div>
    """,
    unsafe_allow_html=True,
)

bi2.markdown(
    f"""
    <div class='bi-card actions'>
        <p class='bi-card-title'>Recommended actions this week</p>
        <ul>
            <li>Distribute the top <b>{min(multi_comp, 100):,}</b> multi-competitor providers
                to rep teams via the CSV export below.</li>
            <li>Focus Q1 sales investment on <b>{top_state_name}</b> —
                <b>${top_state_dollars/1_000_000:.2f}M</b> in competitor exposure concentrated there.</li>
            <li>Refer the top <b>20</b> anomaly-flagged providers to compliance for
                Sunshine-Act / anti-kickback review.</li>
        </ul>
    </div>
    """,
    unsafe_allow_html=True,
)

bi3.markdown(
    f"""
    <div class='bi-card refresh'>
        <p class='bi-card-title'>Data freshness</p>
        <p class='stamp-big'>{datetime.now().strftime('%b %d, %Y')}</p>
        <p class='stamp-sub'>Last queried: {datetime.now().strftime('%I:%M %p')}<br>
        Source: CMS Open Payments 2023 + NPPES Jun 2026 release<br>
        Refresh cadence: RAW daily · Analytics weekly · Anomalies daily</p>
    </div>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Market Intelligence Overview — headline KPI strip
# ---------------------------------------------------------------------------
section_header(
    "Market Intelligence Overview",
    "Headline counts for the population in the current filter window.",
)

c1, c2, c3, c4 = st.columns(4)
c1.markdown(
    kpi_card("Total Providers", f"{kpis['TOTAL_PROVIDERS']:,}",
             "active NPIs in HEALTHCARE_DB", "brand"),
    unsafe_allow_html=True,
)
c2.markdown(
    kpi_card("Competitor-Exposed", f"{exposed_count:,}",
             "in current filter window", "high"),
    unsafe_allow_html=True,
)
c3.markdown(
    kpi_card("Total Competitor $", f"${total_comp/1_000_000:.1f}M",
             "filtered $ flowing to competitors", "medium"),
    unsafe_allow_html=True,
)
c4.markdown(
    kpi_card("Payment Anomalies", f"{anom_in_scope:,}",
             "of 9,346 total flagged", "low"),
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# 2) REVANCE OPPORTUNITY MAP — top states by competitor exposure
# ---------------------------------------------------------------------------

section_header(
    "Competitor Exposure by Territory",
    "Top 10 states by 2023 competitor dollars flowing to dermatologists and plastic surgeons. "
    "Red bars flag Allergan-dominated states (≥ 70 % of competitor spend from Allergan/AbbVie) — "
    "highest opportunity if a Revance commercial pitch lands.",
)

if ce_filt.empty:
    st.warning("No data matches the current filters.")
else:
    state_agg = (
        ce_filt.groupby("PROVIDER_STATE")
        .agg(
            total_competitor=("TOTAL_COMPETITOR_AMOUNT", "sum"),
            allergan=("ALLERGAN_AMOUNT", "sum"),
            other=("OTHER_COMPETITOR_AMOUNT", "sum"),
            providers=("PHYSICIAN_NPI", "nunique"),
        )
        .reset_index()
    )
    state_agg["allergan_share"] = (
        state_agg["allergan"] / state_agg["total_competitor"].replace(0, 1)
    )
    state_agg = state_agg.sort_values("total_competitor", ascending=False).head(10)

    def bar_color(share: float) -> str:
        if share >= 0.70:
            return REVANCE_RED
        if share >= 0.40:
            return WARNING
        return SUCCESS

    state_agg["color"] = state_agg["allergan_share"].apply(bar_color)

    fig = go.Figure(
        go.Bar(
            x=state_agg["PROVIDER_STATE"],
            y=state_agg["total_competitor"],
            marker_color=state_agg["color"],
            text=state_agg["total_competitor"].apply(lambda v: f"${v/1_000_000:.2f}M"),
            textposition="outside",
            hovertemplate=(
                "<b>%{x}</b><br>"
                "Total competitor $: $%{y:,.0f}<br>"
                "Providers: %{customdata[0]:,}<br>"
                "Allergan share: %{customdata[1]:.0%}<extra></extra>"
            ),
            customdata=state_agg[["providers", "allergan_share"]].values,
        )
    )
    fig.update_layout(**PLOTLY_LAYOUT, xaxis_title="", yaxis_title="Total competitor $")
    st.plotly_chart(fig, width='stretch')

    # Insight callout — top state + concentration note
    top_state = state_agg.iloc[0]
    insight_color = "danger" if top_state["allergan_share"] >= 0.70 else "warn"
    st.markdown(
        f"""<div class='insight-card {insight_color}'>
        <b>Top opportunity:</b> {top_state['PROVIDER_STATE']} —
        <b>${top_state['total_competitor']/1_000_000:.2f}M</b> of competitor money flowing to
        <b>{int(top_state['providers']):,}</b> derm/plastic surgery providers,
        <b>{top_state['allergan_share']:.0%}</b> from Allergan/AbbVie alone.
        Concentrate field activity here first.
        </div>""",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# 3) COMPETITOR INTELLIGENCE — top 50 providers
# ---------------------------------------------------------------------------

section_header(
    "Priority Sales Targets",
    "Top 50 physicians ranked by 2023 competitor dollars within the current filter window — "
    "the weekly outreach list for the commercial team. Each row carries an Opportunity score "
    "(higher = more multi-competitor exposure, higher conversion likelihood).",
)

if ce_filt.empty:
    st.info("No providers match the filters.")
else:
    # CSV export — full filtered list, sorted by competitor dollars.
    export_df = (
        ce_filt.sort_values("TOTAL_COMPETITOR_AMOUNT", ascending=False)[[
            "PHYSICIAN_NPI", "PROVIDER_FIRST_NAME", "PROVIDER_LAST_NAME",
            "PROVIDER_STATE", "SPECIALTY_DISPLAY", "SEGMENT",
            "ALLERGAN_AMOUNT", "GALDERMA_AMOUNT", "MERZ_AMOUNT",
            "OTHER_COMPETITOR_AMOUNT", "TOTAL_COMPETITOR_AMOUNT",
            "MULTI_COMPETITOR_EXPOSURE", "OPPORTUNITY_SCORE",
        ]].copy()
    )
    st.download_button(
        label="⬇ Download Priority Target List (CSV)",
        data=export_df.to_csv(index=False).encode("utf-8"),
        file_name=f"priority_targets_{datetime.now().strftime('%Y%m%d')}.csv",
        mime="text/csv",
        help=f"Exports all {len(export_df):,} providers in the current filter window, "
             "sorted by total competitor dollars. Distribute to rep teams via existing "
             "CRM / email workflows.",
    )

    table = (
        ce_filt.sort_values("TOTAL_COMPETITOR_AMOUNT", ascending=False)
        .head(50)
        .copy()
    )
    table["PROVIDER"] = (
        table["PROVIDER_FIRST_NAME"].fillna("") + " " + table["PROVIDER_LAST_NAME"].fillna("")
    ).str.strip()
    table_disp = pd.DataFrame({
        "Provider": table["PROVIDER"],
        "State": table["PROVIDER_STATE"].fillna(""),
        "Specialty": table["SPECIALTY_DISPLAY"].str.slice(0, 40),
        "Segment": table["SEGMENT"].fillna("—"),
        "Allergan $": table["ALLERGAN_AMOUNT"].apply(lambda v: f"${v:,.0f}"),
        "Other Comp $": table["OTHER_COMPETITOR_AMOUNT"].apply(lambda v: f"${v:,.0f}"),
        "Total $": table["TOTAL_COMPETITOR_AMOUNT"].apply(lambda v: f"${v:,.0f}"),
        "Opportunity": table["OPPORTUNITY_SCORE"],
    })

    # Bold colored text — no translucent backgrounds (white text on a 13%-alpha
    # tint disappears against the dark canvas; we learned this the hard way on
    # the Revance dashboard).
    def color_opportunity(val):
        try:
            v = int(val)
        except (TypeError, ValueError):
            return ""
        if v >= 80:
            return f"color: {DANGER}; font-weight: 800;"
        if v >= 60:
            return f"color: {WARNING}; font-weight: 800;"
        return f"color: {SUCCESS}; font-weight: 700;"

    styled = (
        table_disp.style
        .map(color_opportunity, subset=["Opportunity"])
        .set_properties(subset=["Total $"], **{"color": "#FCA5A5", "font-weight": "700"})
        .set_properties(subset=["Allergan $"], **{"color": REVANCE_RED, "font-weight": "600"})
    )
    st.dataframe(styled, hide_index=True, width='stretch', height=520)


# ---------------------------------------------------------------------------
# 4) PROVIDER SEGMENTS
# ---------------------------------------------------------------------------

section_header(
    "Provider Segmentation",
    "Unsupervised KMeans clustering (k=4) across all 934,571 payment-receiving providers. "
    "Segment labels are derived from cluster centroids, not assigned by hand — so they reflect "
    "actual payment behavior, not a marketing taxonomy.",
)

if seg.empty:
    st.info("Segment data is not yet built. Run ml_models/provider_segmentation.py first.")
else:
    p1, p2 = st.columns([1, 1.3])
    with p1:
        fig = px.pie(
            seg,
            names="SEGMENT",
            values="PROVIDERS",
            hole=0.55,
            color="SEGMENT",
            color_discrete_map=SEGMENT_COLORS,
            title="Provider population by segment",
        )
        fig.update_traces(
            textinfo="label+percent",
            textfont=dict(color="#FFFFFF", size=12),
        )
        fig.update_layout(**PLOTLY_LAYOUT)
        st.plotly_chart(fig, width='stretch')

    with p2:
        seg_sorted = seg.sort_values("AVG_PAYMENT", ascending=False)
        fig = px.bar(
            seg_sorted,
            x="SEGMENT",
            y="AVG_PAYMENT",
            color="SEGMENT",
            color_discrete_map=SEGMENT_COLORS,
            title="Average payment per provider by segment ($)",
            text=seg_sorted["AVG_PAYMENT"].apply(lambda v: f"${v:,.0f}"),
        )
        fig.update_traces(textposition="outside")
        fig.update_layout(**PLOTLY_LAYOUT, showlegend=False,
                          xaxis_title="", yaxis_title="Avg payment ($)")
        st.plotly_chart(fig, width='stretch')

    st.markdown(
        f"""
        <div class='insight-card'>
            <b style='color:{REVANCE_RED};'>KOL</b> — broadly-paid by many pharma companies (~15 each).
            Natural pitch targets for a new product entry; relationships already exist with multiple manufacturers.<br>
            <b style='color:#FCA5A5;'>Loyalist</b> — highest avg payment per provider but only ~7-8 companies.
            Brand-anchored heavy spenders; hardest to flip but worth the long game.<br>
            <b style='color:{SUCCESS};'>Growth</b> — moderate payments, 4-5 companies.
            The expansion tier; easiest to grow share with a new commercial product.<br>
            <b style='color:#9CA3AF;'>Dormant</b> — under $100 avg, 1-2 companies.
            Re-engagement candidates rather than first-call targets.
        </div>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# 5) PAYMENT ANOMALY ALERTS
# ---------------------------------------------------------------------------

section_header(
    "Compliance Review Queue",
    "Top 20 physicians whose 2023 payment pattern sits in the statistical tails "
    "(Isolation Forest, contamination=1 %). Each warrants Sunshine-Act / anti-kickback review.",
)

if anom.empty:
    st.info("No anomalies on file yet.")
else:
    anom_view = anom.copy()
    if sel_states:
        anom_view = anom_view[anom_view["STATE"].isin(sel_states)]
    anom_view = anom_view.head(20)

    if anom_view.empty:
        st.info("No anomalies match the current filters.")
    else:
        adisp = pd.DataFrame({
            "NPI": anom_view["NPI"],
            "Provider": anom_view["PROVIDER"].str.slice(0, 32),
            "State": anom_view["STATE"].fillna(""),
            "Credential": anom_view["CREDENTIAL"].fillna("").str.slice(0, 12),
            "Total $": anom_view["TOTAL_PAYMENT_AMOUNT"].apply(lambda v: f"${v:,.0f}"),
            "Companies": anom_view["UNIQUE_PAYING_COMPANIES"],
            "Anomaly Score": anom_view["ANOMALY_SCORE"].apply(lambda v: f"{v:.4f}"),
            "Status": "⚠ Requires Investigation",
        })

        # No row-wide tint — over the dark canvas, white-on-13%-alpha-red reads
        # as gray-on-pink and is unusable. Instead: leave rows on the default
        # dark background and colorize the alarm columns in bold red.
        styled_anom = (
            adisp.style
            .set_properties(
                subset=["Status"],
                **{"color": DANGER, "font-weight": "800", "letter-spacing": "0.04em"},
            )
            .set_properties(
                subset=["Total $", "Anomaly Score"],
                **{"color": "#FCA5A5", "font-weight": "700"},
            )
            .set_properties(
                subset=["Companies"],
                **{"color": WARNING, "font-weight": "700"},
            )
        )
        st.dataframe(styled_anom, hide_index=True, width='stretch', height=540)

        st.markdown(
            f"""<div class='insight-card danger'>
            These NPIs receive payments from <b>26 – 59 distinct manufacturers</b> — far above the typical
            1 – 5 per provider. That breadth of corporate engagement is the unusual pattern. Worth a
            compliance follow-up and, separately, a commercial pull-through review.
            </div>""",
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------------------
# 6) PROVIDER DEEP DIVE
# ---------------------------------------------------------------------------

section_header(
    "Provider Profile",
    "Search by name or NPI for the full per-physician profile: segment, payment history, "
    "competitor exposure, compliance flag.",
)

search = st.text_input(
    "Search provider",
    placeholder="Enter a last name or NPI (e.g. BINDER, KEANEY, 1518059807)",
)

selected_npi = None
if search.strip():
    matches = search_providers(search.strip())
    if matches.empty:
        st.warning(f"No providers match '{search}'.")
    else:
        opts = {
            f"{(row['LAST_NAME'] or '').strip()}, {(row['FIRST_NAME'] or '').strip()}  "
            f"({row['STATE']}) · NPI {row['NPI']}  · ${float(row['TOTAL_PAYMENT_AMOUNT'] or 0):,.0f}":
            row["NPI"]
            for _, row in matches.iterrows()
        }
        choice = st.selectbox(
            f"{len(matches)} match(es). Select a provider:",
            list(opts.keys()),
        )
        selected_npi = opts.get(choice)

if selected_npi:
    detail = load_provider_detail(selected_npi)
    profile = detail["profile"]
    by_company = detail["by_company"]

    if profile.empty:
        st.error("Could not load detail for selected NPI.")
    else:
        r = profile.iloc[0]
        full_name = f"{(r['FIRST_NAME'] or '').strip()} {(r['LAST_NAME'] or '').strip()}".strip()
        segment = r["SEGMENT"] or "—"
        is_anomaly = bool(r["IS_ANOMALY"]) if pd.notna(r["IS_ANOMALY"]) else False
        is_hv = bool(r["HIGH_VALUE_PROVIDER"]) if pd.notna(r["HIGH_VALUE_PROVIDER"]) else False
        multi_comp = bool(r["MULTI_COMPETITOR_EXPOSURE"]) if pd.notna(r["MULTI_COMPETITOR_EXPOSURE"]) else False

        seg_color = SEGMENT_COLORS.get(segment, REVANCE_RED)

        badges = []
        badges.append(f"<span class='badge' style='background:{seg_color};color:#0B0B0B;'>{_html.escape(segment)}</span>")
        if is_hv:
            badges.append(f"<span class='badge' style='background:{REVANCE_RED};color:#FFFFFF;'>High Value</span>")
        if multi_comp:
            badges.append(f"<span class='badge' style='background:{WARNING};color:#0B0B0B;'>Multi-Competitor</span>")
        if is_anomaly:
            badges.append(f"<span class='badge' style='background:{DANGER};color:#FFFFFF;'>Anomaly Flagged</span>")

        st.markdown(
            f"""
            <div class='profile-card'>
                <p class='profile-name'>{_html.escape(full_name or '<unknown>')}</p>
                <p class='profile-sub'>NPI {r['NPI']} · State {r['STATE'] or '—'} · {_html.escape(r['CREDENTIAL'] or 'No credential on file')}</p>
                <div>{''.join(badges)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        d1, d2, d3, d4 = st.columns(4)
        d1.markdown(
            kpi_card("Total Payment Received", f"${float(r['TOTAL_PAYMENT_AMOUNT'] or 0):,.0f}",
                     f"{int(r['TOTAL_PAYMENTS_RECEIVED'] or 0):,} payments", "brand"),
            unsafe_allow_html=True,
        )
        d2.markdown(
            kpi_card("Unique Companies", f"{int(r['UNIQUE_COMPANIES'] or 0):,}",
                     "distinct manufacturers paying", "brand"),
            unsafe_allow_html=True,
        )
        d3.markdown(
            kpi_card(
                "Total Competitor $",
                f"${float(r['TOTAL_COMPETITOR_AMOUNT'] or 0):,.0f}",
                f"Allergan ${float(r['ALLERGAN_AMOUNT'] or 0):,.0f}",
                "high" if (r['TOTAL_COMPETITOR_AMOUNT'] or 0) > 100_000 else "medium",
            ),
            unsafe_allow_html=True,
        )
        d4.markdown(
            kpi_card(
                "Anomaly Score",
                f"{float(r['ANOMALY_SCORE']):.3f}" if pd.notna(r['ANOMALY_SCORE']) else "—",
                "Lower = more anomalous",
                "high" if is_anomaly else "low",
            ),
            unsafe_allow_html=True,
        )

        if not by_company.empty:
            by_company["TOTAL_USD"] = pd.to_numeric(by_company["TOTAL_USD"], errors="coerce").fillna(0.0)
            fig = px.bar(
                by_company,
                x="TOTAL_USD",
                y="COMPANY_NAME",
                orientation="h",
                color="TOTAL_USD",
                color_continuous_scale=["#5C1A1F", REVANCE_RED, "#F87171"],
                title=f"Top 20 paying companies for {full_name}",
            )
            fig.update_layout(
                **PLOTLY_LAYOUT,
                yaxis=dict(categoryorder="total ascending", title=""),
                coloraxis_showscale=False,
                height=520,
            )
            st.plotly_chart(fig, width='stretch')
        else:
            st.info("No payment history on file for this NPI.")


# ---------------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------------

st.markdown(
    f"""
    <div class='footer'>
        <div>
            Healthcare Provider Intelligence Platform · {datetime.now().year}
        </div>
        <div>
            Built on <b style='color:#E5E7EB;'>Snowflake</b> + <b style='color:{REVANCE_RED};'>ML</b>
            · 25M+ records · dbt + Snowpark + KMeans + Isolation Forest
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)
