from flask import (
    Flask, render_template, request,
    redirect, url_for, Response, flash
)
import sqlite3
import csv
import io
from contextlib import closing
from typing import List, Tuple

# 🔐 Auth
from flask_login import (
    LoginManager, UserMixin,
    login_user, login_required,
    logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash

# -------------------------------------------------
# App setup
# -------------------------------------------------
app = Flask(__name__)
app.secret_key = "change-this-secret-key"
DB_PATH = "database/expenses.db"

# -------------------------------------------------
# Login manager
# -------------------------------------------------
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

class User(UserMixin):
    def __init__(self, id, username, password_hash):
        self.id = id
        self.username = username
        self.password_hash = password_hash

@login_manager.user_loader
def load_user(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(
        "SELECT id, username, password_hash FROM users WHERE id=?",
        (user_id,)
    )
    row = c.fetchone()
    conn.close()
    return User(*row) if row else None

# -------------------------------------------------
# Database
# -------------------------------------------------
def init_db():
    with closing(sqlite3.connect(DB_PATH)) as conn:
        c = conn.cursor()

        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT,
                amount REAL,
                date TEXT,
                description TEXT,
                user_id INTEGER
            )
        """)

        conn.commit()

def get_connection():
    return sqlite3.connect(DB_PATH)

def calculate_total(rows: List[Tuple]) -> float:
    return sum(float(r[2]) for r in rows) if rows else 0.0

# -------------------------------------------------
# Authentication routes
# -------------------------------------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = generate_password_hash(request.form["password"])

        conn = get_connection()
        c = conn.cursor()
        try:
            c.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (username, password)
            )
            conn.commit()
            flash("Registered successfully. Please login.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Username already exists.")
        finally:
            conn.close()

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_connection()
        c = conn.cursor()
        c.execute(
            "SELECT id, username, password_hash FROM users WHERE username=?",
            (username,)
        )
        row = c.fetchone()
        conn.close()

        if row and check_password_hash(row[2], password):
            login_user(User(*row))
            return redirect(url_for("index"))

        flash("Invalid username or password")

    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

# -------------------------------------------------
# Expense routes
# -------------------------------------------------
@app.route("/")
@login_required
def index():
    conn = get_connection()
    c = conn.cursor()
    c.execute(
        "SELECT * FROM expenses WHERE user_id=? ORDER BY date DESC",
        (current_user.id,)
    )
    expenses = c.fetchall()
    conn.close()

    total = calculate_total(expenses)
    return render_template("index.html", expenses=expenses, total=total)

@app.route("/add", methods=["GET", "POST"])
@login_required
def add_expense():
    if request.method == "POST":
        conn = get_connection()
        c = conn.cursor()
        c.execute(
            """INSERT INTO expenses
               (category, amount, date, description, user_id)
               VALUES (?, ?, ?, ?, ?)""",
            (
                request.form["category"],
                float(request.form["amount"]),
                request.form["date"],
                request.form["description"],
                current_user.id
            )
        )
        conn.commit()
        conn.close()
        return redirect(url_for("index"))

    return render_template("add_expense.html")

@app.route("/edit/<int:id>", methods=["GET", "POST"])
@login_required
def edit_expense(id):
    conn = get_connection()
    c = conn.cursor()

    c.execute(
        "SELECT id, category, amount, date, description "
        "FROM expenses WHERE id=? AND user_id=?",
        (id, current_user.id)
    )
    expense = c.fetchone()

    if not expense:
        conn.close()
        flash("Expense not found")
        return redirect(url_for("index"))

    if request.method == "POST":
        c.execute(
            """UPDATE expenses
               SET category=?, amount=?, date=?, description=?
               WHERE id=? AND user_id=?""",
            (
                request.form["category"],
                float(request.form["amount"]),
                request.form["date"],
                request.form["description"],
                id,
                current_user.id
            )
        )
        conn.commit()
        conn.close()
        flash("Expense updated")
        return redirect(url_for("index"))

    conn.close()
    return render_template("edit_expense.html", expense=expense)

@app.route("/delete/<int:id>")
@login_required
def delete_expense(id):
    conn = get_connection()
    c = conn.cursor()
    c.execute(
        "DELETE FROM expenses WHERE id=? AND user_id=?",
        (id, current_user.id)
    )
    conn.commit()
    conn.close()
    return redirect(url_for("index"))

# -------------------------------------------------
# Filter
# -------------------------------------------------
@app.route("/filter", methods=["POST"])
@login_required
def filter_expenses():
    month = request.form.get("month", "")
    category = request.form.get("category", "")

    query = "SELECT * FROM expenses WHERE user_id=?"
    params = [current_user.id]

    if month:
        query += " AND strftime('%m', date)=?"
        params.append(month)

    if category:
        query += " AND category LIKE ?"
        params.append(f"%{category}%")

    query += " ORDER BY date DESC"

    conn = get_connection()
    c = conn.cursor()
    c.execute(query, params)
    expenses = c.fetchall()
    conn.close()

    total = calculate_total(expenses)
    return render_template("index.html", expenses=expenses, total=total)

# -------------------------------------------------
# Chart (COMBINED CORRECTLY)
# -------------------------------------------------
@app.route("/chart")
@login_required
def chart():
    conn = get_connection()
    c = conn.cursor()

    c.execute("""
        SELECT category, SUM(amount)
        FROM expenses
        WHERE user_id=?
        GROUP BY category
    """, (current_user.id,))

    data = c.fetchall()
    conn.close()

    categories = [row[0] for row in data]
    amounts = [row[1] for row in data]

    return render_template(
        "chart.html",
        categories=categories,
        amounts=amounts
    )

# -------------------------------------------------
# Export CSV
# -------------------------------------------------
@app.route("/export")
@login_required
def export_csv():
    conn = get_connection()
    c = conn.cursor()
    c.execute(
        "SELECT id, category, amount, date, description FROM expenses WHERE user_id=?",
        (current_user.id,)
    )
    rows = c.fetchall()
    conn.close()

    def generate():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["ID", "Category", "Amount", "Date", "Description"])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)

        for r in rows:
            writer.writerow(r)
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)

    return Response(
        generate(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=expenses.csv"}
    )

# -------------------------------------------------
# Start app
# -------------------------------------------------
if __name__ == "__main__":
    init_db()
    app.run(debug=True)
