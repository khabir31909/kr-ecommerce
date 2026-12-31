import os
import sqlite3
import secrets
import string
from functools import wraps

from flask import (
    Flask, request, redirect, url_for, session, flash,
    render_template_string, abort
)
from werkzeug.security import generate_password_hash, check_password_hash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get(
    "KR_DB_PATH",
    os.path.join(APP_DIR, "kr_ecommerce.sqlite3")
)

app = Flask(__name__)
app.secret_key = os.environ.get(
    "KR_SECRET_KEY",
    "change-this-secret-key-before-public-launch"
)

# প্রথম অ্যাডমিন বানাতে নিচের লাইনে নিজের নিবন্ধিত ১১ সংখ্যার নম্বর বসান।
# অ্যাডমিন তৈরি হওয়ার পর নম্বরটি আবার 01XXXXXXXXX করে দিন।
ADMIN_PHONE = os.environ.get("KR_ADMIN_PHONE", "01XXXXXXXXX").strip()


def db():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c


def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS members(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kr_id TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            phone TEXT UNIQUE NOT NULL,
            pin_hash TEXT NOT NULL,
            referrer_id INTEGER REFERENCES members(id),
            is_admin INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            price REAL NOT NULL,
            cost REAL NOT NULL DEFAULT 0,
            stock INTEGER NOT NULL DEFAULT 0,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER REFERENCES members(id),
            product_id INTEGER REFERENCES products(id),
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            unit_cost REAL NOT NULL,
            status TEXT DEFAULT 'pending',
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            address TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS commissions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER UNIQUE REFERENCES orders(id),
            member_id INTEGER REFERENCES members(id),
            amount REAL NOT NULL,
            status TEXT DEFAULT 'approved',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        c.commit()


def bootstrap_admin():
    """Promote the matching registered account once, if no admin exists."""
    phone = ADMIN_PHONE.strip()
    if len(phone) != 11 or not phone.startswith("01"):
        return
    with db() as c:
        has_admin = c.execute(
            "SELECT 1 FROM members WHERE is_admin=1 LIMIT 1"
        ).fetchone()
        if not has_admin:
            c.execute(
                "UPDATE members SET is_admin=1 WHERE phone=?",
                (phone,)
            )
            c.commit()


def current_member():
    if "member_id" not in session:
        return None
    with db() as c:
        return c.execute(
            "SELECT * FROM members WHERE id=? AND active=1",
            (session["member_id"],)
        ).fetchone()


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_member():
            flash("আগে লগইন করুন।", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        member = current_member()
        if not member or not member["is_admin"]:
            abort(403)
        return f(*args, **kwargs)
    return wrapper


def new_kr_id(c):
    while True:
        code = "KR" + "".join(
            secrets.choice(string.digits) for _ in range(6)
        )
        exists = c.execute(
            "SELECT 1 FROM members WHERE kr_id=?", (code,)
        ).fetchone()
        if not exists:
            return code


BASE = """
<!doctype html>
<html lang="bn">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} | KR E-COMMERCE</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f4f7f5;color:#17251d;
font-family:system-ui,'Noto Sans Bengali',sans-serif}
header{background:#073d2a;color:white;padding:15px max(16px,calc((100% - 1050px)/2));
display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header a{color:white;text-decoration:none;margin-right:12px}
.wrap{max-width:1050px;margin:22px auto;padding:0 14px}
.card{background:white;border:1px solid #e0e9e3;border-radius:14px;
padding:18px;margin:12px 0;box-shadow:0 3px 12px #143b2410}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
h1,h2,h3{margin-top:5px}
input,textarea,select{width:100%;padding:12px;border:1px solid #cbd8cf;
border-radius:9px;margin:5px 0 12px;font:inherit}
button,.btn{background:#087449;color:white;border:0;border-radius:9px;
padding:11px 16px;font:inherit;text-decoration:none;display:inline-block;cursor:pointer}
.secondary{background:#e8f2ec;color:#145237}
.danger{background:#a52c2c}
.muted{color:#617166;font-size:14px}
table{width:100%;border-collapse:collapse;display:block;overflow-x:auto}
td,th{padding:9px;border-bottom:1px solid #e5ece7;text-align:left;font-size:14px}
.notice{padding:10px;border-radius:8px;background:#fff4d9;margin:10px 0}
.ok{background:#e3f7e9}.error{background:#ffe7e7}
.price{font-weight:700;color:#087449;font-size:20px}
footer{text-align:center;padding:24px;color:#718076}
@media(max-width:600px){header{display:block}header nav{margin-top:10px}
td,th{padding:6px;font-size:12px}}
</style>
</head>
<body>
<header>
<div><b>KR E-COMMERCE</b>
<div class="muted" style="color:#cce4d5">কেনাকাটা করুন • বিক্রি করুন • এগিয়ে যান</div>
</div>
<nav>
<a href="{{ url_for('home') }}">হোম</a>
<a href="{{ url_for('shop') }}">দোকান</a>
{% if member %}
<a href="{{ url_for('dashboard') }}">আমার ড্যাশবোর্ড</a>
{% if member['is_admin'] %}<a href="{{ url_for('admin') }}">অ্যাডমিন</a>{% endif %}
<a href="{{ url_for('logout') }}">লগআউট</a>
{% else %}
<a href="{{ url_for('register') }}">নিবন্ধন</a>
<a href="{{ url_for('login') }}">লগইন</a>
{% endif %}
</nav>
</header>
<main class="wrap">
{% for cat,msg in get_flashed_messages(with_categories=true) %}
<div class="notice {{ 'error' if cat=='error' else 'ok' }}">{{ msg }}</div>
{% endfor %}
{{ body|safe }}
</main>
<footer>© KR E-COMMERCE ·
<a style="color:#087449" target="_blank" rel="noopener"
href="https://wa.me/8801882231909">WhatsApp: 01882231909</a>
</footer>
</body>
</html>
"""


def page(title, body, **ctx):
    return render_template_string(
        BASE,
        title=title,
        body=render_template_string(body, **ctx),
        member=current_member()
    )


@app.route("/")
def home():
    with db() as c:
        products = c.execute(
            "SELECT * FROM products WHERE active=1 ORDER BY id DESC LIMIT 6"
        ).fetchall()
    return page("হোম", """
    <section class="card">
    <h1>স্বাগতম KR E-COMMERCE-এ</h1>
    <p>বিশ্বস্ত অনলাইন কেনাকাটা, সদস্য ড্যাশবোর্ড ও রেফারেল সুবিধা—এক প্ল্যাটফর্মে।</p>
    <a class="btn" href="{{ url_for('shop') }}">পণ্য দেখুন</a>
    <a class="btn secondary" href="{{ url_for('register') }}">সদস্য হোন</a>
    </section>
    <h2>নতুন পণ্য</h2>
    <div class="grid">
    {% for p in products %}
    <div class="card">
    <h3>{{ p.name }}</h3><p>{{ p.description }}</p>
    <div class="price">৳{{ '%.2f'|format(p.price) }}</div>
    <a class="btn" href="{{ url_for('order', product_id=p.id) }}">অর্ডার করুন</a>
    </div>
    {% else %}
    <p class="muted">এখনো পণ্য যোগ করা হয়নি। অ্যাডমিন প্যানেল থেকে পণ্য যোগ করুন।</p>
    {% endfor %}
    </div>
    """, products=products)


@app.route("/register", methods=["GET", "POST"])
def register():
    ref = request.args.get("ref", "").strip().upper()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        pin = request.form.get("pin", "")
        ref = request.form.get("ref", "").strip().upper()

        if not name or len(phone) != 11 or not phone.startswith("01") or len(pin) < 6:
            flash("নাম, সঠিক ১১ সংখ্যার মোবাইল নম্বর এবং কমপক্ষে ৬ সংখ্যার PIN দিন।", "error")
        else:
            with db() as c:
                exists = c.execute(
                    "SELECT 1 FROM members WHERE phone=?", (phone,)
                ).fetchone()
                if exists:
                    flash("এই মোবাইল নম্বরে অ্যাকাউন্ট আছে। লগইন করুন।", "error")
                else:
                    sponsor = c.execute(
                        "SELECT id FROM members WHERE kr_id=? AND active=1",
                        (ref,)
                    ).fetchone() if ref else None
                    cur = c.execute(
                        """INSERT INTO members
                        (kr_id,name,phone,pin_hash,referrer_id)
                        VALUES(?,?,?,?,?)""",
                        (new_kr_id(c), name, phone,
                         generate_password_hash(pin),
                         sponsor["id"] if sponsor else None)
                    )
                    session.clear()
                    session["member_id"] = cur.lastrowid
                    flash("নিবন্ধন সফল হয়েছে। আপনার KR ID ড্যাশবোর্ডে পাবেন।", "ok")
                    return redirect(url_for("dashboard"))

    return page("সদস্য নিবন্ধন", """
    <div class="card"><h1>সদস্য নিবন্ধন</h1>
    <form method="post">
    <label>আপনার নাম</label><input name="name" required maxlength="100">
    <label>মোবাইল নম্বর</label>
    <input name="phone" inputmode="numeric" pattern="01[0-9]{9}" maxlength="11" required>
    <label>কমপক্ষে ৬ সংখ্যার PIN</label>
    <input name="pin" type="password" minlength="6" required>
    <label>রেফারেল KR ID (ঐচ্ছিক)</label><input name="ref" value="{{ ref }}">
    <button>অ্যাকাউন্ট খুলুন</button>
    </form>
    <p class="muted">SMS OTP যাচাইকরণ এই সংস্করণে সংযুক্ত নয়।</p>
    </div>
    """, ref=ref)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        pin = request.form.get("pin", "")
        with db() as c:
            member = c.execute(
                "SELECT * FROM members WHERE phone=? AND active=1",
                (phone,)
            ).fetchone()
        if member and check_password_hash(member["pin_hash"], pin):
            session.clear()
            session["member_id"] = member["id"]
            return redirect(url_for("dashboard"))
        flash("মোবাইল নম্বর অথবা PIN সঠিক নয়।", "error")

    return page("লগইন", """
    <div class="card"><h1>সদস্য লগইন</h1>
    <form method="post">
    <label>মোবাইল নম্বর</label><input name="phone" inputmode="numeric" required>
    <label>PIN</label><input name="pin" type="password" required>
    <button>লগইন</button>
    </form></div>
    """)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required
def dashboard():
    member = current_member()
    with db() as c:
        refs = c.execute(
            "SELECT COUNT(*) n FROM members WHERE referrer_id=?",
            (member["id"],)
        ).fetchone()["n"]
        orders = c.execute(
            "SELECT * FROM orders WHERE member_id=? ORDER BY id DESC",
            (member["id"],)
        ).fetchall()
        commission = c.execute(
            """SELECT COALESCE(SUM(amount),0) n FROM commissions
            WHERE member_id=? AND status='approved'""",
            (member["id"],)
        ).fetchone()["n"]

    link = (
        request.url_root.rstrip("/")
        + url_for("register")
        + "?ref="
        + member["kr_id"]
    )
    return page("আমার ড্যাশবোর্ড", """
    <h1>স্বাগতম, {{ member.name }}</h1>
    <div class="grid">
    <div class="card"><div class="muted">আপনার KR ID</div><h2>{{ member.kr_id }}</h2></div>
    <div class="card"><div class="muted">রেফারেল সদস্য</div><h2>{{ refs }}</h2></div>
    <div class="card"><div class="muted">অনুমোদিত কমিশন</div>
    <h2>৳{{ '%.2f'|format(commission) }}</h2></div>
    </div>
    <div class="card"><h2>আপনার রেফারেল লিংক</h2>
    <input readonly value="{{ link }}" onclick="this.select()">
    <p class="muted">লিংকটি কপি করে শেয়ার করুন। যোগ্য অর্ডারের নিট লাভের ৫% কমিশন।</p>
    </div>
    <div class="card"><h2>আমার অর্ডার</h2>
    <table><tr><th>অর্ডার</th><th>পরিমাণ</th><th>অবস্থা</th><th>তারিখ</th></tr>
    {% for o in orders %}
    <tr><td>#{{ o.id }}</td><td>৳{{ '%.2f'|format(o.unit_price*o.quantity) }}</td>
    <td>{{ o.status }}</td><td>{{ o.created_at }}</td></tr>
    {% else %}<tr><td colspan="4">কোনো অর্ডার নেই।</td></tr>{% endfor %}
    </table></div>
    """, member=member, refs=refs, commission=commission, link=link, orders=orders)


@app.route("/shop")
def shop():
    with db() as c:
        products = c.execute(
            """SELECT * FROM products
            WHERE active=1 AND stock>0 ORDER BY id DESC"""
        ).fetchall()
    return page("দোকান", """
    <h1>আমাদের পণ্য</h1><div class="grid">
    {% for p in products %}
    <div class="card"><h3>{{ p.name }}</h3><p>{{ p.description }}</p>
    <div class="price">৳{{ '%.2f'|format(p.price) }}</div>
    <p class="muted">স্টক: {{ p.stock }}</p>
    <a class="btn" href="{{ url_for('order', product_id=p.id) }}">অর্ডার করুন</a>
    </div>
    {% else %}<p>এখন কোনো পণ্য উপলব্ধ নেই।</p>{% endfor %}
    </div>
    """, products=products)


@app.route("/order/<int:product_id>", methods=["GET", "POST"])
@login_required
def order(product_id):
    with db() as c:
        product = c.execute(
            "SELECT * FROM products WHERE id=? AND active=1",
            (product_id,)
        ).fetchone()
    if not product:
        abort(404)

    if request.method == "POST":
        try:
            quantity = int(request.form.get("quantity", "1"))
        except (TypeError, ValueError):
            quantity = 0

        customer_name = request.form.get("customer_name", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()

        if quantity < 1 or quantity > product["stock"]:
            flash("স্টক অনুযায়ী সঠিক পরিমাণ দিন।", "error")
        elif not customer_name or len(phone) != 11 or not phone.startswith("01") or not address:
            flash("নাম, সঠিক ১১ সংখ্যার মোবাইল নম্বর ও ঠিকানা দিন।", "error")
        else:
            member = current_member()
            with db() as c:
                cur = c.execute(
                    "UPDATE products SET stock=stock-? WHERE id=? AND stock>=?",
                    (quantity, product_id, quantity)
                )
                if cur.rowcount == 0:
                    flash("স্টক শেষ বা পর্যাপ্ত নয়।", "error")
                else:
                    c.execute(
                        """INSERT INTO orders
                        (member_id,product_id,quantity,unit_price,unit_cost,
                         customer_name,customer_phone,address)
                        VALUES(?,?,?,?,?,?,?,?)""",
                        (member["id"], product_id, quantity,
                         product["price"], product["cost"],
                         customer_name, phone, address)
                    )
                    order_id = c.execute(
                        "SELECT last_insert_rowid()"
                    ).fetchone()[0]
                    c.commit()
                    flash(f"অর্ডার #{order_id} গ্রহণ করা হয়েছে। অ্যাডমিন নিশ্চিত করবেন।", "ok")
                    return redirect(url_for("dashboard"))

    return page("অর্ডার", """
    <div class="card"><h1>{{ product.name }}</h1>
    <p>{{ product.description }}</p>
    <p class="price">৳{{ '%.2f'|format(product.price) }}</p>
    <form method="post">
    <label>পরিমাণ</label>
    <input name="quantity" type="number" min="1" max="{{ product.stock }}" value="1" required>
    <label>গ্রাহকের নাম</label><input name="customer_name" required>
    <label>মোবাইল নম্বর</label>
    <input name="phone" inputmode="numeric" pattern="01[0-9]{9}" required>
    <label>সম্পূর্ণ ঠিকানা</label><textarea name="address" required></textarea>
    <button>অর্ডার নিশ্চিত করুন</button>
    </form></div>
    """, product=product)


@app.route("/admin")
@admin_required
def admin():
    with db() as c:
        members = c.execute(
            """SELECT m.*,r.kr_id ref_code FROM members m
            LEFT JOIN members r ON m.referrer_id=r.id ORDER BY m.id DESC"""
        ).fetchall()
        orders = c.execute(
            """SELECT o.*,m.name member_name,p.name product_name
            FROM orders o LEFT JOIN members m ON m.id=o.member_id
            LEFT JOIN products p ON p.id=o.product_id ORDER BY o.id DESC"""
        ).fetchall()
        products = c.execute(
            "SELECT * FROM products ORDER BY id DESC"
        ).fetchall()
        commissions = c.execute(
            """SELECT c.*,m.kr_id,o.id oid FROM commissions c
            JOIN members m ON m.id=c.member_id
            JOIN orders o ON o.id=c.order_id ORDER BY c.id DESC"""
        ).fetchall()

    return page("অ্যাডমিন", """
    <h1>অ্যাডমিন প্যানেল</h1>
    <div class="card"><h2>নতুন পণ্য যোগ করুন</h2>
    <form method="post" action="{{ url_for('add_product') }}">
    <label>পণ্যের নাম</label><input name="name" required>
    <label>বিবরণ</label><textarea name="description"></textarea>
    <label>বিক্রয় মূল্য (৳)</label>
    <input name="price" type="number" min="0.01" step="0.01" required>
    <label>প্রতি ইউনিট ক্রয়/খরচ (৳)</label>
    <input name="cost" type="number" min="0" step="0.01" required>
    <label>স্টক</label><input name="stock" type="number" min="0" required>
    <button>পণ্য যোগ করুন</button>
    </form></div>

    <div class="card"><h2>পণ্য তালিকা</h2>
    <table><tr><th>পণ্য</th><th>বিক্রয়</th><th>খরচ</th><th>স্টক</th><th>অ্যাকশন</th></tr>
    {% for p in products %}<tr><td>{{ p.name }}</td><td>৳{{ p.price }}</td>
    <td>৳{{ p.cost }}</td><td>{{ p.stock }}</td><td>
    <form method="post" action="{{ url_for('toggle_product', pid=p.id) }}">
    <button class="secondary">{{ 'বন্ধ করুন' if p.active else 'চালু করুন' }}</button>
    </form></td></tr>{% endfor %}
    </table></div>

    <div class="card"><h2>অর্ডার পরিচালনা</h2>
    <table><tr><th>#</th><th>সদস্য/পণ্য</th><th>মোট</th><th>অবস্থা</th><th>পরিবর্তন</th></tr>
    {% for o in orders %}<tr><td>{{ o.id }}</td>
    <td>{{ o.member_name }} / {{ o.product_name }}</td>
    <td>৳{{ o.unit_price*o.quantity }}</td><td>{{ o.status }}</td><td>
    <form method="post" action="{{ url_for('set_order', oid=o.id) }}">
    <select name="status">
    {% for s in ['pending','confirmed','shipped','delivered','cancelled','returned'] %}
    <option value="{{ s }}" {{ 'selected' if o.status==s else '' }}>{{ s }}</option>
    {% endfor %}
    </select><button>সেভ</button></form></td></tr>{% endfor %}
    </table></div>

    <div class="card"><h2>সদস্য তালিকা</h2>
    <table><tr><th>KR ID</th><th>নাম</th><th>মোবাইল</th><th>রেফারার</th><th>অবস্থা</th><th>অ্যাকশন</th></tr>
    {% for m in members %}<tr><td>{{ m.kr_id }}</td><td>{{ m.name }}</td>
    <td>{{ m.phone }}</td><td>{{ m.ref_code or '—' }}</td>
    <td>{{ 'সক্রিয়' if m.active else 'বন্ধ' }}</td><td>
    {% if not m.is_admin %}
    <form method="post" action="{{ url_for('toggle_member', mid=m.id) }}">
    <button class="secondary">{{ 'বন্ধ' if m.active else 'চালু' }}</button>
    </form>{% else %}অ্যাডমিন{% endif %}
    </td></tr>{% endfor %}
    </table></div>

    <div class="card"><h2>কমিশন রেকর্ড</h2>
    <p>কমিশন = (বিক্রয় মূল্য − ইউনিট খরচ) × পরিমাণ × ৫%।
    ডেলিভারি সম্পন্ন হলে তৈরি হয়; বাতিল/ফেরত হলে বাতিল হয়।</p>
    <table><tr><th>অর্ডার</th><th>সদস্য</th><th>কমিশন</th><th>অবস্থা</th></tr>
    {% for x in commissions %}<tr><td>#{{ x.oid }}</td><td>{{ x.kr_id }}</td>
    <td>৳{{ '%.2f'|format(x.amount) }}</td><td>{{ x.status }}</td></tr>
    {% else %}<tr><td colspan="4">এখনো কমিশন নেই।</td></tr>{% endfor %}
    </table></div>
    """, members=members, orders=orders, products=products, commissions=commissions)


@app.route("/admin/product/add", methods=["POST"])
@admin_required
def add_product():
    try:
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        price = float(request.form["price"])
        cost = float(request.form["cost"])
        stock = int(request.form["stock"])
        if not name or price <= 0 or cost < 0 or stock < 0:
            raise ValueError
        with db() as c:
            c.execute(
                """INSERT INTO products(name,description,price,cost,stock)
                VALUES(?,?,?,?,?)""",
                (name, description, price, cost, stock)
            )
        flash("পণ্য যোগ হয়েছে।", "ok")
    except (ValueError, KeyError):
        flash("পণ্যের তথ্য সঠিকভাবে দিন।", "error")
    return redirect(url_for("admin"))


@app.route("/admin/product/<int:pid>/toggle", methods=["POST"])
@admin_required
def toggle_product(pid):
    with db() as c:
        c.execute(
            "UPDATE products SET active=1-active WHERE id=?", (pid,)
        )
    return redirect(url_for("admin"))


@app.route("/admin/member/<int:mid>/toggle", methods=["POST"])
@admin_required
def toggle_member(mid):
    with db() as c:
        c.execute(
            "UPDATE members SET active=1-active WHERE id=? AND is_admin=0",
            (mid,)
        )
    return redirect(url_for("admin"))


@app.route("/admin/order/<int:oid>/status", methods=["POST"])
@admin_required
def set_order(oid):
    status = request.form.get("status")
    allowed = {
        "pending", "confirmed", "shipped",
        "delivered", "cancelled", "returned"
    }
    if status not in allowed:
        abort(400)

    with db() as c:
        order_row = c.execute(
            "SELECT * FROM orders WHERE id=?", (oid,)
        ).fetchone()
        if not order_row:
            abort(404)

        old_status = order_row["status"]
        was_cancelled = old_status in ("cancelled", "returned")
        will_cancel = status in ("cancelled", "returned")

        # Cancel/return হলে স্টক ফেরত; পরে আবার চালু করলে স্টক পুনরায় কমে।
        if will_cancel and not was_cancelled:
            c.execute(
                "UPDATE products SET stock=stock+? WHERE id=?",
                (order_row["quantity"], order_row["product_id"])
            )
        elif was_cancelled and not will_cancel:
            cur = c.execute(
                """UPDATE products SET stock=stock-?
                WHERE id=? AND stock>=?""",
                (order_row["quantity"], order_row["product_id"],
                 order_row["quantity"])
            )
            if cur.rowcount == 0:
                flash("স্টক পর্যাপ্ত নয়; অর্ডার পুনরায় চালু করা যায়নি।", "error")
                return redirect(url_for("admin"))

        c.execute(
            "UPDATE orders SET status=? WHERE id=?", (status, oid)
        )

        if will_cancel:
            c.execute(
                "UPDATE commissions SET status='reversed' WHERE order_id=?",
                (oid,)
            )
        elif status == "delivered":
            ref = c.execute(
                "SELECT referrer_id FROM members WHERE id=?",
                (order_row["member_id"],)
            ).fetchone()
            if ref and ref["referrer_id"]:
                profit = max(
                    0,
                    (order_row["unit_price"] - order_row["unit_cost"])
                    * order_row["quantity"]
                )
                amount = round(profit * 0.05, 2)
                if amount > 0:
                    c.execute(
                        """INSERT INTO commissions(order_id,member_id,amount,status)
                        VALUES(?,?,?,'approved')
                        ON CONFLICT(order_id) DO UPDATE SET
                        member_id=excluded.member_id,
                        amount=excluded.amount,
                        status='approved'""",
                        (oid, ref["referrer_id"], amount)
                    )
        c.commit()

    flash("অর্ডারের অবস্থা আপডেট হয়েছে।", "ok")
    return redirect(url_for("admin"))


@app.cli.command("init-db")
def init_db_command():
    init_db()
    print("Database initialized.")


# Initialize database when imported by Gunicorn on the hosting platform.
init_db()
bootstrap_admin()

   if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "5000")),
        debug=False
    )
