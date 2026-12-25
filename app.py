import os
import sqlite3
import pandas as pd
from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "churncopilot-secret-2026")

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "churn.db")


# 1. Database Setup (runs automatically on Render/Gunicorn startup)
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_email TEXT,
            name TEXT,
            plan TEXT,
            monthly_spend REAL DEFAULT 0,
            churn_probability REAL DEFAULT 0,
            risk_level TEXT,
            top_signal TEXT
        )
    """)
    conn.commit()
    conn.close()


init_db()


# 2. Helper: Estimate Churn Risk from CSV Row
def estimate_churn(row):
    # Flexible column lookups so sample_customers.csv & other CSVs both work
    def pick(keys, default=None):
        for k in keys:
            for col in row.index:
                if col.strip().lower() == k.lower():
                    val = row[col]
                    if pd.notna(val):
                        return val
        return default

    name = str(pick(["name", "customer_name", "customer", "customer_id", "customerid", "user_id"], "Customer"))
    plan = str(pick(["plan", "subscription_type", "contract", "tier"], "Standard"))
    spend_raw = pick(["monthly_spend", "monthly_revenue", "monthlycharges", "monthly_charges", "spend", "price"], 29.0)
    try:
        spend = float(str(spend_raw).replace("\$", "").replace(",", "").strip())
    except ValueError:
        spend = 29.0

    # Simple risk scoring if CSV doesn't already have a churn probability column
    prob_raw = pick(["churn_probability", "churn_score", "risk_score"], None)
    if prob_raw is not None:
        try:
            prob = float(prob_raw)
            if prob > 1:
                prob = prob / 100.0
        except ValueError:
            prob = 0.5
    else:
        score = 0.25
        tenure_raw = pick(["tenure", "months_active", "account_age"], None)
        tickets_raw = pick(["support_tickets", "tickets", "complaints"], None)
        usage_raw = pick(["login_frequency", "last_login_days", "days_inactive"], None)
        churn_label = str(pick(["churn", "churned"], "")).strip().lower()

        if churn_label in ("yes", "1", "true"):
            score = 0.85
        else:
            try:
                if tenure_raw is not None and float(tenure_raw) < 6:
                    score += 0.25
            except ValueError:
                pass
            try:
                if tickets_raw is not None and float(tickets_raw) >= 3:
                    score += 0.25
            except ValueError:
                pass
            try:
                if usage_raw is not None and float(usage_raw) >= 14:
                    score += 0.20
            except ValueError:
                pass
        prob = min(round(score, 2), 0.98)

    risk_level = "High" if prob >= 0.6 else ("Medium" if prob >= 0.35 else "Low")
    if prob >= 0.6:
        top_signal = str(pick(["top_signal", "reason", "signal"], "Low engagement / high risk"))
    else:
        top_signal = str(pick(["top_signal", "reason", "signal"], "Healthy usage"))

    return {
        "name": name,
        "plan": plan,
        "monthly_spend": spend,
        "churn_probability": prob,
        "risk_level": risk_level,
        "top_signal": top_signal,
    }


# 3. Routes: Pages & Auth
@app.route("/")
def index():
    if "user_email" not in session:
        return redirect(url_for("login"))
    return render_template("dashboard.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if "user_email" in session:
            return redirect(url_for("index"))
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()

    if not email or not password:
        return render_template("login.html", error="All fields are required")

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return render_template("login.html", error="Invalid email or password")

    session["user_email"] = user["email"]
    session["username"] = user["name"]
    return redirect(url_for("index"))


@app.route("/signup", methods=["POST"])
def signup():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()

    if not name or not email or not password:
        return render_template("login.html", error="All fields are required")

    conn = get_db()
    existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if existing:
        conn.close()
        return render_template("login.html", error="Account already exists. Please Sign In.")

    conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        (name, email, generate_password_hash(password)),
    )
    conn.commit()
    conn.close()

    session["user_email"] = email
    session["username"] = name
    return redirect(url_for("index"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# 4. API: Upload CSV (uses exact key "file")
@app.route("/upload", methods=["POST"])
def upload_csv():
    if "user_email" not in session:
        return jsonify({"error": "Please log in first."}), 401

    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["file"]
    if not file or file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    if not file.filename.lower().endswith(".csv"):
        return jsonify({"error": "Please upload a valid .csv file"}), 40