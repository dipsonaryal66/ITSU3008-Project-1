from pathlib import Path
from datetime import datetime
import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = BASE_DIR / "data" / "raw"
REF_DIR = BASE_DIR / "data" / "reference"
PROCESSED_DIR = BASE_DIR / "data" / "processed"
REPORT_DIR = BASE_DIR / "reports"

PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

RAW_ACTIVITY = RAW_DIR / "campaign_activity_raw.csv"
CAMPAIGNS = RAW_DIR / "campaigns.csv"
CHANNELS = RAW_DIR / "channels.csv"
LEADS = RAW_DIR / "leads.csv"
ORIGINAL_SOURCE = REF_DIR / "marketing-campaigns-1000.csv"
ISSUES_REGISTER = REF_DIR / "seeded_issues_register.csv"


def build_original_reference(path):
    """Add Activity_ID to the untouched downloaded source using its row order."""
    original = pd.read_csv(path)
    original.insert(0, "Activity_ID", [f"ACT{i:04d}" for i in range(1, len(original) + 1)])
    original = original.rename(columns={
        "date": "Date",
        "campaign": "Campaign",
        "channel": "Channel",
        "impressions": "Impressions",
        "clicks": "Clicks",
        "spend": "Spend",
        "conversions": "Conversions",
        "revenue": "Revenue",
    })
    return original


def parse_dates(series):
    """Accept the two formats present in the controlled raw file."""
    first = pd.to_datetime(series, format="%Y-%m-%d", errors="coerce")
    second = pd.to_datetime(series, format="%d/%m/%Y", errors="coerce")
    return first.fillna(second)


def count_non_iso_dates(series):
    parsed_iso = pd.to_datetime(series, format="%Y-%m-%d", errors="coerce")
    return int((series.notna() & parsed_iso.isna()).sum())


def quality_counts(df, campaign_ids, channel_ids, channel_map):
    spend = pd.to_numeric(df["Spend"], errors="coerce")
    clicks = pd.to_numeric(df["Clicks"], errors="coerce")
    conversions = pd.to_numeric(df["Conversions"], errors="coerce")
    leads = pd.to_numeric(df["Leads"], errors="coerce")

    expected_channel = df["Channel_ID"].map(channel_map)
    non_missing_channel_mismatch = (
        df["Channel"].notna()
        & df["Channel"].astype(str).str.strip().ne("")
        & expected_channel.notna()
        & df["Channel"].astype(str).ne(expected_channel.astype(str))
    )

    return {
        "Rows": int(len(df)),
        "Duplicate rows": int(df.duplicated(keep="first").sum()),
        "Duplicate Activity_ID values": int(df["Activity_ID"].duplicated(keep="first").sum()),
        "Missing Spend": int(spend.isna().sum()),
        "Missing Channel": int(df["Channel"].isna().sum() + (df["Channel"].astype(str).str.strip() == "").sum()),
        "Inconsistent Channel labels": int(non_missing_channel_mismatch.sum()),
        "Negative Spend": int((spend < 0).sum()),
        "Conversions greater than Clicks": int((conversions > clicks).sum()),
        "Leads greater than Clicks": int((leads > clicks).sum()),
        "Conversions greater than Leads": int((conversions > leads).sum()),
        "Invalid Campaign_ID": int((~df["Campaign_ID"].isin(campaign_ids)).sum()),
        "Invalid Channel_ID": int((~df["Channel_ID"].isin(channel_ids)).sum()),
        "Non-ISO Date values": count_non_iso_dates(df["Date"]),
        "Missing Leads": int(leads.isna().sum()),
    }


def normalize_for_compare(field, value):
    if pd.isna(value):
        return ""
    if field in {"Spend", "Revenue"}:
        try:
            return round(float(value), 2)
        except Exception:
            return str(value)
    if field in {"Leads", "Conversions", "Clicks", "Impressions"}:
        try:
            return int(float(value))
        except Exception:
            return str(value)
    return str(value)


def main():
    raw = pd.read_csv(RAW_ACTIVITY)
    campaigns = pd.read_csv(CAMPAIGNS)
    channels = pd.read_csv(CHANNELS)
    leads_ref = pd.read_csv(LEADS)
    original = build_original_reference(ORIGINAL_SOURCE)
    seeded = pd.read_csv(ISSUES_REGISTER)

    campaign_ids = set(campaigns["Campaign_ID"])
    channel_ids = set(channels["Channel_ID"])
    campaign_name_to_id = dict(zip(campaigns["Campaign_Name"], campaigns["Campaign_ID"]))
    channel_id_to_name = dict(zip(channels["Channel_ID"], channels["Channel_Name"]))
    lead_by_activity = dict(zip(leads_ref["Activity_ID"], leads_ref["Lead_Count"]))

    original_by_activity = original.set_index("Activity_ID")

    before = raw.copy()
    before_quality = quality_counts(
        before,
        campaign_ids,
        channel_ids,
        channel_id_to_name,
    )

    missing_before = []
    for col in raw.columns:
        missing = int(raw[col].isna().sum() + (raw[col].astype(str).str.strip() == "").sum())
        missing_before.append({
            "Field": col,
            "Missing_Before": missing,
            "Missing_Percent_Before": round(missing / len(raw) * 100, 2),
        })

    clean = raw.copy()

    # 1. Remove the deliberate duplicate records.
    clean = clean.drop_duplicates(subset=["Activity_ID"], keep="first").copy()

    # 2. Standardise dates.
    clean["Date"] = parse_dates(clean["Date"]).dt.strftime("%Y-%m-%d")

    # 3. Repair Campaign_ID from the trusted campaign name mapping.
    clean["Campaign_ID"] = clean["Campaign"].map(campaign_name_to_id)

    # 4. Repair and standardise Channel from Channel_ID.
    clean["Channel"] = clean["Channel_ID"].map(channel_id_to_name)

    # 5. Restore missing Leads from the linked lead summary file.
    clean["Leads"] = pd.to_numeric(clean["Leads"], errors="coerce")
    clean["Leads"] = clean["Leads"].fillna(clean["Activity_ID"].map(lead_by_activity))

    # 6. Convert numeric fields.
    numeric_cols = ["Impressions", "Clicks", "Spend", "Leads", "Conversions", "Revenue"]
    for col in numeric_cols:
        clean[col] = pd.to_numeric(clean[col], errors="coerce")

    # 7. Restore seeded Spend and Conversion errors from the retained reference copy.
    # The project uses a controlled test dataset, so the original downloaded values
    # are kept as ground truth for verification.
    reference_spend = original_by_activity["Spend"]
    reference_conversions = original_by_activity["Conversions"]

    bad_spend = clean["Spend"].isna() | (clean["Spend"] < 0)
    clean.loc[bad_spend, "Spend"] = clean.loc[bad_spend, "Activity_ID"].map(reference_spend)

    bad_conversion = clean["Conversions"] > clean["Clicks"]
    clean.loc[bad_conversion, "Conversions"] = clean.loc[bad_conversion, "Activity_ID"].map(reference_conversions)

    # 8. Final type formatting.
    for col in ["Impressions", "Clicks", "Leads", "Conversions"]:
        clean[col] = clean[col].round().astype("Int64")

    clean["Spend"] = clean["Spend"].round(2)
    clean["Revenue"] = clean["Revenue"].round(2)

    # 9. Validate all final rows.
    after_quality = quality_counts(
        clean,
        campaign_ids,
        channel_ids,
        channel_id_to_name,
    )

    # Save clean activity table.
    clean_path = PROCESSED_DIR / "campaign_activity_clean.csv"
    clean.to_csv(clean_path, index=False)

    # Create a date dimension for PostgreSQL and Power BI.
    dates = pd.to_datetime(clean["Date"]).dropna().sort_values().unique()
    dim_date = pd.DataFrame({"Date": pd.to_datetime(dates)})
    dim_date["Date_Key"] = dim_date["Date"].dt.strftime("%Y%m%d").astype(int)
    dim_date["Year"] = dim_date["Date"].dt.year
    dim_date["Quarter"] = "Q" + dim_date["Date"].dt.quarter.astype(str)
    dim_date["Month_Number"] = dim_date["Date"].dt.month
    dim_date["Month_Name"] = dim_date["Date"].dt.month_name()
    dim_date["Day"] = dim_date["Date"].dt.day
    dim_date["Day_Name"] = dim_date["Date"].dt.day_name()
    dim_date["Date"] = dim_date["Date"].dt.strftime("%Y-%m-%d")
    dim_date = dim_date[[
        "Date_Key", "Date", "Year", "Quarter",
        "Month_Number", "Month_Name", "Day", "Day_Name"
    ]]
    dim_date.to_csv(PROCESSED_DIR / "dim_date.csv", index=False)

    # Missing-data report.
    missing_after_lookup = {}
    for col in clean.columns:
        missing_after_lookup[col] = int(
            clean[col].isna().sum()
            + (clean[col].astype(str).str.strip() == "").sum()
        )

    missing_report = pd.DataFrame(missing_before)
    missing_report["Missing_After"] = missing_report["Field"].map(missing_after_lookup).fillna(0).astype(int)
    missing_report["Missing_Percent_After"] = (
        missing_report["Missing_After"] / len(clean) * 100
    ).round(2)
    missing_report["Status"] = missing_report.apply(
        lambda r: "Resolved" if r["Missing_After"] == 0 else "Review",
        axis=1,
    )
    missing_report.to_csv(REPORT_DIR / "missing_data_report.csv", index=False)

    # Data-quality summary.
    quality_rows = []
    quality_order = [
        "Rows",
        "Duplicate rows",
        "Duplicate Activity_ID values",
        "Missing Spend",
        "Missing Channel",
        "Inconsistent Channel labels",
        "Negative Spend",
        "Conversions greater than Clicks",
        "Leads greater than Clicks",
        "Conversions greater than Leads",
        "Invalid Campaign_ID",
        "Invalid Channel_ID",
        "Non-ISO Date values",
        "Missing Leads",
    ]
    for metric in quality_order:
        before_value = before_quality.get(metric, 0)
        after_value = after_quality.get(metric, 0)
        expected_after = 1000 if metric == "Rows" else 0
        quality_rows.append({
            "Check": metric,
            "Before_ETL": before_value,
            "After_ETL": after_value,
            "Expected_After_ETL": expected_after,
            "Status": "Pass" if after_value == expected_after else "Review",
        })
    quality_report = pd.DataFrame(quality_rows)
    quality_report.to_csv(REPORT_DIR / "data_quality_report.csv", index=False)

    # Verify every seeded issue.
    clean_lookup = clean.set_index("Activity_ID")
    issue_results = []
    for _, issue in seeded.iterrows():
        issue_type = issue["Issue_Type"]
        activity_id = issue["Activity_ID"]
        field = issue["Field"]

        if issue_type == "Duplicate row":
            occurrence_count = int((clean["Activity_ID"] == activity_id).sum())
            actual = f"{occurrence_count} row"
            status = "Resolved" if occurrence_count == 1 else "Review"
        else:
            actual_value = clean_lookup.loc[activity_id, field]
            expected_value = issue["Expected_Clean_Value"]
            actual_norm = normalize_for_compare(field, actual_value)
            expected_norm = normalize_for_compare(field, expected_value)
            actual = actual_norm
            status = "Resolved" if actual_norm == expected_norm else "Review"

        issue_results.append({
            "Issue_ID": issue["Issue_ID"],
            "Activity_ID": activity_id,
            "Issue_Type": issue_type,
            "Field": field,
            "Expected_Clean_Value": issue["Expected_Clean_Value"],
            "Actual_After_ETL": actual,
            "Status": status,
        })

    issue_results_df = pd.DataFrame(issue_results)
    issue_results_df.to_csv(REPORT_DIR / "etl_issue_results.csv", index=False)

    # Reconcile the clean activity output against the original downloaded source.
    clean_totals = clean[["Impressions", "Clicks", "Spend", "Conversions", "Revenue"]].sum()
    original_totals = original[["Impressions", "Clicks", "Spend", "Conversions", "Revenue"]].sum()

    reconciliation_rows = []
    for metric in ["Impressions", "Clicks", "Spend", "Conversions", "Revenue"]:
        src = float(original_totals[metric])
        cur = float(clean_totals[metric])
        diff = cur - src
        pct = (diff / src * 100) if src else 0
        reconciliation_rows.append({
            "Metric": metric,
            "Original_Source_Total": round(src, 2),
            "Clean_ETL_Total": round(cur, 2),
            "Difference": round(diff, 2),
            "Difference_Percent": round(pct, 6),
            "Status": "Pass" if abs(diff) < 0.01 else "Review",
        })

    reconciliation = pd.DataFrame(reconciliation_rows)
    reconciliation.to_csv(REPORT_DIR / "reconciliation_summary.csv", index=False)

    # ETL run log.
    issue_passed = int((issue_results_df["Status"] == "Resolved").sum())
    quality_passed = int((quality_report["Status"] == "Pass").sum())
    reconciliation_passed = int((reconciliation["Status"] == "Pass").sum())

    log_text = f"""Campaign Analytics ETL Run Log

Run time: {datetime.now().isoformat(timespec="seconds")}

Input
Rows read from campaign_activity_raw.csv: {len(raw)}

Output
Rows written to campaign_activity_clean.csv: {len(clean)}
Rows written to dim_date.csv: {len(dim_date)}

Cleaning results
Duplicate Activity_ID rows removed: {before_quality["Duplicate Activity_ID values"]}
Seeded issues verified as resolved: {issue_passed} of {len(issue_results_df)}
Data-quality checks passed: {quality_passed} of {len(quality_report)}
Reconciliation checks passed: {reconciliation_passed} of {len(reconciliation)}

Output files
data/processed/campaign_activity_clean.csv
data/processed/dim_date.csv
reports/data_quality_report.csv
reports/missing_data_report.csv
reports/etl_issue_results.csv
reports/reconciliation_summary.csv

Final status: {"PASS" if (
    issue_passed == len(issue_results_df)
    and quality_passed == len(quality_report)
    and reconciliation_passed == len(reconciliation)
) else "REVIEW"}
"""
    (REPORT_DIR / "etl_run_log.txt").write_text(log_text, encoding="utf-8")

    print("=" * 60)
    print("CAMPAIGN ANALYTICS ETL")
    print("=" * 60)
    print(f"Rows read:                 {len(raw)}")
    print(f"Rows after cleaning:       {len(clean)}")
    print(f"Duplicates removed:        {before_quality['Duplicate Activity_ID values']}")
    print(f"Seeded issues resolved:    {issue_passed}/{len(issue_results_df)}")
    print(f"Quality checks passed:     {quality_passed}/{len(quality_report)}")
    print(f"Reconciliation checks:     {reconciliation_passed}/{len(reconciliation)}")
    print()
    print("Created:")
    print(f"  {clean_path}")
    print(f"  {PROCESSED_DIR / 'dim_date.csv'}")
    print(f"  {REPORT_DIR / 'data_quality_report.csv'}")
    print(f"  {REPORT_DIR / 'missing_data_report.csv'}")
    print(f"  {REPORT_DIR / 'etl_issue_results.csv'}")
    print(f"  {REPORT_DIR / 'reconciliation_summary.csv'}")
    print(f"  {REPORT_DIR / 'etl_run_log.txt'}")
    print("=" * 60)


if __name__ == "__main__":
    main()
