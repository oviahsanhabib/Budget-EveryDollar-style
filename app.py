"""EveryDollar-style budget app for Home Assistant (Flask + MariaDB)."""
import calendar
import datetime as dt
import json
import os
import re
import time
from decimal import Decimal, InvalidOperation

from flask import Flask, jsonify, request, send_from_directory

BASE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=None)


def load_opts():
    p = "/data/options.json"
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return {
        "db_host": os.getenv("DB_HOST", "127.0.0.1"),
        "db_port": int(os.getenv("DB_PORT", "3306")),
        "db_name": os.getenv("DB_NAME", "budget"),
        "db_user": os.getenv("DB_USER", "budget"),
        "db_password": os.getenv("DB_PASSWORD", ""),
    }


OPTS = load_opts()


def get_conn():
    import pymysql

    return pymysql.connect(
        host=OPTS["db_host"],
        port=int(OPTS["db_port"]),
        user=OPTS["db_user"],
        password=OPTS["db_password"],
        database=OPTS["db_name"],
        charset="utf8mb4",
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
    )


def q(sql, args=()):
    """Run a SELECT, return list of dict rows."""
    c = get_conn()
    try:
        with c.cursor() as cur:
            cur.execute(sql, args)
            return list(cur.fetchall())
    finally:
        c.close()


def w(sql, args=()):
    """Run a write statement, return (lastrowid, rowcount)."""
    c = get_conn()
    try:
        with c.cursor() as cur:
            cur.execute(sql, args)
            return cur.lastrowid, cur.rowcount
    finally:
        c.close()


# ---------- helpers ----------
def num(x):
    return float(x or 0)


def ds(d):
    return d.isoformat() if hasattr(d, "isoformat") else str(d)


def err(msg, code=400):
    return jsonify({"error": msg}), code


def parse_month(m):
    if not m or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m):
        raise ValueError("month must be YYYY-MM")
    y, mo = int(m[:4]), int(m[5:])
    start = dt.date(y, mo, 1)
    end = dt.date(y + (mo == 12), mo % 12 + 1, 1)
    return start.isoformat(), end.isoformat()


def prev_month(m):
    y, mo = int(m[:4]), int(m[5:])
    return f"{y - 1}-12" if mo == 1 else f"{y}-{mo - 1:02d}"


def money(v):
    try:
        d = Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ValueError("invalid amount")
    return d


# ---------- schema ----------
DDL = [
    """CREATE TABLE IF NOT EXISTS categories (
      id INT AUTO_INCREMENT PRIMARY KEY,
      name VARCHAR(80) NOT NULL,
      grp VARCHAR(80) NOT NULL,
      kind ENUM('income','expense') NOT NULL DEFAULT 'expense',
      sort_order INT NOT NULL DEFAULT 0,
      UNIQUE KEY uq_cat (grp, name)
    )""",
    """CREATE TABLE IF NOT EXISTS budget_items (
      id INT AUTO_INCREMENT PRIMARY KEY,
      month_key CHAR(7) NOT NULL,
      category_id INT NOT NULL,
      planned DECIMAL(12,2) NOT NULL DEFAULT 0,
      UNIQUE KEY uq_bi (month_key, category_id),
      FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS recurring (
      id INT AUTO_INCREMENT PRIMARY KEY,
      name VARCHAR(120) NOT NULL,
      category_id INT NOT NULL,
      amount DECIMAL(12,2) NOT NULL,
      day_of_month TINYINT NOT NULL DEFAULT 1,
      FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS transactions (
      id INT AUTO_INCREMENT PRIMARY KEY,
      tx_date DATE NOT NULL,
      amount DECIMAL(12,2) NOT NULL,
      merchant VARCHAR(120) NOT NULL DEFAULT '',
      note VARCHAR(255) NOT NULL DEFAULT '',
      category_id INT NOT NULL,
      recurring_id INT NULL,
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
      KEY ix_tx_date (tx_date),
      FOREIGN KEY (category_id) REFERENCES categories(id)
    )""",
]

DEFAULT_CATEGORIES = [
    ("Income", "income", ["Paycheck", "Other Income"]),
    ("Giving", "expense", ["Charity"]),
    ("Savings", "expense", ["Emergency Fund", "Retirement", "Vacation"]),
    ("Housing", "expense", ["Rent / Mortgage", "Electric", "Water", "Internet", "Home Maintenance"]),
    ("Transportation", "expense", ["Gas", "Car Insurance", "Car Maintenance"]),
    ("Food", "expense", ["Groceries", "Restaurants"]),
    ("Personal", "expense", ["Phone", "Subscriptions", "Clothing", "Entertainment"]),
    ("Health", "expense", ["Medical", "Pharmacy"]),
    ("Debt", "expense", ["Credit Card", "Loan Payment"]),
]


def init_db():
    for stmt in DDL:
        w(stmt)
    if not q("SELECT id FROM categories LIMIT 1"):
        order = 0
        for grp, kind, names in DEFAULT_CATEGORIES:
            for n in names:
                order += 1
                w(
                    "INSERT INTO categories (name, grp, kind, sort_order) VALUES (%s,%s,%s,%s)",
                    (n, grp, kind, order),
                )


# ---------- pages ----------
@app.get("/")
def index():
    return send_from_directory(BASE, "index.html")


@app.get("/health")
def health():
    return jsonify({"ok": True})


# ---------- categories ----------
@app.get("/api/categories")
def categories():
    rows = q("SELECT id, name, grp, kind FROM categories ORDER BY sort_order, id")
    return jsonify(rows)


@app.post("/api/categories")
def add_category():
    d = request.get_json(force=True, silent=True) or {}
    name = (d.get("name") or "").strip()[:80]
    grp = (d.get("grp") or "").strip()[:80]
    kind = d.get("kind") if d.get("kind") in ("income", "expense") else "expense"
    if not name or not grp:
        return err("name and group are required")
    if q("SELECT id FROM categories WHERE name=%s AND grp=%s", (name, grp)):
        return err("that category already exists", 409)
    order = int(num(q("SELECT MAX(sort_order) AS m FROM categories")[0]["m"])) + 1
    cid, _ = w(
        "INSERT INTO categories (name, grp, kind, sort_order) VALUES (%s,%s,%s,%s)",
        (name, grp, kind, order),
    )
    return jsonify({"id": cid})


@app.put("/api/categories/<int:cid>")
def rename_category(cid):
    d = request.get_json(force=True, silent=True) or {}
    row = q("SELECT name, grp FROM categories WHERE id=%s", (cid,))
    if not row:
        return err("unknown category", 404)
    name = (d.get("name") or row[0]["name"]).strip()[:80]
    grp = (d.get("grp") or row[0]["grp"]).strip()[:80]
    if not name or not grp:
        return err("name can't be empty")
    if q("SELECT id FROM categories WHERE name=%s AND grp=%s AND id<>%s", (name, grp, cid)):
        return err("that category already exists", 409)
    w("UPDATE categories SET name=%s, grp=%s WHERE id=%s", (name, grp, cid))
    return jsonify({"ok": True})


@app.put("/api/groups")
def rename_group():
    d = request.get_json(force=True, silent=True) or {}
    old = (d.get("old") or "").strip()
    new = (d.get("new") or "").strip()[:80]
    if not old or not new:
        return err("old and new group names are required")
    if q(
        "SELECT a.id FROM categories a JOIN categories b ON a.name = b.name AND a.grp = %s AND b.grp = %s",
        (old, new),
    ):
        return err("that would create duplicate category names in the target group", 409)
    w("UPDATE categories SET grp=%s WHERE grp=%s", (new, old))
    return jsonify({"ok": True})


@app.delete("/api/categories/<int:cid>")
def del_category(cid):
    if q("SELECT id FROM transactions WHERE category_id=%s LIMIT 1", (cid,)):
        return err("category has transactions; it can't be deleted", 409)
    w("DELETE FROM recurring WHERE category_id=%s", (cid,))
    w("DELETE FROM budget_items WHERE category_id=%s", (cid,))
    w("DELETE FROM categories WHERE id=%s", (cid,))
    return jsonify({"ok": True})


# ---------- budget ----------
@app.get("/api/budget")
def budget():
    month = request.args.get("month", "")
    try:
        start, end = parse_month(month)
    except ValueError as e:
        return err(str(e))
    rows = q(
        """SELECT c.id, c.name, c.grp, c.kind,
                  COALESCE(b.planned, 0) AS planned,
                  COALESCE((SELECT SUM(t.amount) FROM transactions t
                            WHERE t.category_id = c.id AND t.tx_date >= %s AND t.tx_date < %s), 0) AS actual
           FROM categories c
           LEFT JOIN budget_items b ON b.category_id = c.id AND b.month_key = %s
           ORDER BY CASE WHEN c.kind = 'income' THEN 0 ELSE 1 END, c.sort_order, c.id""",
        (start, end, month),
    )
    groups, order = {}, []
    tot = {"planned_income": 0.0, "planned_expense": 0.0, "income": 0.0, "spent": 0.0}
    for r in rows:
        planned, actual = num(r["planned"]), num(r["actual"])
        key = (r["kind"], r["grp"])
        if key not in groups:
            groups[key] = {"grp": r["grp"], "kind": r["kind"], "items": [], "planned": 0.0, "actual": 0.0}
            order.append(key)
        g = groups[key]
        g["items"].append(
            {"id": r["id"], "name": r["name"], "planned": planned, "actual": actual, "remaining": round(planned - actual, 2)}
        )
        g["planned"] = round(g["planned"] + planned, 2)
        g["actual"] = round(g["actual"] + actual, 2)
        if r["kind"] == "income":
            tot["planned_income"] += planned
            tot["income"] += actual
        else:
            tot["planned_expense"] += planned
            tot["spent"] += actual
    tot = {k: round(v, 2) for k, v in tot.items()}
    tot["left_to_budget"] = round(tot["planned_income"] - tot["planned_expense"], 2)
    return jsonify({"month": month, "groups": [groups[k] for k in order], "totals": tot})


@app.post("/api/planned")
def set_planned():
    d = request.get_json(force=True, silent=True) or {}
    try:
        parse_month(d.get("month"))
        amt = money(d.get("planned", 0))
        cid = int(d.get("category_id"))
    except (ValueError, TypeError) as e:
        return err(str(e))
    if amt < 0:
        return err("planned amount can't be negative")
    row = q("SELECT id FROM budget_items WHERE month_key=%s AND category_id=%s", (d["month"], cid))
    if row:
        w("UPDATE budget_items SET planned=%s WHERE id=%s", (str(amt), row[0]["id"]))
    else:
        w("INSERT INTO budget_items (month_key, category_id, planned) VALUES (%s,%s,%s)", (d["month"], cid, str(amt)))
    return jsonify({"ok": True})


@app.post("/api/copy_plan")
def copy_plan():
    d = request.get_json(force=True, silent=True) or {}
    try:
        parse_month(d.get("month"))
    except ValueError as e:
        return err(str(e))
    month = d["month"]
    prev = q("SELECT category_id, planned FROM budget_items WHERE month_key=%s", (prev_month(month),))
    have = {r["category_id"] for r in q("SELECT category_id FROM budget_items WHERE month_key=%s", (month,))}
    n = 0
    for r in prev:
        if r["category_id"] not in have:
            w(
                "INSERT INTO budget_items (month_key, category_id, planned) VALUES (%s,%s,%s)",
                (month, r["category_id"], str(r["planned"])),
            )
            n += 1
    return jsonify({"copied": n})


# ---------- transactions ----------
@app.get("/api/transactions")
def transactions():
    try:
        start, end = parse_month(request.args.get("month", ""))
    except ValueError as e:
        return err(str(e))
    rows = q(
        """SELECT t.id, t.tx_date, t.amount, t.merchant, t.note, t.category_id,
                  c.name AS category, c.grp, c.kind
           FROM transactions t JOIN categories c ON c.id = t.category_id
           WHERE t.tx_date >= %s AND t.tx_date < %s
           ORDER BY t.tx_date DESC, t.id DESC""",
        (start, end),
    )
    for r in rows:
        r["tx_date"] = ds(r["tx_date"])
        r["amount"] = num(r["amount"])
    return jsonify(rows)


@app.post("/api/transactions")
def add_transaction():
    d = request.get_json(force=True, silent=True) or {}
    try:
        date = dt.date.fromisoformat(d.get("tx_date", ""))
        amt = money(d.get("amount"))
        cid = int(d.get("category_id"))
    except (ValueError, TypeError):
        return err("date, amount and category are required")
    if amt == 0:
        return err("amount can't be zero")
    if not q("SELECT id FROM categories WHERE id=%s", (cid,)):
        return err("unknown category")
    tid, _ = w(
        "INSERT INTO transactions (tx_date, amount, merchant, note, category_id) VALUES (%s,%s,%s,%s,%s)",
        (date.isoformat(), str(amt), (d.get("merchant") or "").strip()[:120], (d.get("note") or "").strip()[:255], cid),
    )
    return jsonify({"id": tid})


@app.delete("/api/transactions/<int:tid>")
def del_transaction(tid):
    w("DELETE FROM transactions WHERE id=%s", (tid,))
    return jsonify({"ok": True})


# ---------- recurring ----------
@app.get("/api/recurring")
def recurring_list():
    rows = q(
        """SELECT r.id, r.name, r.amount, r.day_of_month, r.category_id, c.name AS category, c.kind
           FROM recurring r JOIN categories c ON c.id = r.category_id
           ORDER BY r.day_of_month, r.id"""
    )
    for r in rows:
        r["amount"] = num(r["amount"])
    return jsonify(rows)


@app.post("/api/recurring")
def recurring_add():
    d = request.get_json(force=True, silent=True) or {}
    try:
        amt = money(d.get("amount"))
        cid = int(d.get("category_id"))
        day = int(d.get("day_of_month", 1))
    except (ValueError, TypeError):
        return err("name, amount, category and day are required")
    name = (d.get("name") or "").strip()[:120]
    if not name or amt <= 0 or not 1 <= day <= 31:
        return err("name, positive amount and day 1-31 are required")
    if not q("SELECT id FROM categories WHERE id=%s", (cid,)):
        return err("unknown category")
    rid, _ = w(
        "INSERT INTO recurring (name, category_id, amount, day_of_month) VALUES (%s,%s,%s,%s)",
        (name, cid, str(amt), day),
    )
    return jsonify({"id": rid})


@app.delete("/api/recurring/<int:rid>")
def recurring_del(rid):
    w("UPDATE transactions SET recurring_id=NULL WHERE recurring_id=%s", (rid,))
    w("DELETE FROM recurring WHERE id=%s", (rid,))
    return jsonify({"ok": True})


@app.post("/api/recurring/apply")
def recurring_apply():
    d = request.get_json(force=True, silent=True) or {}
    try:
        start, end = parse_month(d.get("month"))
    except ValueError as e:
        return err(str(e))
    y, mo = int(d["month"][:4]), int(d["month"][5:])
    last = calendar.monthrange(y, mo)[1]
    added = 0
    for r in q("SELECT id, name, category_id, amount, day_of_month FROM recurring ORDER BY id"):
        if q(
            "SELECT id FROM transactions WHERE recurring_id=%s AND tx_date >= %s AND tx_date < %s",
            (r["id"], start, end),
        ):
            continue
        day = min(int(r["day_of_month"]), last)
        w(
            "INSERT INTO transactions (tx_date, amount, merchant, note, category_id, recurring_id) VALUES (%s,%s,%s,%s,%s,%s)",
            (dt.date(y, mo, day).isoformat(), str(r["amount"]), r["name"], "recurring", r["category_id"], r["id"]),
        )
        added += 1
    return jsonify({"added": added})


# ---------- reports ----------
@app.get("/api/reports")
def reports():
    month = request.args.get("month", "")
    try:
        start, end = parse_month(month)
    except ValueError as e:
        return err(str(e))
    by_cat = q(
        """SELECT c.name, c.grp, SUM(t.amount) AS total
           FROM transactions t JOIN categories c ON c.id = t.category_id
           WHERE c.kind = 'expense' AND t.tx_date >= %s AND t.tx_date < %s
           GROUP BY c.id, c.name, c.grp
           ORDER BY total DESC""",
        (start, end),
    )
    by_cat = [{"name": r["name"], "grp": r["grp"], "total": num(r["total"])} for r in by_cat]
    months, m = [], month
    for _ in range(6):
        months.append(m)
        m = prev_month(m)
    trend = []
    for m in reversed(months):
        s, e = parse_month(m)
        inc = spent = 0.0
        for r in q(
            """SELECT c.kind, SUM(t.amount) AS total
               FROM transactions t JOIN categories c ON c.id = t.category_id
               WHERE t.tx_date >= %s AND t.tx_date < %s GROUP BY c.kind""",
            (s, e),
        ):
            if r["kind"] == "income":
                inc = num(r["total"])
            else:
                spent = num(r["total"])
        trend.append({"month": m, "income": inc, "spent": spent})
    return jsonify({"by_category": by_cat, "trend": trend})


def start():
    for attempt in range(30):
        try:
            init_db()
            break
        except Exception as e:  # DB add-on may still be starting
            print(f"[budget] waiting for database ({e})", flush=True)
            time.sleep(2)
    else:
        raise SystemExit("Could not reach the database; check the add-on options.")
    try:
        from waitress import serve

        serve(app, host="0.0.0.0", port=8099)
    except ImportError:
        app.run(host="0.0.0.0", port=8099)


if __name__ == "__main__":
    start()
