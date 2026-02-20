# final_app.py
import os
import json
from datetime import datetime, date
from functools import wraps
from flask import (
    Flask, render_template_string, request, redirect, url_for,
    send_file, session, flash, get_flashed_messages
)
from werkzeug.utils import secure_filename

# Optional libs (export)
try:
    import pandas as pd
except Exception:
    pd = None

try:
    import pdfkit
except Exception:
    pdfkit = None

# ---------------- Config ----------------
app = Flask(__name__)
app.secret_key = "replace_this_with_a_random_secret_key"
DATA_FILE = "products.json"
SALES_FILE = "sales.json"
USERS_FILE = "users.json"
UPLOAD_FOLDER = "static"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Default demo users (will be saved to users.json on first run)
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

def log_sale(entry):
    sales = load_sales()
    sales.append(entry)
    save_sales(sales)

def total_stock_value(products):
    return sum(info.get("sprice", 0) * info.get("qty", 0) for info in products.values())

def total_products_count(products):
    return len(products)

def total_sold_today(sales):
    today = date.today().isoformat()
    return sum(s.get("qty", 0) for s in sales if s.get("date") == today)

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

# Load data into memory (kept in files)
products = load_products()
users = load_users()

# ---------------- Template ----------------
TEMPLATE = """
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Shop Inventory</title>
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <style>
    :root{--primary:#0078D7;--bg:#f4f6f9;--card:#fff;--muted:#6b7280}
    body{font-family:Arial;background:var(--bg);margin:0;padding:18px;color:#111}
    header{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px}
    header h1{margin:0;padding:10px 14px;background:var(--primary);color:#fff;border-radius:8px}
    .top-actions{display:flex;gap:8px;align-items:center}
    .card{background:var(--card);padding:14px;border-radius:10px;box-shadow:0 6px 18px rgba(2,6,23,0.06);margin-bottom:12px}
    .inline{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
    input[type="text"],input[type="number"],select{padding:8px;border-radius:6px;border:1px solid #e5e7eb;min-width:120px}
    button{background:var(--primary);color:white;border:none;padding:8px 12px;border-radius:8px;cursor:pointer}
    button.ghost{background:transparent;color:var(--primary);border:1px solid #dbeafe}
    .muted{color:var(--muted);font-size:13px}
    table{width:100%;border-collapse:collapse;margin-top:8px}
    th,td{padding:8px;border:1px solid #eaeaea;text-align:left;vertical-align:middle}
    th{background:#f1f5f9}
    .thumb{max-width:120px;border-radius:6px}
    .preview{max-width:120px;max-height:90px;border-radius:6px;display:block;margin-top:6px}
    .blue-box{background:#e6f0ff;border:1px solid #cfe4ff;border-radius:8px;padding:10px;cursor:pointer}
    .box-body{display:none;margin-top:10px}
    .box-body.visible{display:block}
    .alert{background:#fff4f4;border:1px solid #f8d7da;color:#842029;padding:10px;border-radius:8px;margin-bottom:12px}
    .small{padding:6px 8px;font-size:13px}
    .flash{position:fixed;right:18px;top:18px;background:#111;color:#fff;padding:10px 14px;border-radius:8px;box-shadow:0 6px 18px rgba(2,6,23,0.12);z-index:9999;opacity:0.95}
    .toast-hide{display:none}
    .file-row{display:flex;flex-direction:column}
    .img-input{margin-top:6px}
    /* Transaction list */
    .txn-row{border:1px solid #e6eef8;border-radius:8px;padding:10px;margin-bottom:8px;background:#fff}
    .txn-header{display:flex;justify-content:space-between;align-items:center;gap:8px}
    .txn-left{display:flex;gap:10px;align-items:center}
    .tag-sale{background:#e6ffed;color:#0b7a3a;padding:6px 8px;border-radius:6px;font-weight:700}
    .txn-details{display:none;margin-top:8px;padding-top:8px;border-top:1px dashed #e6eef8}
    .txn-details.visible{display:block}
    .confirm-modal{position:fixed;left:0;top:0;width:100%;height:100%;background:rgba(0,0,0,0.4);display:flex;align-items:center;justify-content:center;z-index:10000}
    .confirm-card{background:#fff;padding:18px;border-radius:10px;max-width:420px;width:90%}
    .confirm-actions{display:flex;gap:8px;justify-content:flex-end;margin-top:12px}
    .small-ghost{background:transparent;border:1px solid #e5e7eb;padding:6px 10px;border-radius:6px}
  </style>
  <script>
    function toggleBox(id){const e=document.getElementById(id); if(e) e.classList.toggle('visible')}

    // Fill quick bill fields and set price editable
    function fillQuick(name, sprice){
      const nameEl = document.querySelector('input[name="name"]');
      const priceEl = document.querySelector('input[name="price"]');
      const qtyEl = document.querySelector('input[name="qty"]');
      if(nameEl) nameEl.value = name;
      if(priceEl) priceEl.value = sprice;
      if(qtyEl) qtyEl.value = 1;
      // scroll to quick bill
      if(nameEl) nameEl.scrollIntoView({behavior:'smooth', block:'center'});
    }

    // Image preview helper for Add Product and All Products update rows
    function setupImagePreviews(){
      // Add Product preview
      const addInput = document.getElementById('add_image_input');
      const addPreview = document.getElementById('add_image_preview');
      if(addInput && addPreview){
        addInput.addEventListener('change', function(e){
          const f = e.target.files[0];
          if(!f){ addPreview.src=''; addPreview.style.display='none'; return; }
          const url = URL.createObjectURL(f);
          addPreview.src = url; addPreview.style.display='block';
        });
      }

      // Row previews: inputs have class 'img-input' and data-preview attribute with preview id
      document.querySelectorAll('.img-input').forEach(function(inp){
        const pid = inp.getAttribute('data-preview');
        const prev = document.getElementById(pid);
        inp.addEventListener('change', function(e){
          const f = e.target.files[0];
          if(!f){ if(prev){ prev.src=''; prev.style.display='none'; } return; }
          const url = URL.createObjectURL(f);
          if(prev){ prev.src = url; prev.style.display='block'; }
        });
      });
    }

    document.addEventListener('DOMContentLoaded', setupImagePreviews);
  </script>
</head>
<body>
  <header>
    <h1>🛒 My Shop Inventory</h1>
    <div class="top-actions">
      <a href="/export"><button>📤 Export Inventory</button></a>
      <a href="/export_sales"><button class="ghost">📥 Export Sales</button></a>

      {% if session.get('user') %}
        <div style="display:inline-flex; align-items:center; gap:8px;">
          <span style="font-weight:700; color:#0f172a;">{{ session.get('user') }}</span>
          <form method="POST" action="/logout" style="display:inline;">
            <button class="ghost" type="submit">Logout</button>
          </form>
        </div>
      {% else %}
        <a href="/login"><button class="ghost">Login</button></a>
        <a href="/register"><button class="ghost">Register</button></a>
      {% endif %}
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

  <!-- Dashboard box -->
  <div class="blue-box" onclick="toggleBox('dashboardBody')">
    <div style="font-weight:700">Dashboard</div>
  </div>
  <div id="dashboardBody" class="box-body card">
    <div style="display:flex;gap:12px;flex-wrap:wrap">
      <div><strong>Products</strong><div>{{ total_products }}</div></div>
      <div><strong>Stock Value</strong><div>₹{{ total_value }}</div></div>
      <div><strong>Sold Today</strong><div>{{ sold_today }}</div></div>
    </div>

    <h4 style="margin-top:12px">Recent Sales</h4>
    {% if recent_sales %}
      <table>
        <thead><tr><th>Product</th><th>Qty</th><th>Amount</th><th>Profit</th></tr></thead>
        <tbody>
          {% for s in recent_sales %}
            <tr>
              <td>{{ s.product }}</td>
              <td>{{ s.qty }}</td>
              <td>₹{{ '%.2f'|format(s.total) }}</td>
              <td>₹{{ '%.2f'|format(s.get('profit',0)) }}</td>
            </tr>
          {% endfor %}
        </tbody>
      </table>
    {% else %}
      <div class="muted">No sales yet.</div>
    {% endif %}
  </div>

  <!-- Add Product -->
  <div class="card">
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

  <!-- Quick Bill -->
  <div class="card">
    <h3 style="margin-top:0">Quick Bill</h3>
    <form method="POST" action="/search" class="inline">
      <input type="text" name="name" value="{{ search_name }}" placeholder="Product name to search">
      <!-- price is editable here; initially filled from product's sprice -->
      <input type="number" step="0.01" name="price" value="{{ search_price }}" placeholder="S-price (editable)">
      <input type="number" name="qty" value="{{ search_qty or 1 }}" min="1" placeholder="Qty">
      <input type="number" step="0.01" name="discount" value="{{ search_discount or 0 }}" placeholder="Discount %">
      <button type="submit">Search</button>
      <button type="submit" name="clear" value="1">Clear</button>
    </form>

    <p id="liveResult">{{ result }}</p>

    {% if image %}
      <div style="margin-top:10px">
        <div style="font-weight:700">Product Image</div>
        <img src="{{ url_for('static', filename=image) }}" class="thumb" alt="Product Image">
      </div>
    {% endif %}

    {% if result %}
      <div style="margin-top:12px;">
        <div style="display:flex;gap:8px;">
          <form method="POST" action="/print_bill" style="margin:0;">
            <input type="hidden" name="product" value="{{ search_name }}">
            <input type="hidden" name="qty" value="{{ search_qty }}">
            <input type="hidden" name="discount" value="{{ search_discount }}">
            <input type="hidden" name="price" value="{{ search_price }}">
            <button type="submit">🧾 Print Bill (HTML)</button>
          </form>

          <form method="POST" action="/print_and_save" style="margin:0;">
            <input type="hidden" name="product" value="{{ search_name }}">
            <input type="hidden" name="qty" value="{{ search_qty }}">
            <input type="hidden" name="discount" value="{{ search_discount }}">
            <input type="hidden" name="price" value="{{ search_price }}">
            <button type="submit">🖨️ Print & Save PDF</button>
          </form>

          <form method="POST" action="/seal" style="margin:0;">
            <input type="hidden" name="product" value="{{ search_name }}">
            <input type="hidden" name="qty" value="{{ search_qty }}">
            <input type="hidden" name="price" value="{{ search_price }}">
            <button type="submit">📦 Seal (mark sold)</button>
          </form>
        </div>
      </div>
    {% endif %}
  </div>

  <!-- All Products inside a blue collapsible box -->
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
            <td><input name="sprice" type="number" step="0.01" value="{{ info.sprice }}"></td>
            <td><input name="bprice" type="number" step="0.01" value="{{ info.bprice }}"></td>
            <td><input name="qty" type="number" value="{{ info.qty }}" min="0"></td>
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

    <h4 style="margin-top:12px">Total Stock Value: ₹{{ total_value }}</h4>
  </div>
</body>
</html>
"""

# ---------------- Routes ----------------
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
            flash("Invalid username or password. If you don't have an account, register first.")
            return redirect(url_for("login", next=next_url))
    return f"""
    <html><body style="font-family:Arial;padding:20px;">
      <h2>Login</h2>
      <form method="POST" action="{ url_for('login', next=request.args.get('next') or '/') }">
        <input name="username" placeholder="username"><br><br>
        <input name="password" type="password" placeholder="password"><br><br>
        <button type="submit">Login</button>
      </form>
      <p>Don't have an account? <a href="{url_for('register')}">Register here</a>.</p>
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
    return f"""
    <html><body style="font-family:Arial;padding:20px;">
      <h2>Register</h2>
      <form method="POST" action="{ url_for('register') }">
        <input name="username" placeholder="Choose username"><br><br>
        <input name="password" type="password" placeholder="Choose password"><br><br>
        <label>Role: <select name="role"><option value="staff">staff</option><option value="admin">admin</option></select></label><br><br>
        <button type="submit">Register</button>
      </form>
      <p>After registering, log in with your new credentials.</p>
    </body></html>
    """

@app.route("/logout", methods=["POST", "GET"])
def logout():
    session.clear()
    flash("Logged out.")
    return redirect(url_for("home"))

@app.route("/", methods=["GET"])
def home():
    active_category = request.args.get("category", "")
    cats = sorted({info.get("category", "").strip() for info in products.values() if info.get("category","").strip()})
    sales = load_sales()
    total_value = total_stock_value(products)
    total_products = total_products_count(products)
    sold_today = total_sold_today(sales)
    recent_sales = sorted(sales, key=lambda s: s.get("timestamp",""), reverse=True)[:8]

    low_stock = [name for name, info in products.items() if info.get("qty", 0) < LOW_STOCK_THRESHOLD]
    low_stock_count = len(low_stock)

    if active_category:
        table = {k: v for k, v in products.items() if v.get("category", "") == active_category}
    else:
        table = products

    table_safe = {}
    for k, v in table.items():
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
        total_products=total_products,
        sold_today=sold_today,
        recent_sales=recent_sales,
        result="",
        image="",
        search_name="",
        search_price="",
        search_qty=1,
        search_discount=0,
        categories=cats,
        active_category=active_category,
        session=session,
        low_stock=low_stock,
        low_stock_count=low_stock_count,
        low_threshold=LOW_STOCK_THRESHOLD,
        get_flashed_messages=get_flashed_messages
    )

@app.route("/add", methods=["POST"])
@login_required
def add_product():
    name = request.form.get("name", "").strip().lower()
    if not name:
        flash("Name required.")
        return redirect(url_for("home"))
    try:
        bprice = float(request.form.get("bprice", "0"))
    except:
        bprice = 0.0
    try:
        sprice = float(request.form.get("sprice", "0"))
    except:
        sprice = 0.0
    try:
        qty = int(request.form.get("qty", "0"))
    except:
        qty = 0
    category = request.form.get("category", "").strip()
    image_file = request.files.get("image")
    image_filename = ""
    if image_file and image_file.filename:
        image_filename = secure_filename(image_file.filename)
        image_file.save(os.path.join(UPLOAD_FOLDER, image_filename))

    products[name] = {
        "sprice": sprice,
        "bprice": bprice,
        "qty": qty,
        "category": category,
        "image": image_filename,
        "sold": products.get(name, {}).get("sold", 0)
    }
    save_products(products)
    flash(f"Added/updated product '{name}'.")
    return redirect(url_for("home"))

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
        qty = int(qty_str) if qty_str.strip() != "" else 1
    except:
        qty = 1
    try:
        discount = float(discount_str) if discount_str.strip() != "" else 0.0
    except:
        discount = 0.0

    if not name or name not in products:
        flash("Product not found.")
        return redirect(url_for("home"))

    info = products[name]
    # initial_price: if user typed a price, keep it; otherwise use product's stored sprice
    if price_str.strip() != "":
        try:
            initial_price = float(price_str)
        except:
            initial_price = info.get("sprice", 0)
    else:
        initial_price = info.get("sprice", 0)

    bprice = info.get("bprice", 0)
    available_qty = info.get("qty", 0)
    category = info.get("category", "")
    total_price = initial_price * qty
    final_price = total_price - (total_price * discount / 100)
    result_text = f"{name} ({category}) → S-price ₹{initial_price} × Qty {qty} = ₹{total_price:.2f}, After {discount}% → ₹{final_price:.2f} (Available: {available_qty})"

    sales = load_sales()
    total_value = total_stock_value(products)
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
        low_stock=[n for n,i in products.items() if i.get("qty",0) < LOW_STOCK_THRESHOLD],
        low_stock_count=sum(1 for i in products.values() if i.get("qty",0) < LOW_STOCK_THRESHOLD),
        low_threshold=LOW_STOCK_THRESHOLD,
        get_flashed_messages=get_flashed_messages
    )

@app.route("/seal", methods=["POST"])
@login_required
def seal_product():
    """
    Seal (mark sold) from Quick Bill.
    Uses the price provided in the quick bill form (hidden 'price') as the sealing price.
    IMPORTANT: This does NOT update the product's stored sprice in products.json.
    """
    product = request.form.get("product", "").strip().lower()
    qty_str = request.form.get("qty", "1")
    price_str = request.form.get("price", "")
    try:
        seal_qty = int(qty_str) if qty_str.strip() != "" else 1
    except:
        seal_qty = 1

    if not product or product not in products:
        flash("Product not found for sealing.")
        return redirect(url_for("home"))

    # Determine sealing price: if user provided a price in quick bill, use it; otherwise use stored sprice
    try:
        seal_price = float(price_str) if price_str.strip() != "" else products[product].get("sprice", 0)
    except:
        seal_price = products[product].get("sprice", 0)

    available = products[product].get("qty", 0)
    sealed = min(seal_qty, available)
    products[product]["qty"] = available - sealed
    products[product]["sold"] = products[product].get("sold", 0) + sealed
    save_products(products)

    bprice = products[product].get("bprice", 0)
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
    qty = int(request.form.get("qty", "1"))
    discount = float(request.form.get("discount", "0"))
    price_str = request.form.get("price", "")
    if not product or product not in products:
        flash("Product not found.")
        return redirect(url_for("home"))

    # Use provided price for printing (does not change stored sprice)
    try:
        use_price = float(price_str) if price_str.strip() != "" else products[product].get("sprice", 0)
    except:
        use_price = products[product].get("sprice", 0)

    bprice = products[product].get("bprice", 0)
    subtotal = use_price * qty
    final_total = subtotal - (subtotal * discount / 100)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    available = products[product].get("qty", 0)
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
        <h2>My Shop</h2>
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
    qty = int(request.form.get("qty", "1"))
    discount = float(request.form.get("discount", "0"))
    price_str = request.form.get("price", "")
    if not product or product not in products:
        flash("Product not found.")
        return redirect(url_for("home"))

    try:
        use_price = float(price_str) if price_str.strip() != "" else products[product].get("sprice", 0)
    except:
        use_price = products[product].get("sprice", 0)

    bprice = products[product].get("bprice", 0)
    subtotal = use_price * qty
    final_total = subtotal - (subtotal * discount / 100)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    available = products[product].get("qty", 0)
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
    <script>window.onload=function(){{setTimeout(function(){{window.print();}},200);}};</script>
    </head><body>
      <div class="bill">
        <h2>My Shop</h2>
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
        sprice = float(request.form.get("sprice", products[original].get("sprice", 0)))
    except:
        sprice = products[original].get("sprice", 0)
    try:
        bprice = float(request.form.get("bprice", products[original].get("bprice", 0)))
    except:
        bprice = products[original].get("bprice", 0)
    try:
        qty = int(request.form.get("qty", products[original].get("qty", 0)))
    except:
        qty = products[original].get("qty", 0)
    category = request.form.get("category", products[original].get("category", "")).strip()
    image_file = request.files.get("image")
    image_filename = products[original].get("image", "")

    if image_file and image_file.filename:
        image_filename = secure_filename(image_file.filename)
        image_file.save(os.path.join(UPLOAD_FOLDER, image_filename))

    sold_count = products[original].get("sold", 0)
    products.pop(original, None)
    products[new_name] = {
        "sprice": sprice,
        "bprice": bprice,
        "qty": qty,
        "category": category,
        "image": image_filename,
        "sold": sold_count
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

# ---------------- Run ----------------
if __name__ == "__main__":
    # Ensure files exist and defaults are saved
    save_products(products)
    save_sales(load_sales())
    save_users(load_users())
    app.run(debug=True)