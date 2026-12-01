import os
import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DB_PATH = os.environ.get("DB_PATH", "framecard.db")
ADMIN_PIN = os.environ.get("ADMIN_PIN", "2026")
PAYMENT_INFO = os.environ.get("PAYMENT_INFO", "Перевод по СБП: уточните номер в чате или при получении")

USE_PG = DATABASE_URL.startswith("postgres://") or DATABASE_URL.startswith("postgresql://")
if USE_PG:
    import psycopg2
    import psycopg2.extras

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
    if USE_PG:
        url = DATABASE_URL.replace("postgres://", "postgresql://", 1)
        return psycopg2.connect(url)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def q(sql: str) -> str:
    return sql.replace("?", "%s") if USE_PG else sql

def fetch_all(conn, sql: str, params=()):
    if USE_PG:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(q(sql), params)
            return [dict(r) for r in cur.fetchall()]
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]

def fetch_one(conn, sql: str, params=()):
    rows = fetch_all(conn, sql, params)
    return rows[0] if rows else None

def execute(conn, sql: str, params=()):
    if USE_PG:
        with conn.cursor() as cur:
            cur.execute(q(sql), params)
    else:
        conn.execute(sql, params)

def init_db():
    conn = get_db()
    id_col = "SERIAL PRIMARY KEY" if USE_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"

    execute(conn, """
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
    execute(conn, f"""
        CREATE TABLE IF NOT EXISTS orders (
            id {id_col},
            order_type TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            product_id TEXT NOT NULL,
            product_name TEXT NOT NULL,
            price INTEGER NOT NULL,
            color TEXT NOT NULL,
            payment_method TEXT DEFAULT 'Наличными',
            comment TEXT,
            status TEXT DEFAULT 'Новый',
            created_at TEXT NOT NULL
        )
    """)
    # Добавляем колонку payment_method в существующую таблицу, если её ещё нет
    try:
        execute(conn, "ALTER TABLE orders ADD COLUMN payment_method TEXT DEFAULT 'Наличными'")
        conn.commit()
    except Exception:
        conn.rollback()

    execute(conn, """
        CREATE TABLE IF NOT EXISTS serials (
            code TEXT PRIMARY KEY,
            info TEXT NOT NULL
        )
    """)

    prod_count = fetch_one(conn, "SELECT COUNT(*) AS cnt FROM products")["cnt"]
    if prod_count == 0:
        initial_products = [
            ("compact", "FrameCard Compact", "Базовая защита пропуска • Облегчённый корпус", 50, 0, 8, "Стандартный", "Базовая"),
            ("base", "FrameCard Base", "Закруглённые края • 1 заглушка-фиксатор • Гарантия 3 дня", 100, 0, 14, "Синий, Голубой, Красный", "Популярная"),
            ("max", "FrameCard Max", "Усиленный рельефный корпус • 3 заглушки • Гарантия 7 дней", 150, 0, 4, "Титан, Чёрный, Синий", "Прочность"),
            ("max_purple", "FrameCard Max Фиолетовый", "Эксклюзивный драконий перелив • 3 заглушки • Гарантия 7 дней", 200, 0, 0, "Фиолетовый (Dragon Color)", "Лимитированная")
        ]
        for item in initial_products:
            execute(
                conn,
                "INSERT INTO products (id, name, subtitle, price, stock, preorder_left, colors, tag) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                item
            )

    ser_count = fetch_one(conn, "SELECT COUNT(*) AS cnt FROM serials")["cnt"]
    if ser_count == 0:
        for code, info in INITIAL_SERIALS:
            execute(conn, "INSERT INTO serials (code, info) VALUES (?, ?)", (code, info))

    conn.commit()
    conn.close()

init_db()

@app.route("/")
def index():
    return render_template("index.html", payment_info=PAYMENT_INFO)

@app.route("/api/products", methods=["GET"])
def api_products():
    conn = get_db()
    rows = fetch_all(conn, "SELECT * FROM products ORDER BY price ASC")
    conn.close()
    return jsonify(rows)

@app.route("/api/order", methods=["POST"])
def api_order():
    data = request.json or {}
    product_id = data.get("product_id")
    order_type = data.get("order_type", "Предзаказ")
    name = (data.get("customer_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    color = (data.get("color") or "").strip()
    payment_method = (data.get("payment_method") or "Наличными").strip()
    comment = (data.get("comment") or "").strip()

    if not all([product_id, name, phone]):
        return jsonify({"ok": False, "error": "Введите имя и телефон."}), 400

    conn = get_db()
    prod = fetch_one(conn, "SELECT * FROM products WHERE id = ?", (product_id,))
    if not prod:
        conn.close()
        return jsonify({"ok": False, "error": "Модель не найдена."}), 404

    if order_type == "Покупка":
        if prod["stock"] <= 0:
            conn.close()
            return jsonify({"ok": False, "error": "Сейчас нет в наличии. Оформите предзаказ."}), 400
        execute(conn, "UPDATE products SET stock = stock - 1 WHERE id = ?", (product_id,))
    else:
        if prod["preorder_left"] <= 0:
            conn.close()
            return jsonify({"ok": False, "error": "Места на предзаказ этой модели закончились."}), 400
        execute(conn, "UPDATE products SET preorder_left = preorder_left - 1 WHERE id = ?", (product_id,))

    initial_status = "Ждёт проверки оплаты" if payment_method == "Онлайн (СБП)" else "Новый"

    execute(
        conn,
        """INSERT INTO orders (order_type, customer_name, phone, product_id, product_name, price, color, payment_method, comment, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (order_type, name, phone, product_id, prod["name"], prod["price"], color or "Стандарт", payment_method, comment, initial_status, datetime.now().strftime("%d.%m %H:%M"))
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
    row = fetch_one(conn, "SELECT * FROM serials WHERE code = ?", (raw,))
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
    products = fetch_all(conn, "SELECT * FROM products ORDER BY price ASC")
    orders = fetch_all(conn, "SELECT * FROM orders ORDER BY id DESC")
    serials = fetch_all(conn, "SELECT * FROM serials ORDER BY code ASC")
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
    execute(conn, "UPDATE products SET stock = ?, preorder_left = ? WHERE id = ?", (stock, preorder_left, pid))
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
        if USE_PG:
            execute(
                conn,
                "INSERT INTO serials (code, info) VALUES (?, ?) ON CONFLICT (code) DO UPDATE SET info = EXCLUDED.info",
                (code, info)
            )
        else:
            execute(conn, "INSERT OR REPLACE INTO serials (code, info) VALUES (?, ?)", (code, info))
    elif action == "delete" and code:
        execute(conn, "DELETE FROM serials WHERE code = ?", (code,))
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
        execute(conn, "DELETE FROM orders WHERE id = ?", (oid,))
    else:
        execute(conn, "UPDATE orders SET status = ? WHERE id = ?", (status, oid))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
