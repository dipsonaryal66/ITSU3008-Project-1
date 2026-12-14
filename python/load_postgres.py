from pathlib import Path
import csv
import getpass
import psycopg

BASE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

DB_NAME = "campaign_analytics_db"
DB_USER = "postgres"
DB_HOST = "localhost"
DB_PORT = 5432


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def to_none(value):
    if value is None:
        return None
    value = str(value).strip()
    return None if value == "" else value


def main():
    password = getpass.getpass("Enter PostgreSQL password for user postgres: ")

    conn = psycopg.connect(
        dbname=DB_NAME,
        user=DB_USER,
        password=password,
        host=DB_HOST,
        port=DB_PORT,
    )

    try:
        with conn.cursor() as cur:
            # Clear existing data in child-to-parent order.
            cur.execute("""
                TRUNCATE TABLE
                    fact_touchpoints,
                    fact_attribution_conversions,
                    fact_tasks,
                    fact_targets,
                    fact_conversions,
                    fact_leads,
                    fact_campaign_activity,
                    dim_date,
                    dim_channel,
                    dim_campaign
                RESTART IDENTITY CASCADE;
            """)

            # 1. dim_campaign
            campaigns = read_csv(RAW_DIR / "campaigns.csv")
            cur.executemany("""
                INSERT INTO dim_campaign (
                    campaign_id, campaign_name, start_date, end_date, status,
                    primary_objective, budget_allocated,
                    default_attribution_model, comparison_attribution_model
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    r["Campaign_ID"], r["Campaign_Name"], r["Start_Date"], r["End_Date"],
                    r["Status"], r["Primary_Objective"], r["Budget_Allocated"],
                    r["Default_Attribution_Model"], r["Comparison_Attribution_Model"]
                )
                for r in campaigns
            ])

            # 2. dim_channel
            channels = read_csv(RAW_DIR / "channels.csv")
            cur.executemany("""
                INSERT INTO dim_channel (
                    channel_id, channel_name, channel_type,
                    media_type, primary_funnel_role
                )
                VALUES (%s,%s,%s,%s,%s)
            """, [
                (
                    r["Channel_ID"], r["Channel_Name"], r["Channel_Type"],
                    r["Media_Type"], r["Primary_Funnel_Role"]
                )
                for r in channels
            ])

            # 3. dim_date
            dim_date = read_csv(PROCESSED_DIR / "dim_date.csv")
            cur.executemany("""
                INSERT INTO dim_date (
                    date_key, date, year, quarter, month_number,
                    month_name, day, day_name
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    r["Date_Key"], r["Date"], r["Year"], r["Quarter"],
                    r["Month_Number"], r["Month_Name"], r["Day"], r["Day_Name"]
                )
                for r in dim_date
            ])

            # 4. fact_campaign_activity
            activity = read_csv(PROCESSED_DIR / "campaign_activity_clean.csv")
            cur.executemany("""
                INSERT INTO fact_campaign_activity (
                    activity_id, date_key, campaign_id, channel_id,
                    impressions, clicks, spend, leads, conversions, revenue
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    r["Activity_ID"],
                    str(r["Date"]).replace("-", ""),
                    r["Campaign_ID"],
                    r["Channel_ID"],
                    r["Impressions"],
                    r["Clicks"],
                    r["Spend"],
                    r["Leads"],
                    r["Conversions"],
                    r["Revenue"],
                )
                for r in activity
            ])

            # 5. fact_leads
            leads = read_csv(RAW_DIR / "leads.csv")
            cur.executemany("""
                INSERT INTO fact_leads (
                    lead_record_id, activity_id, campaign_id, channel_id,
                    lead_date, lead_source, lead_count, qualified_lead_count
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    r["Lead_Record_ID"], r["Activity_ID"], r["Campaign_ID"],
                    r["Channel_ID"], r["Lead_Date"], r["Lead_Source"],
                    r["Lead_Count"], r["Qualified_Lead_Count"]
                )
                for r in leads
            ])

            # 6. fact_conversions
            conversions = read_csv(RAW_DIR / "conversions.csv")
            cur.executemany("""
                INSERT INTO fact_conversions (
                    conversion_record_id, activity_id, campaign_id, channel_id,
                    conversion_date, conversion_count, revenue,
                    average_conversion_value
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    r["Conversion_Record_ID"], r["Activity_ID"], r["Campaign_ID"],
                    r["Channel_ID"], r["Conversion_Date"], r["Conversion_Count"],
                    r["Revenue"], r["Average_Conversion_Value"]
                )
                for r in conversions
            ])

            # 7. fact_targets
            targets = read_csv(RAW_DIR / "targets.csv")
            cur.executemany("""
                INSERT INTO fact_targets (
                    target_id, campaign_id, period_start, period_end,
                    budget_target, impression_target, click_target,
                    lead_target, conversion_target, revenue_target
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    r["Target_ID"], r["Campaign_ID"], r["Period_Start"], r["Period_End"],
                    r["Budget_Target"], r["Impression_Target"], r["Click_Target"],
                    r["Lead_Target"], r["Conversion_Target"], r["Revenue_Target"]
                )
                for r in targets
            ])

            # 8. fact_tasks
            tasks = read_csv(RAW_DIR / "tasks.csv")
            cur.executemany("""
                INSERT INTO fact_tasks (
                    task_id, campaign_id, task_name, task_category,
                    assigned_role, priority, due_date, completion_date, status
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    r["Task_ID"], r["Campaign_ID"], r["Task_Name"], r["Task_Category"],
                    r["Assigned_Role"], r["Priority"], r["Due_Date"],
                    to_none(r["Completion_Date"]), r["Status"]
                )
                for r in tasks
            ])

            # 9. fact_attribution_conversions
            attrib_conversions = read_csv(RAW_DIR / "attribution_conversions.csv")
            cur.executemany("""
                INSERT INTO fact_attribution_conversions (
                    conversion_id, customer_id, campaign_id,
                    conversion_date, conversion_value
                )
                VALUES (%s,%s,%s,%s,%s)
            """, [
                (
                    r["Conversion_ID"], r["Customer_ID"], r["Campaign_ID"],
                    r["Conversion_Date"], r["Conversion_Value"]
                )
                for r in attrib_conversions
            ])

            # 10. fact_touchpoints
            touchpoints = read_csv(RAW_DIR / "touchpoints.csv")
            cur.executemany("""
                INSERT INTO fact_touchpoints (
                    touchpoint_id, conversion_id, customer_id, campaign_id,
                    touchpoint_date, touchpoint_order, channel_id, channel_name
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, [
                (
                    r["Touchpoint_ID"], r["Conversion_ID"], r["Customer_ID"],
                    r["Campaign_ID"], r["Touchpoint_Date"], r["Touchpoint_Order"],
                    r["Channel_ID"], r["Channel_Name"]
                )
                for r in touchpoints
            ])

        conn.commit()

        # Verification counts
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 'dim_campaign', COUNT(*) FROM dim_campaign
                UNION ALL SELECT 'dim_channel', COUNT(*) FROM dim_channel
                UNION ALL SELECT 'dim_date', COUNT(*) FROM dim_date
                UNION ALL SELECT 'fact_campaign_activity', COUNT(*) FROM fact_campaign_activity
                UNION ALL SELECT 'fact_leads', COUNT(*) FROM fact_leads
                UNION ALL SELECT 'fact_conversions', COUNT(*) FROM fact_conversions
                UNION ALL SELECT 'fact_targets', COUNT(*) FROM fact_targets
                UNION ALL SELECT 'fact_tasks', COUNT(*) FROM fact_tasks
                UNION ALL SELECT 'fact_attribution_conversions', COUNT(*) FROM fact_attribution_conversions
                UNION ALL SELECT 'fact_touchpoints', COUNT(*) FROM fact_touchpoints
                ORDER BY 1;
            """)
            rows = cur.fetchall()

        print("\nPOSTGRESQL LOAD COMPLETE")
        print("=" * 52)
        for table_name, count in rows:
            print(f"{table_name:<32} {count}")
        print("=" * 52)
        print("Database:", DB_NAME)
        print("Status: PASS")

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
