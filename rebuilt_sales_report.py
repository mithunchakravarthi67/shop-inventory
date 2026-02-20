# rebuild_sales_report.py
import os
import pandas as pd

static = "static"
csv_monthly = os.path.join(static, "sales_report.csv")
csv_daily = os.path.join(static, "sales_report_daily.csv")
out_xlsx = os.path.join(static, "sales_report.xlsx")

sheets_written = []

with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
    if os.path.exists(csv_monthly):
        try:
            dfm = pd.read_csv(csv_monthly)
            dfm.to_excel(writer, sheet_name="Monthly Summary", index=False)
            sheets_written.append("Monthly Summary")
        except Exception as e:
            print("Failed to write Monthly Summary:", e)
    else:
        print("Missing:", csv_monthly)

    if os.path.exists(csv_daily):
        try:
            dfd = pd.read_csv(csv_daily)
            # If daily CSV contains product-level rows, write as Daily Sales (Product Level)
            # If it contains daily summary, write as Daily Summary
            # Heuristic: if columns include 'Product' -> product-level
            cols = [c.lower() for c in dfd.columns]
            if "product" in cols:
                dfd.to_excel(writer, sheet_name="Daily Sales (Product Level)", index=False)
                sheets_written.append("Daily Sales (Product Level)")
            else:
                dfd.to_excel(writer, sheet_name="Daily Summary", index=False)
                sheets_written.append("Daily Summary")
        except Exception as e:
            print("Failed to write Daily sheet:", e)
    else:
        print("Missing:", csv_daily)

print("Wrote XLSX:", out_xlsx, "Sheets:", sheets_written)