"""
EMEA Incrementality Operations — Interactive Dashboard
Streamlit app wrapping the notebook pipeline with Asana-style Gantt & capacity views.

Launch:  streamlit run app.py
"""
import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
from pathlib import Path

# Detect if running on Streamlit Cloud (no criteopy available)
try:
    import criteopy  # noqa: F401
    _HAS_CRITEOPY = True
except ImportError:
    _HAS_CRITEOPY = False

# ── Page config ──
st.set_page_config(
    page_title="EMEA Incrementality Ops",
    page_icon="C",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Criteo brand CSS (matching presentation brand guidelines) ──
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;900&display=swap');

/* ===== Criteo Brand Tokens ===== */
:root {
    --criteo-orange:  #FE5000;
    --criteo-blue:    #006CD6;
    --criteo-dark:    #121212;
    --criteo-white:   #FFFFFF;
    --criteo-light:   #F8F9FA;
    --criteo-gray:    #6A6A6A;
    --criteo-border:  #EFEFEF;
    --criteo-green:   #27ae60;
    --criteo-amber:   #f39c12;
}

/* ===== Global Typography ===== */
html, body, [class*="css"] {
    font-family: 'Inter', 'Segoe UI', Arial, sans-serif !important;
    color: var(--criteo-dark);
}
h1, h2, h3, h4 {
    font-family: 'Inter', 'Segoe UI', Arial, sans-serif !important;
    letter-spacing: -0.03em;
    line-height: 1.1;
    color: var(--criteo-dark);
}
h1 { font-weight: 900 !important; }
h2 { font-weight: 900 !important; }
h3 { font-weight: 700 !important; color: var(--criteo-orange) !important; }

/* ===== Layout ===== */
.block-container { padding-top: 1.2rem; max-width: 1400px; }

/* ===== KPI Metrics ===== */
[data-testid="stMetric"] {
    background: var(--criteo-light);
    border-radius: 14px;
    padding: 16px 20px;
    border: 1px solid var(--criteo-border);
    box-shadow: 0 2px 8px rgba(0,0,0,0.04);
}
[data-testid="stMetric"] label {
    font-size: 0.7rem !important;
    color: var(--criteo-gray) !important;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    font-weight: 600 !important;
}
[data-testid="stMetric"] [data-testid="stMetricValue"] {
    color: var(--criteo-orange) !important;
    font-weight: 900 !important;
    font-size: 2rem !important;
}

/* ===== Sidebar ===== */
[data-testid="stSidebar"] {
    background: var(--criteo-dark) !important;
}
[data-testid="stSidebar"] * {
    color: rgba(255,255,255,0.85) !important;
}
[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3 {
    color: var(--criteo-white) !important;
}
[data-testid="stSidebar"] .stRadio label,
[data-testid="stSidebar"] .stMultiSelect label {
    color: rgba(255,255,255,0.6) !important;
    font-size: 0.8rem !important;
}
[data-testid="stSidebar"] hr {
    border-color: rgba(255,255,255,0.12) !important;
}
[data-testid="stSidebar"]::after {
    content: "";
    position: absolute;
    bottom: 0; left: 0;
    width: 100%; height: 4px;
    background: var(--criteo-orange);
}

/* ===== Tabs ===== */
.stTabs [data-baseweb="tab-list"] {
    gap: 0;
    border-bottom: 2px solid var(--criteo-border);
}
.stTabs [data-baseweb="tab"] {
    font-family: 'Inter', sans-serif !important;
    font-weight: 600;
    font-size: 0.85rem;
    padding: 10px 20px;
    color: var(--criteo-gray);
    border-bottom: 3px solid transparent;
}
.stTabs [aria-selected="true"] {
    color: var(--criteo-orange) !important;
    border-bottom: 3px solid var(--criteo-orange) !important;
    background: transparent !important;
}

/* ===== Tables ===== */
[data-testid="stDataFrame"] th {
    background: var(--criteo-dark) !important;
    color: var(--criteo-white) !important;
    font-weight: 700 !important;
    font-size: 0.75rem !important;
}
[data-testid="stDataFrame"] td {
    font-size: 0.8rem !important;
    border-bottom: 1px solid var(--criteo-border) !important;
}

/* ===== Cards (light) ===== */
.light-card {
    padding: 16px 20px;
    border-radius: 14px;
    background: var(--criteo-white);
    border: 1px solid var(--criteo-border);
    box-shadow: 0 2px 8px rgba(0,0,0,0.04);
}

/* ===== Orange accent bar under header ===== */
.criteo-header-bar {
    height: 4px;
    background: linear-gradient(90deg, var(--criteo-orange) 0%, var(--criteo-blue) 100%);
    border-radius: 2px;
    margin: 8px 0 20px 0;
}

/* ===== Status badges ===== */
.status-badge {
    display: inline-block;
    padding: 2px 10px;
    border-radius: 12px;
    font-size: 0.7rem;
    font-weight: 700;
}
.status-active  { background: rgba(39,174,96,0.15); color: #27ae60; }
.status-waiting { background: rgba(243,156,18,0.15); color: #f39c12; }
.status-over    { background: rgba(231,76,60,0.15); color: #e74c3c; }

/* ===== Footer ===== */
.criteo-footer {
    text-align: center;
    padding: 24px 0 8px;
    color: var(--criteo-gray);
    font-size: 0.7rem;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    border-top: 1px solid var(--criteo-border);
    margin-top: 32px;
}
</style>
""", unsafe_allow_html=True)

# ── Constants ──
CRITEO_ORANGE = "#FE5000"
CRITEO_BLUE = "#006CD6"
CRITEO_DARK = "#121212"
CRITEO_GREEN = "#27ae60"
CRITEO_AMBER = "#f39c12"
PHASE_COLORS = {
    "Active Test": CRITEO_GREEN,
    "Pre-launch: Waiting": CRITEO_AMBER,
    "Pre-launch: Est. Test": "#e67e22",
}


# ══════════════════════════════════════════════════════════════
# TEST ENTRY PERSISTENCE (CSV-backed)
# ══════════════════════════════════════════════════════════════
DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
TESTS_FILE = DATA_DIR / "tests.csv"

TEST_COLUMNS = [
    "assignee", "partner", "partner_id", "test_type", "jira_key",
    "status", "start_date", "end_date", "spend_euro", "notes",
    "created_by", "created_at", "updated_at",
]

STATUS_OPTIONS = ["Draft", "Pre-launch", "Active", "Completed", "Cancelled"]
TEST_TYPE_OPTIONS = ["Brand Lift", "Conversion Lift", "Incrementality", "Geo-based", "PSA/Ghost Ads"]


def load_tests() -> pd.DataFrame:
    if TESTS_FILE.exists() and TESTS_FILE.stat().st_size > 0:
        return pd.read_csv(TESTS_FILE, parse_dates=["start_date", "end_date", "created_at", "updated_at"])
    return pd.DataFrame(columns=TEST_COLUMNS)


def save_tests(df: pd.DataFrame):
    df.to_csv(TESTS_FILE, index=False)



@st.cache_data(ttl=3600, show_spinner="Running pipeline against Presto & Vertica…")
def load_live_data():
    """Load real data from the Criteo pipeline (requires criteopy + VPN)."""
    from pipeline import PipelineConfig, run_full_pipeline
    import criteopy as cpy
    ax_db = cpy.AXDBTools()
    return run_full_pipeline(ax_db)


def load_demo_data():
    """Generate representative demo data for offline use."""
    from pipeline import PipelineConfig
    cfg = PipelineConfig()
    today = pd.Timestamp.today().normalize()
    assignees = list(cfg.emea_assignees)

    # Active tests
    active_records = [
        ("e.perezheredia", "Invia Travel", -42, 14, 12400),
        ("e.perezheredia", "eDreams ODIGEO", -28, 28, 8900),
        ("e.perezheredia", "lastminute.com", -14, 42, 5200),
        ("j.bacchilega", "Decathlon", -35, 21, 18300),
        ("j.bacchilega", "MediaMarkt", -21, 35, 15600),
        ("j.bacchilega", "FNAC Darty", -7, 49, 3100),
        ("a.valbuenasanchez", "Booking.com", -56, 0, 42000),
        ("a.valbuenasanchez", "Vueling", -30, 26, 9800),
        ("a.valbuenasanchez", "Privalia", -18, 38, 6700),
        ("a.valbuenasanchez", "Zalando", -10, 46, 4500),
        ("h.carre", "Carrefour", -25, 31, 11200),
        ("h.carre", "Cdiscount", -12, 44, 7800),
    ]
    rows_team = []
    for a, partner, d0, d1, spend in active_records:
        rows_team.append({
            "resolved_assignee": a, "group_name": partner,
            "partner_id": hash(partner) % 100000,
            "papatool_test_id": abs(hash(partner + a)) % 900000 + 100000,
            "start_date": today + pd.Timedelta(days=d0),
            "end_date": today + pd.Timedelta(days=d1),
            "forecasted_end_date": today + pd.Timedelta(days=d0) + pd.Timedelta(weeks=cfg.test_duration_weeks),
            "spend_euro": spend, "test_status": "ongoing",
        })
    df_team = pd.DataFrame(rows_team)

    # Pre-launch
    prelaunch_records = [
        ("e.perezheredia", "Kiwi.com", "INCR-401", "In Progress", -60),
        ("j.bacchilega", "Leroy Merlin", "INCR-415", "To Do", -45),
        ("h.carre", "Boulanger", "INCR-422", "In Progress", -30),
        ("h.carre", "Conforama", "INCR-430", "To Do", -20),
    ]
    median_lag = 55
    rows_pre = []
    for a, partner, key, status, created_ago in prelaunch_records:
        creation = today + pd.Timedelta(days=created_ago)
        est_start = creation + pd.Timedelta(days=median_lag)
        rows_pre.append({
            "resolved_assignee": a, "group_name": partner, "key": key,
            "last_status": status,
            "partner_id": str(hash(partner) % 100000),
            "creation_date": creation,
            "est_test_start": est_start,
            "forecasted_end_date": est_start + pd.Timedelta(weeks=cfg.test_duration_weeks),
        })
    df_prelaunch = pd.DataFrame(rows_pre)

    # Summary
    summary = []
    for a in assignees:
        pa = df_team[df_team["resolved_assignee"] == a]
        pp = df_prelaunch[df_prelaunch["resolved_assignee"] == a]
        ac = pa["papatool_test_id"].nunique()
        pc = len(pp)
        summary.append({
            "Assignee": a, "Active": ac, "Pre-launch": pc,
            "Total Pipeline": ac + pc,
            "Utilization": f"{ac / cfg.capacity_per_assignee:.0%}",
            "Active Partners": ", ".join(pa["group_name"].unique()) or "—",
            "Pre-launch Partners": ", ".join(pp["group_name"].unique()) or "—",
            "Next Slot": "NOW" if (ac + pc) < cfg.capacity_per_assignee else
                         (pa.sort_values("forecasted_end_date").iloc[0]["forecasted_end_date"].strftime("%Y-%m-%d")
                          if not pa.empty else "—"),
        })

    return {
        "cfg": cfg,
        "df_team": df_team,
        "df_prelaunch": df_prelaunch,
        "df_summary": pd.DataFrame(summary),
        "median_lag_days": median_lag,
    }


# ══════════════════════════════════════════════════════════════
# SIDEBAR
# ══════════════════════════════════════════════════════════════
with st.sidebar:
    st.markdown("""
    <div style="padding:4px 0 12px;">
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 50" width="140">
            <text x="0" y="38" font-family="Inter,sans-serif" font-weight="900" font-size="40" fill="#FE5000">criteo</text>
        </svg>
        <div style="font-size:0.65rem; color:rgba(255,255,255,0.45); letter-spacing:0.15em; text-transform:uppercase; margin-top:2px;">AXSI Team · EMEA Ops</div>
    </div>
    """, unsafe_allow_html=True)
    st.markdown("## Settings")

    if _HAS_CRITEOPY:
        data_mode = st.radio("Data source", ["Live (Presto + Vertica)", "Demo data"], index=1)
    else:
        data_mode = "Demo data"
        st.caption("Cloud mode — using demo data")

    if data_mode.startswith("Live"):
        try:
            data = load_live_data()
            st.success("Connected to live data")
        except Exception as e:
            st.error(f"Connection failed: {e}")
            st.info("Falling back to demo data")
            data = load_demo_data()
    else:
        data = load_demo_data()

    cfg = data["cfg"]
    st.markdown("---")
    st.markdown(f"**Window:** {cfg.year_start} → {cfg.year_end}")
    st.markdown(f"**Team:** {len(cfg.emea_assignees)} assignees")
    st.markdown(f"**Capacity:** {cfg.capacity_per_assignee} tests / person")
    st.markdown(f"**Test duration:** {cfg.test_duration_weeks} weeks")
    st.markdown(f"**Median lag:** {data['median_lag_days']} days")

    st.markdown("---")
    selected_assignees = st.multiselect(
        "Filter assignees",
        options=list(cfg.emea_assignees),
        default=list(cfg.emea_assignees),
    )

    st.markdown("---")
    st.caption("Built by AXSI Team · Criteo 2026")

# ══════════════════════════════════════════════════════════════
# FILTER DATA
# ══════════════════════════════════════════════════════════════
df_team = data["df_team"][data["df_team"]["resolved_assignee"].isin(selected_assignees)].copy()
df_prelaunch = data["df_prelaunch"][data["df_prelaunch"]["resolved_assignee"].isin(selected_assignees)].copy()
df_summary = data["df_summary"][data["df_summary"]["Assignee"].isin(selected_assignees)].copy()
today = pd.Timestamp.today().normalize()


# ══════════════════════════════════════════════════════════════
# HEADER
# ══════════════════════════════════════════════════════════════
st.markdown(f"""
<div style="display:flex; align-items:center; gap:16px; margin-bottom:8px;">
    <h1 style="margin:0; color:{CRITEO_DARK};">EMEA Incrementality Operations</h1>
    <span style="background:{CRITEO_ORANGE}; color:#fff; padding:4px 12px; border-radius:20px;
                 font-size:0.75rem; font-weight:700;">LIVE DASHBOARD</span>
</div>
<div class="criteo-header-bar"></div>
""", unsafe_allow_html=True)

# ── KPI row ──
k1, k2, k3, k4, k5 = st.columns(5)
total_active = df_team["papatool_test_id"].nunique()
total_pre = len(df_prelaunch)
total_cap = cfg.capacity_per_assignee * len(selected_assignees)
total_spend = df_team.drop_duplicates("papatool_test_id")["spend_euro"].sum()

k1.metric("Active Tests", total_active)
k2.metric("Pre-launch", total_pre)
k3.metric("Team Capacity", f"{total_active}/{total_cap}")
k4.metric("Utilization", f"{total_active / total_cap:.0%}" if total_cap > 0 else "—")
k5.metric("Total Spend", f"€{total_spend:,.0f}")

st.markdown("---")

# ══════════════════════════════════════════════════════════════
# TAB LAYOUT
# ══════════════════════════════════════════════════════════════
tab_gantt, tab_capacity, tab_detail, tab_prelaunch, tab_entry = st.tabs([
    "Timeline (Gantt)", "Capacity Over Time", "Active Tests", "Pre-launch Pipeline", "Test Entry"
])


# ── TAB 1: GANTT TIMELINE ──
with tab_gantt:
    st.subheader("Timeline by Assignee")

    # Build timeline dataframe
    records = []
    active_dedup = df_team.drop_duplicates("papatool_test_id")
    for _, r in active_dedup.iterrows():
        partner = r["group_name"] if pd.notna(r["group_name"]) else f"PID {r['partner_id']}"
        records.append(dict(
            Assignee=r["resolved_assignee"], Task=partner,
            Start=pd.to_datetime(r["start_date"]), Finish=pd.to_datetime(r["forecasted_end_date"]),
            Phase="Active Test",
            Info=f"Test #{int(r['papatool_test_id'])} · €{r['spend_euro']:,.0f}",
        ))
    for _, r in df_prelaunch.iterrows():
        partner = r["group_name"] if pd.notna(r["group_name"]) else f"PID {r['partner_id']}"
        records.append(dict(
            Assignee=r["resolved_assignee"], Task=partner,
            Start=pd.to_datetime(r["creation_date"]), Finish=pd.to_datetime(r["est_test_start"]),
            Phase="Pre-launch: Waiting",
            Info=f"{r['key']} · {r['last_status']}",
        ))
        records.append(dict(
            Assignee=r["resolved_assignee"], Task=partner,
            Start=pd.to_datetime(r["est_test_start"]), Finish=pd.to_datetime(r["forecasted_end_date"]),
            Phase="Pre-launch: Est. Test",
            Info=f"{r['key']} · Est. test phase",
        ))

    if records:
        df_tl = pd.DataFrame(records)
        fig_gantt = px.timeline(
            df_tl.sort_values(["Assignee", "Phase", "Start"]),
            x_start="Start", x_end="Finish", y="Task",
            color="Phase", facet_row="Assignee",
            color_discrete_map=PHASE_COLORS,
            category_orders={"Phase": list(PHASE_COLORS.keys())},
            hover_data={"Info": True, "Phase": True, "Start": True, "Finish": True,
                        "Task": False, "Assignee": False},
            labels={"Task": ""},
        )
        # Today marker
        today_ms = pd.Timestamp.now().timestamp() * 1000
        fig_gantt.add_shape(type="line", x0=today_ms, x1=today_ms, y0=0, y1=1,
                            yref="paper", line=dict(color="red", dash="dash", width=2))
        fig_gantt.add_annotation(x=today_ms, y=1.02, yref="paper", text="Today",
                                 showarrow=False, font=dict(color="red", size=12, family="Inter"))
        fig_gantt.update_yaxes(matches=None, showticklabels=True, autorange="reversed")
        fig_gantt.update_layout(
            height=max(500, len(df_tl) * 28),
            margin=dict(l=200, t=60, b=40, r=20),
            font=dict(family="Inter", size=12, color=CRITEO_DARK),
            legend=dict(orientation="h", y=1.08, x=0.5, xanchor="center",
                        font=dict(size=11)),
            plot_bgcolor="#FAFAFA",
            paper_bgcolor="white",
        )
        st.plotly_chart(fig_gantt, use_container_width=True)
    else:
        st.info("No timeline data to display with current filters.")


# ── TAB 2: CAPACITY OVER TIME ──
with tab_capacity:
    st.subheader("Capacity Over Time")

    view_mode = st.radio("View", ["Individual Assignees", "Team Aggregate"], horizontal=True)

    if not df_tl.empty if records else False:
        week_range = pd.date_range(
            start=min(df_tl["Start"].min(), today - pd.Timedelta(weeks=8)),
            end=df_tl["Finish"].max() + pd.Timedelta(weeks=2), freq="W-MON")

        rows_cap = []
        for a in selected_assignees:
            pa = active_dedup[active_dedup["resolved_assignee"] == a]
            pp = df_prelaunch[df_prelaunch["resolved_assignee"] == a]
            for d in week_range:
                n_act = int(((pd.to_datetime(pa["start_date"]) <= d) &
                             (pd.to_datetime(pa["forecasted_end_date"]) >= d)).sum())
                n_pre = int(((pd.to_datetime(pp["est_test_start"]) <= d) &
                             (pd.to_datetime(pp["forecasted_end_date"]) >= d)).sum())
                rows_cap.append(dict(Date=d, Assignee=a, Active=n_act, **{"Pre-launch (est.)": n_pre}))

        df_cap = pd.DataFrame(rows_cap)
        df_cap_long = df_cap.melt(id_vars=["Date", "Assignee"],
                                   value_vars=["Active", "Pre-launch (est.)"],
                                   var_name="Type", value_name="Tests")

        if view_mode == "Individual Assignees":
            fig = px.area(df_cap_long, x="Date", y="Tests", color="Type",
                          facet_col="Assignee",
                          color_discrete_map={"Active": CRITEO_GREEN, "Pre-launch (est.)": "#e67e22"},
                          category_orders={"Assignee": selected_assignees})
            fig.add_hline(y=cfg.capacity_per_assignee, line_dash="dash", line_color="red",
                          annotation_text=f"Capacity ({cfg.capacity_per_assignee})")
            today_str = datetime.now().strftime("%Y-%m-%d")
            fig.add_shape(type="line", x0=today_str, x1=today_str, y0=0, y1=1,
                          yref="paper", line=dict(color="gray", dash="dot", width=1))
        else:
            team_cap = cfg.capacity_per_assignee * len(selected_assignees)
            df_agg = df_cap.groupby("Date").agg(
                Active=("Active", "sum"), **{"Pre-launch (est.)": ("Pre-launch (est.)", "sum")}
            ).reset_index()
            df_agg_long = df_agg.melt(id_vars=["Date"], value_vars=["Active", "Pre-launch (est.)"],
                                       var_name="Type", value_name="Tests")
            fig = px.area(df_agg_long, x="Date", y="Tests", color="Type",
                          color_discrete_map={"Active": CRITEO_GREEN, "Pre-launch (est.)": "#e67e22"})
            fig.add_hline(y=team_cap, line_dash="dash", line_color="red",
                          annotation_text=f"Team Capacity ({team_cap})")
            today_str = datetime.now().strftime("%Y-%m-%d")
            fig.add_shape(type="line", x0=today_str, x1=today_str, y0=0, y1=1,
                          yref="paper", line=dict(color="gray", dash="dot", width=1))

        fig.update_yaxes(dtick=1, rangemode="tozero")
        fig.update_layout(
            height=450, font=dict(family="Inter", size=12),
            legend=dict(orientation="h", y=1.1, x=0.5, xanchor="center"),
            plot_bgcolor="#FAFAFA",
        )
        st.plotly_chart(fig, use_container_width=True)

        # Heatmap view
        st.markdown("#### Utilization Heatmap")
        heat_data = []
        for a in selected_assignees:
            for d in week_range:
                sub = df_cap[(df_cap["Assignee"] == a) & (df_cap["Date"] == d)]
                if not sub.empty:
                    total = sub["Active"].values[0] + sub["Pre-launch (est.)"].values[0]
                    heat_data.append({"Assignee": a, "Week": d.strftime("%b %d"), "Load": total})
        if heat_data:
            df_heat = pd.DataFrame(heat_data)
            fig_heat = px.density_heatmap(
                df_heat, x="Week", y="Assignee", z="Load",
                color_continuous_scale=[[0, "#e8f5e9"], [0.5, "#fff3e0"], [0.8, "#ffccbc"], [1.0, "#ef5350"]],
                labels={"Load": "Tests"},
            )
            fig_heat.update_layout(height=250, margin=dict(l=150, t=20, b=40),
                                    font=dict(family="Inter", size=11))
            st.plotly_chart(fig_heat, use_container_width=True)
    else:
        st.info("No capacity data to display.")


# ── TAB 3: ACTIVE TESTS DETAIL ──
with tab_detail:
    st.subheader("Active Tests — Detailed View")

    if not df_team.empty:
        detail = (df_team[["resolved_assignee", "partner_id", "group_name",
                           "papatool_test_id", "start_date", "forecasted_end_date", "spend_euro"]]
                  .drop_duplicates(subset=["resolved_assignee", "papatool_test_id"])
                  .sort_values(["resolved_assignee", "forecasted_end_date"])
                  .reset_index(drop=True))
        detail.columns = ["Assignee", "Partner ID", "Partner", "Test ID",
                          "Start Date", "Est. End", "Spend (€)"]
        detail["Spend (€)"] = detail["Spend (€)"].apply(lambda x: f"€{x:,.0f}")
        detail["Start Date"] = pd.to_datetime(detail["Start Date"]).dt.strftime("%Y-%m-%d")
        detail["Est. End"] = pd.to_datetime(detail["Est. End"]).dt.strftime("%Y-%m-%d")

        # Color-code by assignee
        st.dataframe(detail, use_container_width=True, hide_index=True,
                      column_config={
                          "Test ID": st.column_config.NumberColumn(format="%d"),
                          "Partner ID": st.column_config.NumberColumn(format="%d"),
                      })
    else:
        st.info("No active tests for selected assignees.")


# ── TAB 4: PRE-LAUNCH PIPELINE ──
with tab_prelaunch:
    st.subheader("Pre-launch Pipeline — Jira Open, Not Yet Testing")
    st.caption(f"Estimated test start based on median lag of {data['median_lag_days']} days from ticket creation")

    if not df_prelaunch.empty:
        pre_detail = (df_prelaunch[["resolved_assignee", "partner_id", "group_name",
                                    "key", "last_status", "creation_date",
                                    "est_test_start", "forecasted_end_date"]]
                      .sort_values(["resolved_assignee", "est_test_start"])
                      .reset_index(drop=True))
        pre_detail.columns = ["Assignee", "Partner ID", "Partner", "Jira Key",
                              "Status", "Created", "Est. Start", "Est. End"]
        pre_detail["Created"] = pd.to_datetime(pre_detail["Created"]).dt.strftime("%Y-%m-%d")
        pre_detail["Est. Start"] = pd.to_datetime(pre_detail["Est. Start"]).dt.strftime("%Y-%m-%d")
        pre_detail["Est. End"] = pd.to_datetime(pre_detail["Est. End"]).dt.strftime("%Y-%m-%d")

        st.dataframe(pre_detail, use_container_width=True, hide_index=True)
    else:
        st.info("No pre-launch tickets for selected assignees.")


# ── TAB 5: TEST ENTRY (Asana-style input) ──
with tab_entry:
    st.subheader("Test Entry")
    st.caption("Add new tests or edit existing entries. Changes are saved automatically.")

    df_tests = load_tests()

    # ── New test form ──
    with st.expander("Add new test", expanded=not len(df_tests)):
        with st.form("new_test_form", clear_on_submit=True):
            col_a, col_b = st.columns(2)
            with col_a:
                new_assignee = st.selectbox("Assignee", list(cfg.emea_assignees))
                new_partner = st.text_input("Partner name")
                new_partner_id = st.text_input("Partner ID")
                new_test_type = st.selectbox("Test type", TEST_TYPE_OPTIONS)
                new_jira = st.text_input("Jira key (e.g. INCR-450)", "")
            with col_b:
                new_status = st.selectbox("Status", STATUS_OPTIONS, index=1)
                new_start = st.date_input("Start date", value=datetime.today())
                new_end = st.date_input("End date", value=datetime.today() + timedelta(weeks=int(cfg.test_duration_weeks)))
                new_spend = st.number_input("Spend (EUR)", min_value=0, value=0, step=500)
                new_notes = st.text_area("Notes", "", height=80)

            submitted = st.form_submit_button("Add test", type="primary")
            if submitted:
                if not new_partner.strip():
                    st.error("Partner name is required.")
                else:
                    now = datetime.now().isoformat(timespec="seconds")
                    new_row = pd.DataFrame([{
                        "assignee": new_assignee,
                        "partner": new_partner.strip(),
                        "partner_id": new_partner_id.strip(),
                        "test_type": new_test_type,
                        "jira_key": new_jira.strip(),
                        "status": new_status,
                        "start_date": pd.Timestamp(new_start),
                        "end_date": pd.Timestamp(new_end),
                        "spend_euro": new_spend,
                        "notes": new_notes.strip(),
                        "created_by": new_assignee,
                        "created_at": now,
                        "updated_at": now,
                    }])
                    df_tests = pd.concat([df_tests, new_row], ignore_index=True)
                    save_tests(df_tests)
                    st.success(f"Added test for {new_partner.strip()}")
                    st.rerun()

    # ── Editable table of existing entries ──
    if not df_tests.empty:
        st.markdown("#### Existing entries")
        st.caption("Edit cells directly, then click Save changes.")

        edited_df = st.data_editor(
            df_tests,
            num_rows="dynamic",
            use_container_width=True,
            hide_index=True,
            column_config={
                "assignee": st.column_config.SelectboxColumn("Assignee", options=list(cfg.emea_assignees), required=True),
                "status": st.column_config.SelectboxColumn("Status", options=STATUS_OPTIONS, required=True),
                "test_type": st.column_config.SelectboxColumn("Test Type", options=TEST_TYPE_OPTIONS),
                "start_date": st.column_config.DateColumn("Start"),
                "end_date": st.column_config.DateColumn("End"),
                "spend_euro": st.column_config.NumberColumn("Spend (EUR)", format="%.0f"),
                "created_at": st.column_config.TextColumn("Created", disabled=True),
                "updated_at": st.column_config.TextColumn("Updated", disabled=True),
            },
        )

        col_save, col_export = st.columns([1, 1])
        with col_save:
            if st.button("Save changes", type="primary"):
                edited_df["updated_at"] = datetime.now().isoformat(timespec="seconds")
                save_tests(edited_df)
                st.success("Changes saved.")
                st.rerun()
        with col_export:
            csv_data = df_tests.to_csv(index=False).encode("utf-8")
            st.download_button("Export CSV", csv_data, "tests_export.csv", "text/csv")
    else:
        st.info("No tests entered yet. Use the form above to add the first one.")


# ══════════════════════════════════════════════════════════════
# CAPACITY SUMMARY TABLE
# ══════════════════════════════════════════════════════════════
st.markdown("---")
st.subheader("Capacity Summary")
if not df_summary.empty:
    st.dataframe(df_summary, use_container_width=True, hide_index=True)

# Footer
st.markdown(f"""
<div class="criteo-footer">
    Criteo · AXSI Team · Confidential & Proprietary · {datetime.now().strftime('%B %Y')}
</div>
""", unsafe_allow_html=True)
