# shop_app.py
"""
Complete single-file Flask POS app that:
- Serves the full dashboard UI in the browser.
- Opens the laptop browser automatically when started.
- Binds to 0.0.0.0 so other devices on the same LAN (phone on same Wi‑Fi) can reach it.
- If pyngrok is installed and NGROK_AUTHTOKEN is set, attempts to start an ngrok tunnel
  and saves the public HTTPS URL into settings['chrome_link'] automatically.
- Includes a Settings page where you can copy the Chrome/Mobile link or start ngrok from the UI.
Requirements:
- Python 3.8+
- Flask
- Optional: pandas, pdfkit, pyngrok for extra features
Run:
    python shop_app.py
Then:
- The laptop browser will open automatically to the app.
- To access from phone on same Wi‑Fi, open the local network URL printed in the console.
- To get a public HTTPS URL, install ngrok, set NGROK_AUTHTOKEN, or run `ngrok http 5000` in another terminal.
"""

import os
import json
import socket
import threading
import time
from datetime import datetime, date
from functools import wraps
from flask import (
    Flask, render_template_string, request, redirect, url_for,
    send_file, session, flash, get_flashed_messages, jsonify
)
from werkzeug.utils import secure_filename

# Optional libs
try:
    import pandas as pd
except Exception:
    pd = None

try:
    import pdfkit
except Exception:
    pdfkit = None

# Optional pyngrok
try:
    from pyngrok import ngrok, conf as ngrok_conf
    PYNGROK_AVAILABLE = True
except Exception:
    PYNGROK_AVAILABLE = False

# ---------------- Config ----------------
app = Flask(__name__)
app.secret_key = os.environ.get("APP_SECRET", "replace_this_with_a_random_secret_key")
DATA_FILE = "products.json"
SALES_FILE = "sales.json"
USERS_FILE = "users.json"
SETTINGS_FILE = "settings.json"
UPLOAD_FOLDER = "static"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

DEFAULT_USERS = {
    "admin": {"password": "adminpass", "role": "admin"},
    "staff": {"password": "staffpass", "role": "staff"}
}

LOW_STOCK_THRESHOLD = 15

# ---------------- Helpers ----------------
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def load_products():
    return load_json(DATA_FILE, {})

def save_products(products):
    save_json(DATA_FILE, products)

def load_sales():
    return load_json(SALES_FILE, [])

def save_sales(sales):
    save_json(SALES_FILE, sales)

def load_users():
    users = load_json(USERS_FILE, {})
    if not users:
        save_json(USERS_FILE, DEFAULT_USERS)
        return DEFAULT_USERS.copy()
    return users

def save_users(users):
    save_json(USERS_FILE, users)

def detect_local_ip():
    """Return a local network IP address that other devices on the same LAN can reach."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"

def load_settings():
    defaults = {
        "shop_name": "Shree Basaveshwara stores",
        "logo": "",
        "theme_accent": "#0ea5a4",
        "chrome_link": ""  # will be filled automatically at startup or by user
    }
    s = load_json(SETTINGS_FILE, {})
    for k, v in defaults.items():
        if k not in s:
            s[k] = v
    save_json(SETTINGS_FILE, s)
    return s

def save_settings(s):
    save_json(SETTINGS_FILE, s)

def _to_float(x):
    try:
        return float(x)
    except Exception:
        try:
            return float(str(x).replace(",", "").strip())
        except Exception:
            return 0.0

def _to_int(x):
    try:
        return int(x)
    except Exception:
        try:
            return int(float(str(x).replace(",", "").strip()))
        except Exception:
            return 0

def total_stock_value(products):
    total = 0.0
    for info in products.values():
        s = _to_float(info.get("sprice", 0))
        q = _to_int(info.get("qty", 0))
        total += s * q
    return round(total, 2)

def total_investment_value(products):
    total = 0.0
    for info in products.values():
        b = _to_float(info.get("bprice", 0))
        q = _to_int(info.get("qty", 0))
        total += b * q
    return round(total, 2)

def total_products_count(products):
    return len(products)

def total_sold_today(sales):
    today = date.today().isoformat()
    return sum(_to_int(s.get("qty", 0)) for s in sales if s.get("date") == today)

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)
    return decorated

def role_required(roles):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if "user" not in session:
                return redirect(url_for("login", next=request.path))
            users = load_users()
            user = session.get("user")
            role = users.get(user, {}).get("role")
            if role not in roles:
                flash("You do not have permission to perform this action.")
                return redirect(url_for("home"))
            return f(*args, **kwargs)
        return decorated
    return decorator

# ---------------- Reporting helpers ----------------
def compute_daily_totals(sales_list=None, target_date=None):
    if sales_list is None:
        sales_list = load_sales()
    if target_date is None:
        target_date = date.today().isoformat()
    total_sales = 0.0
    total_profit = 0.0
    for s in sales_list:
        if s.get("date") == target_date:
            total_sales += _to_float(s.get("total", 0))
            total_profit += _to_float(s.get("profit", 0))
    return round(total_sales, 2), round(total_profit, 2)

def compute_monthly_totals(sales_list=None):
    if sales_list is None:
        sales_list = load_sales()
    months = {}
    for s in sales_list:
        d = s.get("date")
        if not d:
            ts = s.get("timestamp", "")
            if ts and len(ts) >= 10:
                d = ts[:10]
        if not d:
            continue
        month_key = d[:7]
        months.setdefault(month_key, {"sales": 0.0, "profit": 0.0})
        months[month_key]["sales"] += _to_float(s.get("total", 0))
        months[month_key]["profit"] += _to_float(s.get("profit", 0))
    for k in months:
        months[k]["sales"] = round(months[k]["sales"], 2)
        months[k]["profit"] = round(months[k]["profit"], 2)
    return dict(sorted(months.items()))

def compute_monthly_top_items(sales_list=None):
    if sales_list is None:
        sales_list = load_sales()
    months = {}
    for s in sales_list:
        d = s.get("date") or (s.get("timestamp", "")[:10] if s.get("timestamp") else None)
        if not d:
            continue
        month_key = d[:7]
        months.setdefault(month_key, {})
        prod = s.get("product")
        qty = _to_int(s.get("qty", 0))
        months[month_key][prod] = months[month_key].get(prod, 0) + qty
    result = {}
    for m, prod_map in months.items():
        if not prod_map:
            continue
        top_prod = max(prod_map.items(), key=lambda x: x[1])
        result[m] = {"top_product": top_prod[0], "qty": top_prod[1]}
    return dict(sorted(result.items()))

def compute_daily_details(sales_list=None):
    if sales_list is None:
        sales_list = load_sales()
    daily_rows = []
    daily_totals = {}
    for s in sorted(sales_list, key=lambda x: x.get("timestamp", "")):
        ts = s.get("timestamp") or ""
        d = s.get("date") or (ts[:10] if ts else "")
        product = s.get("product", "")
        qty = _to_int(s.get("qty", 0))
        total = _to_float(s.get("total", 0))
        profit = _to_float(s.get("profit", 0))
        daily_rows.append({
            "Date": d,
            "Timestamp": ts,
            "Product": product,
            "Qty": qty,
            "Total": round(total, 2),
            "Profit": round(profit, 2)
        })
        if d not in daily_totals:
            daily_totals[d] = {"sales": 0.0, "profit": 0.0, "products": {}}
        daily_totals[d]["sales"] += total
        daily_totals[d]["profit"] += profit
        daily_totals[d]["products"][product] = daily_totals[d]["products"].get(product, 0) + qty
    for d in daily_totals:
        daily_totals[d]["sales"] = round(daily_totals[d]["sales"], 2)
        daily_totals[d]["profit"] = round(daily_totals[d]["profit"], 2)
    return daily_rows, dict(sorted(daily_totals.items()))

def _save_sales_report_to_static(monthly_totals, monthly_top, daily_totals, daily_rows, path_base=None):
    if path_base is None:
        path_base = os.path.join(UPLOAD_FOLDER, "sales_report")
    xlsx_path = path_base + ".xlsx"
    csv_path = path_base + ".csv"
    csv_daily_path = path_base + "_daily.csv"

    rows_monthly = []
    for m, vals in monthly_totals.items():
        top = monthly_top.get(m, {})
        rows_monthly.append({
            "Month": m,
            "Total Sales": vals.get("sales", 0.0),
            "Total Profit": vals.get("profit", 0.0),
            "Top Product": top.get("top_product", ""),
            "Top Qty": top.get("qty", 0)
        })

    rows_daily_products = []
    for d, vals in daily_totals.items():
        for p, q in sorted(vals["products"].items()):
            total_for_prod = 0.0
            profit_for_prod = 0.0
            for r in daily_rows:
                if r["Date"] == d and r["Product"] == p:
                    total_for_prod += _to_float(r.get("Total", 0))
                    profit_for_prod += _to_float(r.get("Profit", 0))
            rows_daily_products.append({
                "Date": d,
                "Product": p,
                "Qty": q,
                "Total Sales": round(total_for_prod, 2),
                "Total Profit": round(profit_for_prod, 2)
            })

    try:
        if pd is None:
            raise ImportError("pandas not installed")
        with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
            if rows_monthly:
                pd.DataFrame(rows_monthly).to_excel(writer, sheet_name="Monthly Summary", index=False)
            if rows_daily_products:
                pd.DataFrame(rows_daily_products).to_excel(writer, sheet_name="Daily Sales (Product Level)", index=False)
            if daily_rows:
                pd.DataFrame(daily_rows, columns=["Date","Timestamp","Product","Qty","Total","Profit"]).to_excel(writer, sheet_name="Raw Sales Rows", index=False)
        pd.DataFrame(rows_daily_products).to_csv(csv_daily_path, index=False)
        pd.DataFrame(rows_monthly).to_csv(csv_path, index=False)
        return xlsx_path, csv_path
    except Exception:
        try:
            with open(csv_daily_path, "w", encoding="utf-8") as f:
                headers = ["Date", "Product", "Qty", "Total Sales", "Total Profit"]
                f.write(",".join(headers) + "\n")
                for r in rows_daily_products:
                    line = ",".join('"' + str(r.get(h, "")) + '"' for h in headers)
                    f.write(line + "\n")
            with open(csv_path, "w", encoding="utf-8") as f:
                headers = ["Month", "Total Sales", "Total Profit", "Top Product", "Top Qty"]
                f.write(",".join(headers) + "\n")
                for r in rows_monthly:
                    line = ",".join('"' + str(r.get(h, "")) + '"' for h in headers)
                    f.write(line + "\n")
            return None, csv_daily_path
        except Exception:
            return None, None

def export_full_inventory_and_reports(path=None):
    sales = load_sales()
    prods = load_products()
    monthly_top = compute_monthly_top_items(sales)
    monthly = compute_monthly_totals(sales)
    daily_rows, daily_totals = compute_daily_details(sales)

    rows = []
    total_investment_sum = 0.0
    for name, info in prods.items():
        initial_qty = _to_int(info.get("initial_qty", info.get("qty", 0)))
        bprice = _to_float(info.get("bprice", 0))
        sprice = _to_float(info.get("sprice", 0))
        current_qty = _to_int(info.get("qty", 0))
        added = info.get("added", "")
        investment = round(bprice * initial_qty, 2)
        total_investment_sum += investment
        rows.append({
            "Product Name": name,
            "Category": info.get("category", ""),
            "Initial Qty": initial_qty,
            "Current Qty": current_qty,
            "B-price": bprice,
            "S-price": sprice,
            "Total Investment": investment,
            "Added": added
        })

    if path is None:
        path = os.path.join(UPLOAD_FOLDER, "full_inventory_report.xlsx")

    rows_sales_report = []
    for m, vals in monthly.items():
        top = monthly_top.get(m, {})
        rows_sales_report.append({
            "Month": m,
            "Total Sales": vals.get("sales", 0.0),
            "Total Profit": vals.get("profit", 0.0),
            "Top Product": top.get("top_product", ""),
            "Top Qty": top.get("qty", 0)
        })

    try:
        if pd is None:
            raise ImportError("pandas not installed")
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            pd.DataFrame(rows).to_excel(writer, sheet_name="Products", index=False)
            if rows_sales_report:
                pd.DataFrame(rows_sales_report).to_excel(writer, sheet_name="Monthly Summary", index=False)
            daily_summary_rows = []
            for d, vals in daily_totals.items():
                products_sold = "; ".join(f"{p}:{q}" for p, q in sorted(vals["products"].items()))
                daily_summary_rows.append({
                    "Date": d,
                    "Total Sales": vals.get("sales", 0.0),
                    "Total Profit": vals.get("profit", 0.0),
                    "Products Sold": products_sold
                })
            if daily_summary_rows:
                pd.DataFrame(daily_summary_rows).to_excel(writer, sheet_name="Daily Summary", index=False)
            daily_product_rows = []
            for d, vals in daily_totals.items():
                for p, q in sorted(vals["products"].items()):
                    total_for_prod = 0.0
                    profit_for_prod = 0.0
                    for r in daily_rows:
                        if r["Date"] == d and r["Product"] == p:
                            total_for_prod += _to_float(r.get("Total", 0))
                            profit_for_prod += _to_float(r.get("Profit", 0))
                    daily_product_rows.append({
                        "Date": d,
                        "Product": p,
                        "Qty": q,
                        "Total Sales": round(total_for_prod, 2),
                        "Total Profit": round(profit_for_prod, 2)
                    })
            if daily_product_rows:
                pd.DataFrame(daily_product_rows).to_excel(writer, sheet_name="Daily Sales (Product Level)", index=False)
            if daily_rows:
                pd.DataFrame(daily_rows, columns=["Date","Timestamp","Product","Qty","Total","Profit"]).to_excel(writer, sheet_name="Raw Sales Rows", index=False)
            pd.DataFrame([{"Metric": "Total Investment", "Value": round(total_investment_sum, 2)}]).to_excel(writer, sheet_name="Summary", index=False)

        _save_sales_report_to_static(monthly, monthly_top, daily_totals, daily_rows)
        return path
    except Exception:
        _save_sales_report_to_static(monthly, monthly_top, daily_totals, daily_rows)
        return None

def update_reports():
    sales = load_sales()
    try:
        export_full_inventory_and_reports()
    except Exception:
        pass
    return {"daily": compute_daily_totals(sales), "monthly": compute_monthly_totals(sales)}

# ---------------- Data operations ----------------
def log_sale(entry):
    sales = load_sales()
    sales.append(entry)
    save_sales(sales)
    try:
        update_reports()
    except Exception:
        pass

def clear_dashboard_data():
    save_sales([])
    try:
        update_reports()
    except Exception:
        pass

# Load data into memory
products = load_products()
users = load_users()
settings = load_settings()

try:
    update_reports()
except Exception:
    pass

# ---------------- Templates ----------------
TEMPLATE = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>{{ settings.shop_name }}</title>
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <style>
    :root{
      --primary-1: {{ settings.theme_accent }};
      --primary-2: #3b82f6;
      --accent: #f97316;
      --bg: linear-gradient(180deg, #f7fbff 0%, #f0f7fb 100%);
      --card: #ffffff;
      --muted: #6b7280;
      --text: #0f172a;
    }
    *{box-sizing:border-box}
    body{font-family:Inter, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial; background:var(--bg); margin:0; padding:20px; color:var(--text)}
    header{display:flex;justify-content:space-between;align-items:center;margin-bottom:18px}
    .brand{display:flex;align-items:center;gap:12px}
    .brand h1{margin:0;padding:8px 12px;background:linear-gradient(90deg,var(--primary-1),var(--primary-2));color:#fff;border-radius:10px;box-shadow:0 6px 18px rgba(59,130,246,0.12);font-size:18px}
    .logo{width:64px;height:64px;border-radius:10px;overflow:hidden;display:flex;align-items:center;justify-content:center;background:#fff;border:1px solid rgba(0,0,0,0.04)}
    .logo img{max-width:100%;max-height:100%;display:block}
    .top-actions{display:flex;gap:10px;align-items:center}
    .settings-btn{background:transparent;border:none;cursor:pointer;padding:8px;border-radius:8px;color:var(--primary-2);font-weight:700}
    .card{background:var(--card);padding:14px;border-radius:12px;box-shadow:0 8px 30px rgba(15,23,42,0.06);margin-bottom:14px}
    .inline{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
    input[type="text"],input[type="number"],select,textarea{padding:10px;border-radius:8px;border:1px solid #e6eef8;min-width:120px;background:#fbfdff}
    button{background:linear-gradient(90deg,var(--primary-2),var(--primary-1));color:white;border:none;padding:10px 14px;border-radius:10px;cursor:pointer;box-shadow:0 6px 18px rgba(14,165,164,0.08)}
    button.ghost{background:transparent;color:var(--primary-2);border:1px solid rgba(59,130,246,0.12);padding:8px 12px}
    .muted{color:var(--muted);font-size:13px}
    table{width:100%;border-collapse:collapse;margin-top:10px}
    th,td{padding:10px;border-bottom:1px solid #f1f5f9;text-align:left;vertical-align:middle}
    th{background:linear-gradient(90deg,#f8fbff,#ffffff);color:var(--muted);font-weight:700}
    .preview{max-width:120px;max-height:90px;border-radius:6px;display:block;margin-top:6px}
    .blue-box{background:linear-gradient(90deg,#e6f0ff,#f0f9ff);border-radius:10px;padding:12px;cursor:pointer;border:1px solid #dbeafe}
    .box-body{display:none;margin-top:10px}
    .box-body.visible{display:block}
    .alert{background:#fff4f4;border:1px solid #f8d7da;color:#842029;padding:10px;border-radius:8px;margin-bottom:12px}
    .flash{background:#fffbe6;border:1px solid #ffecb5;padding:10px;border-radius:8px;margin-bottom:10px}
    .danger-btn{background:#ef4444;color:#fff;border:none;padding:8px 12px;border-radius:8px;cursor:pointer}
    .preview-card { display:flex; gap:16px; align-items:center; padding:12px; background:linear-gradient(90deg,#ffffff,#fbfdff); border-radius:10px; margin-top:10px; box-shadow:0 6px 18px rgba(2,6,23,0.04) }
    .preview-card img { max-width:160px; border-radius:8px; }
    footer { margin-top:18px; color:var(--muted); font-size:13px; text-align:center; }
    .settings-link { display:inline-flex; gap:8px; align-items:center; padding:8px 10px; border-radius:8px; background:rgba(59,130,246,0.06); color:var(--primary-2); text-decoration:none; }
    @media (max-width:720px){
      header { flex-direction:column; gap:12px; align-items:flex-start; }
    }
  </style>

  <script>
    function toggleBox(id){const e=document.getElementById(id); if(e) e.classList.toggle('visible')}
    function confirmClear(){ if(!confirm('Clear all dashboard data (sales history and reports)? This cannot be undone.')) return false; return true; }

    function recalcCartTotals(){
      const rows = document.querySelectorAll('.cart-table tbody tr');
      let grand = 0;
      rows.forEach(function(r){
        const priceCell = r.querySelector('td:nth-child(3)');
        const qtyCell = r.querySelector('td:nth-child(4)');
        const discCell = r.querySelector('td:nth-child(5)');
        if(!priceCell || !qtyCell) return;
        const price = parseFloat(priceCell.textContent.replace('₹','').trim()) || 0;
        const qty = parseFloat(qtyCell.textContent.trim()) || 0;
        const disc = parseFloat(discCell.textContent.trim()) || 0;
        const line = (price * qty) - (price * qty * disc / 100);
        grand += line;
      });
      const globalInput = document.getElementById('global_discount_input');
      const globalDisc = globalInput ? (parseFloat(globalInput.value) || 0) : 0;
      const grandAfter = grand - (grand * globalDisc / 100);
      const grandBeforeEl = document.getElementById('grand_before');
      const grandAfterEl = document.getElementById('grand_after');
      if(grandBeforeEl) grandBeforeEl.textContent = '₹' + grand.toFixed(2);
      if(grandAfterEl) grandAfterEl.textContent = '₹' + grandAfter.toFixed(2);
    }

    document.addEventListener('DOMContentLoaded', function(){
      recalcCartTotals();
      const g = document.getElementById('global_discount_input');
      if(g){
        g.addEventListener('input', function(){ recalcCartTotals(); });
      }
    });
  </script>
</head>
<body>
  <header>
    <div class="brand">
      <div class="logo">
        {% if settings.logo %}
          <img src="{{ url_for('static', filename=settings.logo) }}" alt="logo">
        {% else %}
          <div style="font-weight:700;color:var(--primary-2);padding:6px">SB</div>
        {% endif %}
      </div>
      <h1>{{ settings.shop_name }}</h1>
    </div>

    <div class="top-actions">
      {% if session.get('user') %}
        <div style="display:inline-flex; align-items:center; gap:10px;">
          <span style="font-weight:700; color:#0f172a;">{{ session.get('user') }}</span>
          <form method="POST" action="/logout" style="display:inline;">
            <button class="ghost" type="submit">Logout</button>
          </form>
        </div>
      {% else %}
        <a href="/login"><button class="ghost">Login</button></a>
        <a href="/register"><button class="ghost">Register</button></a>
      {% endif %}
      <a href="{{ url_for('settings') }}" class="settings-link" title="Settings">⚙️ Settings</a>
    </div>
  </header>

  {% for msg in get_flashed_messages() %}
    <div class="flash">{{ msg }}</div>
  {% endfor %}

  {% if low_stock %}
    <div class="alert">
      <div><strong>Low stock alert:</strong> {{ low_stock_count }} product(s) below {{ low_threshold }} units.</div>
      <div class="muted">Low items: {{ low_stock|join(', ') }}</div>
    </div>
  {% endif %}

  <!-- Dashboard -->
  <div class="blue-box" onclick="toggleBox('dashboardBody')">
    <div style="font-weight:700">Dashboard</div>
  </div>
  <div id="dashboardBody" class="box-body card">
    <div style="display:flex;gap:18px;flex-wrap:wrap;align-items:center">
      <div>
        <div class="muted" style="font-size:13px">Products</div>
        <div style="font-weight:800;font-size:18px"> {{ total_products }} </div>
      </div>

      <div>
        <div class="muted" style="font-size:13px">Total Stock Value (S‑price)</div>
        <div style="font-weight:800;font-size:18px">₹{{ total_value }}</div>
      </div>

      <div>
        <div class="muted" style="font-size:13px">Total Investment (B‑price)</div>
        <div style="font-weight:800;font-size:18px">₹{{ total_investment }}</div>
      </div>

      <div>
        <div class="muted" style="font-size:13px">Sold Today</div>
        <div style="font-weight:800;font-size:18px"> {{ sold_today }} </div>
      </div>
    </div>

    <h4 style="margin-top:12px">Recent Sales</h4>
    {% if recent_sales %}
      <table>
        <thead><tr><th>Product</th><th>Qty</th><th>Amount</th><th>Profit</th><th>Date/Time</th></tr></thead>
        <tbody>
          {% for s in recent_sales %}
            <tr>
              <td>{{ s.product }}</td>
              <td>{{ s.qty }}</td>
              <td>₹{{ '%.2f'|format(s.total) }}</td>
              <td>₹{{ '%.2f'|format(s.get('profit',0)) }}</td>
              <td>{{ s.get('timestamp') or s.get('date') }}</td>
            </tr>
          {% endfor %}
        </tbody>
      </table>
    {% else %}
      <div class="muted">No sales yet.</div>
    {% endif %}

    <div style="margin-top:12px;display:flex;gap:12px;align-items:center">
      <div style="padding:10px;border-radius:8px;background:linear-gradient(90deg,#fff,#fbfdff)">
        <div class="muted">Today's Sales</div>
        <div style="font-weight:800;font-size:18px">₹{{ daily_sales_total }}</div>
      </div>
      <div style="padding:10px;border-radius:8px;background:linear-gradient(90deg,#fff,#fbfdff)">
        <div class="muted">Today's Profit</div>
        <div style="font-weight:800;font-size:18px">₹{{ daily_profit_total }}</div>
      </div>
    </div>

    <div style="margin-top:14px">
      <h4>Monthly Totals</h4>
      {% if monthly_profits %}
        <table>
          <thead><tr><th>Month</th><th>Total Sales (₹)</th><th>Total Profit (₹)</th></tr></thead>
          <tbody>
            {% for month, vals in monthly_profits.items() %}
              <tr>
                <td>{{ month }}</td>
                <td>{{ vals.sales }}</td>
                <td>{{ vals.profit }}</td>
              </tr>
            {% endfor %}
          </tbody>
        </table>

        <div style="margin-top:8px;display:flex;gap:12px;align-items:center">
          <div class="muted">Full report file: <strong>static/full_inventory_report.xlsx</strong> (or CSV fallback)</div>

          <form method="POST" action="/update_monthly" style="margin:0;">
            <button type="submit" style="background:linear-gradient(90deg,#06b6d4,#0ea5a4);color:#fff;border:none;padding:8px 12px;border-radius:10px;cursor:pointer;display:inline-flex;align-items:center;gap:8px">
              Update Full Report
            </button>
          </form>

          <form method="GET" action="/export_full" style="margin:0;">
            <button type="submit" style="background:linear-gradient(90deg,#3b82f6,#06b6d4);color:#fff;border:none;padding:8px 12px;border-radius:10px;cursor:pointer;display:inline-flex;align-items:center;gap:8px">
              Download Full Report
            </button>
          </form>

          <form method="POST" action="/clear_dashboard" style="margin:0;" onsubmit="return confirmClear();">
            <button type="submit" class="danger-btn">Clear Dashboard Data</button>
          </form>
        </div>

      {% else %}
        <div class="muted">No monthly data yet.</div>
      {% endif %}
    </div>
  </div>

  <!-- Add Product -->
  <div class="card" style="margin-top:12px">
    <h3 style="margin-top:0">Add Product</h3>
    <form method="POST" action="/add" enctype="multipart/form-data" class="inline">
      <input type="text" name="name" placeholder="Product name" required>
      <input type="number" step="0.01" name="bprice" placeholder="B-price (buy price)" required>
      <input type="number" step="0.01" name="sprice" placeholder="S-price (selling price)" required>
      <input type="number" name="qty" placeholder="Initial Qty" required min="0">
      <input type="text" name="category" placeholder="Category">
      <div class="file-row">
        <input type="file" name="image" id="add_image_input">
        <img id="add_image_preview" class="preview" style="display:none" alt="Preview">
      </div>
      <button type="submit">Add</button>
    </form>
    <p class="muted">Order: Name → B-price → S-price. Profit = (S-price - B-price) × qty sold.</p>
  </div>

  <!-- Quick Bill with preview and cart -->
  <div class="card">
    <h3 style="margin-top:0">Quick Bill</h3>

    <!-- Search & preview product -->
    <form method="POST" action="/cart_preview" class="inline" style="align-items:center;">
      <input type="text" name="name" placeholder="Type product name and press Search" value="{{ preview_product or '' }}">
      <button type="submit">Search</button>
      <button type="submit" formaction="/search" formmethod="post" class="ghost">Legacy Search</button>
    </form>

    {% if preview_product %}
      <div class="preview-card">
        <div style="flex:1">
          {% if preview_image %}
            <img src="{{ url_for('static', filename=preview_image) }}" alt="Preview">
          {% else %}
            <div style="width:160px;height:100px;background:#f3f4f6;border-radius:8px;display:flex;align-items:center;justify-content:center;color:#9ca3af">No image</div>
          {% endif %}
        </div>
        <div style="flex:2">
          <div style="font-weight:800;font-size:18px;text-transform:capitalize">{{ preview_product }}</div>
          <div class="small-muted">Available: {{ preview_available }}</div>
          <form method="POST" action="/cart_add" style="margin-top:10px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
            <input type="hidden" name="name" value="{{ preview_product }}">
            <div>
              <div class="small-muted">Price</div>
              <input type="number" step="0.01" name="price" value="{{ preview_price }}">
            </div>
            <div>
              <div class="small-muted">Qty</div>
              <input type="number" name="qty" value="1" min="1">
            </div>
            <div>
              <div class="small-muted">Discount %</div>
              <input type="number" step="0.01" name="discount" value="0">
            </div>
            <div>
              <button type="submit">Add to Bill</button>
            </div>
          </form>
        </div>
      </div>
    {% endif %}

    <p class="muted" style="margin-top:10px">You can add multiple products to the bill. After adding, set a global discount (optional) and checkout.</p>

    <!-- Cart display -->
    <h4 style="margin-top:12px">Current Bill</h4>
    {% set cart = session.get('cart', []) %}
    {% if cart %}
      <table class="cart-table">
        <thead><tr><th>#</th><th>Product</th><th>Price</th><th>Qty</th><th>Discount %</th><th>Line Total</th><th>Action</th></tr></thead>
        <tbody>
          {% set grand = 0 %}
          {% for item in cart %}
            {% set line = (item.price * item.qty) - (item.price * item.qty * (item.discount|float) / 100) %}
            <tr>
              <td>{{ loop.index }}</td>
              <td style="text-transform:capitalize">{{ item.product }}</td>
              <td>₹{{ '%.2f'|format(item.price) }}</td>
              <td>{{ item.qty }}</td>
              <td>{{ item.discount }}</td>
              <td>₹{{ '%.2f'|format(line) }}</td>
              <td>
                <form method="POST" action="/cart_remove" style="display:inline;">
                  <input type="hidden" name="index" value="{{ loop.index0 }}">
                  <button type="submit" class="ghost">Remove</button>
                </form>
              </td>
            </tr>
            {% set grand = grand + line %}
          {% endfor %}
        </tbody>
        <tfoot>
          <tr>
            <td colspan="6" style="text-align:right">
              <form method="POST" action="/cart_set_discount" style="display:inline-flex;gap:10px;align-items:center;">
                <div class="small-muted">Global Discount %</div>
                <input id="global_discount_input" type="number" step="0.01" name="global_discount" value="{{ session.get('global_discount', 0) }}">
                <button type="submit" class="ghost">Apply</button>
              </form>
            </td>
            <td></td>
          </tr>
          {% set global_disc = session.get('global_discount', 0) %}
          {% set grand_after = grand - (grand * (global_disc|float) / 100) %}
          <tr>
            <td colspan="5" style="text-align:right" class="small-muted">Subtotal (before global discount)</td>
            <td id="grand_before">₹{{ '%.2f'|format(grand) }}</td>
            <td></td>
          </tr>
          <tr>
            <td colspan="5" style="text-align:right" class="small-muted">Grand Total (after {{ global_disc }}% discount)</td>
            <td id="grand_after">₹{{ '%.2f'|format(grand_after) }}</td>
            <td></td>
          </tr>
        </tfoot>
      </table>

      <div style="margin-top:12px;display:flex;gap:10px;flex-wrap:wrap;">
        <form method="POST" action="/cart_checkout" style="margin:0;">
          <input type="hidden" name="action" value="print_save">
          <button type="submit">🧾 Print & Save Bill</button>
        </form>

        <form method="POST" action="/cart_checkout" style="margin:0;">
          <input type="hidden" name="action" value="sale_save">
          <button type="submit" class="ghost">💾 Sale & Save Bill</button>
        </form>

        <!-- NEW: Sale only (no receipt, no PDF) -->
        <form method="POST" action="/cart_checkout" style="margin:0;">
          <input type="hidden" name="action" value="sale">
          <button type="submit" class="ghost" style="background:linear-gradient(90deg,#10b981,#059669);color:#fff">✅ Sale</button>
        </form>

        <form method="POST" action="/cart_clear" style="margin:0;">
          <button type="submit" class="ghost">Clear Bill</button>
        </form>
      </div>
    {% else %}
      <div class="muted">No items in the bill. Add products above.</div>
    {% endif %}
  </div>

  <!-- All Products -->
  <div class="blue-box" onclick="toggleBox('productsBody')">
    <div style="font-weight:700">All Products</div>
  </div>
  <div id="productsBody" class="box-body card">
    <table>
      <thead>
        <tr>
          <th>Product</th>
          <th>S-price (₹)</th>
          <th>B-price (₹)</th>
          <th>Qty</th>
          <th>Sealed/Sold</th>
          <th>Category</th>
          <th>Image</th>
          <th>Update</th>
          <th>Delete</th>
        </tr>
      </thead>
      <tbody>
        {% for name, info in table.items() %}
        <tr>
          <form method="POST" action="/update" enctype="multipart/form-data">
            <td>
              <input type="hidden" name="original_name" value="{{ name }}">
              <input name="name" value="{{ name }}">
            </td>

            <td>
              <div class="cell-label">
                <div class="cell-title">S-price (₹)</div>
                <input name="sprice" type="number" step="0.01" value="{{ info.sprice }}">
              </div>
            </td>

            <td>
              <div class="cell-label">
                <div class="cell-title">B-price (₹)</div>
                <input name="bprice" type="number" step="0.01" value="{{ info.bprice }}">
              </div>
            </td>

            <td>
              <div class="cell-label">
                <div class="cell-title">Qty</div>
                <input name="qty" type="number" value="{{ info.qty }}" min="0">
              </div>
            </td>

            <td style="text-align:center">{{ info.sold }}</td>
            <td><input name="category" value="{{ info.category }}"></td>
            <td>
              {% set preview_id = "preview_" + loop.index|string %}
              {% if info.image %}
                <img id="{{ preview_id }}" src="{{ url_for('static', filename=info.image) }}" class="preview" alt="Preview">
              {% else %}
                <img id="{{ preview_id }}" src="" class="preview" style="display:none" alt="Preview">
              {% endif %}
              <input type="file" name="image" class="img-input" data-preview="{{ preview_id }}">
            </td>
            <td><button type="submit">Save</button></td>
          </form>
          <td>
            <form method="POST" action="/delete">
              <input type="hidden" name="delete" value="{{ name }}">
              <button type="submit" onclick="return confirm('Delete {{ name }}?')">Delete</button>
            </form>
          </td>
        </tr>
        {% endfor %}
      </tbody>
    </table>

    <div style="display:flex;gap:18px;margin-top:12px;align-items:center">
      <div>
        <div class="muted" style="font-size:13px">Total Stock Value (S‑price)</div>
        <div style="font-weight:800;font-size:18px">₹{{ total_value }}</div>
      </div>
      <div>
        <div class="muted" style="font-size:13px">Total Investment (B‑price)</div>
        <div style="font-weight:800;font-size:18px">₹{{ total_investment }}</div>
      </div>
    </div>
  </div>

  <footer>Built with care • {{ settings.shop_name }}</footer>
</body>
</html>
"""

SETTINGS_TEMPLATE = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Settings - {{ settings.shop_name }}</title>
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <style>
    body{font-family:Inter,Arial;background:linear-gradient(180deg,#f7fbff,#eef7fb);margin:0;padding:40px;display:flex;align-items:center;justify-content:center;min-height:100vh}
    .card{width:720px;background:#fff;padding:20px;border-radius:12px;box-shadow:0 12px 40px rgba(2,6,23,0.06)}
    h2{margin:0 0 12px 0;color:#0f172a}
    .row{display:flex;gap:12px;align-items:center;margin-bottom:12px}
    input[type="text"],input[type="file"]{padding:10px;border-radius:8px;border:1px solid #e6eef8;width:100%}
    button{padding:10px 14px;border-radius:8px;border:none;background:linear-gradient(90deg,#3b82f6,#06b6d4);color:#fff;cursor:pointer}
    .muted{color:#64748b;font-size:13px}
    .logo-preview{width:120px;height:120px;border-radius:8px;border:1px solid #e6eef8;display:flex;align-items:center;justify-content:center;background:#fbfdff}
    .copy-btn{padding:8px 10px;border-radius:8px;border:none;background:#111827;color:#fff;cursor:pointer}
    .small{font-size:13px;color:#475569}
  </style>
  <script>
    function copyChromeLink() {
      const el = document.getElementById('chrome_link_input');
      if (!el) return;
      el.select();
      el.setSelectionRange(0, 99999);
      try {
        document.execCommand('copy');
        alert('Link copied to clipboard');
      } catch (e) {
        navigator.clipboard && navigator.clipboard.writeText(el.value).then(function(){ alert('Link copied to clipboard'); }, function(){ alert('Unable to copy'); });
      }
    }
    function startTunnel() {
      const btn = document.getElementById('start_tunnel_btn');
      btn.disabled = true;
      btn.textContent = 'Starting...';
      fetch('{{ url_for("start_tunnel") }}', { method: 'POST' })
        .then(r => r.json())
        .then(j => {
          btn.disabled = false;
          btn.textContent = 'Start ngrok Tunnel';
          if (j.success) {
            document.getElementById('chrome_link_input').value = j.url;
            alert('Tunnel started: ' + j.url + '\\nSaved to settings.');
          } else {
            alert('Failed to start tunnel: ' + j.error);
          }
        })
        .catch(e => {
          btn.disabled = false;
          btn.textContent = 'Start ngrok Tunnel';
          alert('Error starting tunnel: ' + e);
        });
    }
  </script>
</head>
<body>
  <div class="card">
    <h2>Settings</h2>
    <form method="POST" action="{{ url_for('settings') }}" enctype="multipart/form-data">
      <div class="row">
        <div style="flex:1">
          <label class="muted">Shop name</label>
          <input type="text" name="shop_name" value="{{ settings.shop_name }}" required>
        </div>
        <div style="width:140px;text-align:center">
          <label class="muted">Current logo</label>
          <div class="logo-preview">
            {% if settings.logo %}
              <img src="{{ url_for('static', filename=settings.logo) }}" style="max-width:100%;max-height:100%">
            {% else %}
              <div style="color:#94a3b8;font-weight:700">No logo</div>
            {% endif %}
          </div>
        </div>
      </div>

      <div class="row">
        <div style="flex:1">
          <label class="muted">Upload new logo (PNG/JPG)</label>
          <input type="file" name="logo">
        </div>
        <div style="width:200px">
          <label class="muted">Accent color (hex)</label>
          <input type="text" name="theme_accent" value="{{ settings.theme_accent }}">
        </div>
      </div>

      <div class="row">
        <div style="flex:1">
          <label class="muted">Chrome / Mobile link (paste your app URL)</label>
          <input id="chrome_link_input" type="text" name="chrome_link" value="{{ settings.chrome_link }}" placeholder="Saved link or local network URL">
          <div class="small">If you want a public HTTPS URL, install pyngrok and set NGROK_AUTHTOKEN, then click Start ngrok Tunnel.</div>
        </div>
        <div style="width:140px;display:flex;flex-direction:column;gap:8px;align-items:center;justify-content:center">
          <button type="button" class="copy-btn" onclick="copyChromeLink()">Copy Link</button>
          <button id="start_tunnel_btn" type="button" style="background:linear-gradient(90deg,#06b6d4,#0ea5a4);color:#fff" onclick="startTunnel()">Start ngrok Tunnel</button>
        </div>
      </div>

      <div style="display:flex;gap:10px;align-items:center;margin-top:12px">
        <button type="submit">Save Settings</button>
        <a href="{{ url_for('export_full') }}"><button type="button" style="background:linear-gradient(90deg,#06b6d4,#0ea5a4)">Download Full Report</button></a>
        <a href="{{ url_for('export_sales') }}"><button type="button" class="ghost" style="background:transparent;border:1px solid #e6eef8;color:#0f172a">Export Sales (XLSX)</button></a>
      </div>
    </form>

    <div style="margin-top:18px" class="muted">
      Exports are available here. You can change shop name, upload a new logo, and set a Chrome/mobile link for quick access. The logo file will be saved to the static folder.
      <div style="margin-top:8px" class="small">Notes: "Start ngrok Tunnel" requires pyngrok and a verified ngrok authtoken. If you don't have that, use the local network URL shown in the box (http://&lt;your_pc_ip&gt;:5000) and open it from your phone on the same Wi‑Fi.</div>
    </div>
  </div>
</body>
</html>
"""

# ---------------- Routes ----------------
@app.route("/settings", endpoint="settings", methods=["GET", "POST"])
@login_required
def settings_route():
    global settings
    if request.method == "POST":
        shop_name = request.form.get("shop_name", "").strip()
        accent = request.form.get("theme_accent", settings.get("theme_accent", "#0ea5a4")).strip() or settings.get("theme_accent")
        chrome_link = request.form.get("chrome_link", "").strip() or settings.get("chrome_link", "")
        logo_file = request.files.get("logo")
        logo_filename = settings.get("logo", "")
        if logo_file and logo_file.filename:
            filename = secure_filename(logo_file.filename)
            base, ext = os.path.splitext(filename)
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            filename = f"{base}_{timestamp}{ext}"
            logo_file.save(os.path.join(UPLOAD_FOLDER, filename))
            logo_filename = filename
        settings["shop_name"] = shop_name or settings.get("shop_name")
        settings["logo"] = logo_filename
        settings["theme_accent"] = accent
        settings["chrome_link"] = chrome_link
        save_settings(settings)
        flash("Settings saved.")
        return redirect(url_for("settings"))
    return render_template_string(SETTINGS_TEMPLATE, settings=settings)

@app.route("/start_tunnel", methods=["POST"])
@login_required
def start_tunnel():
    """
    Start an ngrok HTTP tunnel programmatically using pyngrok.
    Requires:
      - pip install pyngrok
      - NGROK_AUTHTOKEN environment variable set to your ngrok authtoken
    If NGROK_AUTHTOKEN is missing, returns an error instructing the user.
    """
    global settings
    if not PYNGROK_AVAILABLE:
        return jsonify({"success": False, "error": "pyngrok not installed. Install with: pip install pyngrok"}), 400
    ngrok_token = os.environ.get("NGROK_AUTHTOKEN")
    if not ngrok_token:
        return jsonify({"success": False, "error": "NGROK_AUTHTOKEN not set. Obtain and set your ngrok authtoken."}), 400
    try:
        ngrok_conf.get_default().auth_token = ngrok_token
        port = int(os.environ.get("PORT", "5000"))
        existing = ngrok.get_tunnels()
        for t in existing:
            if t.proto == "https":
                public_url = t.public_url
                settings["chrome_link"] = public_url
                save_settings(settings)
                return jsonify({"success": True, "url": public_url})
        http_tunnel = ngrok.connect(addr=port, proto="http")
        public_url = http_tunnel.public_url
        settings["chrome_link"] = public_url
        save_settings(settings)
        return jsonify({"success": True, "url": public_url})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route("/login", methods=["GET", "POST"])
def login():
    next_url = request.args.get("next") or url_for("home")
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        users = load_users()
        user = users.get(username)
        if user and user.get("password") == password:
            session["user"] = username
            session["role"] = user.get("role", "staff")
            flash("Logged in.")
            return redirect(next_url)
        else:
            flash("Invalid username or password.")
            return redirect(url_for("login", next=next_url))
    return """
    <!doctype html><html><body style="font-family:Arial"><h2>Login</h2>
    <form method="POST"><input name="username" placeholder="Username" required><br><input name="password" type="password" placeholder="Password" required><br><button type="submit">Login</button></form>
    </body></html>
    """

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "staff")
        if not username or not password:
            flash("Username and password are required.")
            return redirect(url_for("register"))
        users = load_users()
        if username in users:
            flash("Username already exists. Choose another.")
            return redirect(url_for("register"))
        users[username] = {"password": password, "role": role}
        save_users(users)
        flash("Registration successful. You can now log in.")
        return redirect(url_for("login"))
    return """
    <!doctype html><html><body style="font-family:Arial"><h2>Register</h2>
    <form method="POST"><input name="username" placeholder="Choose username" required><br><input name="password" type="password" placeholder="Choose password" required><br><button type="submit">Register</button></form>
    </body></html>
    """

@app.route("/logout", methods=["POST", "GET"])
def logout():
    session.clear()
    flash("Logged out.")
    return redirect(url_for("home"))

@app.route("/", methods=["GET"])
def home():
    global settings
    settings = load_settings()
    sales = load_sales()
    total_value = total_stock_value(products)
    total_investment = total_investment_value(products)
    total_products = total_products_count(products)
    sold_today = total_sold_today(sales)
    recent_sales = sorted(sales, key=lambda s: s.get("timestamp",""), reverse=True)[:8]

    low_stock = [name for name, info in products.items() if _to_int(info.get("qty", 0)) < LOW_STOCK_THRESHOLD]
    low_stock_count = len(low_stock)

    table_safe = {}
    for k, v in products.items():
        table_safe[k] = {
            "sprice": v.get("sprice", 0),
            "bprice": v.get("bprice", 0),
            "qty": v.get("qty", 0),
            "sold": v.get("sold", 0),
            "category": v.get("category", ""),
            "image": v.get("image", "")
        }

    daily_sales_total, daily_profit_total = compute_daily_totals(load_sales())
    monthly_profits = compute_monthly_totals(load_sales())

    if "cart" not in session:
        session["cart"] = []
    if "global_discount" not in session:
        session["global_discount"] = 0

    preview_product = session.get("preview_product")
    preview_price = session.get("preview_price")
    preview_image = session.get("preview_image")
    preview_available = session.get("preview_available")

    return render_template_string(
        TEMPLATE,
        table=table_safe,
        total_value=round(total_value, 2),
        total_investment=round(total_investment, 2),
        total_products=total_products,
        sold_today=sold_today,
        recent_sales=recent_sales,
        session=session,
        low_stock=low_stock,
        low_stock_count=low_stock_count,
        low_threshold=LOW_STOCK_THRESHOLD,
        get_flashed_messages=get_flashed_messages,
        daily_sales_total=daily_sales_total,
        daily_profit_total=daily_profit_total,
        monthly_profits=monthly_profits,
        preview_product=preview_product,
        preview_price=preview_price,
        preview_image=preview_image,
        preview_available=preview_available,
        settings=settings
    )

@app.route("/add", methods=["POST"])
@login_required
def add_product():
    name = request.form.get("name", "").strip().lower()
    if not name:
        flash("Name required.")
        return redirect(url_for("home"))
    try:
        bprice = _to_float(request.form.get("bprice", "0"))
    except:
        bprice = 0.0
    try:
        sprice = _to_float(request.form.get("sprice", "0"))
    except:
        sprice = 0.0
    try:
        qty = _to_int(request.form.get("qty", "0"))
    except:
        qty = 0
    category = request.form.get("category", "").strip()
    image_file = request.files.get("image")
    image_filename = ""
    if image_file and image_file.filename:
        image_filename = secure_filename(image_file.filename)
        image_file.save(os.path.join(UPLOAD_FOLDER, image_filename))

    existing = products.get(name, {})
    added_ts = existing.get("added") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    initial_qty = existing.get("initial_qty", qty)
    if not existing:
        initial_qty = qty

    products[name] = {
        "sprice": sprice,
        "bprice": bprice,
        "qty": qty,
        "initial_qty": initial_qty,
        "category": category,
        "image": image_filename,
        "sold": existing.get("sold", 0),
        "added": added_ts
    }
    save_products(products)
    flash(f"Added/updated product '{name}'.")
    return redirect(url_for("home"))

@app.route("/cart_preview", methods=["POST"])
@login_required
def cart_preview():
    name = request.form.get("name", "").strip().lower()
    if not name:
        flash("Enter a product name to preview.")
        return redirect(url_for("home"))
    if name not in products:
        flash("Product not found.")
        return redirect(url_for("home"))
    info = products[name]
    session["preview_product"] = name
    session["preview_price"] = info.get("sprice", 0)
    session["preview_image"] = info.get("image", "")
    session["preview_available"] = info.get("qty", 0)
    return redirect(url_for("home"))

@app.route("/cart_add", methods=["POST"])
@login_required
def cart_add():
    name = request.form.get("name", "").strip().lower()
    if not name:
        flash("Product name required to add to bill.")
        return redirect(url_for("home"))
    if name not in products:
        flash("Product not found.")
        return redirect(url_for("home"))

    try:
        price = _to_float(request.form.get("price", "") or products[name].get("sprice", 0))
    except:
        price = _to_float(products[name].get("sprice", 0))
    try:
        qty = _to_int(request.form.get("qty", "1"))
    except:
        qty = 1
    try:
        discount = _to_float(request.form.get("discount", "0"))
    except:
        discount = 0.0

    cart = session.get("cart", [])
    cart.append({"product": name, "price": round(price, 2), "qty": qty, "discount": round(discount, 2)})
    session["cart"] = cart

    session.pop("preview_product", None)
    session.pop("preview_price", None)
    session.pop("preview_image", None)
    session.pop("preview_available", None)

    flash(f"Added {qty} x {name} to bill.")
    return redirect(url_for("home"))

@app.route("/cart_remove", methods=["POST"])
@login_required
def cart_remove():
    idx = request.form.get("index")
    try:
        i = int(idx)
    except:
        flash("Invalid item index.")
        return redirect(url_for("home"))
    cart = session.get("cart", [])
    if 0 <= i < len(cart):
        removed = cart.pop(i)
        session["cart"] = cart
        flash(f"Removed {removed.get('product')} from bill.")
    else:
        flash("Item not found in bill.")
    return redirect(url_for("home"))

@app.route("/cart_clear", methods=["POST"])
@login_required
def cart_clear():
    session["cart"] = []
    session["global_discount"] = 0
    flash("Cleared current bill.")
    return redirect(url_for("home"))

@app.route("/cart_set_discount", methods=["POST"])
@login_required
def cart_set_discount():
    try:
        disc = _to_float(request.form.get("global_discount", 0))
    except:
        disc = 0.0
    session["global_discount"] = round(disc, 2)
    flash(f"Applied {disc}% discount to all items in bill.")
    return redirect(url_for("home"))

@app.route("/cart_checkout", methods=["POST"])
@login_required
def cart_checkout():
    cart = session.get("cart", [])
    if not cart:
        flash("No items in bill.")
        return redirect(url_for("home"))

    action = request.form.get("action", "sale_save")
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    today = date.today().isoformat()
    receipt_lines = []
    total_amount = 0.0
    total_profit = 0.0
    global_disc = _to_float(session.get("global_discount", 0))

    for item in cart:
        product = item.get("product")
        qty = _to_int(item.get("qty", 0))
        price = _to_float(item.get("price", 0))
        discount = _to_float(item.get("discount", 0))
        if product not in products:
            continue
        available = _to_int(products[product].get("qty", 0))
        sold_qty = min(qty, available)
        products[product]["qty"] = available - sold_qty
        products[product]["sold"] = products[product].get("sold", 0) + sold_qty

        subtotal = price * sold_qty
        line_after = subtotal - (subtotal * discount / 100)
        bprice = _to_float(products[product].get("bprice", 0))
        profit = round((price - bprice) * sold_qty, 2)

        entry = {
            "timestamp": timestamp,
            "date": today,
            "type": "cart",
            "product": product,
            "qty": sold_qty,
            "price": price,
            "total": round(line_after, 2),
            "profit": profit,
            "user": session.get("user")
        }
        log_sale(entry)
        total_amount += line_after
        total_profit += profit
        receipt_lines.append({
            "product": product,
            "qty": sold_qty,
            "price": price,
            "discount": discount,
            "line_total": round(line_after, 2),
            "profit": profit
        })

    grand_before = total_amount
    grand_after = grand_before - (grand_before * global_disc / 100)
    total_profit = round(total_profit, 2)

    save_products(products)

    if action == "sale":
        session["cart"] = []
        session["global_discount"] = 0
        flash(f"Sale recorded. Total: ₹{grand_after:.2f} | Profit: ₹{total_profit:.2f}")
        return redirect(url_for("home"))

    session["cart"] = []
    session["global_discount"] = 0

    items_html = ""
    for r in receipt_lines:
        items_html += f"<div style='margin-bottom:6px'>{r['product']} — Qty: {r['qty']} — Price: ₹{r['price']:.2f} — Discount: {r['discount']}% — Line: ₹{r['line_total']:.2f}</div>"

    receipt_html = f"""
    <!doctype html>
    <html>
    <head><meta charset="utf-8"><title>Receipt - Multiple Items</title>
    <style>body{{font-family:Arial;padding:20px}}.bill{{max-width:720px;margin:0 auto;border:1px solid #e6eef8;padding:18px;border-radius:8px}}</style>
    </head><body>
      <div class="bill">
        <h2>{settings.get('shop_name')}</h2>
        <div>Date/Time: {timestamp}</div><hr>
        {items_html}
        <hr>
        <div><strong>Subtotal:</strong> ₹{grand_before:.2f}</div>
        <div><strong>Global Discount:</strong> {global_disc}%</div>
        <div style="margin-top:8px;"><strong>Total Amount:</strong> ₹{grand_after:.2f}</div>
        <div><strong>Total Profit:</strong> ₹{total_profit:.2f}</div>
        <hr><div>Served by: {session.get('user')}</div>
      </div>
    </body></html>
    """

    safe_base = secure_filename(f"receipt_multi_{datetime.now().strftime('%Y%m%d%H%M%S')}")
    receipt_path = os.path.join(UPLOAD_FOLDER, safe_base + ".html")
    pdf_path = os.path.join(UPLOAD_FOLDER, safe_base + ".pdf")
    with open(receipt_path, "w", encoding="utf-8") as f:
        f.write(receipt_html)

    pdf_created = False
    if pdfkit and action == "print_save":
        try:
            pdfkit.from_file(receipt_path, pdf_path)
            pdf_created = True
        except Exception:
            pdf_created = False

    if pdf_created:
        download_url = url_for('static', filename=os.path.basename(pdf_path))
        receipt_html = receipt_html.replace(
            '</div></body></html>',
            f'<div style="margin-top:8px;"><a href="{download_url}" target="_blank">Download PDF copy</a></div></div></body></html>'
        )

    flash("Sale processed and saved.")
    return receipt_html

@app.route("/search", methods=["POST"])
@login_required
def search_product():
    if "clear" in request.form:
        return redirect(url_for("home"))

    name = request.form.get("name", "").strip().lower()
    qty_str = request.form.get("qty", "1")
    discount_str = request.form.get("discount", "0")
    price_str = request.form.get("price", "")

    try:
        qty = _to_int(qty_str) if qty_str.strip() != "" else 1
    except:
        qty = 1
    try:
        discount = _to_float(discount_str) if discount_str.strip() != "" else 0.0
    except:
        discount = 0.0

    if not name or name not in products:
        flash("Product not found.")
        return redirect(url_for("home"))

    info = products[name]
    if price_str.strip() != "":
        try:
            initial_price = _to_float(price_str)
        except:
            initial_price = _to_float(info.get("sprice", 0))
    else:
        initial_price = _to_float(info.get("sprice", 0))

    bprice = _to_float(info.get("bprice", 0))
    available_qty = _to_int(info.get("qty", 0))
    category = info.get("category", "")
    total_price = initial_price * qty
    final_price = total_price - (total_price * discount / 100)
    result_text = f"{name} ({category}) → S-price ₹{initial_price} × Qty {qty} = ₹{total_price:.2f}, After {discount}% → ₹{final_price:.2f} (Available: {available_qty})"

    sales = load_sales()
    total_value = total_stock_value(products)
    total_investment = total_investment_value(products)
    total_products = total_products_count(products)
    sold_today = total_sold_today(sales)
    recent_sales = sorted(sales, key=lambda s: s.get("timestamp",""), reverse=True)[:8]

    table_safe = {}
    for k, v in products.items():
        table_safe[k] = {
            "sprice": v.get("sprice", 0),
            "bprice": v.get("bprice", 0),
            "qty": v.get("qty", 0),
            "sold": v.get("sold", 0),
            "category": v.get("category", ""),
            "image": v.get("image", "")
        }

    return render_template_string(
        TEMPLATE,
        table=table_safe,
        total_value=round(total_value, 2),
        total_investment=round(total_investment, 2),
        total_products=total_products,
        sold_today=sold_today,
        recent_sales=recent_sales,
        result=result_text,
        image=info.get("image", ""),
        search_name=name,
        search_price=initial_price,
        search_qty=qty,
        search_discount=discount,
        categories=sorted({info.get("category","").strip() for info in products.values() if info.get("category","").strip()}),
        active_category="",
        session=session,
        low_stock=[n for n,i in products.items() if _to_int(i.get("qty",0)) < LOW_STOCK_THRESHOLD],
        low_stock_count=sum(1 for i in products.values() if _to_int(i.get("qty",0)) < LOW_STOCK_THRESHOLD),
        low_threshold=LOW_STOCK_THRESHOLD,
        get_flashed_messages=get_flashed_messages,
        settings=settings
    )

@app.route("/seal", methods=["POST"])
@login_required
def seal_product():
    product = request.form.get("product", "").strip().lower()
    qty_str = request.form.get("qty", "1")
    price_str = request.form.get("price", "")
    try:
        seal_qty = _to_int(qty_str) if qty_str.strip() != "" else 1
    except:
        seal_qty = 1

    if not product or product not in products:
        flash("Product not found for sealing.")
        return redirect(url_for("home"))

    try:
        seal_price = _to_float(price_str) if price_str.strip() != "" else _to_float(products[product].get("sprice", 0))
    except:
        seal_price = _to_float(products[product].get("sprice", 0))

    available = _to_int(products[product].get("qty", 0))
    sealed = min(seal_qty, available)
    products[product]["qty"] = available - sealed
    products[product]["sold"] = products[product].get("sold", 0) + sealed
    save_products(products)

    bprice = _to_float(products[product].get("bprice", 0))
    total = round(seal_price * sealed, 2)
    profit = round((seal_price - bprice) * sealed, 2)
    entry = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "date": date.today().isoformat(),
        "type": "sealed",
        "product": product,
        "qty": sealed,
        "price": seal_price,
        "total": total,
        "profit": profit,
        "user": session.get("user")
    }
    log_sale(entry)
    flash(f"Sealed {sealed} unit(s) of {product} at ₹{seal_price:.2f} each. Available now: {products[product]['qty']}")
    return redirect(url_for("home"))

@app.route("/print_bill", methods=["POST"])
@login_required
def print_bill():
    product = request.form.get("product", "").strip().lower()
    qty = _to_int(request.form.get("qty", "1"))
    discount = _to_float(request.form.get("discount", "0"))
    price_str = request.form.get("price", "")
    if not product or product not in products:
        flash("Product not found.")
        return redirect(url_for("home"))

    try:
        use_price = _to_float(price_str) if price_str.strip() != "" else _to_float(products[product].get("sprice", 0))
    except:
        use_price = _to_float(products[product].get("sprice", 0))

    bprice = _to_float(products[product].get("bprice", 0))
    subtotal = use_price * qty
    final_total = subtotal - (subtotal * discount / 100)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    available = _to_int(products[product].get("qty", 0))
    sold_qty = min(qty, available)
    products[product]["qty"] = available - sold_qty
    products[product]["sold"] = products[product].get("sold", 0) + sold_qty
    save_products(products)

    profit = round((use_price - bprice) * sold_qty, 2)
    entry = {
        "timestamp": timestamp,
        "date": date.today().isoformat(),
        "type": "printed",
        "product": product,
        "qty": sold_qty,
        "price": use_price,
        "total": round(final_total, 2),
        "profit": profit,
        "user": session.get("user")
    }
    log_sale(entry)

    receipt_html = f"""
    <!doctype html>
    <html>
    <head><meta charset="utf-8"><title>Receipt - {product}</title>
    <style>body{{font-family:Arial;padding:20px}}.bill{{max-width:480px;margin:0 auto;border:1px solid #e6eef8;padding:18px;border-radius:8px}}</style>
    <script>window.onload=function(){{setTimeout(function(){{window.print();}},200);}};</script>
    </head><body>
      <div class="bill">
        <h2>{settings.get('shop_name')}</h2>
        <div>Date/Time: {timestamp}</div><hr>
        <div><strong>Product:</strong> {product}</div>
        <div><strong>Quantity:</strong> {sold_qty}</div>
        <div><strong>Price used:</strong> ₹{use_price:.2f}</div>
        <div><strong>B-price:</strong> ₹{bprice:.2f}</div>
        <div><strong>Profit:</strong> ₹{profit:.2f}</div>
        <div><strong>Discount:</strong> {discount}%</div>
        <div><strong>Subtotal:</strong> ₹{subtotal:.2f}</div>
        <div style="margin-top:8px;"><strong>Final:</strong> ₹{final_total:.2f}</div>
        <hr><div>Served by: {session.get('user')}</div>
      </div>
    </body></html>
    """
    return receipt_html

@app.route("/print_and_save", methods=["POST"])
@login_required
def print_and_save():
    product = request.form.get("product", "").strip().lower()
    qty = _to_int(request.form.get("qty", "1"))
    discount = _to_float(request.form.get("discount", "0"))
    price_str = request.form.get("price", "")
    if not product or product not in products:
        flash("Product not found.")
        return redirect(url_for("home"))

    try:
        use_price = _to_float(price_str) if price_str.strip() != "" else _to_float(products[product].get("sprice", 0))
    except:
        use_price = _to_float(products[product].get("sprice", 0))

    bprice = _to_float(products[product].get("bprice", 0))
    subtotal = use_price * qty
    final_total = subtotal - (subtotal * discount / 100)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    available = _to_int(products[product].get("qty", 0))
    sold_qty = min(qty, available)
    products[product]["qty"] = available - sold_qty
    products[product]["sold"] = products[product].get("sold", 0) + sold_qty
    save_products(products)

    profit = round((use_price - bprice) * sold_qty, 2)
    entry = {
        "timestamp": timestamp,
        "date": date.today().isoformat(),
        "type": "printed_saved",
        "product": product,
        "qty": sold_qty,
        "price": use_price,
        "total": round(final_total, 2),
        "profit": profit,
        "user": session.get("user")
    }
    log_sale(entry)

    receipt_html = f"""
    <!doctype html>
    <html>
    <head><meta charset="utf-8"><title>Receipt - {product}</title>
    <style>body{{font-family:Arial;padding:20px}}.bill{{max-width:480px;margin:0 auto;border:1px solid #e6eef8;padding:18px;border-radius:8px}}</style>
    </head><body>
      <div class="bill">
        <h2>{settings.get('shop_name')}</h2>
        <div>Date/Time: {timestamp}</div><hr>
        <div><strong>Product:</strong> {product}</div>
        <div><strong>Quantity:</strong> {sold_qty}</div>
        <div><strong>Price used:</strong> ₹{use_price:.2f}</div>
        <div><strong>B-price:</strong> ₹{bprice:.2f}</div>
        <div><strong>Profit:</strong> ₹{profit:.2f}</div>
        <div><strong>Discount:</strong> {discount}%</div>
        <div><strong>Subtotal:</strong> ₹{subtotal:.2f}</div>
        <div style="margin-top:8px;"><strong>Final:</strong> ₹{final_total:.2f}</div>
        <hr><div>Served by: {session.get('user')}</div>
        <div id="pdfLink"></div>
      </div>
    </body></html>
    """

    safe_base = secure_filename(f"receipt_{product}_{datetime.now().strftime('%Y%m%d%H%M%S')}")
    receipt_path = os.path.join(UPLOAD_FOLDER, safe_base + ".html")
    pdf_path = os.path.join(UPLOAD_FOLDER, safe_base + ".pdf")
    with open(receipt_path, "w", encoding="utf-8") as f:
        f.write(receipt_html)

    pdf_created = False
    if pdfkit:
        try:
            pdfkit.from_file(receipt_path, pdf_path)
            pdf_created = True
        except Exception:
            pdf_created = False

    if pdf_created:
        download_url = url_for('static', filename=os.path.basename(pdf_path))
        receipt_html = receipt_html.replace(
            '<div id="pdfLink"></div>',
            f'<div id="pdfLink"><a href="{download_url}" target="_blank">Download PDF copy</a></div>'
        )

    return receipt_html

@app.route("/update", methods=["POST"])
@role_required(["admin"])
def update_product():
    original = request.form.get("original_name", "").strip().lower()
    if not original or original not in products:
        flash("Original product not found.")
        return redirect(url_for("home"))

    new_name = request.form.get("name", original).strip().lower()
    try:
        sprice = _to_float(request.form.get("sprice", products[original].get("sprice", 0)))
    except:
        sprice = _to_float(products[original].get("sprice", 0))
    try:
        bprice = _to_float(request.form.get("bprice", products[original].get("bprice", 0)))
    except:
        bprice = _to_float(products[original].get("bprice", 0))
    try:
        qty = _to_int(request.form.get("qty", products[original].get("qty", 0)))
    except:
        qty = _to_int(products[original].get("qty", 0))
    category = request.form.get("category", products[original].get("category", "")).strip()
    image_file = request.files.get("image")
    image_filename = products[original].get("image", "")

    if image_file and image_file.filename:
        image_filename = secure_filename(image_file.filename)
        image_file.save(os.path.join(UPLOAD_FOLDER, image_filename))

    added_ts = products[original].get("added", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    initial_qty = products[original].get("initial_qty", qty)

    sold_count = products[original].get("sold", 0)
    products.pop(original, None)
    products[new_name] = {
        "sprice": sprice,
        "bprice": bprice,
        "qty": qty,
        "initial_qty": initial_qty,
        "category": category,
        "image": image_filename,
        "sold": sold_count,
        "added": added_ts
    }
    save_products(products)
    flash("Product updated.")
    return redirect(url_for("home"))

@app.route("/delete", methods=["POST"])
@role_required(["admin"])
def delete_product():
    name = request.form.get("delete", "").strip().lower()
    if name in products:
        products.pop(name)
        save_products(products)
        flash("Product deleted.")
    return redirect(url_for("home"))

@app.route("/export", methods=["GET"])
@login_required
def export_products():
    if not products:
        flash("No products to export.")
        return redirect(url_for("home"))
    if pd is None:
        flash("Pandas not installed. Install pandas to enable export.")
        return redirect(url_for("home"))
    df = pd.DataFrame.from_dict(products, orient="index")
    df.index.name = "Product Name"
    excel_file = "products.xlsx"
    df.to_excel(excel_file, engine="openpyxl")
    return send_file(excel_file, as_attachment=True)

@app.route("/export_sales", methods=["GET"])
@role_required(["admin"])
def export_sales():
    sales = load_sales()
    if not sales:
        flash("No sales to export.")
        return redirect(url_for("home"))
    if pd is None:
        flash("Pandas not installed. Install pandas to enable export.")
        return redirect(url_for("home"))
    df = pd.DataFrame(sales)
    excel_file = "sales.xlsx"
    df.to_excel(excel_file, index=False, engine="openpyxl")
    return send_file(excel_file, as_attachment=True)

@app.route("/update_monthly", methods=["POST"])
@login_required
def update_monthly():
    try:
        export_full_inventory_and_reports()
        flash("Full report and Sales Report (monthly & daily) updated successfully and saved to static.")
    except Exception:
        flash("Failed to update full report. Check server logs.")
    return redirect(url_for("home"))

@app.route("/export_full", methods=["GET"])
@login_required
def export_full():
    try:
        out = export_full_inventory_and_reports()
        if out and isinstance(out, str) and out.endswith(".xlsx"):
            return send_file(out, as_attachment=True)
        flash("Export completed. Check the static folder for CSV files (fallback).")
        return redirect(url_for("home"))
    except Exception:
        flash("Failed to export full report. Check server logs.")
        return redirect(url_for("home"))

@app.route("/clear_dashboard", methods=["POST"])
@login_required
def clear_dashboard():
    try:
        clear_dashboard_data()
        flash("Dashboard data cleared. Sales history reset from now on.")
    except Exception:
        flash("Failed to clear dashboard data. Check server logs.")
    return redirect(url_for("home"))

# ---------------- Run ----------------
def _open_browser(local_url):
    time.sleep(0.8)
    try:
        import webbrowser
        webbrowser.open(local_url, new=2)
    except Exception:
        pass

if __name__ == "__main__":
    save_products(products)
    save_sales(load_sales())
    save_users(load_users())
    save_settings(settings)
    try:
        update_reports()
    except Exception:
        pass

    host = "0.0.0.0"
    port = int(os.environ.get("PORT", "5000"))

    # If pyngrok is available and NGROK_AUTHTOKEN is set, start ngrok and save HTTPS URL.
    try:
        ngrok_token = os.environ.get("NGROK_AUTHTOKEN")
        public_url = None
        if PYNGROK_AVAILABLE and ngrok_token:
            try:
                ngrok_conf.get_default().auth_token = ngrok_token
                existing = ngrok.get_tunnels()
                for t in existing:
                    if t.proto == "https":
                        public_url = t.public_url
                        break
                if not public_url:
                    http_tunnel = ngrok.connect(addr=port, proto="http")
                    public_url = http_tunnel.public_url
                if public_url:
                    settings["chrome_link"] = public_url
                    save_settings(settings)
                    print(f"[ngrok] Public URL: {public_url} (saved to settings.chrome_link)")
            except Exception as e:
                print("ngrok start failed:", e)
        else:
            # No ngrok authtoken: prefill settings.chrome_link with local network HTTP URL if empty
            local_ip = detect_local_ip()
            local_url = f"http://{local_ip}:{port}"
            if not settings.get("chrome_link"):
                settings["chrome_link"] = local_url
                save_settings(settings)
            print(f"[info] Local network URL (copy this into your phone's Chrome): {local_url}")
    except Exception as e:
        print("Failed to determine or save link:", e)

    # Open laptop browser to localhost
    local_open_url = f"http://127.0.0.1:{port}/"
    threading.Thread(target=_open_browser, args=(local_open_url,), daemon=True).start()

    try:
        from waitress import serve
        print(f"Starting server on {host}:{port} ...")
        serve(app, host=host, port=port)
    except Exception:
        print(f"Starting Flask dev server on {host}:{port} ...")
        app.run(host=host, port=port, debug=False, use_reloader=False)