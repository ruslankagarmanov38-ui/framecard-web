import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DB_PATH = os.environ.get("DB_PATH", "framecard.db")
ADMIN_PIN = os.environ.get("ADMIN_PIN", "2026")

# Список оригинальных серийников (можно пополнять здесь или прямо из админ-панели сайта)
INITIAL_SERIALS = [
    ("9776553", "FrameCard Base • Классическая серия"),
    ("9777553", "FrameCard Max • Усиленная серия"),
    ("9775101", "FrameCard Compact • Партия №1"),
    ("9776102", "FrameCard Base • Партия №1"),
    ("9777701", "FrameCard Max Фиолетовый • Лимитированная серия (1/3)"),
    ("9777702", "FrameCard Max Фиолетовый • Лимитированная серия (2/3)"),
    ("9777703", "FrameCard Max Фиолетовый • Лимитированная серия (3/3)")
]

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            subtitle TEXT NOT NULL,
            price INTEGER NOT NULL,
            stock INTEGER NOT NULL,
            preorder_left INTEGER NOT NULL,
            colors TEXT NOT NULL,
            tag TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_type TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            product_id TEXT NOT NULL,
            product_name TEXT NOT NULL,
            price INTEGER NOT NULL,
            color TEXT NOT NULL,
            comment TEXT,
            status TEXT DEFAULT 'Новый',
            created_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS serials (
            code TEXT PRIMARY KEY,
            info TEXT NOT NULL
        )
    """)

    cur.execute("SELECT COUNT(*) FROM products")
    if cur.fetchone()[0] == 0:
        initial_products = [
            ("compact", "FrameCard Compact", "Базовая защита пропуска • Облегчённый корпус", 50, 0, 8, "Стандартный", "Базовая"),
            ("base", "FrameCard Base", "Закруглённые края • 1 заглушка-фиксатор • Гарантия 3 дня", 100, 0, 14, "Синий, Голубой, Красный", "Популярная"),
            ("max", "FrameCard Max", "Усиленный рельефный корпус • 3 заглушки • Гарантия 7 дней", 150, 0, 4, "Титан, Чёрный, Синий", "Прочность"),
            ("max_purple", "FrameCard Max Фиолетовый", "Эксклюзивный драконий перелив • 3 заглушки • Гарантия 7 дней", 200, 0, 0, "Фиолетовый (Dragon Color)", "Лимитированная")
        ]
        cur.executemany(
            "INSERT INTO products (id, name, subtitle, price, stock, preorder_left, colors, tag) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            initial_products
        )

    cur.execute("SELECT COUNT(*) FROM serials")
    if cur.fetchone()[0] == 0:
        cur.executemany("INSERT INTO serials (code, info) VALUES (?, ?)", INITIAL_SERIALS)

    conn.commit()
    conn.close()

init_db()

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/products", methods=["GET"])
def api_products():
    conn = get_db()
    rows = conn.execute("SELECT * FROM products").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/order", methods=["POST"])
def api_order():
    data = request.json or {}
    product_id = data.get("product_id")
    order_type = data.get("order_type", "Предзаказ")
    name = (data.get("customer_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    color = (data.get("color") or "").strip()
    comment = (data.get("comment") or "").strip()

    if not all([product_id, name, phone]):
        return jsonify({"ok": False, "error": "Введите имя и телефон."}), 400

    conn = get_db()
    prod = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if not prod:
        conn.close()
        return jsonify({"ok": False, "error": "Модель не найдена."}), 404

    if order_type == "Покупка":
        if prod["stock"] <= 0:
            conn.close()
            return jsonify({"ok": False, "error": "Сейчас нет в наличии. Оформите предзаказ."}), 400
        conn.execute("UPDATE products SET stock = stock - 1 WHERE id = ?", (product_id,))
    else:
        if prod["preorder_left"] <= 0:
            conn.close()
            return jsonify({"ok": False, "error": "Места на предзаказ этой модели закончились."}), 400
        conn.execute("UPDATE products SET preorder_left = preorder_left - 1 WHERE id = ?", (product_id,))

    conn.execute(
        """INSERT INTO orders (order_type, customer_name, phone, product_id, product_name, price, color, comment, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (order_type, name, phone, product_id, prod["name"], prod["price"], color or "Стандарт", comment, datetime.now().strftime("%d.%m %H:%M"))
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/verify", methods=["POST"])
def api_verify():
    data = request.json or {}
    raw = (data.get("code") or "").strip()
    if not raw:
        return jsonify({"authentic": False, "info": "Пустой код"})
    conn = get_db()
    row = conn.execute("SELECT * FROM serials WHERE code = ?", (raw,)).fetchone()
    conn.close()
    if row:
        return jsonify({"authentic": True, "info": row["info"]})
    return jsonify({"authentic": False})

@app.route("/api/admin/data", methods=["POST"])
def api_admin_data():
    data = request.json or {}
    if data.get("pin") != ADMIN_PIN:
        return jsonify({"ok": False, "error": "Неверный пароль"}), 403
    conn = get_db()
    products = [dict(r) for r in conn.execute("SELECT * FROM products").fetchall()]
    orders = [dict(r) for r in conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()]
    serials = [dict(r) for r in conn.execute("SELECT * FROM serials ORDER BY code ASC").fetchall()]
    conn.close()
    return jsonify({"ok": True, "products": products, "orders": orders, "serials": serials})

@app.route("/api/admin/update_product", methods=["POST"])
def api_admin_update_product():
    data = request.json or {}
    if data.get("pin") != ADMIN_PIN:
        return jsonify({"ok": False, "error": "Нет доступа"}), 403
    pid = data.get("product_id")
    stock = max(0, int(data.get("stock", 0)))
    preorder_left = max(0, int(data.get("preorder_left", 0)))
    conn = get_db()
    conn.execute("UPDATE products SET stock = ?, preorder_left = ? WHERE id = ?", (stock, preorder_left, pid))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/admin/serial", methods=["POST"])
def api_admin_serial():
    data = request.json or {}
    if data.get("pin") != ADMIN_PIN:
        return jsonify({"ok": False, "error": "Нет доступа"}), 403
    action = data.get("action")
    code = (data.get("code") or "").strip()
    info = (data.get("info") or "Оригинальный держатель FrameCard").strip()
    conn = get_db()
    if action == "add" and code:
        conn.execute("INSERT OR REPLACE INTO serials (code, info) VALUES (?, ?)", (code, info))
    elif action == "delete" and code:
        conn.execute("DELETE FROM serials WHERE code = ?", (code,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/admin/order_status", methods=["POST"])
def api_admin_status():
    data = request.json or {}
    if data.get("pin") != ADMIN_PIN:
        return jsonify({"ok": False, "error": "Нет доступа"}), 403
    oid = data.get("order_id")
    status = data.get("status")
    conn = get_db()
    if status == "DELETE":
        conn.execute("DELETE FROM orders WHERE id = ?", (oid,))
    else:
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, oid))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))