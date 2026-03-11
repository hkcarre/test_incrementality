"""
EMEA Incrementality Operations — Data Pipeline
Reusable module extracted from Incrementality_operations.ipynb
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dataclasses import dataclass


@dataclass
class PipelineConfig:
    """Single source of truth for tuneable parameters."""
    year_start: str = "2025-01-01"
    year_end: str = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    emea_assignees: tuple = ("e.perezheredia", "j.bacchilega", "a.valbuenasanchez", "h.carre")
    capacity_per_assignee: int = 5
    test_duration_weeks: int = 8
    freshness_days: int = 7


def region_case_sql() -> str:
    return """
    CASE WHEN sno_region LIKE '%EMEA%' THEN 'EMEA'
         WHEN sno_region LIKE '%AMERICAS%' THEN 'AMERICAS'
         WHEN sno_region LIKE '%APAC%' THEN 'APAC'
         WHEN sno_region LIKE '%ASIA%' THEN 'APAC'
         ELSE 'other' END"""


def fetch_brand_lift_ids(ax_db) -> list:
    """Fetch brand-lift test IDs to exclude."""
    query = """
    WITH partners AS (
        SELECT partner_id, day
        FROM   glup_parquet.banner_brand_survey
        WHERE  day >= '2021-09-01'
        GROUP BY 1, 2
    ),
    papatools AS (
        SELECT partner_id, papatool_test_id, test_start_date, test_end_date
        FROM   bi_advertiser_advanced.dim_incrementality_abtest
        WHERE  partner_id IN (SELECT DISTINCT partner_id FROM partners)
          AND  test_start_date >= DATE('2021-09-01')
    )
    SELECT papatool_test_id AS brand_lift_id
    FROM   papatools t
    JOIN   partners p
      ON   t.partner_id = p.partner_id
     AND   (DATE(p.day) BETWEEN t.test_start_date AND t.test_end_date
            OR (DATE(p.day) >= t.test_start_date AND t.test_end_date IS NULL))
    GROUP BY 1
    """
    df = ax_db.run_presto_query(query)
    return sorted(df["brand_lift_id"].tolist()) if not df.empty else []


def fetch_active_tests(ax_db, cfg: PipelineConfig, bl_ids: list) -> pd.DataFrame:
    """Fetch currently active incrementality tests, apply dedup + freshness filters."""
    bl_sql = ",".join(str(i) for i in bl_ids) if bl_ids else "0"
    region_sql = region_case_sql()

    query = f"""
    SELECT
        partner_id,
        {region_sql} AS sno_region,
        papatool_test_id,
        'incrementality_test' AS test_type,
        'ongoing' AS test_status,
        start_date, end_date, test_duration, pop_size,
        test_data.campaign_id,
        week(DATE(stats.day)) AS week,
        SUM(marketplace_revenue_euro) AS spend_euro
    FROM (
        SELECT partner_id, sno_region, papatool_test_id,
               start_date, campaign_id, end_date, test_duration,
               SUM(pop_size) AS pop_size
        FROM (
            SELECT
                ia.partner_id, dc.sno_region,
                main_abtest_id AS papatool_test_id,
                DATE(start_date) AS start_date,
                CASE WHEN DATE(end_date) IS NULL THEN DATE(day_part)
                     ELSE DATE(end_date) END AS end_date,
                DATE_DIFF('day', start_date,
                    CASE WHEN DATE(end_date) IS NULL THEN DATE(day_part)
                         ELSE DATE(end_date) END) AS test_duration,
                pop_size,
                ROW_NUMBER() OVER (
                    PARTITION BY ia.partner_id, c.campaign_id, main_abtest_id, pop_id
                    ORDER BY DATE_DIFF('day', start_date,
                        CASE WHEN DATE(end_date) IS NULL THEN DATE(day_part)
                             ELSE DATE(end_date) END) DESC
                ) AS rank,
                c.campaign_id
            FROM incrementality.running_partner_iabtests AS ia
            CROSS JOIN UNNEST(campaigns_exposed_in_pop_legacy) AS c (campaign_id)
            JOIN bi_core.dim_campaign AS dc ON c.campaign_id = dc.campaign_id
            WHERE main_abtest_id NOT IN ({bl_sql})
              AND DATE(start_date) <= CURRENT_DATE
              AND (DATE(end_date) IS NULL OR DATE(end_date) >= CURRENT_DATE)
        ) tmp WHERE rank = 1
        GROUP BY 1,2,3,4,5,6,7
    ) test_data
    JOIN bi_core.fact_campaign_device_stats_daily AS stats
      ON test_data.campaign_id = stats.campaign_id
     AND DATE(stats.day) >= test_data.start_date
     AND DATE(stats.day) <= test_data.end_date
     AND stats.day >= '{cfg.year_start}' AND stats.day <= '{cfg.year_end}'
    WHERE pop_size <> 100
    GROUP BY 1,2,3,4,5,6,7,8,9,10,11
    ORDER BY 3
    """
    df = ax_db.run_presto_query(query)
    if df.empty:
        return df

    # Dedup: keep latest test per partner
    df["start_date"] = pd.to_datetime(df["start_date"])
    latest = (df.drop_duplicates(subset=["partner_id", "papatool_test_id"])
              .sort_values("start_date")
              .groupby("partner_id")["papatool_test_id"].last()
              .reset_index().rename(columns={"papatool_test_id": "latest_test_id"}))
    df = df.merge(latest, on="partner_id")
    df = df[df["papatool_test_id"] == df["latest_test_id"]].drop(columns=["latest_test_id"])

    # Freshness filter
    today = pd.Timestamp.today().normalize()
    df["end_date"] = pd.to_datetime(df["end_date"])
    df["_days_since_end"] = (today - df["end_date"]).dt.days
    freshness = df.groupby("papatool_test_id")["_days_since_end"].min().reset_index()
    stale = set(freshness.loc[freshness["_days_since_end"] > cfg.freshness_days, "papatool_test_id"])
    df = df[~df["papatool_test_id"].isin(stale)].drop(columns=["_days_since_end"])

    return df


def flag_booking(ax_db, df: pd.DataFrame) -> pd.DataFrame:
    """Flag Booking.com tests."""
    booking_pids = ax_db.run_vertica_query("""
        SELECT p.partner_id
        FROM bi_core.dim_client c
        INNER JOIN bi_core.dim_partner p ON c.client_id = p.most_displayed_client_id
        WHERE c.global_account_name = 'BOOKING.COM'
    """)["partner_id"].tolist()
    df["is_booking"] = df["partner_id"].isin(booking_pids)
    df["test_label"] = np.where(df["is_booking"], "Booking", "Standard")
    return df


def fetch_jira(ax_db) -> pd.DataFrame:
    """Fetch Jira tickets for incrementality tests."""
    query = """
    SELECT key, creation_date, advertiser_id, issue_type,
           partner_id, partner_name, group_name, region, assignee, last_status,
           parent_ticket_id, has_subtasks
    FROM   self_rollout.dim_jira_ticket_current
    WHERE  ticket_category_4 LIKE '%Incrementality test%'
    """
    return ax_db.run_presto_query(query)


def resolve_assignees(ax_db, df_tests: pd.DataFrame, jira_df: pd.DataFrame,
                      cfg: PipelineConfig) -> dict:
    """
    Resolve assignees via Jira parent-task linkage, compute capacity, pre-launch pipeline.
    Returns dict with: df_team, df_prelaunch, df_assigned, df_summary, median_lag_days
    """
    assignees = list(cfg.emea_assignees)

    tasks = jira_df[jira_df["issue_type"] == "Task"].copy()
    subtasks = jira_df[jira_df["issue_type"] == "Sub-task"].copy()

    task_lookup = tasks.set_index("key")["assignee"].to_dict()
    subtasks["resolved_assignee"] = subtasks["parent_ticket_id"].map(task_lookup)
    tasks["resolved_assignee"] = tasks["assignee"]

    keep = ["partner_id", "group_name", "resolved_assignee", "key", "last_status", "creation_date"]
    jira_map = pd.concat([
        tasks[tasks["partner_id"].notna()][keep],
        subtasks[subtasks["partner_id"].notna()][keep]
    ], ignore_index=True)

    jira_map["partner_id"] = jira_map["partner_id"].astype(str).str.strip().str.split(",")
    jira_map = jira_map.explode("partner_id")
    jira_map["partner_id"] = jira_map["partner_id"].str.strip()
    jira_map = jira_map[jira_map["partner_id"] != ""].dropna(subset=["resolved_assignee"])

    jira_map["_active"] = ~jira_map["last_status"].isin(["Closed"])
    jira_map = (jira_map.sort_values("_active", ascending=False)
                .drop_duplicates(subset=["partner_id"], keep="first")
                .drop(columns=["_active"]))

    # Filter to EMEA ongoing
    df_active = df_tests[(df_tests["test_status"] == "ongoing") & (df_tests["sno_region"] == "EMEA")].copy()
    df_active_tests = (df_active.groupby(["partner_id", "papatool_test_id", "start_date", "end_date", "test_status"])
                       .agg({"spend_euro": "sum"}).reset_index())
    df_active_tests["partner_id_str"] = df_active_tests["partner_id"].astype(str).str.strip()

    df_assigned = df_active_tests.merge(
        jira_map[["partner_id", "group_name", "resolved_assignee", "creation_date"]],
        left_on="partner_id_str", right_on="partner_id", how="left", suffixes=("", "_jira"))

    # Group-name fallback
    unmatched_mask = df_assigned["resolved_assignee"].isna()
    if unmatched_mask.sum() > 0:
        pids = df_assigned.loc[unmatched_mask, "partner_id_str"].unique()
        pid_sql = ",".join(pids)
        try:
            fb_groups = ax_db.run_vertica_query(f"""
                SELECT p.partner_id, UPPER(c.global_account_name) AS global_account_name
                FROM bi_core.dim_partner p
                JOIN bi_core.dim_client c ON p.most_displayed_client_id = c.client_id
                WHERE p.partner_id IN ({pid_sql})
            """)
            fb_groups["partner_id_str"] = fb_groups["partner_id"].astype(str).str.strip()
            jira_fb = (jira_map[jira_map["resolved_assignee"].isin(assignees)]
                       .dropna(subset=["group_name"]).copy())
            jira_fb["group_upper"] = jira_fb["group_name"].str.upper().str.strip()
            jira_fb = (jira_fb.drop_duplicates(subset=["group_upper"], keep="first")
                       [["group_upper", "group_name", "resolved_assignee", "creation_date"]]
                       .rename(columns={"group_upper": "global_account_name",
                                        "group_name": "fb_group_name",
                                        "resolved_assignee": "fb_assignee",
                                        "creation_date": "fb_creation_date"}))
            fb_map = fb_groups.merge(jira_fb, on="global_account_name", how="inner")
            if not fb_map.empty:
                fb_lookup = fb_map.set_index("partner_id_str")
                for idx in df_assigned.index[unmatched_mask]:
                    pid = df_assigned.at[idx, "partner_id_str"]
                    if pid in fb_lookup.index:
                        row = fb_lookup.loc[pid]
                        if isinstance(row, pd.DataFrame):
                            row = row.iloc[0]
                        df_assigned.at[idx, "resolved_assignee"] = row["fb_assignee"]
                        df_assigned.at[idx, "group_name"] = row["fb_group_name"]
                        df_assigned.at[idx, "creation_date"] = row["fb_creation_date"]
        except Exception:
            pass

    df_team = df_assigned[df_assigned["resolved_assignee"].isin(assignees)].copy()

    # Ticket→test lag
    df_team["creation_date"] = pd.to_datetime(df_team["creation_date"])
    df_team["start_date"] = pd.to_datetime(df_team["start_date"])
    df_team["ticket_to_test_days"] = (df_team["start_date"] - df_team["creation_date"]).dt.days
    recent = df_team.loc[(df_team["ticket_to_test_days"] > 0) &
                         (df_team["creation_date"] >= "2025-01-01"), "ticket_to_test_days"].drop_duplicates()
    median_lag = int(recent.median()) if len(recent) >= 3 else 60

    # Pre-launch pipeline
    active_pids = set(df_active_tests["partner_id_str"].unique())
    jira_all = pd.concat([tasks, subtasks], ignore_index=True)
    jira_all["partner_id"] = jira_all["partner_id"].astype(str).str.strip().str.split(",")
    jira_all = jira_all.explode("partner_id")
    jira_all["partner_id"] = jira_all["partner_id"].str.strip()
    jira_all = jira_all[jira_all["partner_id"].notna() & (jira_all["partner_id"] != "nan") & (jira_all["partner_id"] != "")]

    jira_emea = jira_all[
        (jira_all["resolved_assignee"].isin(assignees)) &
        (jira_all["region"] == "EMEA") &
        (~jira_all["last_status"].isin(["Closed"]))
    ].copy()
    jira_emea["has_active"] = jira_emea["partner_id"].isin(active_pids)
    keys_active = set(jira_emea.loc[jira_emea["has_active"], "key"])
    pre_exploded = jira_emea[~jira_emea["key"].isin(keys_active)].copy()

    df_prelaunch = (pre_exploded.groupby("key")
                    .agg(resolved_assignee=("resolved_assignee", "first"),
                         partner_id=("partner_id", lambda x: ",".join(sorted(x.unique()))),
                         group_name=("group_name", "first"),
                         last_status=("last_status", "first"),
                         creation_date=("creation_date", "first"))
                    .reset_index())
    df_prelaunch["creation_date"] = pd.to_datetime(df_prelaunch["creation_date"])
    df_prelaunch["est_test_start"] = df_prelaunch["creation_date"] + pd.Timedelta(days=median_lag)
    df_prelaunch["forecasted_end_date"] = df_prelaunch["est_test_start"] + pd.Timedelta(weeks=cfg.test_duration_weeks)

    # Forecasted end for active tests
    df_team["forecasted_end_date"] = df_team["start_date"] + pd.Timedelta(weeks=cfg.test_duration_weeks)

    # Capacity summary
    summary_rows = []
    for a in assignees:
        pa = df_team[df_team["resolved_assignee"] == a]
        active_count = pa["papatool_test_id"].nunique()
        pp = df_prelaunch[df_prelaunch["resolved_assignee"] == a]
        prelaunch_count = len(pp)
        total = active_count + prelaunch_count
        util = active_count / cfg.capacity_per_assignee

        active_names = sorted(pa.drop_duplicates("papatool_test_id")["group_name"].dropna().unique().tolist())
        prelaunch_names = sorted(pp["group_name"].dropna().unique().tolist())

        active_ends = pa.drop_duplicates("papatool_test_id")[["forecasted_end_date"]].assign(category="Active")
        pre_ends = pp[["forecasted_end_date"]].assign(category="Pre-launch")
        all_ends = pd.concat([active_ends, pre_ends]).sort_values("forecasted_end_date").reset_index(drop=True)

        if total < cfg.capacity_per_assignee:
            next_slot = "NOW ✅"
        else:
            n = min(total - cfg.capacity_per_assignee, len(all_ends) - 1)
            next_slot = all_ends.iloc[n]["forecasted_end_date"].strftime("%Y-%m-%d")

        summary_rows.append({
            "Assignee": a, "Active": active_count, "Pre-launch": prelaunch_count,
            "Total Pipeline": total, "Utilization": f"{util:.0%}",
            "Active Partners": ", ".join(active_names) or "—",
            "Pre-launch Partners": ", ".join(prelaunch_names) or "—",
            "Next Slot": next_slot,
        })

    return {
        "df_team": df_team,
        "df_prelaunch": df_prelaunch,
        "df_assigned": df_assigned,
        "df_summary": pd.DataFrame(summary_rows),
        "median_lag_days": median_lag,
    }


def run_full_pipeline(ax_db, cfg: PipelineConfig = None) -> dict:
    """Run the entire pipeline end-to-end. Returns all results as a dict."""
    if cfg is None:
        cfg = PipelineConfig()

    bl_ids = fetch_brand_lift_ids(ax_db)
    df_tests = fetch_active_tests(ax_db, cfg, bl_ids)
    df_tests = flag_booking(ax_db, df_tests)
    jira_df = fetch_jira(ax_db)
    result = resolve_assignees(ax_db, df_tests, jira_df, cfg)

    return {
        "cfg": cfg,
        "bl_ids": bl_ids,
        "df_tests": df_tests,
        "jira_df": jira_df,
        **result,
    }
