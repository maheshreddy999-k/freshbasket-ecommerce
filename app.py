import os
import sqlite3
import uuid
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "freshbasket.db")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "freshbasket-dev-secret-change-in-prod")

COUPONS = {
    "FRESH10": {"type": "percent", "value": 10, "min_order": 199, "label": "10% off above ₹199"},
    "FIRST50": {"type": "flat", "value": 50, "min_order": 250, "label": "Flat ₹50 off above ₹250"},
    "ORGANIC15": {"type": "percent", "value": 15, "min_order": 400, "label": "15% off above ₹400"},
}

FREE_DELIVERY_THRESHOLD = 299
DELIVERY_FEE = 39
ORDER_STATUSES = ["Placed", "Packed", "Out for Delivery", "Delivered", "Cancelled"]


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            phone TEXT DEFAULT '',
            address TEXT DEFAULT '',
            role TEXT NOT NULL DEFAULT 'customer',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            slug TEXT UNIQUE NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            original_price REAL,
            unit TEXT NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            is_organic INTEGER NOT NULL DEFAULT 0,
            is_featured INTEGER NOT NULL DEFAULT 0,
            origin TEXT DEFAULT 'Local Farm',
            emoji TEXT DEFAULT '🥬',
            badge TEXT DEFAULT '',
            description TEXT NOT NULL,
            nutrition TEXT DEFAULT '',
            rating REAL NOT NULL DEFAULT 4.5,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            user_name TEXT NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS cart_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            UNIQUE(session_id, product_id),
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_number TEXT UNIQUE NOT NULL,
            user_id INTEGER,
            customer_name TEXT NOT NULL,
            customer_email TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            address TEXT NOT NULL,
            city TEXT NOT NULL,
            pincode TEXT NOT NULL,
            delivery_slot TEXT NOT NULL,
            payment_method TEXT NOT NULL,
            payment_ref TEXT DEFAULT '',
            payment_status TEXT NOT NULL DEFAULT 'Paid',
            coupon_code TEXT DEFAULT '',
            subtotal REAL NOT NULL,
            discount REAL NOT NULL DEFAULT 0,
            delivery_fee REAL NOT NULL DEFAULT 0,
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Placed',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER,
            product_name TEXT NOT NULL,
            unit TEXT NOT NULL,
            price REAL NOT NULL,
            quantity INTEGER NOT NULL,
            emoji TEXT DEFAULT '🥬',
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
        );
        """
    )

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Seed users if empty
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        db.executemany(
            """
            INSERT INTO users (name, email, password_hash, phone, address, role, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "Store Admin",
                    "admin@freshbasket.in",
                    generate_password_hash("admin123"),
                    "9876543210",
                    "FreshBasket Hub, Market Yard",
                    "admin",
                    now,
                ),
                (
                    "Demo Buyer",
                    "buyer@freshbasket.in",
                    generate_password_hash("buyer123"),
                    "9123456789",
                    "14-22 Green Valley Apartments, Main Road",
                    "customer",
                    now,
                ),
            ],
        )

    # Seed products if empty
    if db.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        sample_products = [
            ("Country Tomatoes", "country-tomatoes", "Vegetables", 34, 45, "1 kg", 65, 0, 1, "Guntur Farms", "🍅", "Best Seller", "Vine-ripened tangy red country tomatoes ideal for curries, chutneys, and daily cooking.", "Rich in Lycopene & Vitamin C", 4.7),
            ("Alphonso Mangoes", "alphonso-mangoes", "Fruits", 320, 390, "1 kg", 28, 1, 1, "Ratnagiri Orchards", "🥭", "Seasonal", "Sweet, aromatic, fiber-free Alphonso mangoes hand-picked at peak ripeness.", "High in Vitamin A & Antioxidants", 4.9),
            ("Fresh Palak (Spinach)", "fresh-palak", "Leafy Greens", 22, 30, "1 bunch", 42, 1, 1, "Local Organic Farm", "🥬", "Organic", "Crisp, tender green spinach leaves washed and packed the same morning.", "Iron, Folate & Calcium", 4.6),
            ("Red Onions", "red-onions", "Vegetables", 38, 48, "1 kg", 90, 0, 0, "Kurnool Farms", "🧅", "", "Firm, pungent red onions with dry outer skins for longer kitchen storage.", "Vitamin B6 & Quercetin", 4.5),
            ("Robusta Bananas", "robusta-bananas", "Fruits", 48, 60, "1 dozen", 54, 0, 1, "Godavari Belt", "🍌", "Fresh Pick", "Naturally ripened creamy bananas—great for breakfast bowls, smoothies, and snacks.", "Potassium & Quick Energy", 4.7),
            ("Farm Potatoes", "farm-potatoes", "Vegetables", 32, 40, "1 kg", 110, 0, 0, "Agra Farms", "🥔", "", "Smooth-skinned versatile potatoes perfect for roasting, frying, and curries.", "Potassium & Vitamin B6", 4.4),
            ("Crisp Red Apples", "crisp-red-apples", "Fruits", 165, 195, "1 kg", 36, 0, 1, "Shimla Orchards", "🍎", "Imported Grade", "Crunchy, sweet-tart mountain apples packed with natural freshness.", "Dietary Fiber & Vitamin C", 4.8),
            ("Organic Broccoli", "organic-broccoli", "Organic", 75, 95, "500 g", 18, 1, 0, "Ooty Hydroponic", "🥦", "Organic", "Pesticide-free tight green broccoli florets suited for stir-fries and steaming.", "Vitamin K, C & Fiber", 4.6),
            ("Fresh Carrots", "fresh-carrots", "Vegetables", 45, 58, "500 g", 48, 0, 0, "Nilgiri Hills", "🥕", "", "Sweet, crunchy orange carrots ideal for salads, juices, and pulao.", "Beta-Carotene & Vitamin A", 4.5),
            ("Green Capsicum", "green-capsicum", "Vegetables", 52, 65, "500 g", 30, 0, 0, "Chittoor Farms", "🫑", "", "Glossy, thick-walled bell peppers bursting with crisp flavor.", "Vitamin C & Antioxidants", 4.4),
            ("Seedless Green Grapes", "seedless-green-grapes", "Fruits", 95, 120, "500 g", 24, 0, 1, "Nashik Vineyards", "🍇", "Sweet Pick", "Juicy, crisp seedless green grapes chilled immediately after harvest.", "Resveratrol & Vitamin K", 4.7),
            ("Fresh Coriander (Kothmir)", "fresh-coriander", "Leafy Greens", 15, 22, "1 bunch", 55, 1, 0, "Local Hydroponic", "🌿", "Farm Fresh", "Fragrant green coriander leaves with tender stems to finish every dish.", "Vitamin A, C & K", 4.8),
            ("Ripe Avocados", "ripe-avocados", "Exotics", 180, 220, "2 pcs", 14, 1, 1, "Coorg Estate", "🥑", "Limited", "Creamy, buttery avocados ready to slice for toast, guacamole, or salads.", "Healthy Fats & Folate", 4.8),
            ("Sweet Pomegranates", "sweet-pomegranates", "Fruits", 140, 170, "1 kg", 32, 0, 0, "Anantapur Orchards", "🍎", "Ruby Arils", "Heavy, juicy pomegranates filled with deep-red sweet ruby seeds.", "Iron & Antioxidants", 4.6),
            ("Baby Strawberries", "baby-strawberries", "Exotics", 130, 160, "250 g pack", 9, 1, 0, "Mahabaleshwar", "🍓", "Low Stock", "Sweet-tangy bright red strawberries picked at dawn and punnet-packed.", "Vitamin C & Manganese", 4.9),
            ("Tender Cucumber", "tender-cucumber", "Vegetables", 28, 36, "500 g", 60, 0, 0, "Local Farm", "🥒", "", "Cool, crisp hydrating cucumbers ideal for daily salads and raitas.", "95% Hydration & Vitamin K", 4.5),
        ]
        for p in sample_products:
            db.execute(
                """
                INSERT INTO products
                (name, slug, category, price, original_price, unit, stock, is_organic, is_featured,
                 origin, emoji, badge, description, nutrition, rating, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*p, now),
            )

        # Seed a couple of reviews
        db.executemany(
            """
            INSERT INTO reviews (product_id, user_name, rating, comment, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (1, "Ananya R.", 5, "Very fresh and juicy tomatoes, packed neatly without bruising.", now),
                (2, "Karthik M.", 5, "Authentic Alphonso aroma and super sweet. Worth every rupee!", now),
                (3, "Priya S.", 4, "Crisp spinach leaves and clean roots. Delivered early morning.", now),
            ],
        )

    # Seed one sample order for demo buyer so order management is immediately visible
    if db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0:
        buyer = db.execute("SELECT id FROM users WHERE email = ?", ("buyer@freshbasket.in",)).fetchone()
        if buyer:
            order_no = "FB-2026-1001"
            cur = db.execute(
                """
                INSERT INTO orders
                (order_number, user_id, customer_name, customer_email, customer_phone,
                 address, city, pincode, delivery_slot, payment_method, payment_ref,
                 payment_status, coupon_code, subtotal, discount, delivery_fee, total, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_no,
                    buyer["id"],
                    "Demo Buyer",
                    "buyer@freshbasket.in",
                    "9123456789",
                    "14-22 Green Valley Apartments, Main Road",
                    "Guntur",
                    "522509",
                    "Morning (7:00 AM - 10:00 AM)",
                    "UPI",
                    "UPI-DEMO94821",
                    "Paid",
                    "FRESH10",
                    376.0,
                    37.6,
                    0.0,
                    338.4,
                    "Out for Delivery",
                    now,
                ),
            )
            order_id = cur.lastrowid
            db.executemany(
                """
                INSERT INTO order_items (order_id, product_id, product_name, unit, price, quantity, emoji)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (order_id, 2, "Alphonso Mangoes", "1 kg", 320.0, 1, "🥭"),
                    (order_id, 1, "Country Tomatoes", "1 kg", 34.0, 1, "🍅"),
                    (order_id, 3, "Fresh Palak (Spinach)", "1 bunch", 22.0, 1, "🥬"),
                ],
            )

    db.commit()
    db.close()


# ---------------------------------------------------------------------------
# Session & Cart helpers
# ---------------------------------------------------------------------------

def get_cart_session_id():
    if "cart_sid" not in session:
        session["cart_sid"] = str(uuid.uuid4())
    return session["cart_sid"]


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def get_cart_details():
    db = get_db()
    sid = get_cart_session_id()
    rows = db.execute(
        """
        SELECT c.id AS cart_id, c.quantity, p.*
        FROM cart_items c
        JOIN products p ON p.id = c.product_id
        WHERE c.session_id = ?
        ORDER BY c.id DESC
        """,
        (sid,),
    ).fetchall()

    items = []
    subtotal = 0.0
    total_qty = 0
    for row in rows:
        line_total = round(row["price"] * row["quantity"], 2)
        subtotal += line_total
        total_qty += row["quantity"]
        items.append({"row": row, "line_total": line_total})

    subtotal = round(subtotal, 2)
    coupon_code = session.get("coupon_code", "").upper()
    discount = 0.0
    coupon_info = None

    if coupon_code in COUPONS and subtotal >= COUPONS[coupon_code]["min_order"]:
        coupon_info = COUPONS[coupon_code]
        if coupon_info["type"] == "percent":
            discount = round(subtotal * (coupon_info["value"] / 100.0), 2)
        else:
            discount = round(min(coupon_info["value"], subtotal), 2)
    elif coupon_code:
        session.pop("coupon_code", None)
        coupon_code = ""

    after_discount = max(0.0, subtotal - discount)
    delivery_fee = 0.0 if (after_discount >= FREE_DELIVERY_THRESHOLD or after_discount == 0) else DELIVERY_FEE
    total = round(after_discount + delivery_fee, 2)
    remaining_for_free = max(0.0, round(FREE_DELIVERY_THRESHOLD - after_discount, 2))

    return {
        "items": items,
        "count": total_qty,
        "subtotal": subtotal,
        "coupon_code": coupon_code,
        "coupon_info": coupon_info,
        "discount": discount,
        "delivery_fee": delivery_fee,
        "total": total,
        "remaining_for_free": remaining_for_free,
    }


@app.context_processor
def inject_globals():
    cart = get_cart_details()
    return {
        "user": current_user(),
        "cart_count": cart["count"],
        "free_delivery_threshold": FREE_DELIVERY_THRESHOLD,
        "coupons": COUPONS,
        "order_statuses": ORDER_STATUSES,
    }


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user():
            flash("Please sign in to continue.", "info")
            return redirect(url_for("auth", next=request.path))
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user = current_user()
        if not user or user["role"] != "admin":
            flash("Admin access required.", "error")
            return redirect(url_for("auth", next=request.path))
        return f(*args, **kwargs)
    return decorated


# ---------------------------------------------------------------------------
# Storefront routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    db = get_db()
    category = request.args.get("category", "All")
    query = request.args.get("q", "").strip()
    sort = request.args.get("sort", "featured")
    organic_only = request.args.get("organic", "0") == "1"

    sql = "SELECT * FROM products WHERE 1=1"
    params = []

    if category and category != "All":
        if category == "Organic":
            sql += " AND is_organic = 1"
        else:
            sql += " AND category = ?"
            params.append(category)

    if query:
        sql += " AND (name LIKE ? OR description LIKE ? OR category LIKE ? OR origin LIKE ?)"
        like = f"%{query}%"
        params.extend([like, like, like, like])

    if organic_only:
        sql += " AND is_organic = 1"

    sort_map = {
        "featured": "is_featured DESC, rating DESC",
        "price_asc": "price ASC",
        "price_desc": "price DESC",
        "rating": "rating DESC",
        "newest": "id DESC",
    }
    sql += f" ORDER BY {sort_map.get(sort, 'is_featured DESC, id ASC')}"

    products = db.execute(sql, params).fetchall()
    categories = ["All", "Vegetables", "Fruits", "Leafy Greens", "Organic", "Exotics"]
    return render_template(
        "index.html",
        products=products,
        categories=categories,
        active_category=category,
        search_query=query,
        sort=sort,
        organic_only=organic_only,
    )


@app.route("/product/<slug>", methods=["GET", "POST"])
def product_detail(slug):
    db = get_db()
    product = db.execute("SELECT * FROM products WHERE slug = ?", (slug,)).fetchone()
    if not product:
        flash("Product not found.", "error")
        return redirect(url_for("index"))

    if request.method == "POST":
        user_name = request.form.get("user_name", "").strip()
        if current_user() and not user_name:
            user_name = current_user()["name"]
        rating = max(1, min(5, int(request.form.get("rating", 5))))
        comment = request.form.get("comment", "").strip()
        if user_name and comment:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db.execute(
                "INSERT INTO reviews (product_id, user_name, rating, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                (product["id"], user_name, rating, comment, now),
            )
            avg = db.execute("SELECT ROUND(AVG(rating), 1) FROM reviews WHERE product_id = ?", (product["id"],)).fetchone()[0]
            if avg:
                db.execute("UPDATE products SET rating = ? WHERE id = ?", (avg, product["id"]))
            db.commit()
            flash("Thanks! Your review has been posted.", "success")
            return redirect(url_for("product_detail", slug=slug))
        flash("Please provide your name and review comment.", "error")

    reviews = db.execute(
        "SELECT * FROM reviews WHERE product_id = ? ORDER BY id DESC", (product["id"],)
    ).fetchall()
    related = db.execute(
        "SELECT * FROM products WHERE category = ? AND id != ? LIMIT 4",
        (product["category"], product["id"]),
    ).fetchall()
    return render_template("product_detail.html", product=product, reviews=reviews, related=related)


# ---------------------------------------------------------------------------
# Cart routes
# ---------------------------------------------------------------------------

@app.route("/cart")
def cart():
    return render_template("cart.html", cart=get_cart_details())


@app.route("/cart/add/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    db = get_db()
    product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if not product:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "message": "Product not found"}), 404
        flash("Product not found.", "error")
        return redirect(url_for("index"))

    qty = max(1, int(request.form.get("quantity", 1)))
    sid = get_cart_session_id()
    existing = db.execute(
        "SELECT * FROM cart_items WHERE session_id = ? AND product_id = ?", (sid, product_id)
    ).fetchone()

    new_qty = (existing["quantity"] + qty) if existing else qty
    if new_qty > product["stock"]:
        msg = f"Only {product['stock']} {product['unit']} available in stock."
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "message": msg}), 400
        flash(msg, "error")
        return redirect(request.referrer or url_for("index"))

    if existing:
        db.execute(
            "UPDATE cart_items SET quantity = ? WHERE id = ?", (new_qty, existing["id"])
        )
    else:
        db.execute(
            "INSERT INTO cart_items (session_id, product_id, quantity) VALUES (?, ?, ?)",
            (sid, product_id, qty),
        )
    db.commit()

    cart_data = get_cart_details()
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(
            {
                "ok": True,
                "message": f"Added {product['name']} to basket",
                "cart_count": cart_data["count"],
                "total": cart_data["total"],
            }
        )
    flash(f"Added {product['name']} to your basket.", "success")
    return redirect(request.referrer or url_for("cart"))


@app.route("/cart/update/<int:cart_id>", methods=["POST"])
def update_cart(cart_id):
    db = get_db()
    sid = get_cart_session_id()
    action = request.form.get("action", "set")
    item = db.execute(
        """
        SELECT c.*, p.stock, p.name, p.unit
        FROM cart_items c JOIN products p ON p.id = c.product_id
        WHERE c.id = ? AND c.session_id = ?
        """,
        (cart_id, sid),
    ).fetchone()
    if not item:
        return redirect(url_for("cart"))

    if action == "inc":
        qty = item["quantity"] + 1
    elif action == "dec":
        qty = item["quantity"] - 1
    else:
        qty = int(request.form.get("quantity", 1))

    if qty <= 0:
        db.execute("DELETE FROM cart_items WHERE id = ?", (cart_id,))
    elif qty > item["stock"]:
        flash(f"Only {item['stock']} {item['unit']} of {item['name']} in stock.", "error")
    else:
        db.execute("UPDATE cart_items SET quantity = ? WHERE id = ?", (qty, cart_id))
    db.commit()
    return redirect(url_for("cart"))


@app.route("/cart/remove/<int:cart_id>", methods=["POST"])
def remove_from_cart(cart_id):
    db = get_db()
    db.execute(
        "DELETE FROM cart_items WHERE id = ? AND session_id = ?", (cart_id, get_cart_session_id())
    )
    db.commit()
    flash("Item removed from basket.", "info")
    return redirect(url_for("cart"))


@app.route("/cart/coupon", methods=["POST"])
def apply_coupon():
    code = request.form.get("coupon_code", "").strip().upper()
    if not code:
        session.pop("coupon_code", None)
        flash("Coupon removed.", "info")
        return redirect(url_for("cart"))

    cart_data = get_cart_details()
    if code not in COUPONS:
        flash("Invalid coupon code.", "error")
    elif cart_data["subtotal"] < COUPONS[code]["min_order"]:
        flash(f"Minimum order ₹{COUPONS[code]['min_order']} required for {code}.", "error")
    else:
        session["coupon_code"] = code
        flash(f"Coupon {code} applied!", "success")
    return redirect(url_for("cart"))


# ---------------------------------------------------------------------------
# Checkout & Orders
# ---------------------------------------------------------------------------

@app.route("/checkout", methods=["GET", "POST"])
def checkout():
    cart_data = get_cart_details()
    if not cart_data["items"]:
        flash("Your basket is empty. Add some fresh produce first!", "info")
        return redirect(url_for("index"))

    if request.method == "POST":
        db = get_db()
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        city = request.form.get("city", "").strip()
        pincode = request.form.get("pincode", "").strip()
        delivery_slot = request.form.get("delivery_slot", "Morning (7:00 AM - 10:00 AM)")
        payment_method = request.form.get("payment_method", "UPI")
        upi_id = request.form.get("upi_id", "").strip()
        card_last4 = request.form.get("card_number", "").replace(" ", "")[-4:]
        bank_name = request.form.get("bank_name", "").strip()

        if not all([name, email, phone, address, city, pincode]):
            flash("Please fill in all required delivery fields.", "error")
            return render_template("checkout.html", cart=cart_data)

        if payment_method == "UPI":
            payment_ref = f"UPI-{upi_id or 'PAY'}-{uuid.uuid4().hex[:6].upper()}"
            payment_status = "Paid"
        elif payment_method == "Card":
            payment_ref = f"CARD-****{card_last4 or '0000'}-{uuid.uuid4().hex[:5].upper()}"
            payment_status = "Paid"
        elif payment_method == "Net Banking":
            payment_ref = f"NB-{bank_name or 'BANK'}-{uuid.uuid4().hex[:6].upper()}"
            payment_status = "Paid"
        else:
            payment_method = "Cash on Delivery"
            payment_ref = "Pay on doorstep"
            payment_status = "Pending"

        # Verify stock before creating order
        for item in cart_data["items"]:
            p = db.execute("SELECT stock, name FROM products WHERE id = ?", (item["row"]["id"],)).fetchone()
            if not p or p["stock"] < item["row"]["quantity"]:
                flash(f"Insufficient stock for {item['row']['name']}.", "error")
                return redirect(url_for("cart"))

        order_number = f"FB-{datetime.now().strftime('%Y%m')}-{uuid.uuid4().hex[:5].upper()}"
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        user = current_user()

        cur = db.execute(
            """
            INSERT INTO orders
            (order_number, user_id, customer_name, customer_email, customer_phone,
             address, city, pincode, delivery_slot, payment_method, payment_ref,
             payment_status, coupon_code, subtotal, discount, delivery_fee, total, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_number,
                user["id"] if user else None,
                name,
                email,
                phone,
                address,
                city,
                pincode,
                delivery_slot,
                payment_method,
                payment_ref,
                payment_status,
                cart_data["coupon_code"],
                cart_data["subtotal"],
                cart_data["discount"],
                cart_data["delivery_fee"],
                cart_data["total"],
                "Placed",
                now,
            ),
        )
        order_id = cur.lastrowid

        for item in cart_data["items"]:
            r = item["row"]
            db.execute(
                """
                INSERT INTO order_items (order_id, product_id, product_name, unit, price, quantity, emoji)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (order_id, r["id"], r["name"], r["unit"], r["price"], r["quantity"], r["emoji"]),
            )
            db.execute(
                "UPDATE products SET stock = MAX(0, stock - ?) WHERE id = ?",
                (r["quantity"], r["id"]),
            )

        db.execute("DELETE FROM cart_items WHERE session_id = ?", (get_cart_session_id(),))
        db.commit()
        session.pop("coupon_code", None)
        session["last_order_number"] = order_number

        flash(f"Order {order_number} placed successfully!", "success")
        return redirect(url_for("order_detail", order_number=order_number))

    return render_template("checkout.html", cart=cart_data)


@app.route("/orders")
def orders():
    db = get_db()
    user = current_user()
    if user:
        rows = db.execute(
            "SELECT * FROM orders WHERE user_id = ? OR customer_email = ? ORDER BY id DESC",
            (user["id"], user["email"]),
        ).fetchall()
    elif session.get("last_order_number"):
        rows = db.execute(
            "SELECT * FROM orders WHERE order_number = ? ORDER BY id DESC",
            (session["last_order_number"],),
        ).fetchall()
    else:
        rows = []

    order_list = []
    for o in rows:
        items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (o["id"],)).fetchall()
        order_list.append({"order": o, "items": items})

    return render_template("orders.html", orders=order_list)


@app.route("/order/<order_number>")
def order_detail(order_number):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE order_number = ?", (order_number,)).fetchone()
    if not order:
        flash("Order not found.", "error")
        return redirect(url_for("orders"))
    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order["id"],)).fetchall()
    return render_template("order_detail.html", order=order, items=items)


@app.route("/order/<order_number>/cancel", methods=["POST"])
def cancel_order(order_number):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE order_number = ?", (order_number,)).fetchone()
    if not order:
        flash("Order not found.", "error")
        return redirect(url_for("orders"))

    if order["status"] not in ("Placed", "Packed"):
        flash("This order can no longer be cancelled.", "error")
        return redirect(url_for("order_detail", order_number=order_number))

    db.execute("UPDATE orders SET status = 'Cancelled' WHERE id = ?", (order["id"],))
    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order["id"],)).fetchall()
    for it in items:
        if it["product_id"]:
            db.execute(
                "UPDATE products SET stock = stock + ? WHERE id = ?",
                (it["quantity"], it["product_id"]),
            )
    db.commit()
    flash(f"Order {order_number} has been cancelled and stock restored.", "info")
    return redirect(url_for("order_detail", order_number=order_number))


@app.route("/order/<order_number>/reorder", methods=["POST"])
def reorder(order_number):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE order_number = ?", (order_number,)).fetchone()
    if not order:
        return redirect(url_for("orders"))

    sid = get_cart_session_id()
    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order["id"],)).fetchall()
    added = 0
    for it in items:
        if not it["product_id"]:
            continue
        p = db.execute("SELECT stock FROM products WHERE id = ?", (it["product_id"],)).fetchone()
        if p and p["stock"] > 0:
            qty = min(it["quantity"], p["stock"])
            existing = db.execute(
                "SELECT id FROM cart_items WHERE session_id = ? AND product_id = ?",
                (sid, it["product_id"]),
            ).fetchone()
            if existing:
                db.execute("UPDATE cart_items SET quantity = ? WHERE id = ?", (qty, existing["id"]))
            else:
                db.execute(
                    "INSERT INTO cart_items (session_id, product_id, quantity) VALUES (?, ?, ?)",
                    (sid, it["product_id"], qty),
                )
            added += 1
    db.commit()
    flash(f"{added} item(s) added back to your basket!", "success")
    return redirect(url_for("cart"))


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

@app.route("/auth", methods=["GET", "POST"])
def auth():
    mode = request.args.get("mode", "login")
    next_url = request.args.get("next", url_for("index"))

    if request.method == "POST":
        db = get_db()
        action = request.form.get("action", "login")
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if action == "register":
            name = request.form.get("name", "").strip()
            phone = request.form.get("phone", "").strip()
            if not name or not email or len(password) < 6:
                flash("Enter a valid name, email, and password (min 6 characters).", "error")
                return render_template("auth.html", mode="register", next_url=next_url)

            exists = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if exists:
                flash("An account with this email already exists.", "error")
                return render_template("auth.html", mode="login", next_url=next_url)

            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash, phone, role, created_at) VALUES (?, ?, ?, ?, 'customer', ?)",
                (name, email, generate_password_hash(password), phone, now),
            )
            db.commit()
            session["user_id"] = cur.lastrowid
            flash(f"Welcome to FreshBasket, {name}!", "success")
            return redirect(next_url or url_for("index"))

        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "error")
            return render_template("auth.html", mode="login", next_url=next_url)

        session["user_id"] = user["id"]
        flash(f"Welcome back, {user['name']}!", "success")
        if user["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(next_url or url_for("index"))

    return render_template("auth.html", mode=mode, next_url=next_url)


@app.route("/logout")
def logout():
    session.pop("user_id", None)
    flash("You have been signed out.", "info")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# Admin Dashboard
# ---------------------------------------------------------------------------

@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    status_filter = request.args.get("status", "All")
    products = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()

    if status_filter != "All":
        all_orders = db.execute(
            "SELECT * FROM orders WHERE status = ? ORDER BY id DESC", (status_filter,)
        ).fetchall()
    else:
        all_orders = db.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()

    revenue = db.execute(
        "SELECT COALESCE(SUM(total), 0) FROM orders WHERE status != 'Cancelled'"
    ).fetchone()[0]
    order_count = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    low_stock = db.execute("SELECT COUNT(*) FROM products WHERE stock <= 15").fetchone()[0]

    stats = {
        "revenue": round(revenue, 2),
        "order_count": order_count,
        "low_stock": low_stock,
        "product_count": len(products),
    }
    return render_template(
        "admin.html",
        products=products,
        orders=all_orders,
        stats=stats,
        status_filter=status_filter,
    )


@app.route("/admin/product/add", methods=["POST"])
@admin_required
def admin_add_product():
    db = get_db()
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "Vegetables")
    price = float(request.form.get("price", 0))
    original_price = request.form.get("original_price", "").strip()
    orig_val = float(original_price) if original_price else None
    unit = request.form.get("unit", "1 kg").strip()
    stock = int(request.form.get("stock", 0))
    is_organic = 1 if request.form.get("is_organic") else 0
    origin = request.form.get("origin", "Local Farm").strip()
    emoji = request.form.get("emoji", "🥬").strip() or "🥬"
    description = request.form.get("description", "Fresh farm produce.").strip()

    slug_base = "-".join(name.lower().split())
    slug = f"{slug_base}-{uuid.uuid4().hex[:4]}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    db.execute(
        """
        INSERT INTO products
        (name, slug, category, price, original_price, unit, stock, is_organic, origin, emoji, description, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (name, slug, category, price, orig_val, unit, stock, is_organic, origin, emoji, description, now),
    )
    db.commit()
    flash(f"Product '{name}' added!", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/product/update/<int:product_id>", methods=["POST"])
@admin_required
def admin_update_product(product_id):
    db = get_db()
    price = float(request.form.get("price", 0))
    stock = int(request.form.get("stock", 0))
    db.execute("UPDATE products SET price = ?, stock = ? WHERE id = ?", (price, stock, product_id))
    db.commit()
    flash("Product updated.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/product/delete/<int:product_id>", methods=["POST"])
@admin_required
def admin_delete_product(product_id):
    db = get_db()
    db.execute("DELETE FROM products WHERE id = ?", (product_id,))
    db.commit()
    flash("Product deleted.", "info")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/order/status/<int:order_id>", methods=["POST"])
@admin_required
def admin_update_order_status(order_id):
    db = get_db()
    new_status = request.form.get("status", "Placed")
    if new_status in ORDER_STATUSES:
        db.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
        if new_status == "Delivered":
            db.execute("UPDATE orders SET payment_status = 'Paid' WHERE id = ?", (order_id,))
        db.commit()
        flash(f"Order status updated to {new_status}.", "success")
    return redirect(url_for("admin_dashboard"))


# ---------------------------------------------------------------------------
# JSON API Endpoints
# ---------------------------------------------------------------------------

@app.route("/api/products")
def api_products():
    rows = get_db().execute("SELECT * FROM products ORDER BY id ASC").fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/cart")
def api_cart():
    c = get_cart_details()
    return jsonify(
        {
            "count": c["count"],
            "subtotal": c["subtotal"],
            "discount": c["discount"],
            "delivery_fee": c["delivery_fee"],
            "total": c["total"],
            "items": [
                {
                    "id": it["row"]["id"],
                    "name": it["row"]["name"],
                    "price": it["row"]["price"],
                    "quantity": it["row"]["quantity"],
                    "line_total": it["line_total"],
                }
                for it in c["items"]
            ],
        }
    )


@app.route("/api/cart/count")
def api_cart_count():
    return jsonify({"count": get_cart_details()["count"]})


@app.route("/api/orders/<order_number>")
def api_order(order_number):
    db = get_db()
    order = db.execute("SELECT * FROM orders WHERE order_number = ?", (order_number,)).fetchone()
    if not order:
        return jsonify({"error": "Not found"}), 404
    items = db.execute("SELECT * FROM order_items WHERE order_id = ?", (order["id"],)).fetchall()
    return jsonify({"order": dict(order), "items": [dict(i) for i in items]})


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
