# EMEA Incrementality Operations — Dashboard

Interactive Streamlit dashboard for the AXSI team's incrementality test pipeline.

## Features

- **📊 Gantt Timeline** — Asana-style swimlane chart by assignee with active + pre-launch phases
- **📈 Capacity Over Time** — Area chart + utilization heatmap (individual & team aggregate)
- **📋 Active Tests** — Searchable/sortable table of all running tests with spend data
- **🚀 Pre-launch Pipeline** — Jira tickets not yet testing, with estimated launch dates
- **⚙️ Filters** — Toggle assignees, switch between live data & demo mode

## Quick Start

```bash
cd dashboard
pip install -r requirements.txt
streamlit run app.py
```

The app starts in **Demo mode** with representative data. To connect to live Criteo data:

1. Ensure you're on the Criteo VPN
2. Have `criteopy` installed (`pip install criteopy`)
3. Switch to "🔴 Live (Presto + Vertica)" in the sidebar

## Data Sources (Live Mode)

| Source | System | Purpose |
|--------|--------|---------|
| `incrementality.running_partner_iabtests` | Presto | Active test detection |
| `bi_advertiser_advanced.dim_incrementality_abtest` | Presto | Brand-lift exclusion |
| `glup_parquet.banner_brand_survey` | Presto | Brand-lift partner IDs |
| `bi_core.fact_campaign_device_stats_daily` | Presto | Spend aggregation |
| `bi_core.dim_campaign` | Presto | Region mapping |
| `bi_core.dim_client` / `dim_partner` | Vertica | Partner name resolution |
| `self_rollout.dim_jira_ticket_current` | Presto | Jira ticket linkage |

## Architecture

```
dashboard/
  app.py            ← Streamlit UI (tabs, charts, filters)
  pipeline.py       ← Data pipeline (queries, transforms, capacity model)
  requirements.txt  ← Python dependencies
```

## Team

AXSI Team — Criteo 2026
