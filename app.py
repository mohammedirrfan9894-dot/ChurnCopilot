import csv
import io
import os
from functools import wraps
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

import database as db
import ml_engine
import ai_service

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "churncopilot-secret-2026")

# Ensure tables exist when server starts
db.init_db()


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Unauthorized. Please log in."}), 401
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def find_col_value(row, possible_names, default=""):
    """Automatically matches common column names across Netflix/Swiggy/SaaS datasets."""
    normalized = {k.strip().lower().replace(" ", "_"): v for k, v in row.items() if k}
    for name in possible_names:
        if name in normalized and normalized[name] not in (None, ""):
            return str(normalized[name]).strip()
    return default


@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = db.get_db()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()

        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            return redirect(url_for("dashboard"))
        error = "Invalid email or password."

    return render_template("login.html", mode="login", error=error)


@app.route("/signup", methods=["GET", "POST"])
def signup():
    error = None
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            error = "All fields are required."
        else:
            conn = db.get_db()
            existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            if existing:
                conn.close()
                error = "An account with this email already exists."
            else:
                pw_hash = generate_password_hash(password)
                cur = conn.execute(
                    "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                    (name, email, pw_hash)
                )
                conn.commit()
                session["user_id"] = cur.lastrowid
                session["user_name"] = name
                conn.close()
                return redirect(url_for("dashboard"))

    return render_template("login.html", mode="signup", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", user_name=session.get("user_name", "User"))


@app.route("/api/upload", methods=["POST"])
@login_required
def upload_csv():
    if "file" not in request.files:
        return jsonify({"error": "No file part in request"}), 400
    file = request.files["file"]
    if not file or file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    user_id = session["user_id"]
    stream = io.StringIO(file.stream.read().decode("utf-8-sig"), newline=None)
    reader = csv.DictReader(stream)

    conn = db.get_db()
    conn.execute("DELETE FROM customers WHERE user_id = ?", (user_id,))
    rows_processed = 0

    for idx, row in enumerate(reader, start=1):
        name = find_col_value(row, ["name", "customer_name", "user_id", "customer_id", "customer", "id"], f"Customer #{idx}")
        email = find_col_value(row, ["email", "user_email", "contact", "mail"], "")
        plan_type = find_col_value(row, ["plan_type", "subscription_type", "plan", "tier", "contract", "package"], "Standard")
        signup_date = find_col_value(row, ["signup_date", "join_date", "start_date", "created_at"], "")

        try:
            monthly_spend = float(find_col_value(row, ["monthly_spend", "monthly_revenue", "subscription_fee", "monthlycharges", "amount", "price", "fee", "revenue", "spend"], 0) or 0)
        except ValueError:
            monthly_spend = 0.0

        try:
            login_drop_pct = float(find_col_value(row, ["login_drop_pct", "usage_drop", "drop_pct", "inactivity_pct"], 0) or 0)
        except ValueError:
            login_drop_pct = 0.0

        try:
            support_tickets = int(float(find_col_value(row, ["support_tickets", "tickets", "complaints", "issues", "support_calls"], 0) or 0))
        except ValueError:
            support_tickets = 0

        try:
            last_active_days = int(float(find_col_value(row, ["last_active_days", "days_inactive", "days_since_last_order", "last_login_days", "recency", "tenure"], 0) or 0))
        except ValueError:
            last_active_days = 0

        prob, risk_level, top_reason = ml_engine.predict_churn(
            login_drop_pct, support_tickets, last_active_days, monthly_spend
        )

        cur = conn.execute(
            "INSERT INTO customers (user_id, name, email, plan_type, monthly_spend, signup_date) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, name, email, plan_type, monthly_spend, signup_date)
        )
        customer_id = cur.lastrowid

        conn.execute(
            "INSERT INTO usage_metrics (customer_id, login_drop_pct, support_tickets, last_active_days) VALUES (?, ?, ?, ?)",
            (customer_id, login_drop_pct, support_tickets, last_active_days)
        )
        conn.execute(
            "INSERT INTO predictions (customer_id, churn_probability, risk_level, top_reason) VALUES (?, ?, ?, ?)",
            (customer_id, prob, risk_level, top_reason)
        )
        rows_processed += 1

    conn.commit()
    conn.close()
    return jsonify({"rows": rows_processed, "status": "ok"})


@app.route("/api/customers", methods=["GET"])
@login_required
def get_customers():
    user_id = session["user_id"]
    customers = db.get_dashboard_data(user_id)
    total = len(customers)
    high_risk = sum(1 for c in customers if c.get("risk_level") == "High")
    revenue_at_risk = round(
        sum(float(c.get("monthly_spend", 0) or 0) for c in customers if c.get("risk_level") == "High"),
        2
    )
    return jsonify({
        "customers": customers,
        "stats": {
            "total": total,
            "high_risk": high_risk,
            "revenue_at_risk": revenue_at_risk
        }
    })


@app.route("/api/generate-email", methods=["POST"])
@login_required
def generate_email():
    data = request.get_json() or {}
    customer_id = data.get("customer_id")
    name = data.get("name", "Customer")
    plan_type = data.get("plan_type", "Pro")
    monthly_spend = data.get("monthly_spend", 0)
    risk_level = data.get("risk_level", "High")
    top_reason = data.get("top_reason", "recent drop in engagement")

    email_draft = ai_service.generate_retention_email(
        name, plan_type, monthly_spend, risk_level, top_reason
    )

    if customer_id:
        conn = db.get_db()
        conn.execute(
            "INSERT INTO retention_actions (customer_id, ai_email_draft, status) VALUES (?, ?, 'Draft')",
            (customer_id, email_draft)
        )
        conn.commit()
        conn.close()

    return jsonify({"email_draft": email_draft})


if __name__ == "__main__":
    app.run(debug=True)