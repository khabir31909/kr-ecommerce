import os
import sqlite3
import secrets
import string
from functools import wraps
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from flask import (
    Flask, request, redirect, url_for, session, flash,
    render_template_string, abort, send_from_directory, send_file
)
from io import BytesIO
from datetime import datetime

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("KR_DB_PATH", os.path.join(APP_DIR, "kr_ecommerce.sqlite3"))
UPLOAD_DIR = os.path.join(APP_DIR, "uploads")
PRIVATE_UPLOAD_DIR = os.path.join(APP_DIR, "private_uploads")
os.makedirs(PRIVATE_UPLOAD_DIR, exist_ok=True)
ADMIN_PHONE = os.environ.get("KR_ADMIN_PHONE", "01636078308").strip()
OWNER_PHONE = os.environ.get("KR_OWNER_PHONE", "").strip()
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
PRODUCT_CATEGORIES = ("Garments", "Electronics", "Cosmetics", "Consumer", "Food Supplement")

app = Flask(__name__)
app.secret_key = os.environ.get("KR_SECRET_KEY", "change-this-secret-key-before-public-launch")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
os.makedirs(UPLOAD_DIR, exist_ok=True)


def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def table_columns(conn, table):
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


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
            is_admin INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            price REAL NOT NULL,
            cost REAL NOT NULL DEFAULT 0,
            stock INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            image TEXT DEFAULT '',
            category TEXT NOT NULL DEFAULT 'Consumer',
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
        CREATE TABLE IF NOT EXISTS commission_entries(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL REFERENCES orders(id),
            member_id INTEGER REFERENCES members(id),
            commission_key TEXT NOT NULL,
            generation INTEGER,
            amount REAL NOT NULL,
            status TEXT DEFAULT 'approved',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(order_id, commission_key)
        );
        CREATE TABLE IF NOT EXISTS expenses(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            amount REAL NOT NULL CHECK(amount >= 0),
            note TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS app_settings(
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS notifications(
            id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER NOT NULL REFERENCES members(id),
            title TEXT NOT NULL, message TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS admin_audit(
            id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id INTEGER, action TEXT NOT NULL,
            details TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS coupons(
            id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL,
            discount_type TEXT NOT NULL CHECK(discount_type IN ('percent','fixed')),
            discount_value REAL NOT NULL CHECK(discount_value>0), min_order REAL NOT NULL DEFAULT 0,
            max_uses INTEGER NOT NULL DEFAULT 0, used_count INTEGER NOT NULL DEFAULT 0,
            starts_at TEXT DEFAULT '', expires_at TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS product_reviews(
            id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER UNIQUE NOT NULL REFERENCES orders(id),
            product_id INTEGER NOT NULL REFERENCES products(id), member_id INTEGER NOT NULL REFERENCES members(id),
            rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5), review TEXT NOT NULL DEFAULT '',
            photo TEXT DEFAULT '', visible INTEGER NOT NULL DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS support_messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER NOT NULL REFERENCES members(id),
            sender_role TEXT NOT NULL CHECK(sender_role IN ('member','admin')), message TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS wallet_ledger(
            id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER NOT NULL REFERENCES members(id),
            entry_type TEXT NOT NULL, amount REAL NOT NULL CHECK(amount>0), reference TEXT UNIQUE,
            status TEXT NOT NULL DEFAULT 'pending', note TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS order_status_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(id),
            old_status TEXT, new_status TEXT NOT NULL, note TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS login_attempts(
            id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT NOT NULL, success INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        c.executescript("""
        CREATE TABLE IF NOT EXISTS rank_applications(
            id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER NOT NULL REFERENCES members(id),
            requested_rank TEXT NOT NULL, nid_front TEXT NOT NULL, nid_back TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', admin_note TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, reviewed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS withdrawals(
            id INTEGER PRIMARY KEY AUTOINCREMENT, member_id INTEGER NOT NULL REFERENCES members(id),
            amount REAL NOT NULL CHECK(amount>0), method TEXT NOT NULL, account_number TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', admin_note TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, reviewed_at TEXT
        );
        """)
        # Add missing columns without deleting existing records.
        migrations = {
            "members": {
                "is_admin": "INTEGER NOT NULL DEFAULT 0",
                "active": "INTEGER NOT NULL DEFAULT 1",
                "rank": "TEXT NOT NULL DEFAULT ''",
                "profile_image": "TEXT NOT NULL DEFAULT ''",
                "language": "TEXT NOT NULL DEFAULT 'bn'",
                # Separate purchase qualification from account access/admin disable.
                "purchase_qualified": "INTEGER NOT NULL DEFAULT 0",
            },
            "products": {
                "active": "INTEGER NOT NULL DEFAULT 1",
                "image": "TEXT DEFAULT ''",
                "description": "TEXT DEFAULT ''",
                "cost": "REAL NOT NULL DEFAULT 0",
                "category": "TEXT NOT NULL DEFAULT 'Consumer'",
            },
            "orders": {
                "unit_cost": "REAL NOT NULL DEFAULT 0",
                "status": "TEXT DEFAULT 'pending'",
                "payment_method": "TEXT NOT NULL DEFAULT 'cod'",
                "payment_number": "TEXT DEFAULT ''",
                "payment_txn": "TEXT DEFAULT ''",
                "delivery_charge": "REAL NOT NULL DEFAULT 0",
                "courier_name": "TEXT NOT NULL DEFAULT ''",
                "courier_tracking": "TEXT NOT NULL DEFAULT ''",
                "coupon_code": "TEXT NOT NULL DEFAULT ''",
                "service_charge": "REAL NOT NULL DEFAULT 0",
                "advertiser_id": "INTEGER REFERENCES members(id)",
            },
        }
        for table, columns in migrations.items():
            existing = table_columns(c, table)
            for column, definition in columns.items():
                if column not in existing:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        # Backfill purchase qualification without changing the existing account
        # access flag. Only successfully delivered product value is counted;
        # delivery and service charges are intentionally excluded.
        c.execute("""
            UPDATE members
            SET purchase_qualified = CASE WHEN COALESCE((
                SELECT SUM(o.unit_price * o.quantity)
                FROM orders o
                WHERE o.member_id = members.id AND lower(o.status) = 'delivered'
            ), 0) >= 1000 THEN 1 ELSE 0 END
        """)
        # Preserve legacy direct-referral commission history as generation 1.
        c.execute("""
            INSERT OR IGNORE INTO commission_entries
            (order_id, member_id, commission_key, generation, amount, status, created_at)
            SELECT order_id, member_id, 'legacy_generation_1', 1, amount, status, created_at
            FROM commissions
            WHERE order_id IS NOT NULL
        """)
        c.commit()


def bootstrap_admin():
    phone = ADMIN_PHONE
    if len(phone) != 11 or not phone.startswith("01") or not phone.isdigit():
        return
    with db() as c:
        member = c.execute(
            "SELECT id FROM members WHERE phone=? AND active=1", (phone,)
        ).fetchone()
        if member:
            c.execute("UPDATE members SET is_admin=1 WHERE id=?", (member["id"],))
        if OWNER_PHONE and len(OWNER_PHONE) == 11 and OWNER_PHONE.startswith("01") and OWNER_PHONE.isdigit():
            owner = c.execute("SELECT id FROM members WHERE phone=? AND active=1", (OWNER_PHONE,)).fetchone()
            if owner:
                c.execute("UPDATE members SET is_admin=1 WHERE id=?", (owner["id"],))


def get_setting(conn, key, default=""):
    row = conn.execute("SELECT setting_value FROM app_settings WHERE setting_key=?", (key,)).fetchone()
    return row["setting_value"] if row else default


def current_member():
    member_id = session.get("member_id")
    if not member_id:
        return None
    with db() as c:
        return c.execute(
            "SELECT * FROM members WHERE id=? AND active=1", (member_id,)
        ).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_member():
            flash("এই কাজের জন্য আগে লগইন করুন।", "error")
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapped


def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        member = current_member()
        if not member or not member["is_admin"]:
            abort(403)
        return fn(*args, **kwargs)
    return wrapped


def owner_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        member = current_member()
        if not member or not OWNER_PHONE or member["phone"] != OWNER_PHONE:
            abort(403)
        return fn(*args, **kwargs)
    return wrapped


def audit(conn, action, details=""):
    actor = current_member()
    conn.execute("INSERT INTO admin_audit(actor_id,action,details) VALUES(?,?,?)",
                 (actor["id"] if actor else None, action, details[:500]))


def notify_member(conn, member_id, title, message):
    if member_id:
        conn.execute("INSERT INTO notifications(member_id,title,message) VALUES(?,?,?)",
                      (member_id, title[:120], message[:1000]))


def save_profile_image(file):
    if not file or not file.filename:
        return ""
    filename = secure_filename(file.filename)
    if "." not in filename or filename.rsplit(".", 1)[1].lower() not in {"png", "jpg", "jpeg", "webp"}:
        raise ValueError("শুধু JPG, PNG বা WEBP ছবি দিন।")
    ext = filename.rsplit(".", 1)[1].lower()
    stored = "profile_" + secrets.token_hex(16) + "." + ext
    file.save(os.path.join(UPLOAD_DIR, stored))
    return stored


def new_kr_id(conn):
    while True:
        value = "KR" + "".join(secrets.choice(string.digits) for _ in range(6))
        if not conn.execute("SELECT 1 FROM members WHERE kr_id=?", (value,)).fetchone():
            return value


def save_product_image(file):
    if not file or not file.filename:
        return ""
    filename = secure_filename(file.filename)
    if "." not in filename or filename.rsplit(".", 1)[1].lower() not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("শুধু JPG, PNG, WEBP বা GIF ছবি দিন।")
    ext = filename.rsplit(".", 1)[1].lower()
    stored = secrets.token_hex(16) + "." + ext
    file.save(os.path.join(UPLOAD_DIR, stored))
    return stored


RANKS = ["Starter", "Bronze", "Silver", "Gold", "Platinum", "Diamond"]
RANK_RATE = {"Starter": 0.010, "Bronze": 0.010, "Silver": 0.008,
             "Gold": 0.007, "Platinum": 0.006, "Diamond": 0.005}

def calculate_order_commissions(conn, order_row):
    """Allocate delivery-earned commissions from net product profit.

    Advertiser 5% is a sub-allocation of the 35.4% reserve/incentive pool;
    it is not deducted from buyer, referral, rank, or company rates.
    """
    oid = order_row["id"]
    conn.execute("DELETE FROM commission_entries WHERE order_id=?", (oid,))
    conn.execute("UPDATE commissions SET status='reversed' WHERE order_id=?", (oid,))
    profit = max(0.0, (float(order_row["unit_price"])-float(order_row["unit_cost"])) * int(order_row["quantity"]))
    if profit <= 0:
        return
    buyer_id = order_row["member_id"]
    buyer_qualified = False
    if buyer_id:
        buyer = conn.execute("SELECT active, purchase_qualified FROM members WHERE id=?", (buyer_id,)).fetchone()
        buyer_qualified = bool(buyer and buyer["active"] and buyer["purchase_qualified"])
        if buyer_qualified:
            conn.execute("INSERT INTO commission_entries(order_id,member_id,commission_key,generation,amount,status) VALUES(?,?,?,0,?,'approved')",
                         (oid, buyer_id, "buyer_5_percent", round(profit*0.05,2)))
        ancestors=[]; current=buyer_id; visited={buyer_id}
        try:
            max_generations = int(get_setting(conn, "commission_generation_count", "10"))
        except (TypeError, ValueError):
            max_generations = 10
        max_generations = max(1, min(20, max_generations))
        for _ in range(max_generations):
            row=conn.execute("SELECT referrer_id FROM members WHERE id=?",(current,)).fetchone()
            aid=row["referrer_id"] if row else None
            if not aid or aid in visited: break
            visited.add(aid); ancestors.append(aid); current=aid
        if ancestors:
            conn.execute("INSERT INTO commission_entries(order_id,member_id,commission_key,generation,amount,status) VALUES(?,?,?,1,?,'approved')",
                         (oid, ancestors[0], "generation_1_5_percent", round(profit*0.05,2)))
            if max_generations > 1 and len(ancestors) > 1:
                share=0.10/(max_generations-1)
                for gen, aid in enumerate(ancestors[1:], start=2):
                    conn.execute("INSERT INTO commission_entries(order_id,member_id,commission_key,generation,amount,status) VALUES(?,?,?,?,?,'approved')",
                                 (oid, aid, f"generation_{gen}_share", gen, round(profit*share,2)))
    # Advertiser's 5% is funded from the 35.4% reserve, leaving 30.4% reserve.
    advertiser_id = order_row["advertiser_id"] if "advertiser_id" in order_row.keys() else None
    if advertiser_id:
        advertiser = conn.execute("SELECT id, active FROM members WHERE id=?", (advertiser_id,)).fetchone()
        if advertiser and advertiser["active"] and advertiser["id"] != buyer_id:
            conn.execute("INSERT INTO commission_entries(order_id,member_id,commission_key,generation,amount,status) VALUES(?,?,?,NULL,?,'approved')",
                         (oid, advertiser_id, "advertiser_5_percent_from_reserve", round(profit*0.05,2)))
    # Eligible rank holders on buyer's upline; total rank allocation is capped at 4.6%.
    eligible=[]; current=buyer_id; visited=set()
    while current:
        row=conn.execute("SELECT referrer_id FROM members WHERE id=?",(current,)).fetchone()
        current=row["referrer_id"] if row else None
        if not current or current in visited: break
        visited.add(current)
        m=conn.execute("SELECT rank FROM members WHERE id=? AND active=1",(current,)).fetchone()
        rank=m["rank"] if m else ""
        if rank in RANK_RATE: eligible.append((current,rank,RANK_RATE[rank]))
    total_rate=sum(x[2] for x in eligible)
    if total_rate>0:
        scale=min(1.0,0.046/total_rate)
        for mid,rank,rate in eligible:
            amount=round(profit*rate*scale,2)
            if amount>0:
                conn.execute("INSERT INTO commission_entries(order_id,member_id,commission_key,generation,amount,status) VALUES(?,?,?,NULL,?,'approved')",
                             (oid,mid,"rank_"+rank.lower(),amount))


def refresh_member_purchase_qualification(conn, member_id):
    """Recompute the ৳1,000 delivered-product threshold across all orders."""
    if not member_id:
        return False
    total = conn.execute("""
        SELECT COALESCE(SUM(unit_price * quantity), 0) AS total
        FROM orders WHERE member_id=? AND lower(status)='delivered'
    """, (member_id,)).fetchone()["total"]
    qualified = 1 if float(total or 0) >= 1000 else 0
    conn.execute("UPDATE members SET purchase_qualified=? WHERE id=?", (qualified, member_id))
    return bool(qualified)

def active_customers_in_branch(conn, root_id):
    return conn.execute("""SELECT COUNT(DISTINCT m.id) n FROM members m
        WHERE m.active=1 AND m.purchase_qualified=1
        AND m.id IN (WITH RECURSIVE tree(id) AS (SELECT ? UNION ALL SELECT x.id FROM members x JOIN tree t ON x.referrer_id=t.id) SELECT id FROM tree)
    """, (root_id,)).fetchone()["n"]

def rank_qualification(conn, member_id):
    branches=conn.execute("SELECT id FROM members WHERE referrer_id=? AND active=1",(member_id,)).fetchall()
    branch_ids=[x["id"] for x in branches]
    if len(branch_ids)<3: return ""
    counts=[]
    for bid in branch_ids:
        counts.append(active_customers_in_branch(conn,bid))
    if sum(1 for n in counts if n>=10)>=3: best="Starter"
    else: best=""
    # Higher ranks require 3 qualifying members of the immediately lower rank
    # within each of three distinct direct-referral branches.
    lower="Starter"
    for rank in RANKS[1:]:
        qualified_branches=0
        for bid in branch_ids:
            q=conn.execute("""WITH RECURSIVE tree(id) AS (SELECT ? UNION ALL SELECT m.id FROM members m JOIN tree t ON m.referrer_id=t.id)
                SELECT COUNT(*) n FROM members WHERE id IN (SELECT id FROM tree) AND rank=? AND active=1""",(bid,lower)).fetchone()["n"]
            if q>=3: qualified_branches+=1
        if qualified_branches>=3: best=rank
        else: break
        lower=rank
    return best


def reverse_order_commissions(conn, order_id):
    conn.execute(
        "UPDATE commission_entries SET status='reversed' WHERE order_id=?", (order_id,)
    )
    conn.execute(
        "UPDATE commissions SET status='reversed' WHERE order_id=?", (order_id,)
    )


BASE = """
<!doctype html><html lang="bn"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="google-site-verification" content="j4D5qpLoVbPHF2hOi_1yCubN3BIZmxoL1K4l9ykhLJk" />
<title>{{ title }} | KR E-COMMERCE</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f7f5;color:#17251d;font-family:system-ui,'Noto Sans Bengali',sans-serif}
header{background:#073d2a;color:white;padding:15px max(16px,calc((100% - 1050px)/2));display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header a{color:white;text-decoration:none;margin-right:12px}.wrap{max-width:1050px;margin:22px auto;padding:0 14px}
.card{background:white;border:1px solid #e0e9e3;border-radius:14px;padding:18px;margin:12px 0;box-shadow:0 3px 12px #143b2410}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}h1,h2,h3{margin-top:5px}
input,textarea,select{width:100%;padding:12px;border:1px solid #cbd8cf;border-radius:9px;margin:5px 0 12px;font:inherit}
button,.btn{background:#087449;color:white;border:0;border-radius:9px;padding:11px 16px;font:inherit;text-decoration:none;display:inline-block;cursor:pointer}
.secondary{background:#e8f2ec;color:#145237}.danger{background:#a52c2c}.muted{color:#617166;font-size:14px}
table{width:100%;border-collapse:collapse;display:block;overflow-x:auto}td,th{padding:9px;border-bottom:1px solid #e5ece7;text-align:left;font-size:14px}
.notice{padding:10px;border-radius:8px;background:#fff4d9;margin:10px 0}.ok{background:#e3f7e9}.error{background:#ffe7e7}
.price{font-weight:700;color:#087449;font-size:20px}footer{text-align:center;padding:24px;color:#718076}
@media(max-width:600px){header{display:block}header nav{margin-top:10px}td,th{padding:6px;font-size:12px}}
</style></head><body><header><div><b>KR E-COMMERCE</b><div class="muted" style="color:#cce4d5">কেনাকাটা করুন • বিক্রি করুন • এগিয়ে যান</div></div>
<nav><a href="{{ url_for('home') }}">হোম</a><a href="{{ url_for('shop') }}">দোকান</a>
{% if member %}<a href="{{ url_for('dashboard') }}">ড্যাশবোর্ড</a>{% if member['is_admin'] %}<a href="{{ url_for('admin') }}">অ্যাডমিন</a>{% endif %}{% if owner_phone and member['phone']==owner_phone %}<a href="{{ url_for('owner_dashboard') }}">মালিক</a>{% endif %}<a href="{{ url_for('logout') }}">লগআউট</a>
{% else %}<a href="{{ url_for('register') }}">নিবন্ধন</a><a href="{{ url_for('login') }}">লগইন</a>{% endif %}</nav></header>
<main class="wrap">{% for cat,msg in get_flashed_messages(with_categories=true) %}<div class="notice {{ 'error' if cat=='error' else 'ok' }}">{{ msg }}</div>{% endfor %}{{ body|safe }}</main>
<footer>© KR E-COMMERCE</footer></body></html>
"""


def page(title, body, **ctx):
    return render_template_string(
        BASE, title=title, body=render_template_string(body, **ctx),
        member=current_member(), owner_phone=OWNER_PHONE
    )


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


@app.route("/")
def home():
    with db() as c:
        products = c.execute(
            "SELECT * FROM products WHERE active=1 ORDER BY id DESC LIMIT 6"
        ).fetchall()
        headline = get_setting(c, "home_headline", "স্বাগতম KR E-COMMERCE-এ")
        ad_text = get_setting(c, "home_ad_text", "")
        ad_link = get_setting(c, "home_ad_link", "")
    return page("হোম", """
    {% if ad_text %}<section class="card" style="border:2px solid #d7a63c;text-align:center"><b>বিজ্ঞাপন</b><p>{{ ad_text }}</p>{% if ad_link %}<a class="btn" href="{{ ad_link }}" target="_blank" rel="noopener">বিস্তারিত</a>{% endif %}</section>{% endif %}
    <section class="card"><h1>{{ headline }}</h1>
    <p>বিশ্বস্ত অনলাইন কেনাকাটা, সদস্য ড্যাশবোর্ড ও রেফারেল সুবিধা—এক প্ল্যাটফর্মে।</p>
    <a class="btn" href="{{ url_for('shop') }}">পণ্য দেখুন</a>
    <a class="btn secondary" href="{{ url_for('register') }}">সদস্য হোন</a></section>
    <h2>নতুন পণ্য</h2><div class="grid">{% for p in products %}<div class="card">
    {% if p.image %}<img src="{{ url_for('uploaded_file',filename=p.image) }}" style="width:100%;max-height:220px;object-fit:cover">{% endif %}
    <h3>{{ p.name }}</h3><p>{{ p.description }}</p><div class="price">৳{{ '%.2f'|format(p.price) }}</div>
    <a class="btn" href="{{ url_for('order',product_id=p.id) }}">অর্ডার করুন</a></div>
    {% else %}<p class="muted">এখনো পণ্য যোগ করা হয়নি।</p>{% endfor %}</div>
    """, products=products, headline=headline, ad_text=ad_text, ad_link=ad_link)


@app.route("/register", methods=["GET", "POST"])
def register():
    ref = (request.args.get("ref", "").strip().upper() or session.get("ad_referrer_kr_id", "").strip().upper())
    if ref: session["ad_referrer_kr_id"] = ref
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        pin = request.form.get("pin", "")
        ref = (request.form.get("ref", "").strip().upper() or session.get("ad_referrer_kr_id", "").strip().upper())
        if not name or len(phone) != 11 or not phone.startswith("01") or not phone.isdigit() or len(pin) < 6:
            flash("নাম, সঠিক ১১ সংখ্যার মোবাইল নম্বর এবং কমপক্ষে ৬ অক্ষরের PIN দিন।", "error")
        else:
            with db() as c:
                exists = c.execute("SELECT 1 FROM members WHERE phone=?", (phone,)).fetchone()
                if exists:
                    flash("এই মোবাইল নম্বরে অ্যাকাউন্ট আছে। লগইন করুন।", "error")
                else:
                    sponsor = c.execute(
                        "SELECT id FROM members WHERE kr_id=? AND active=1", (ref,)
                    ).fetchone() if ref else None
                    cur = c.execute("""
                        INSERT INTO members(kr_id,name,phone,pin_hash,referrer_id)
                        VALUES(?,?,?,?,?)
                    """, (new_kr_id(c), name, phone, generate_password_hash(pin),
                          sponsor["id"] if sponsor else None))
                    if phone == ADMIN_PHONE:
                        has_admin = c.execute(
                            "SELECT 1 FROM members WHERE is_admin=1 LIMIT 1"
                        ).fetchone()
                        if not has_admin:
                            c.execute("UPDATE members SET is_admin=1 WHERE id=?", (cur.lastrowid,))
                    session.clear()
                    session["member_id"] = cur.lastrowid
                    flash("নিবন্ধন সফল হয়েছে। আপনার KR ID ড্যাশবোর্ডে পাবেন।", "ok")
                    return redirect(url_for("dashboard"))
    return page("সদস্য নিবন্ধন", """
    <div class="card"><h1>সদস্য নিবন্ধন</h1><form method="post">
    <label>আপনার নাম</label><input name="name" required maxlength="100">
    <label>মোবাইল নম্বর</label><input name="phone" inputmode="numeric" pattern="01[0-9]{9}" maxlength="11" required>
    <label>কমপক্ষে ৬ অক্ষরের PIN</label><input name="pin" type="password" minlength="6" required>
    <label>রেফারেল KR ID (ঐচ্ছিক)</label><input name="ref" value="{{ ref }}"><button>অ্যাকাউন্ট খুলুন</button></form>
    <p class="muted">SMS OTP যাচাইকরণ সংযুক্ত নয়।</p></div>
    """, ref=ref)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        pin = request.form.get("pin", "")
        with db() as c:
            recent = c.execute("SELECT COUNT(*) n FROM login_attempts WHERE phone=? AND success=0 AND created_at >= datetime('now','-15 minutes')", (phone,)).fetchone()["n"]
            member = c.execute("SELECT * FROM members WHERE phone=? AND active=1", (phone,)).fetchone()
            if recent >= 8:
                member = None
                flash("অনেকবার ভুল চেষ্টা হয়েছে। ১৫ মিনিট পরে চেষ্টা করুন।", "error")
        if member and check_password_hash(member["pin_hash"], pin):
            with db() as c: c.execute("INSERT INTO login_attempts(phone,success) VALUES(?,1)",(phone,))
            session.clear()
            session["member_id"] = member["id"]
            return redirect(url_for("admin" if member["is_admin"] else "dashboard"))
        else:
            with db() as c: c.execute("INSERT INTO login_attempts(phone,success) VALUES(?,0)",(phone,))
            flash("মোবাইল নম্বর অথবা PIN সঠিক নয়।", "error")
    return page("লগইন", """
    <div class="card"><h1>সদস্য লগইন</h1><form method="post">
    <label>মোবাইল নম্বর</label><input name="phone" inputmode="numeric" required>
    <label>PIN</label><input name="pin" type="password" required><button>লগইন</button>
    </form></div>""")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required
def dashboard():
    member = current_member()
    with db() as c:
        refs = c.execute("SELECT COUNT(*) n FROM members WHERE referrer_id=?", (member["id"],)).fetchone()["n"]
        referred = c.execute(
            "SELECT kr_id,name,phone,active,created_at FROM members WHERE referrer_id=? ORDER BY id DESC",
            (member["id"],)
        ).fetchall()
        orders = c.execute("SELECT * FROM orders WHERE member_id=? ORDER BY id DESC", (member["id"],)).fetchall()
        commission = c.execute("""
            SELECT COALESCE(SUM(amount),0) n FROM commission_entries
            WHERE member_id=? AND status='approved'
        """, (member["id"],)).fetchone()["n"]
        notifications = c.execute("SELECT * FROM notifications WHERE member_id=? ORDER BY id DESC LIMIT 30", (member["id"],)).fetchall()
    link = request.url_root.rstrip("/") + url_for("register") + "?ref=" + member["kr_id"]
    return page("ড্যাশবোর্ড", """
    <h1>স্বাগতম, {{ member.name }}</h1>
    <div class="card"><h2>প্রোফাইল ছবি</h2>{% if member.profile_image %}<img src="{{ url_for('uploaded_file',filename=member.profile_image) }}" style="width:90px;height:90px;border-radius:50%;object-fit:cover">{% endif %}<form method="post" enctype="multipart/form-data" action="{{ url_for('profile_update') }}"><input type="file" name="profile_image" accept="image/png,image/jpeg,image/webp" required><button>ছবি আপলোড করুন</button></form></div>
    <div class="card"><h2>নোটিফিকেশন</h2>{% for n in notifications %}<p><b>{{ n.title }}</b> — {{ n.message }} <span class="muted">{{ n.created_at }}</span></p>{% else %}<p>নতুন নোটিফিকেশন নেই।</p>{% endfor %}</div>
    <div class="grid">
    <div class="card"><div class="muted">আপনার KR ID</div><h2>{{ member.kr_id }}</h2></div>
    <div class="card"><div class="muted">রেফারেল সদস্য</div><h2>{{ refs }}</h2></div>
    <div class="card"><div class="muted">মোট অনুমোদিত কমিশন</div><h2>৳{{ '%.2f'|format(commission) }}</h2></div></div>
    <div class="card"><h2>আপনার রেফারেল লিংক</h2><input readonly value="{{ link }}" onclick="this.select()">
    <p class="muted">নিট লাভের ৫% অর্ডারকারী, ৫% প্রথম রেফারার এবং ২য়–১০ম প্রজন্মে মোট ১০% ভাগ হয়। পদবি কমিশনের সম্মিলিত সীমা ৪.৬%।</p></div>
    <div class="card"><h2>আমার রেফার করা সদস্য ({{ refs }})</h2>
    <table><tr><th>KR ID</th><th>নাম</th><th>মোবাইল</th><th>তারিখ</th><th>অবস্থা</th></tr>
    {% for r in referred %}<tr><td>{{ r.kr_id }}</td><td>{{ r.name }}</td><td>{{ r.phone }}</td><td>{{ r.created_at }}</td><td>{{ 'সক্রিয়' if r.active else 'বন্ধ' }}</td></tr>
    {% else %}<tr><td colspan="5">এখনো কেউ যোগ দেয়নি।</td></tr>{% endfor %}</table></div>
    <div class="card"><h2>সদস্য সুবিধা</h2><a class="btn" href="{{ url_for('rank_apply') }}">পদবির আবেদন</a> <a class="btn secondary" href="{{ url_for('withdraw') }}">কমিশন উত্তোলন</a> <a class="btn" href="{{ url_for('wallet') }}">ওয়ালেট</a> <a class="btn" href="{{ url_for('member_support_chat') }}">সাপোর্ট</a> <a class="btn" href="{{ url_for('leaderboard') }}">লিডারবোর্ড</a> <a class="btn" href="{{ url_for('qr_referral') }}">রেফারেল QR</a> <a class="btn secondary" href="{{ url_for('set_language',lang='en') }}">English</a></div>
    <div class="card"><h2>আমার অর্ডার</h2><table><tr><th>অর্ডার</th><th>মোট</th><th>অবস্থা</th><th>তারিখ</th></tr>
    {% for o in orders %}<tr><td>#{{ o.id }} <a href="{{ url_for('track_order',oid=o.id) }}">ট্র্যাক</a> {% if o.status=='delivered' %}<a href="{{ url_for('submit_review',oid=o.id) }}">রিভিউ</a>{% endif %}</td><td>৳{{ '%.2f'|format(o.unit_price*o.quantity+(o.delivery_charge or 0)+(o.service_charge or 0)) }}</td><td>{{ o.status }}</td><td>{{ o.created_at }}</td></tr>
    {% else %}<tr><td colspan="4">কোনো অর্ডার নেই।</td></tr>{% endfor %}</table></div>
    """, member=member, refs=refs, referred=referred, orders=orders, commission=commission, link=link, notifications=notifications)


@app.route("/shop")
def shop():
    ref = request.args.get("ref", "").strip().upper()
    if ref:
        with db() as c:
            sponsor = c.execute("SELECT id FROM members WHERE kr_id=? AND active=1", (ref,)).fetchone()
        if sponsor:
            session["ad_referrer_id"] = sponsor["id"]
            session["ad_referrer_kr_id"] = ref
    product_filter = request.args.get("product", type=int)
    category_filter = request.args.get("category", "").strip()
    if category_filter not in PRODUCT_CATEGORIES:
        category_filter = ""
    with db() as c:
        if product_filter:
            products = c.execute("SELECT * FROM products WHERE active=1 AND stock>0 AND id=? ORDER BY id DESC", (product_filter,)).fetchall()
        elif category_filter:
            products = c.execute("SELECT * FROM products WHERE active=1 AND stock>0 AND category=? ORDER BY id DESC", (category_filter,)).fetchall()
        else:
            products = c.execute("SELECT * FROM products WHERE active=1 AND stock>0 ORDER BY id DESC").fetchall()
    return page("দোকান", """
    <h1>আমাদের পণ্য</h1>
    <div class="card"><b>ক্যাটাগরি নির্বাচন করুন</b><p><a class="btn secondary" href="{{ url_for('shop') }}">সব পণ্য</a> {% for cat in categories %}<a class="btn secondary" href="{{ url_for('shop',category=cat) }}">{{ cat }}</a> {% endfor %}</p></div>
    {% if selected_category %}<p>নির্বাচিত ক্যাটাগরি: <b>{{ selected_category }}</b></p>{% endif %}
    <div class="grid">{% for p in products %}<div class="card">
    {% if p.image %}<img src="{{ url_for('uploaded_file',filename=p.image) }}" style="width:100%;max-height:220px;object-fit:cover">{% endif %}
    <h3>{{ p.name }}</h3><p class="muted">ক্যাটাগরি: {{ p.category }}</p><p>{{ p.description }}</p><div class="price">৳{{ '%.2f'|format(p.price) }}</div>
    <p class="muted">স্টক: {{ p.stock }}</p><a class="btn" href="{{ url_for('order',product_id=p.id) }}">অর্ডার করুন</a>{% if member %} <a class="btn secondary" href="{{ url_for('promote_product',pid=p.id) }}">প্রচার করুন</a>{% endif %}</div>
    {% else %}<p>এখন কোনো পণ্য উপলব্ধ নেই।</p>{% endfor %}</div>""", products=products, categories=PRODUCT_CATEGORIES, selected_category=category_filter)


@app.route("/order/<int:product_id>", methods=["GET", "POST"])
def order(product_id):
    with db() as c:
        product = c.execute("SELECT * FROM products WHERE id=? AND active=1", (product_id,)).fetchone()
        payment_numbers = {
            "bkash": get_setting(c, "company_bkash"),
            "nagad": get_setting(c, "company_nagad"),
        }
        delivery_charge = float(get_setting(c, "delivery_charge", "0") or 0)
        service_enabled = get_setting(c, "service_charge_enabled", "0") == "1"
        service_charge = float(get_setting(c, "service_charge_amount", "0") or 0) if service_enabled else 0.0
        service_description = get_setting(c, "service_charge_description", "অর্ডার প্রসেসিং ও প্যাকেজিং খরচ।") if service_enabled else ""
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
        payment_method = request.form.get("payment_method", "cod").strip()
        payment_number = request.form.get("payment_number", "").strip()
        payment_txn = request.form.get("payment_txn", "").strip()
        if payment_method not in {"bkash", "nagad", "cod"}: payment_method = ""
        if quantity < 1 or quantity > product["stock"]:
            flash("স্টক অনুযায়ী সঠিক পরিমাণ দিন।", "error")
        elif not customer_name or len(phone) != 11 or not phone.startswith("01") or not phone.isdigit() or not address or not payment_method:
            flash("নাম, মোবাইল, ঠিকানা ও পেমেন্ট পদ্ধতি সঠিকভাবে দিন।", "error")
        elif payment_method in {"bkash", "nagad"} and (not payment_number or not payment_txn):
            flash("বিকাশ/নগদ নম্বর এবং ট্রানজেকশন আইডি দিন।", "error")
        else:
            member = current_member()
            coupon_code = request.form.get("coupon_code", "").strip().upper()
            coupon_discount = 0.0
            with db() as c:
                coupon = c.execute("SELECT * FROM coupons WHERE code=? AND active=1", (coupon_code,)).fetchone() if coupon_code else None
                subtotal = float(product["price"]) * quantity
                if coupon_code:
                    if not coupon or subtotal < float(coupon["min_order"] or 0) or (coupon["max_uses"] and coupon["used_count"] >= coupon["max_uses"]):
                        flash("কুপনটি অকার্যকর, মেয়াদোত্তীর্ণ বা ব্যবহারের সীমা শেষ।", "error")
                        return redirect(url_for("order", product_id=product_id))
                    if coupon["expires_at"] and coupon["expires_at"] < __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"):
                        flash("কুপনের মেয়াদ শেষ।", "error")
                        return redirect(url_for("order", product_id=product_id))
                    coupon_discount = min(subtotal, subtotal * coupon["discount_value"] / 100 if coupon["discount_type"] == "percent" else coupon["discount_value"])
                cur = c.execute(
                    "UPDATE products SET stock=stock-? WHERE id=? AND stock>=?",
                    (quantity, product_id, quantity)
                )
                if cur.rowcount == 0:
                    flash("স্টক শেষ বা পর্যাপ্ত নয়।", "error")
                else:
                    cur = c.execute("""
                        INSERT INTO orders(member_id,product_id,quantity,unit_price,unit_cost,
                        customer_name,customer_phone,address,payment_method,payment_number,payment_txn,delivery_charge,coupon_code,service_charge,advertiser_id)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (member["id"] if member else None, product_id, quantity,
                          product["price"] - (coupon_discount / quantity), product["cost"], customer_name, phone, address, payment_method, payment_number, payment_txn, delivery_charge, coupon_code, service_charge, session.get("ad_referrer_id")))
                    order_id = cur.lastrowid
                    c.execute("INSERT INTO order_status_history(order_id,old_status,new_status,note) VALUES(?,NULL,'pending','অর্ডার তৈরি')", (order_id,))
                    if coupon_code and coupon:
                        c.execute("UPDATE coupons SET used_count=used_count+1 WHERE id=?", (coupon["id"],))
                    session.pop("ad_referrer_id", None)
                    if member:
                        notify_member(c, member["id"], "অর্ডার গ্রহণ করা হয়েছে", f"আপনার অর্ডার #{order_id} গ্রহণ করা হয়েছে। অ্যাডমিন নিশ্চিত করবেন।")
                    flash(f"অর্ডার #{order_id} গ্রহণ করা হয়েছে। অ্যাডমিন নিশ্চিত করবেন।", "ok")
                    return redirect(url_for("dashboard") if member else url_for("home"))
    return page("অর্ডার", """
    <div class="card">{% if product.image %}<img src="{{ url_for('uploaded_file',filename=product.image) }}" style="width:100%;max-height:280px;object-fit:contain">{% endif %}
    <h1>{{ product.name }}</h1><p>{{ product.description }}</p><p class="price">পণ্যের মূল্য: ৳{{ '%.2f'|format(product.price) }}</p><p>ডেলিভারি চার্জ: ৳{{ '%.2f'|format(delivery_charge) }} | সার্ভিস চার্জ: ৳{{ '%.2f'|format(service_charge) }} {{service_description}}</p><p>মোট (কুপন ছাড়ের আগে): ৳{{ '%.2f'|format(product.price+delivery_charge+service_charge) }}</p>
    <form method="post"><label>কুপন কোড (ঐচ্ছিক)</label><input name="coupon_code"><label>পরিমাণ</label><input name="quantity" type="number" min="1" max="{{ product.stock }}" value="1" required>
    <label>গ্রাহকের নাম</label><input name="customer_name" required><label>মোবাইল নম্বর</label>
    <input name="phone" inputmode="numeric" pattern="01[0-9]{9}" required><label>সম্পূর্ণ ঠিকানা</label>
    <textarea name="address" required></textarea>
    <label>পেমেন্ট পদ্ধতি</label><select name="payment_method" required><option value="cod">হোম ডেলিভারি — পণ্য পেয়ে টাকা</option><option value="bkash">বিকাশ</option><option value="nagad">নগদ</option></select>
    <div class="notice">বিকাশ কোম্পানি নম্বর: <b>{{ payment_numbers.bkash or 'অ্যাডমিন পরে যুক্ত করবেন' }}</b><br>
    নগদ কোম্পানি নম্বর: <b>{{ payment_numbers.nagad or 'অ্যাডমিন পরে যুক্ত করবেন' }}</b><br>
    <span class="muted">টাকা পাঠানোর আগে নম্বরটি অ্যাডমিনের সঙ্গে নিশ্চিত করুন। স্বয়ংক্রিয় পেমেন্ট গেটওয়ে নেই; অ্যাডমিন ম্যানুয়ালি যাচাই করবেন।</span></div>
    <label>যে নম্বর থেকে টাকা পাঠিয়েছেন</label><input name="payment_number" inputmode="numeric">
    <label>ট্রানজেকশন আইডি (অনলাইন পেমেন্ট হলে)</label><input name="payment_txn">
    <button>অর্ডার নিশ্চিত করুন</button></form></div>
    """, product=product, payment_numbers=payment_numbers, delivery_charge=delivery_charge, service_charge=service_charge, service_description=service_description)


def save_private_nid(file):
    if not file or not file.filename: raise ValueError("NID ছবি দিন।")
    filename=secure_filename(file.filename)
    ext=filename.rsplit(".",1)[-1].lower() if "." in filename else ""
    if ext not in {"jpg","jpeg","png","webp"}: raise ValueError("JPG, PNG বা WEBP ছবি দিন।")
    stored=secrets.token_hex(20)+"."+ext
    file.save(os.path.join(PRIVATE_UPLOAD_DIR,stored))
    return stored

@app.route("/rank/apply", methods=["GET","POST"])
@login_required
def rank_apply():
    member=current_member()
    with db() as c:
        eligible=rank_qualification(c,member["id"])
        pending=c.execute("SELECT id FROM rank_applications WHERE member_id=? AND status='pending'",(member["id"],)).fetchone()
        if request.method=="POST":
            if not eligible or (member["rank"] in RANKS and RANKS.index(eligible) <= RANKS.index(member["rank"])): flash("নতুন উচ্চতর পদবির যোগ্যতা এখনো পূরণ হয়নি।","error")
            elif pending: flash("আপনার একটি আবেদন যাচাইয়ের অপেক্ষায় আছে।","error")
            else:
                try:
                    front=save_private_nid(request.files.get("nid_front")); back=save_private_nid(request.files.get("nid_back"))
                    c.execute("INSERT INTO rank_applications(member_id,requested_rank,nid_front,nid_back) VALUES(?,?,?,?)",(member["id"],eligible,front,back))
                    flash("পদবির আবেদন জমা হয়েছে। অ্যাডমিন যাচাই করবেন।","ok")
                except ValueError as e: flash(str(e),"error")
                return redirect(url_for("rank_apply"))
        apps=c.execute("SELECT * FROM rank_applications WHERE member_id=? ORDER BY id DESC",(member["id"],)).fetchall()
    return page("পদবির আবেদন", """<div class='card'><h1>পদবির আবেদন</h1><p>বর্তমান পদবি: {{ member.rank or 'নেই' }}</p><p>যোগ্য সর্বোচ্চ পদবি: {{ eligible or 'এখনো যোগ্য নন' }}</p><p>Starter: ৩টি আলাদা শাখায় ১০ জন করে সক্রিয় ক্রেতা। পরের পদবিগুলোতে ৩টি আলাদা শাখায় আগের পদবির ৩ জন করে প্রয়োজন।</p>
    <h3>পদবি ও কমিশন/পুরস্কার</h3><ul><li>Starter — ১%</li><li>Bronze — ১%, কক্সবাজার ভ্রমণ ও ৳৫,০০০</li><li>Silver — ০.৮০%, পরিবারের জন্য কক্সবাজার ভ্রমণের সুযোগ</li><li>Gold — ০.৭০%, ১০০ সিসি মোটরসাইকেল</li><li>Platinum — ০.৬০%, ১৫০ সিসি মোটরসাইকেল</li><li>Diamond — ০.৫০%, ৳৫,০০,০০০</li></ul><p class='muted'>সব সদস্যের পদবি কমিশন মিলিয়ে প্রতি অর্ডারের নিট লাভের সর্বোচ্চ ৪.৬%।</p>
    <form method='post' enctype='multipart/form-data'><label>NID কার্ডের সামনের ছবি</label><input type='file' name='nid_front' accept='image/*' required><label>NID কার্ডের পেছনের ছবি</label><input type='file' name='nid_back' accept='image/*' required><button {% if not eligible or pending %}disabled{% endif %}>আবেদন জমা দিন</button></form></div>
    <div class='card'><h2>আবেদনের অবস্থা</h2>{% for a in apps %}<p>{{ a.requested_rank }} — {{ a.status }} — {{ a.created_at }}</p>{% else %}<p>কোনো আবেদন নেই।</p>{% endfor %}</div>""",member=member,eligible=eligible,pending=pending,apps=apps)

@app.route("/withdraw", methods=["GET","POST"])
@login_required
def withdraw():
    member=current_member()
    with db() as c:
        earned=c.execute("SELECT COALESCE(SUM(amount),0) n FROM commission_entries WHERE member_id=? AND status='approved'",(member["id"],)).fetchone()["n"]
        paid=c.execute("SELECT COALESCE(SUM(amount),0) n FROM withdrawals WHERE member_id=? AND status IN ('pending','paid')",(member["id"],)).fetchone()["n"]
        rows=c.execute("SELECT * FROM withdrawals WHERE member_id=? ORDER BY id DESC",(member["id"],)).fetchall()
        if request.method=="POST":
            try: amount=float(request.form.get("amount","0"))
            except ValueError: amount=0
            method=request.form.get("method",""); number=request.form.get("account_number","").strip()
            if amount<=0 or amount>max(0,earned-paid) or method not in {"bkash","nagad"} or len(number)!=11 or not number.startswith("01") or not number.isdigit():
                flash("উত্তোলনের পরিমাণ, পদ্ধতি বা নম্বর সঠিক নয়।","error")
            else:
                c.execute("INSERT INTO withdrawals(member_id,amount,method,account_number) VALUES(?,?,?,?)",(member["id"],amount,method,number))
                flash("উত্তোলনের আবেদন জমা হয়েছে।","ok"); return redirect(url_for("withdraw"))
    return page("কমিশন উত্তোলন","""<div class='card'><h1>কমিশন উত্তোলন</h1><p>অনুমোদিত কমিশন: ৳{{ '%.2f'|format(earned) }}</p><p>আবেদন/পরিশোধে আটকে: ৳{{ '%.2f'|format(paid) }}</p><p>উত্তোলনযোগ্য: ৳{{ '%.2f'|format(earned-paid) }}</p><form method='post'><label>টাকার পরিমাণ</label><input name='amount' type='number' min='1' step='.01' required><label>পদ্ধতি</label><select name='method'><option value='bkash'>বিকাশ</option><option value='nagad'>নগদ</option></select><label>নিজের নম্বর</label><input name='account_number' pattern='01[0-9]{9}' maxlength='11' required><button>উত্তোলনের আবেদন</button></form></div><div class='card'><h2>আবেদনের ইতিহাস</h2>{% for x in rows %}<p>৳{{ '%.2f'|format(x.amount) }} — {{ x.method }} — {{ x.status }}</p>{% else %}<p>কোনো আবেদন নেই।</p>{% endfor %}</div>""",earned=earned,paid=paid,rows=rows)

@app.route("/admin/rank/<int:aid>/<decision>",methods=["POST"])
@admin_required
def review_rank(aid,decision):
    if decision not in {"approve","reject"}: abort(400)
    with db() as c:
        a=c.execute("SELECT * FROM rank_applications WHERE id=? AND status='pending'",(aid,)).fetchone()
        if not a: abort(404)
        if decision=="approve":
            eligible=rank_qualification(c,a["member_id"])
            if RANKS.index(eligible) < RANKS.index(a["requested_rank"]) if eligible else True:
                flash("বর্তমান যোগ্যতা আর মেলে না; অনুমোদন করা যায়নি।","error"); return redirect(url_for("admin"))
            c.execute("UPDATE members SET rank=? WHERE id=?",(a["requested_rank"],a["member_id"]))
            c.execute("UPDATE rank_applications SET status='approved',reviewed_at=CURRENT_TIMESTAMP WHERE id=?",(aid,))
        else: c.execute("UPDATE rank_applications SET status='rejected',reviewed_at=CURRENT_TIMESTAMP WHERE id=?",(aid,))
    flash("পদবির আবেদন আপডেট হয়েছে।","ok"); return redirect(url_for("admin"))

@app.route("/private-nid/<path:filename>")
@admin_required
def private_nid(filename):
    return send_from_directory(PRIVATE_UPLOAD_DIR,filename,as_attachment=True)

@app.route("/admin/withdrawal/<int:wid>/<decision>",methods=["POST"])
@admin_required
def review_withdrawal(wid,decision):
    if decision not in {"paid","rejected"}: abort(400)
    with db() as c:
        row=c.execute("SELECT * FROM withdrawals WHERE id=? AND status='pending'",(wid,)).fetchone()
        if not row: abort(404)
        c.execute("UPDATE withdrawals SET status=?,reviewed_at=CURRENT_TIMESTAMP WHERE id=?",(decision,wid))
    flash("উত্তোলনের আবেদন আপডেট হয়েছে।","ok"); return redirect(url_for("admin"))


@app.route("/profile/update", methods=["POST"])
@login_required
def profile_update():
    try:
        image = save_profile_image(request.files.get("profile_image"))
        if not image:
            raise ValueError
        with db() as c:
            c.execute("UPDATE members SET profile_image=? WHERE id=?", (image, current_member()["id"]))
        flash("প্রোফাইল ছবি আপলোড হয়েছে।", "ok")
    except ValueError as exc:
        flash(str(exc) or "সঠিক ছবি নির্বাচন করুন।", "error")
    return redirect(url_for("dashboard"))


@app.route("/admin/site-settings", methods=["GET", "POST"])
@admin_required
def site_settings():
    with db() as c:
        if request.method == "POST":
            headline = request.form.get("home_headline", "").strip()[:180]
            ad_text = request.form.get("home_ad_text", "").strip()[:500]
            ad_link = request.form.get("home_ad_link", "").strip()[:500]
            try:
                charge = float(request.form.get("delivery_charge", "0"))
                service_amount = float(request.form.get("service_charge_amount", "0"))
                if charge < 0 or service_amount < 0: raise ValueError
                service_enabled = "1" if request.form.get("service_charge_enabled") == "on" else "0"
                service_desc = request.form.get("service_charge_description", "").strip()[:250]
                for key, value in (("home_headline",headline),("home_ad_text",ad_text),("home_ad_link",ad_link),("delivery_charge",str(charge)),("service_charge_enabled",service_enabled),("service_charge_amount",str(service_amount)),("service_charge_description",service_desc)):
                    c.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES(?,?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value", (key,value))
                audit(c, "site_settings_update", "Homepage advertisement/headline/delivery charge updated")
                flash("হোমপেজ ও ডেলিভারি চার্জ সংরক্ষণ হয়েছে।", "ok")
                return redirect(url_for("site_settings"))
            except ValueError:
                flash("ডেলিভারি চার্জ সঠিকভাবে দিন।", "error")
        vals = {k:get_setting(c,k, d) for k,d in (("home_headline","স্বাগতম KR E-COMMERCE-এ"),("home_ad_text",""),("home_ad_link",""),("delivery_charge","0"),("service_charge_enabled","0"),("service_charge_amount","0"),("service_charge_description","অর্ডার প্রসেসিং ও প্যাকেজিং খরচ."))}
    return page("ওয়েবসাইট সেটিংস", """<div class="card"><h1>হোমপেজ ও ডেলিভারি সেটিংস</h1><form method="post"><label>হেডলাইন</label><input name="home_headline" value="{{ v.home_headline }}"><label>বিজ্ঞাপনের লেখা</label><textarea name="home_ad_text">{{ v.home_ad_text }}</textarea><label>বিজ্ঞাপনের লিংক (ঐচ্ছিক)</label><input name="home_ad_link" value="{{ v.home_ad_link }}"><label>ডেলিভারি চার্জ (৳)</label><input type="number" min="0" step="0.01" name="delivery_charge" value="{{ v.delivery_charge }}"><label><input style="width:auto" type="checkbox" name="service_charge_enabled" {{ 'checked' if v.service_charge_enabled=='1' else '' }}> সার্ভিস চার্জ চালু</label><label>সার্ভিস চার্জ (৳)</label><input type="number" min="0" step="0.01" name="service_charge_amount" value="{{ v.service_charge_amount }}"><label>সার্ভিস চার্জের বিবরণ</label><input name="service_charge_description" value="{{ v.service_charge_description }}"><button>সংরক্ষণ</button></form></div>""", v=vals)


@app.route("/owner")
@login_required
@owner_required
def owner_dashboard():
    with db() as c:
        logs = c.execute("SELECT a.*,m.name,m.phone FROM admin_audit a LEFT JOIN members m ON m.id=a.actor_id ORDER BY a.id DESC LIMIT 200").fetchall()
        admins = c.execute("SELECT kr_id,name,phone,active FROM members WHERE is_admin=1 ORDER BY id").fetchall()
    return page("মালিক ড্যাশবোর্ড", """<h1>কোম্পানি মালিক ড্যাশবোর্ড</h1><div class="card"><h2>অ্যাডমিন তালিকা</h2>{% for a in admins %}<p>{{ a.name }} — {{ a.phone }} — {{ 'সক্রিয়' if a.active else 'বন্ধ' }}</p>{% endfor %}</div><div class="card"><h2>অ্যাডমিন কার্যক্রমের হিসাব</h2><table><tr><th>সময়</th><th>অ্যাডমিন</th><th>কাজ</th><th>বিস্তারিত</th></tr>{% for x in logs %}<tr><td>{{ x.created_at }}</td><td>{{ x.name or 'System' }} {{ x.phone or '' }}</td><td>{{ x.action }}</td><td>{{ x.details }}</td></tr>{% else %}<tr><td colspan="4">এখনো কোনো লগ নেই।</td></tr>{% endfor %}</table></div>""", admins=admins, logs=logs)


@app.route("/admin")
@admin_required
def admin():
    with db() as c:
        members = c.execute("""
            SELECT m.*,r.kr_id ref_code FROM members m
            LEFT JOIN members r ON m.referrer_id=r.id ORDER BY m.id DESC
        """).fetchall()
        orders = c.execute("""
            SELECT o.*,m.name member_name,m.phone member_phone,p.name product_name
            FROM orders o LEFT JOIN members m ON m.id=o.member_id
            LEFT JOIN products p ON p.id=o.product_id ORDER BY o.id DESC
        """).fetchall()
        pending_count = c.execute("SELECT COUNT(*) n FROM orders WHERE status='pending'").fetchone()["n"]
        products = c.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
        totals = c.execute("""
            SELECT COALESCE(SUM(unit_price*quantity),0) sales,
            COALESCE(SUM(unit_cost*quantity),0) costs,COUNT(*) orders_count
            FROM orders WHERE status='delivered'
        """).fetchone()
        expense_total = c.execute("SELECT COALESCE(SUM(amount),0) n FROM expenses").fetchone()["n"]
        expense_rows = c.execute("SELECT * FROM expenses ORDER BY id DESC LIMIT 100").fetchall()
        commission_rows = c.execute("""
            SELECT ce.*,m.kr_id,m.name,o.id oid FROM commission_entries ce
            LEFT JOIN members m ON m.id=ce.member_id
            JOIN orders o ON o.id=ce.order_id ORDER BY ce.id DESC LIMIT 500
        """).fetchall()
        rank_apps = c.execute("SELECT a.*,m.name,m.kr_id FROM rank_applications a JOIN members m ON m.id=a.member_id WHERE a.status='pending' ORDER BY a.id").fetchall()
        withdrawal_rows = c.execute("SELECT w.*,m.name,m.kr_id FROM withdrawals w JOIN members m ON m.id=w.member_id ORDER BY w.id DESC LIMIT 200").fetchall()
        commission_total = c.execute("""
            SELECT COALESCE(SUM(amount),0) n FROM commission_entries WHERE status='approved'
        """).fetchone()["n"]
    return page("অ্যাডমিন", """
    <h1>অ্যাডমিন প্যানেল</h1>
    <div class="card"><h2>ওয়েবসাইট সেটিংস</h2><p>হোমপেজ বিজ্ঞাপন, হেডলাইন ও ডেলিভারি চার্জ পরিবর্তন করুন।</p><a class="btn" href="{{ url_for('site_settings') }}">সেটিংস খুলুন</a></div>
    <div class="card"><h2>ডেটাবেজ ব্যাকআপ</h2><p>সদস্য, পণ্য, অর্ডার, কমিশন ও সেটিংসের বর্তমান SQLite কপি ডাউনলোড করে নিরাপদ স্থানে রাখুন।</p><p class="muted">ব্যাকআপটি অ্যাডমিন লগইন ছাড়া ডাউনলোড করা যাবে না। Restore এখনো চালু করা হয়নি, যাতে ভুল ফাইল দিয়ে বর্তমান ডেটা মুছে না যায়।</p><a class="btn" href="{{ url_for('download_database_backup') }}">ডেটাবেজ ব্যাকআপ ডাউনলোড</a></div>
    {% if owner_mode %}<div class="card"><a class="btn" href="{{ url_for('owner_dashboard') }}">মালিক ড্যাশবোর্ড ও অ্যাডমিন লগ</a></div>{% endif %}
    <div class="card"><h2>API ও ব্যাকআপ সেটিংস</h2><p>SMS OTP, কুরিয়ার, bKash/Nagad এবং ক্লাউড ব্যাকআপের পছন্দ পরে নির্ধারণ করুন।</p><a class="btn" href="{{ url_for('integration_settings') }}">API ও ব্যাকআপ সেটিংস খুলুন</a></div>
    <div class="card"><h2>পেমেন্ট নম্বর সেটিংস</h2><p>কোম্পানির বিকাশ ও নগদ নম্বর পরে এখানে যোগ বা পরিবর্তন করুন।</p><a class="btn" href="{{ url_for('payment_settings') }}">নম্বর সেট করুন</a></div>
    <div class="card"><h2>নতুন সার্ভিস পরিচালনা</h2><a class="btn" href="{{ url_for('coupon_admin') }}">কুপন</a> <a class="btn" href="{{ url_for('admin_wallet') }}">ওয়ালেট যাচাই</a> <a class="btn" href="{{ url_for('leaderboard') }}">লিডারবোর্ড</a>{% for m in members[:10] %}<a class="btn secondary" href="{{ url_for('admin_support_chat',mid=m.id) }}">{{m.kr_id}} সাপোর্ট</a>{% endfor %}</div>
    <div class="card"><h2>জেনারেশন কমিশন সেটিংস</h2><p>কত নম্বর জেনারেশন পর্যন্ত কমিশন যাবে তা নির্ধারণ করুন।</p><a class="btn" href="{{ url_for('commission_settings') }}">জেনারেশন সংখ্যা পরিবর্তন</a></div>
    <div class="card"><h2>নতুন অর্ডার: {{ pending_count }}টি</h2></div>
    <div class="grid">
    <div class="card"><div class="muted">ডেলিভারি সম্পন্ন বিক্রি</div><h2>৳{{ '%.2f'|format(totals.sales) }}</h2></div>
    <div class="card"><div class="muted">পণ্যের খরচ</div><h2>৳{{ '%.2f'|format(totals.costs) }}</h2></div>
    <div class="card"><div class="muted">মোট অর্ডার</div><h2>{{ totals.orders_count }}</h2></div>
    <div class="card"><div class="muted">পণ্য খরচ বাদে লাভ</div><h2>৳{{ '%.2f'|format(totals.sales-totals.costs) }}</h2></div>
    <div class="card"><div class="muted">অতিরিক্ত খরচ</div><h2>৳{{ '%.2f'|format(expense_total) }}</h2></div>
    <div class="card"><div class="muted">অনুমোদিত কমিশন</div><h2>৳{{ '%.2f'|format(commission_total) }}</h2></div>
    <div class="card"><div class="muted">কমিশন ও অতিরিক্ত খরচ বাদে অবশিষ্ট</div><h2>৳{{ '%.2f'|format(totals.sales-totals.costs-expense_total-commission_total) }}</h2></div></div>
    <div class="card"><h2>নতুন পণ্য যোগ করুন</h2><form method="post" enctype="multipart/form-data" action="{{ url_for('add_product') }}">
    <label>পণ্যের নাম</label><input name="name" required><label>ক্যাটাগরি</label><select name="category" required>{% for cat in categories %}<option value="{{ cat }}">{{ cat }}</option>{% endfor %}</select><label>বিবরণ</label><textarea name="description"></textarea>
    <label>বিক্রয় মূল্য</label><input name="price" type="number" min="0.01" step="0.01" required>
    <label>প্রতি ইউনিট খরচ</label><input name="cost" type="number" min="0" step="0.01" required>
    <label>স্টক</label><input name="stock" type="number" min="0" required><label>ছবি (সর্বোচ্চ ৫ MB)</label>
    <input name="image" type="file" accept="image/*"><button>পণ্য যোগ করুন</button></form></div>
    <div class="card"><h2>পণ্য তালিকা</h2><table><tr><th>পণ্য</th><th>ক্যাটাগরি</th><th>বিক্রয়</th><th>খরচ</th><th>স্টক</th><th>অ্যাকশন</th></tr>
    {% for p in products %}<tr><td>{{ p.name }}</td><td>{{ p.category }}</td><td>৳{{ p.price }}</td><td>৳{{ p.cost }}</td><td>{{ p.stock }}</td><td>
    <form method="post" action="{{ url_for('toggle_product',pid=p.id) }}"><button class="secondary">{{ 'বন্ধ' if p.active else 'চালু' }}</button></form>
    <a class="btn secondary" href="{{ url_for('edit_product',pid=p.id) }}">এডিট</a>
    <form method="post" action="{{ url_for('delete_product',pid=p.id) }}"><button class="danger">ডিলিট</button></form></td></tr>{% endfor %}</table></div>
    <div class="card"><h2>অর্ডার পরিচালনা</h2><table><tr><th>#</th><th>গ্রাহক</th><th>পণ্য</th><th>মোট</th><th>কুরিয়ার/ট্র্যাকিং</th><th>অবস্থা</th><th>পরিবর্তন</th></tr>
    {% for o in orders %}<tr><td>{{ o.id }}</td><td>{{ o.customer_name }}<br>{{ o.customer_phone }}<br>{{ o.address }}<br>পেমেন্ট: {{ o.payment_method }} {{ o.payment_number or '' }} {{ o.payment_txn or '' }}<br>সদস্য: {{ o.member_name or 'অতিথি' }}</td>
    <td>{{ o.product_name }} × {{ o.quantity }}</td><td>৳{{ '%.2f'|format(o.unit_price*o.quantity+(o.delivery_charge or 0)) }}</td><td>{{ o.courier_name or 'নির্বাচিত নয়' }}<br>{{ o.courier_tracking or '' }}</td><td>{{ o.status }}</td><td>
    <form method="post" action="{{ url_for('set_order',oid=o.id) }}"><select name="courier_name"><option value="">কুরিয়ার নির্বাচন</option>{% for cr in ['Steadfast','Pathao Courier','RedX'] %}<option value="{{ cr }}" {{ 'selected' if o.courier_name==cr else '' }}>{{ cr }}</option>{% endfor %}</select><input name="courier_tracking" placeholder="ট্র্যাকিং নম্বর" value="{{ o.courier_tracking or '' }}"><select name="status">{% for s in ['pending','confirmed','shipped','delivered','cancelled','returned'] %}
    <option value="{{ s }}" {{ 'selected' if o.status==s else '' }}>{{ s }}</option>{% endfor %}</select><button>সেভ</button></form></td></tr>{% endfor %}</table></div>
    <div class="card"><h2>সদস্য তালিকা</h2><table><tr><th>KR ID</th><th>নাম</th><th>মোবাইল</th><th>রেফারার</th><th>পদবি</th><th>অবস্থা</th><th>অ্যাকাউন্ট সহায়তা</th></tr>
    {% for m in members %}<tr><td>{{ m.kr_id }}</td><td>{{ m.name }}</td><td>{{ m.phone }}</td><td>{{ m.ref_code or '—' }}</td><td>{{ m.rank or '—' }}</td><td>{{ 'সক্রিয়' if m.active else 'বন্ধ' }}</td><td>
    <form method="post" action="{{ url_for('member_support',mid=m.id) }}"><input name="name" value="{{ m.name }}" required><input name="phone" value="{{ m.phone }}" pattern="01[0-9]{9}" maxlength="11" required><input name="new_pin" type="password" minlength="6" placeholder="নতুন PIN (ঐচ্ছিক)"><button class="secondary">তথ্য/PIN আপডেট</button></form>
    {% if not m.is_admin %}<form method="post" action="{{ url_for('toggle_member',mid=m.id) }}"><button class="secondary">{{ 'বন্ধ' if m.active else 'চালু' }}</button></form>{% else %}অ্যাডমিন{% endif %}</td></tr>{% endfor %}</table></div>
    <div class="card"><h2>কোম্পানির অতিরিক্ত খরচ</h2><form method="post" action="{{ url_for('add_expense') }}">
    <label>খরচের নাম</label><input name="title" required><label>টাকার পরিমাণ</label><input name="amount" type="number" min="0.01" step="0.01" required>
    <label>বিবরণ</label><textarea name="note"></textarea><button>খরচ যোগ করুন</button></form>
    <table><tr><th>খরচ</th><th>টাকা</th><th>তারিখ</th></tr>{% for e in expense_rows %}<tr><td>{{ e.title }} {{ e.note }}</td><td>৳{{ '%.2f'|format(e.amount) }}</td><td>{{ e.created_at }}</td></tr>{% else %}<tr><td colspan="3">কোনো খরচ নেই।</td></tr>{% endfor %}</table></div>
    <div class="card"><h2>পদবির আবেদন যাচাই</h2><table><tr><th>সদস্য</th><th>পদবি</th><th>NID</th><th>অ্যাকশন</th></tr>{% for a in rank_apps %}<tr><td>{{ a.name }} ({{ a.kr_id }})</td><td>{{ a.requested_rank }}</td><td><a href="{{ url_for('private_nid',filename=a.nid_front) }}">সামনে</a> / <a href="{{ url_for('private_nid',filename=a.nid_back) }}">পেছনে</a></td><td><form method="post" action="{{ url_for('review_rank',aid=a.id,decision='approve') }}"><button>অনুমোদন</button></form><form method="post" action="{{ url_for('review_rank',aid=a.id,decision='reject') }}"><button class="danger">বাতিল</button></form></td></tr>{% else %}<tr><td colspan="4">কোনো অপেক্ষমাণ আবেদন নেই।</td></tr>{% endfor %}</table></div>
    <div class="card"><h2>কমিশন উত্তোলন আবেদন</h2><table><tr><th>সদস্য</th><th>টাকা</th><th>পদ্ধতি/নম্বর</th><th>অ্যাকশন</th></tr>{% for w in withdrawal_rows %}<tr><td>{{ w.name }} ({{ w.kr_id }})</td><td>৳{{ '%.2f'|format(w.amount) }}</td><td>{{ w.method }} — {{ w.account_number }}</td><td>{% if w.status=='pending' %}<form method="post" action="{{ url_for('review_withdrawal',wid=w.id,decision='paid') }}"><button>পরিশোধ</button></form><form method="post" action="{{ url_for('review_withdrawal',wid=w.id,decision='rejected') }}"><button class="danger">বাতিল</button></form>{% else %}{{ w.status }}{% endif %}</td></tr>{% else %}<tr><td colspan="4">কোনো আবেদন নেই।</td></tr>{% endfor %}</table></div>
    <div class="card"><h2>কমিশন রেকর্ড</h2><p>অর্ডারকারী ৫%, প্রথম প্রজন্ম ৫%, ২য়–১০ম প্রজন্মে মোট ১০%; পদবি কমিশনের সম্মিলিত সর্বোচ্চ সীমা ৪.৬%। কোম্পানির অংশ ৪০%।</p>
    <table><tr><th>অর্ডার</th><th>সদস্য</th><th>ধরন</th><th>প্রজন্ম</th><th>টাকা</th><th>অবস্থা</th></tr>
    {% for x in commission_rows %}<tr><td>#{{ x.oid }}</td><td>{{ x.name or '—' }} ({{ x.kr_id or '—' }})</td><td>{{ x.commission_key }}</td><td>{{ x.generation }}</td><td>৳{{ '%.2f'|format(x.amount) }}</td><td>{{ x.status }}</td></tr>
    {% else %}<tr><td colspan="6">এখনো কমিশন নেই।</td></tr>{% endfor %}</table></div>
    """, members=members, orders=orders, products=products, pending_count=pending_count,
    totals=totals, expense_total=expense_total, expense_rows=expense_rows,
    commission_rows=commission_rows, commission_total=commission_total, rank_apps=rank_apps, withdrawal_rows=withdrawal_rows, categories=PRODUCT_CATEGORIES, owner_mode=bool(OWNER_PHONE and current_member()["phone"] == OWNER_PHONE))


@app.route("/admin/integration-settings", methods=["GET", "POST"])
@admin_required
def integration_settings():
    """Future-ready per-provider settings. These preferences do not claim live API connectivity."""
    defaults = {
        "sms_enabled": "0", "sms_provider": "none",
        "courier_steadfast_enabled": "0", "courier_pathao_enabled": "0", "courier_redx_enabled": "0",
        "payment_bkash_enabled": "0", "payment_nagad_enabled": "0",
        "backup_enabled": "0", "backup_schedule": "manual",
        "backup_storage": "not_configured", "backup_retention": "30",
    }
    allowed = {
        "sms_provider": {"none", "ssl", "twilio", "other"},
        "backup_schedule": {"manual", "daily", "weekly"},
        "backup_storage": {"not_configured", "s3_compatible", "google_drive"},
    }
    with db() as c:
        vals = {key: get_setting(c, "integration_" + key, default)
                for key, default in defaults.items()}
        if request.method == "POST":
            submitted = {
                "sms_enabled": "1" if request.form.get("sms_enabled") == "1" else "0",
                "sms_provider": request.form.get("sms_provider", "none"),
                "courier_steadfast_enabled": "1" if request.form.get("courier_steadfast_enabled") == "1" else "0",
                "courier_pathao_enabled": "1" if request.form.get("courier_pathao_enabled") == "1" else "0",
                "courier_redx_enabled": "1" if request.form.get("courier_redx_enabled") == "1" else "0",
                "payment_bkash_enabled": "1" if request.form.get("payment_bkash_enabled") == "1" else "0",
                "payment_nagad_enabled": "1" if request.form.get("payment_nagad_enabled") == "1" else "0",
                "backup_enabled": "1" if request.form.get("backup_enabled") == "1" else "0",
                "backup_schedule": request.form.get("backup_schedule", "manual"),
                "backup_storage": request.form.get("backup_storage", "not_configured"),
                "backup_retention": request.form.get("backup_retention", "30"),
            }
            valid = all(submitted[k] in choices for k, choices in allowed.items())
            try:
                retention = int(submitted["backup_retention"])
                valid = valid and 1 <= retention <= 365
            except (TypeError, ValueError):
                valid = False
            if not valid:
                flash("সেটিংসের একটি মান সঠিক নয়। আবার নির্বাচন করুন।", "error")
            else:
                for key, value in submitted.items():
                    c.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES(?,?) "
                              "ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value",
                              ("integration_" + key, str(value)))
                # Keep the older single-provider key readable by older builds.
                courier_choice = next((provider for provider in ("steadfast", "pathao", "redx")
                                       if submitted["courier_" + provider + "_enabled"] == "1"), "none")
                c.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES('integration_courier_provider',?) "
                          "ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value",
                          (courier_choice,))
                audit(c, "integration_preferences_updated",
                      "Saved independent SMS, courier, payment and backup preferences; no live APIs activated")
                flash("সেটআপের পছন্দ সংরক্ষিত হয়েছে। বাস্তব API সংযোগ এখনো চালু নয়।", "ok")
                return redirect(url_for("integration_settings"))
            vals.update(submitted)

    return page("API ও ব্যাকআপ সেটিংস", """
    <div class="card"><h1>ভবিষ্যৎ সার্ভিস ও API সেটআপ</h1>
    <p class="muted">এই প্যানেলে প্রতিটি সার্ভিস আলাদাভাবে প্রস্তুত/বন্ধ রাখা যাবে। এখনকার সুইচগুলো কেবল পছন্দ সংরক্ষণ করে—বাস্তব API সংযোগ, পেমেন্ট, SMS, কুরিয়ার বুকিং বা ক্লাউড ব্যাকআপ চালু করে না। অনুমোদিত API ও নিরাপদ credential storage যোগ করে পরীক্ষা করার পরই কোনো সার্ভিস Live করা হবে।</p>
    <form method="post">
    <h3>১. SMS ও OTP</h3>
    <label><input type="checkbox" name="sms_enabled" value="1" {{'checked' if vals.sms_enabled=='1' else ''}}> SMS/OTP ব্যবস্থাটি ভবিষ্যতে চালু করার জন্য নির্বাচন</label>
    <label>SMS প্রদানকারী</label><select name="sms_provider">
      <option value="none" {{'selected' if vals.sms_provider=='none' else ''}}>এখনো নির্বাচন করিনি</option>
      <option value="ssl" {{'selected' if vals.sms_provider=='ssl' else ''}}>SSL Wireless</option>
      <option value="twilio" {{'selected' if vals.sms_provider=='twilio' else ''}}>Twilio</option>
      <option value="other" {{'selected' if vals.sms_provider=='other' else ''}}>অন্য Provider</option>
    </select><p class="muted">অবস্থা: API অ্যাকাউন্ট/সংযোগ/টেস্ট বাকি।</p>
    <hr><h3>২. কুরিয়ার—প্রতিটি আলাদা</h3>
    <label><input type="checkbox" name="courier_steadfast_enabled" value="1" {{'checked' if vals.courier_steadfast_enabled=='1' else ''}}> Steadfast প্রস্তুত রাখুন</label>
    <label><input type="checkbox" name="courier_pathao_enabled" value="1" {{'checked' if vals.courier_pathao_enabled=='1' else ''}}> Pathao Courier প্রস্তুত রাখুন</label>
    <label><input type="checkbox" name="courier_redx_enabled" value="1" {{'checked' if vals.courier_redx_enabled=='1' else ''}}> RedX প্রস্তুত রাখুন</label>
    <p class="muted">তিনটি কুরিয়ারই আলাদাভাবে নির্বাচন করা যাবে। API credentials, বুকিং/ক্যানসেল, tracking ও webhook পরীক্ষা বাকি।</p>
    <hr><h3>৩. পেমেন্ট গেটওয়ে—প্রতিটি আলাদা</h3>
    <label><input type="checkbox" name="payment_bkash_enabled" value="1" {{'checked' if vals.payment_bkash_enabled=='1' else ''}}> bKash প্রস্তুত রাখুন</label>
    <label><input type="checkbox" name="payment_nagad_enabled" value="1" {{'checked' if vals.payment_nagad_enabled=='1' else ''}}> Nagad প্রস্তুত রাখুন</label>
    <p class="muted">Server-side verification, webhook/execute flow, duplicate transaction প্রতিরোধ ও refund/reconciliation পরীক্ষা ছাড়া কোনো স্বয়ংক্রিয় পেমেন্ট চালু হবে না।</p>
    <hr><h3>৪. ক্লাউড ব্যাকআপ ও নিরাপদ Restore</h3>
    <label><input type="checkbox" name="backup_enabled" value="1" {{'checked' if vals.backup_enabled=='1' else ''}}> ভবিষ্যৎ স্বয়ংক্রিয় ব্যাকআপের জন্য নির্বাচন</label>
    <label>সময়সূচি</label><select name="backup_schedule">
      <option value="manual" {{'selected' if vals.backup_schedule=='manual' else ''}}>ম্যানুয়াল</option>
      <option value="daily" {{'selected' if vals.backup_schedule=='daily' else ''}}>প্রতিদিন</option>
      <option value="weekly" {{'selected' if vals.backup_schedule=='weekly' else ''}}>প্রতি সপ্তাহে</option>
    </select>
    <label>ক্লাউড সংরক্ষণ</label><select name="backup_storage">
      <option value="not_configured" {{'selected' if vals.backup_storage=='not_configured' else ''}}>পরে নির্বাচন করব</option>
      <option value="s3_compatible" {{'selected' if vals.backup_storage=='s3_compatible' else ''}}>S3-compatible storage</option>
      <option value="google_drive" {{'selected' if vals.backup_storage=='google_drive' else ''}}>Google Drive</option>
    </select>
    <label>ব্যাকআপ কত দিন রাখবেন?</label><input type="number" min="1" max="365" name="backup_retention" value="{{vals.backup_retention}}" required>
    <p class="muted">এখনো cloud upload, scheduled job বা Restore চালু নয়। Restore-এর আগে backup integrity যাচাই, বর্তমান DB snapshot, confirmation এবং rollback আবশ্যক।</p>
    <button>সেটিংস সংরক্ষণ করুন</button> <a class="btn secondary" href="{{url_for('admin')}}">অ্যাডমিনে ফিরুন</a>
    </form></div>
    """, vals=vals)


@app.route("/admin/commission-settings", methods=["GET", "POST"])
@admin_required
def commission_settings():
    with db() as c:
        if request.method == "POST":
            raw = request.form.get("generation_count", "10").strip()
            try:
                count = int(raw)
            except ValueError:
                count = 0
            if not 1 <= count <= 20:
                flash("জেনারেশন সংখ্যা ১ থেকে ২০-এর মধ্যে দিন।", "error")
            else:
                c.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES('commission_generation_count',?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value", (str(count),))
                audit(c, "commission_generation_count_updated", f"সর্বোচ্চ জেনারেশন {count} করা হয়েছে")
                flash(f"এখন থেকে নতুন অর্ডারের কমিশন সর্বোচ্চ {count} জেনারেশন পর্যন্ত হিসাব হবে।", "ok")
                return redirect(url_for("commission_settings"))
        current_count = get_setting(c, "commission_generation_count", "10")
    return page("জেনারেশন কমিশন সেটিংস", """
    <div class="card"><h1>জেনারেশন কমিশন সেটিংস</h1>
    <p>১ থেকে ২০ পর্যন্ত নির্বাচন করতে পারবেন। প্রথম জেনারেশনের ৫% অপরিবর্তিত থাকবে। ২য় থেকে নির্বাচিত শেষ জেনারেশন পর্যন্ত মোট ১০% সমান ভাগে বণ্টন হবে। কোনো জেনারেশন না থাকলে অবণ্টিত টাকা কোম্পানির কাছেই থাকবে।</p>
    <p><b>গুরুত্বপূর্ণ:</b> এই পরিবর্তন শুধু সেটিংস সংরক্ষণের পর সম্পন্ন হওয়া নতুন কমিশন হিসাবের ক্ষেত্রে কার্যকর হবে; আগের অর্ডারের কমিশন রেকর্ড বদলাবে না।</p>
    <form method="post"><label>সর্বোচ্চ কত নম্বর জেনারেশন কমিশন পাবে?</label>
    <input name="generation_count" type="number" min="1" max="20" step="1" value="{{ current_count }}" required>
    <button>সেটিংস সংরক্ষণ করুন</button> <a class="btn secondary" href="{{ url_for('admin') }}">অ্যাডমিনে ফিরুন</a></form></div>
    """, current_count=current_count)


@app.route("/admin/payment-settings", methods=["GET", "POST"])
@admin_required
def payment_settings():
    with db() as c:
        if request.method == "POST":
            bkash = request.form.get("company_bkash", "").strip()
            nagad = request.form.get("company_nagad", "").strip()
            for label, number in (("বিকাশ", bkash), ("নগদ", nagad)):
                if number and (len(number) != 11 or not number.startswith("01") or not number.isdigit()):
                    flash(f"{label} কোম্পানি নম্বর ১১ সংখ্যার সঠিক বাংলাদেশি মোবাইল নম্বর হতে হবে।", "error")
                    break
            else:
                c.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES('company_bkash',?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value", (bkash,))
                c.execute("INSERT INTO app_settings(setting_key,setting_value) VALUES('company_nagad',?) ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value", (nagad,))
                flash("কোম্পানির পেমেন্ট নম্বর সংরক্ষণ হয়েছে।", "ok")
                return redirect(url_for("payment_settings"))
        bkash = get_setting(c, "company_bkash")
        nagad = get_setting(c, "company_nagad")
    return page("পেমেন্ট নম্বর সেটিংস", """
    <div class="card"><h1>কোম্পানির পেমেন্ট নম্বর</h1>
    <p>এখানে কোম্পানির টাকা গ্রহণের বিকাশ ও নগদ নম্বর দিন। ফাঁকা রাখলে অর্ডার পেজে “অ্যাডমিন পরে যুক্ত করবেন” দেখাবে।</p>
    <form method="post"><label>কোম্পানির বিকাশ নম্বর</label><input name="company_bkash" inputmode="numeric" pattern="01[0-9]{9}" maxlength="11" value="{{ bkash }}" placeholder="01XXXXXXXXX">
    <label>কোম্পানির নগদ নম্বর</label><input name="company_nagad" inputmode="numeric" pattern="01[0-9]{9}" maxlength="11" value="{{ nagad }}" placeholder="01XXXXXXXXX">
    <button>সংরক্ষণ করুন</button> <a class="btn secondary" href="{{ url_for('admin') }}">অ্যাডমিনে ফিরুন</a></form></div>
    """, bkash=bkash, nagad=nagad)


@app.route("/admin/product/add", methods=["POST"])
@admin_required
def add_product():
    image = ""
    try:
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Consumer").strip()
        if category not in PRODUCT_CATEGORIES:
            raise ValueError
        price = float(request.form.get("price", "0"))
        cost = float(request.form.get("cost", "0"))
        stock = int(request.form.get("stock", "0"))
        if not name or price <= 0 or cost < 0 or stock < 0:
            raise ValueError
        image = save_product_image(request.files.get("image"))
        with db() as c:
            c.execute("""
                INSERT INTO products(name,description,price,cost,stock,image,category)
                VALUES(?,?,?,?,?,?,?)
            """, (name, description, price, cost, stock, image, category))
        with db() as c: audit(c, "product_add", f"Product added: {name}")
        flash("পণ্য যোগ হয়েছে।", "ok")
    except (ValueError, KeyError):
        flash("পণ্যের তথ্য বা ছবির ধরন সঠিক নয়।", "error")
    return redirect(url_for("admin"))


@app.route("/admin/product/<int:pid>/edit", methods=["GET", "POST"])
@admin_required
def edit_product(pid):
    with db() as c:
        product = c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    if not product:
        abort(404)
    if request.method == "POST":
        try:
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            category = request.form.get("category", "Consumer").strip()
            if category not in PRODUCT_CATEGORIES:
                raise ValueError
            price = float(request.form.get("price", "0"))
            cost = float(request.form.get("cost", "0"))
            stock = int(request.form.get("stock", "0"))
            if not name or price <= 0 or cost < 0 or stock < 0:
                raise ValueError
            image = save_product_image(request.files.get("image"))
            with db() as c:
                if image:
                    c.execute("UPDATE products SET name=?,description=?,price=?,cost=?,stock=?,image=?,category=? WHERE id=?",
                              (name, description, price, cost, stock, image, category, pid))
                else:
                    c.execute("UPDATE products SET name=?,description=?,price=?,cost=?,stock=?,category=? WHERE id=?",
                              (name, description, price, cost, stock, category, pid))
            flash("পণ্য আপডেট হয়েছে।", "ok")
            return redirect(url_for("admin"))
        except (ValueError, KeyError):
            flash("সঠিক তথ্য দিন।", "error")
    return page("পণ্য এডিট", """
    <div class="card"><h1>পণ্য এডিট</h1><form method="post" enctype="multipart/form-data">
    <label>নাম</label><input name="name" value="{{ p.name }}" required><label>ক্যাটাগরি</label><select name="category" required>{% for cat in categories %}<option value="{{ cat }}" {% if p.category==cat %}selected{% endif %}>{{ cat }}</option>{% endfor %}</select><label>বিবরণ</label><textarea name="description">{{ p.description }}</textarea>
    <label>বিক্রয় মূল্য</label><input name="price" type="number" min="0.01" step="0.01" value="{{ p.price }}" required>
    <label>ক্রয়/খরচ</label><input name="cost" type="number" min="0" step="0.01" value="{{ p.cost }}" required>
    <label>স্টক</label><input name="stock" type="number" min="0" value="{{ p.stock }}" required>
    <label>নতুন ছবি (না দিলে আগের ছবি থাকবে)</label><input name="image" type="file" accept="image/*">
    <button>আপডেট করুন</button><a class="btn secondary" href="{{ url_for('admin') }}">ফিরে যান</a></form></div>
    """, p=product, categories=PRODUCT_CATEGORIES)


@app.route("/admin/product/<int:pid>/delete", methods=["POST"])
@admin_required
def delete_product(pid):
    with db() as c:
        product = c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        if not product:
            abort(404)
        used = c.execute("SELECT 1 FROM orders WHERE product_id=? LIMIT 1", (pid,)).fetchone()
        if used:
            c.execute("UPDATE products SET active=0 WHERE id=?", (pid,))
            flash("এই পণ্যে অর্ডার আছে, তাই মুছে না দিয়ে বন্ধ করা হয়েছে।", "error")
        else:
            c.execute("DELETE FROM products WHERE id=?", (pid,))
            if product["image"]:
                try:
                    os.remove(os.path.join(UPLOAD_DIR, product["image"]))
                except OSError:
                    pass
            flash("পণ্য মুছে ফেলা হয়েছে।", "ok")
    return redirect(url_for("admin"))


@app.route("/admin/product/<int:pid>/toggle", methods=["POST"])
@admin_required
def toggle_product(pid):
    with db() as c:
        c.execute("UPDATE products SET active=1-active WHERE id=?", (pid,))
    return redirect(url_for("admin"))


@app.route("/admin/member/<int:mid>/support", methods=["POST"])
@admin_required
def member_support(mid):
    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    new_pin = request.form.get("new_pin", "")
    if not name or len(phone) != 11 or not phone.startswith("01") or not phone.isdigit() or (new_pin and len(new_pin) < 6):
        flash("সদস্যের নাম/মোবাইল বা নতুন PIN সঠিক নয়।", "error")
        return redirect(url_for("admin"))
    with db() as c:
        exists = c.execute("SELECT id FROM members WHERE phone=? AND id<>?", (phone,mid)).fetchone()
        if exists:
            flash("এই মোবাইল নম্বর অন্য সদস্য ব্যবহার করছেন।", "error")
            return redirect(url_for("admin"))
        if new_pin:
            c.execute("UPDATE members SET name=?,phone=?,pin_hash=? WHERE id=?", (name,phone,generate_password_hash(new_pin),mid))
            detail = f"Member #{mid} profile updated and PIN reset"
        else:
            c.execute("UPDATE members SET name=?,phone=? WHERE id=?", (name,phone,mid))
            detail = f"Member #{mid} profile updated"
        audit(c, "member_support", detail)
        notify_member(c, mid, "অ্যাকাউন্ট তথ্য আপডেট", "আপনার অ্যাকাউন্টের তথ্য অ্যাডমিন আপডেট করেছেন।")
    flash("সদস্যের অ্যাকাউন্ট তথ্য আপডেট হয়েছে।", "ok")
    return redirect(url_for("admin"))


@app.route("/admin/member/<int:mid>/toggle", methods=["POST"])
@admin_required
def toggle_member(mid):
    with db() as c:
        c.execute("UPDATE members SET active=1-active WHERE id=? AND is_admin=0", (mid,))
        audit(c, "member_toggle", f"Member #{mid} active status changed")
    return redirect(url_for("admin"))


@app.route("/admin/expense/add", methods=["POST"])
@admin_required
def add_expense():
    title = request.form.get("title", "").strip()
    note = request.form.get("note", "").strip()
    try:
        amount = float(request.form.get("amount", "0"))
        if not title or amount <= 0:
            raise ValueError
        with db() as c:
            c.execute("INSERT INTO expenses(title,amount,note) VALUES(?,?,?)", (title, amount, note))
            audit(c, "expense_add", f"{title}: {amount}")
        flash("খরচের হিসাব যোগ হয়েছে।", "ok")
    except ValueError:
        flash("খরচের তথ্য সঠিকভাবে দিন।", "error")
    return redirect(url_for("admin"))


@app.route("/admin/order/<int:oid>/status", methods=["POST"])
@admin_required
def _set_order_with_history(oid):
    status = request.form.get("status")
    allowed = {"pending", "confirmed", "shipped", "delivered", "cancelled", "returned"}
    if status not in allowed:
        abort(400)
    with db() as c:
        order_row = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if not order_row:
            abort(404)
        old_status = order_row["status"]
        courier_name = request.form.get("courier_name", "").strip()
        courier_tracking = request.form.get("courier_tracking", "").strip()
        if courier_name not in {"", "Steadfast", "Pathao Courier", "RedX"}:
            abort(400)
        was_cancelled = old_status in ("cancelled", "returned")
        will_cancel = status in ("cancelled", "returned")
        if will_cancel and not was_cancelled:
            c.execute("UPDATE products SET stock=stock+? WHERE id=?",
                      (order_row["quantity"], order_row["product_id"]))
        elif was_cancelled and not will_cancel:
            cur = c.execute(
                "UPDATE products SET stock=stock-? WHERE id=? AND stock>=?",
                (order_row["quantity"], order_row["product_id"], order_row["quantity"])
            )
            if cur.rowcount == 0:
                flash("স্টক পর্যাপ্ত নয়; অর্ডার পুনরায় চালু করা যায়নি।", "error")
                return redirect(url_for("admin"))
        c.execute("UPDATE orders SET status=?,courier_name=?,courier_tracking=? WHERE id=?", (status, courier_name, courier_tracking, oid))
        if order_row["member_id"]:
            refresh_member_purchase_qualification(c, order_row["member_id"])
        if status != old_status or courier_tracking != order_row["courier_tracking"]:
            c.execute("INSERT INTO order_status_history(order_id,old_status,new_status,note) VALUES(?,?,?,?)", (oid, old_status, status, f"{courier_name} {courier_tracking}".strip()))
        if order_row["member_id"] and status != old_status:
            labels = {"confirmed":"অর্ডার নিশ্চিত হয়েছে", "cancelled":"অর্ডার বাতিল হয়েছে", "shipped":"অর্ডার পাঠানো হয়েছে", "delivered":"অর্ডার পৌঁছে দেওয়া হয়েছে", "returned":"অর্ডার ফেরত এসেছে", "pending":"অর্ডার অপেক্ষমাণ"}
            notify_member(c, order_row["member_id"], labels.get(status, "অর্ডার আপডেট"), f"আপনার অর্ডার #{oid}-এর অবস্থা: {status}")
        audit(c, "order_update", f"Order #{oid}: {old_status} -> {status}; courier={courier_name}; tracking={courier_tracking}")
        if will_cancel:
            reverse_order_commissions(c, oid)
        elif status == "delivered":
            updated = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
            calculate_order_commissions(c, updated)
        elif old_status == "delivered" and status != "delivered":
            reverse_order_commissions(c, oid)
    flash("অর্ডারের অবস্থা আপডেট হয়েছে।", "ok")
    return redirect(url_for("admin"))


# --- Additional member services (safe additive tables; existing records are retained) ---
def _money(v):
    try: return round(max(0.0, float(v)), 2)
    except (TypeError, ValueError): return 0.0

@app.route("/referral-qr.png")
@login_required
def qr_referral():
    try:
        import qrcode
        from io import BytesIO
        from flask import send_file
        m=current_member(); link=request.url_root.rstrip("/")+url_for("register")+"?ref="+m["kr_id"]
        img=qrcode.make(link); bio=BytesIO(); img.save(bio,format="PNG"); bio.seek(0)
        return send_file(bio,mimetype="image/png",download_name="KR-referral-QR.png")
    except ImportError:
        return page("QR", "<div class='card'>QR তৈরির লাইব্রেরি ইনস্টল নেই। requirements.txt আপডেটের পর চালু হবে।</div>")

@app.route("/language/<lang>")
@login_required
def set_language(lang):
    if lang not in {"bn", "en"}: abort(400)
    with db() as c: c.execute("UPDATE members SET language=? WHERE id=?", (lang, current_member()["id"]))
    flash("ভাষা পরিবর্তন হয়েছে।" if lang == "bn" else "Language updated.", "ok")
    return redirect(request.referrer or url_for("dashboard"))

@app.route("/product/<int:pid>/promote")
@login_required
def promote_product(pid):
    member=current_member()
    with db() as c: product=c.execute("SELECT id,name FROM products WHERE id=? AND active=1",(pid,)).fetchone()
    if not product: abort(404)
    link=request.url_root.rstrip("/")+url_for("shop")+f"?product={pid}&ref={member['kr_id']}"
    return page("পণ্য প্রচার", """<div class='card'><h1>{{ p.name }} প্রচার করুন</h1><p>আপনার বিজ্ঞাপন লিংক:</p><input readonly value='{{ link }}' onclick='this.select()'><p><a class='btn' target='_blank' rel='noopener' href='https://www.facebook.com/sharer/sharer.php?u={{ link|urlencode }}'>Facebook</a> <a class='btn' href='https://wa.me/?text={{ link|urlencode }}'>WhatsApp</a></p><p>TikTok, Instagram ও YouTube-এ পোস্ট করতে লিংক কপি করে নিজের পোস্ট/ভিডিওতে যুক্ত করুন। সব প্ল্যাটফর্মে সরাসরি অটো-পোস্ট API অনুমোদন করে না।</p></div>""",p=product,link=link)

@app.route("/coupon", methods=["GET","POST"])
@admin_required
def coupon_admin():
    with db() as c:
        if request.method=="POST":
            code=request.form.get("code","").strip().upper()
            typ=request.form.get("discount_type","percent")
            val=_money(request.form.get("discount_value")); minimum=_money(request.form.get("min_order"))
            try: uses=max(0,int(request.form.get("max_uses","0")))
            except ValueError: uses=0
            if not code or typ not in {"percent","fixed"} or val<=0 or (typ=="percent" and val>100):
                flash("কুপনের তথ্য সঠিক নয়।","error")
            else:
                try:
                    c.execute("INSERT INTO coupons(code,discount_type,discount_value,min_order,max_uses,expires_at) VALUES(?,?,?,?,?,?)",(code,typ,val,minimum,uses,request.form.get("expires_at","").strip()))
                    audit(c,"coupon_create",f"Coupon {code} created")
                    flash("কুপন তৈরি হয়েছে।","ok")
                except sqlite3.IntegrityError: flash("এই কুপন কোড আগে থেকেই আছে।","error")
        rows=c.execute("SELECT * FROM coupons ORDER BY id DESC").fetchall()
    return page("কুপন", """<div class='card'><h1>কুপন ও ডিসকাউন্ট</h1><form method='post'><label>কোড</label><input name='code' required><label>ধরন</label><select name='discount_type'><option value='percent'>শতাংশ</option><option value='fixed'>নির্দিষ্ট টাকা</option></select><label>ছাড়</label><input name='discount_value' type='number' min='.01' step='.01' required><label>ন্যূনতম অর্ডার</label><input name='min_order' type='number' min='0' step='.01' value='0'><label>সর্বোচ্চ ব্যবহার (০=সীমাহীন)</label><input name='max_uses' type='number' min='0' value='0'><label>মেয়াদ শেষ (YYYY-MM-DD HH:MM:SS; ঐচ্ছিক)</label><input name='expires_at'><button>কুপন তৈরি</button></form></div><div class='card'><table><tr><th>কোড</th><th>ছাড়</th><th>ব্যবহার</th><th>মেয়াদ</th></tr>{% for x in rows %}<tr><td>{{x.code}}</td><td>{{x.discount_value}} {{'%' if x.discount_type=='percent' else '৳'}}</td><td>{{x.used_count}} / {{x.max_uses or '∞'}}</td><td>{{x.expires_at or 'নেই'}}</td></tr>{% endfor %}</table></div>""",rows=rows)

@app.route("/review/<int:oid>", methods=["GET","POST"])
@login_required
def submit_review(oid):
    m=current_member()
    with db() as c:
        o=c.execute("SELECT * FROM orders WHERE id=? AND member_id=? AND status='delivered'",(oid,m['id'])).fetchone()
        if not o: abort(404)
        if c.execute("SELECT 1 FROM product_reviews WHERE order_id=?",(oid,)).fetchone():
            flash("এই অর্ডারে ইতিমধ্যে রিভিউ দিয়েছেন।","error"); return redirect(url_for('dashboard'))
        if request.method=='POST':
            try: rating=int(request.form.get('rating','0'))
            except ValueError: rating=0
            review=request.form.get('review','').strip()[:2000]
            photo_file=request.files.get('photo')
            photo_name=""
            if photo_file and photo_file.filename:
                safe=secure_filename(photo_file.filename)
                ext=safe.rsplit('.',1)[-1].lower() if '.' in safe else ''
                if ext not in {'jpg','jpeg','png','webp'}:
                    flash("রিভিউ ছবির জন্য JPG, PNG বা WEBP দিন।","error")
                    return redirect(url_for('submit_review',oid=oid))
                photo_name='review_'+secrets.token_hex(16)+'.'+ext
                photo_file.save(os.path.join(UPLOAD_DIR,photo_name))
            if rating not in range(1,6): flash("১ থেকে ৫ স্টার দিন।","error")
            else:
                c.execute("INSERT INTO product_reviews(order_id,product_id,member_id,rating,review,photo) VALUES(?,?,?,?,?,?)",(oid,o['product_id'],m['id'],rating,review,photo_name))
                flash("রিভিউ জমা হয়েছে।","ok"); return redirect(url_for('dashboard'))
    return page("রিভিউ", """<div class='card'><h1>পণ্যের রিভিউ</h1><form method='post'><label>রেটিং</label><select name='rating'><option value='5'>৫</option><option value='4'>৪</option><option value='3'>৩</option><option value='2'>২</option><option value='1'>১</option></select><label>মতামত</label><textarea name='review' maxlength='2000'></textarea><label>ছবি (ঐচ্ছিক)</label><input type='file' name='photo' accept='image/png,image/jpeg,image/webp'><button>জমা দিন</button></form></div>""")

@app.route("/support", methods=["GET","POST"])
@login_required
def member_support_chat():
    m=current_member()
    with db() as c:
        if request.method=='POST':
            msg=request.form.get('message','').strip()
            if msg: c.execute("INSERT INTO support_messages(member_id,sender_role,message) VALUES(?,'member',?)",(m['id'],msg[:2000]))
        rows=c.execute("SELECT * FROM support_messages WHERE member_id=? ORDER BY id",(m['id'],)).fetchall()
        c.execute("UPDATE support_messages SET is_read=1 WHERE member_id=? AND sender_role='admin'",(m['id'],))
    return page("লাইভ সাপোর্ট", """<div class='card'><h1>সাপোর্ট ইনবক্স</h1><p class='muted'>এই সংস্করণে পেজ রিফ্রেশ করে মেসেজ দেখা যায়; তাৎক্ষণিক WebSocket চ্যাট নয়।</p>{% for x in rows %}<p><b>{{'অ্যাডমিন' if x.sender_role=='admin' else 'আপনি'}}:</b> {{x.message}} <small>{{x.created_at}}</small></p>{% endfor %}<form method='post'><textarea name='message' required maxlength='2000'></textarea><button>পাঠান</button></form></div>""",rows=rows)

@app.route("/admin/support/<int:mid>",methods=["GET","POST"])
@admin_required
def admin_support_chat(mid):
    with db() as c:
        member=c.execute("SELECT * FROM members WHERE id=?",(mid,)).fetchone()
        if not member: abort(404)
        if request.method=='POST':
            msg=request.form.get('message','').strip()
            if msg: c.execute("INSERT INTO support_messages(member_id,sender_role,message) VALUES(?,'admin',?)",(mid,msg[:2000])); notify_member(c,mid,"সাপোর্টের উত্তর",msg[:900])
        rows=c.execute("SELECT * FROM support_messages WHERE member_id=? ORDER BY id",(mid,)).fetchall()
        c.execute("UPDATE support_messages SET is_read=1 WHERE member_id=? AND sender_role='member'",(mid,))
    return page("সদস্য সাপোর্ট", """<div class='card'><h1>{{m.name}} — {{m.kr_id}}</h1>{% for x in rows %}<p><b>{{x.sender_role}}:</b> {{x.message}}</p>{% endfor %}<form method='post'><textarea name='message' required></textarea><button>উত্তর দিন</button></form></div>""",m=member,rows=rows)

@app.route("/wallet")
@login_required
def wallet():
    m=current_member()
    with db() as c:
        rows=c.execute("SELECT * FROM wallet_ledger WHERE member_id=? ORDER BY id DESC",(m['id'],)).fetchall()
        approved=c.execute("SELECT COALESCE(SUM(amount),0) n FROM wallet_ledger WHERE member_id=? AND entry_type='topup' AND status='approved'",(m['id'],)).fetchone()['n']
        pending=c.execute("SELECT COALESCE(SUM(amount),0) n FROM wallet_ledger WHERE member_id=? AND entry_type='topup' AND status='pending'",(m['id'],)).fetchone()['n']
        commissions=c.execute("SELECT COALESCE(SUM(amount),0) n FROM commission_entries WHERE member_id=? AND status='approved'",(m['id'],)).fetchone()['n']
        pending_commissions=c.execute("SELECT COALESCE(SUM(amount),0) n FROM commission_entries WHERE member_id=? AND status='pending'",(m['id'],)).fetchone()['n']
        withdrawn=c.execute("SELECT COALESCE(SUM(amount),0) n FROM withdrawals WHERE member_id=? AND status='paid'",(m['id'],)).fetchone()['n']
    return page("ওয়ালেট", """<div class='card'><h1>ওয়ালেট</h1><p>অনুমোদিত কমিশন: ৳{{'%.2f'|format(commissions)}}</p><p>অপেক্ষমাণ কমিশন: ৳{{'%.2f'|format(pending_commissions)}}</p><p>উত্তোলিত কমিশন: ৳{{'%.2f'|format(withdrawn)}}</p><p>অনুমোদিত জমা: ৳{{'%.2f'|format(approved)}}</p><p>যাচাই অপেক্ষায়: ৳{{'%.2f'|format(pending)}}</p><p class='muted'>স্বয়ংক্রিয় পেমেন্ট গেটওয়ে যুক্ত নয়; তাই এখানে টাকা জমার অনুরোধ নথিভুক্ত হয়, যাচাই ছাড়া ব্যালেন্সে যোগ হয় না।</p><form method='post' action='{{url_for("wallet_topup")}}'><label>টাকার পরিমাণ</label><input name='amount' type='number' min='1' step='.01' required><label>যে নম্বর থেকে পেমেন্ট করেছেন</label><input name='phone' inputmode='numeric' pattern='01[0-9]{9}' required><label>ট্রানজেকশন আইডি</label><input name='txn' required><button>জমার আবেদন</button></form><table><tr><th>ধরন</th><th>টাকা</th><th>রেফারেন্স</th><th>অবস্থা</th></tr>{% for x in rows %}<tr><td>{{x.entry_type}}</td><td>৳{{x.amount}}</td><td>{{x.reference or '—'}}</td><td>{{x.status}}</td></tr>{% endfor %}</table></div>""",approved=approved,pending=pending,commissions=commissions,pending_commissions=pending_commissions,withdrawn=withdrawn,rows=rows)

@app.route("/wallet/topup",methods=["POST"])
@login_required
def wallet_topup():
    m=current_member(); amount=_money(request.form.get('amount')); phone=request.form.get('phone','').strip(); txn=request.form.get('txn','').strip()
    if amount<=0 or len(phone)!=11 or not phone.startswith('01') or not phone.isdigit() or not txn:
        flash("টাকা, পেমেন্ট নম্বর ও ট্রানজেকশন আইডি দিন।","error")
    else:
        with db() as c:
            try: c.execute("INSERT INTO wallet_ledger(member_id,entry_type,amount,reference,status,note) VALUES(?,'topup',?,?,'pending',?)",(m['id'],amount,txn,phone)); notify_member(c,m['id'],"ওয়ালেট জমার আবেদন","আপনার জমার আবেদন যাচাইয়ের অপেক্ষায় আছে।")
            except sqlite3.IntegrityError: flash("এই ট্রানজেকশন আইডি আগে জমা হয়েছে।","error")
            else: flash("জমার আবেদন জমা হয়েছে; যাচাই না হওয়া পর্যন্ত ব্যালেন্স যোগ হবে না।","ok")
    return redirect(url_for('wallet'))

@app.route("/admin/wallet")
@admin_required
def admin_wallet():
    with db() as c: rows=c.execute("SELECT w.*,m.name,m.kr_id,m.phone FROM wallet_ledger w JOIN members m ON m.id=w.member_id ORDER BY w.id DESC").fetchall()
    return page("ওয়ালেট যাচাই", """<div class='card'><h1>ওয়ালেট জমার আবেদন</h1><table><tr><th>সদস্য</th><th>টাকা</th><th>Txn</th><th>পেমেন্ট নম্বর</th><th>অবস্থা</th><th>অ্যাকশন</th></tr>{% for x in rows %}<tr><td>{{x.name}} ({{x.kr_id}})<br>{{x.phone}}</td><td>{{x.amount}}</td><td>{{x.reference}}</td><td>{{x.note}}</td><td>{{x.status}}</td><td>{% if x.status=='pending' %}<form method='post' action='{{url_for("admin_wallet_decide",wid=x.id,decision="approve")}}'><button>যাচাই ও অনুমোদন</button></form><form method='post' action='{{url_for("admin_wallet_decide",wid=x.id,decision="reject")}}'><button class='danger'>বাতিল</button></form>{% endif %}</td></tr>{% endfor %}</table></div>""",rows=rows)

@app.route("/admin/wallet/<int:wid>/<decision>",methods=["POST"])
@admin_required
def admin_wallet_decide(wid,decision):
    if decision not in {'approve','reject'}: abort(400)
    with db() as c:
        row=c.execute("SELECT * FROM wallet_ledger WHERE id=?",(wid,)).fetchone()
        if not row: abort(404)
        if row['status']=='pending':
            c.execute("UPDATE wallet_ledger SET status=? WHERE id=?",('approved' if decision=='approve' else 'rejected',wid))
            notify_member(c,row['member_id'],"ওয়ালেট আবেদন আপডেট","আপনার ওয়ালেট জমার আবেদন অনুমোদিত হয়েছে।" if decision=='approve' else "আপনার ওয়ালেট জমার আবেদন বাতিল হয়েছে।")
            audit(c,'wallet_topup_review',f"Ledger #{wid}: {decision}")
    return redirect(url_for('admin_wallet'))

@app.route("/leaderboard")
def leaderboard():
    with db() as c: rows=c.execute("SELECT m.name,m.kr_id,COALESCE(SUM(o.unit_price*o.quantity),0) sales FROM members m LEFT JOIN orders o ON o.member_id=m.id AND o.status='delivered' WHERE m.active=1 GROUP BY m.id ORDER BY sales DESC LIMIT 50").fetchall()
    return page("সেলস লিডারবোর্ড", """<div class='card'><h1>সদস্য সেলস লিডারবোর্ড</h1><table><tr><th>ক্রম</th><th>সদস্য</th><th>ডেলিভার্ড বিক্রি</th></tr>{% for x in rows %}<tr><td>{{loop.index}}</td><td>{{x.name}} ({{x.kr_id[:5]}}…)</td><td>৳{{'%.2f'|format(x.sales)}}</td></tr>{% endfor %}</table></div>""",rows=rows)

@app.route("/track/<int:oid>")
@login_required
def track_order(oid):
    m=current_member()
    with db() as c:
        o=c.execute("SELECT * FROM orders WHERE id=? AND member_id=?",(oid,m['id'])).fetchone()
        if not o: abort(404)
        history=c.execute("SELECT * FROM order_status_history WHERE order_id=? ORDER BY id",(oid,)).fetchall()
    return page("অর্ডার ট্র্যাকিং", """<div class='card'><h1>অর্ডার #{{o.id}}</h1><p>অবস্থা: {{o.status}}</p><p>কুরিয়ার: {{o.courier_name or 'নির্বাচিত নয়'}}</p><p>ট্র্যাকিং নম্বর: {{o.courier_tracking or 'নেই'}}</p><h3>অবস্থার ইতিহাস</h3>{% for h in history %}<p>{{h.created_at}} — {{h.old_status or 'নতুন'}} → {{h.new_status}}</p>{% endfor %}</div>""",o=o,history=history)


@app.route("/admin/database-backup", methods=["GET"])
@admin_required
def download_database_backup():
    """Download a transactionally consistent SQLite snapshot; admin-only."""
    if not os.path.isfile(DB_PATH):
        abort(404)
    snapshot = sqlite3.connect(":memory:")
    try:
        with db() as source:
            source.backup(snapshot)
        payload = snapshot.serialize()
    finally:
        snapshot.close()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    with db() as c:
        audit(c, "database_backup_download", f"SQLite snapshot downloaded at {stamp}")
    return send_file(BytesIO(payload), mimetype="application/vnd.sqlite3",
                     as_attachment=True, download_name=f"kr_ecommerce_backup_{stamp}.sqlite3")


@app.cli.command("init-db")
def init_db_command():
    init_db()
    bootstrap_admin()
    print("Database initialized.")


@app.errorhandler(403)
def forbidden(_error):
    return page("অনুমতি নেই", "<div class='card'><h2>এই পেজ দেখার অনুমতি আপনার নেই।</h2></div>"), 403


@app.errorhandler(404)
def not_found(_error):
    return page("পাওয়া যায়নি", "<div class='card'><h2>পেজ বা তথ্য পাওয়া যায়নি।</h2></div>"), 404


@app.errorhandler(413)
def upload_too_large(_error):
    return page("ফাইল বড়", "<div class='card'><h2>ছবিটি ৫ MB-এর বেশি। ছোট ছবি দিন।</h2></div>"), 413


# Preserve the original endpoint name used by existing templates.
app.add_url_rule("/admin/order/<int:oid>/status", endpoint="set_order", view_func=app.view_functions["_set_order_with_history"], methods=["POST"])

# Initialize tables and promote the configured registered admin. Existing rows are retained.
init_db()
bootstrap_admin()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
