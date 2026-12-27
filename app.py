import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "churncopilot-secret-2026")
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "churn.db")


# 1. Database Setup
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
def estimate_churn(row, pd_module):
    def pick(keys, default=None):
        for k in keys:
            for col in row.index:
                if col.strip().lower() == k.lower():
                    val = row[col]
                    if pd_module.notna(val):
                        return val
        return default

    name = str(pick(["name", "customer_name", "customer", "customer_id", "customerid", "user_id"], "Customer"))
    plan = str(pick(["plan", "subscription_type", "contract", "tier"], "Standard"))
    spend_raw = pick(["monthly_spend", "monthly_revenue", "monthlycharges", "monthly_charges", "spend", "price"], 29.0)
    try:
        spend = float(str(spend_raw).replace("\$", "").replace(",", "").strip())
    except ValueError:
        spend = 29.0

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


# 3. Routes: Pages & Auth (Email + Password only)
@app.route("/")
def index():
    if "user_email" not in session:
        return redirect(url_for("login"))
    return render_template("dashboard.html")


@app.route("/dashboard")
def dashboard():
    if "user_email" not in session:
        return redirect(url_for("login"))
    return render_template("dashboard.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if "user_email" in session:
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()

    if not email or not password:
        return render_template("login.html", error="Email and password are required")

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()

    if not user:
        return render_template("login.html", error="Account not found. Please Sign Up first.")

    if not check_password_hash(user["password_hash"], password):
        return render_template("login.html", error="Incorrect password. Please try again.")

    session["user_email"] = user["email"]
    return redirect(url_for("dashboard"))


@app.route("/signup", methods=["POST"])
def signup():
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip()

    if not email or not password:
        return render_template("login.html", error="Email and password are required")

    conn = get_db()
    existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if existing:
        conn.close()
        return render_template("login.html", error="Account already exists. Please Sign In.")

    conn.execute(
        "INSERT INTO users (email, password_hash) VALUES (?, ?)",
        (email, generate_password_hash(password)),
    )
    conn.commit()
    conn.close()

    session["user_email"] = email
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# 4. API: Upload CSV (uses exact key "file")
@app.route("/upload", methods=["POST"])
def upload_csv():
    import pandas as pd

    if "user_email" not in session:
        return jsonify({"error": "Please log in first."}), 401

    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["file"]
    if not file or file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    if not file.filename.lower().endswith(".csv"):
        return jsonify({"error": "Please upload a valid .csv file"}), 400

    try:
        df = pd.read_csv(file)
        if df.empty:
            return jsonify({"error": "The uploaded CSV file is empty."}), 400

        conn = get_db()
        conn.execute("DELETE FROM customers WHERE user_email = ?", (session["user_email"],))

        rows_to_insert = []
        for _, row in df.head(200).iterrows():
            c = estimate_churn(row, pd)
            rows_to_insert.append((
                session["user_email"],
                c["name"],
                c["plan"],
                c["monthly_spend"],
                c["churn_probability"],
                c["risk_level"],
                c["top_signal"],
            ))

        conn.executemany("""
            INSERT INTO customers
            (user_email, name, plan, monthly_spend, churn_probability, risk_level, top_signal)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, rows_to_insert)
        conn.commit()
        conn.close()

        return jsonify({
            "message": f"Uploaded and analyzed {len(rows_to_insert)} customers successfully!"
        })
    except Exception as e:
        return jsonify({"error": f"Failed to process CSV: {str(e)}"}), 500


# 5. API: Get Customers
@app.route("/api/customers", methods=["GET"])
def get_customers():
    if "user_email" not in session:
        return jsonify([]), 401

    conn = get_db()
    rows = conn.execute("""
        SELECT id, name, plan, monthly_spend, churn_probability, risk_level, top_signal
        FROM customers
        WHERE user_email = ?
        ORDER BY churn_probability DESC
    """, (session["user_email"],)).fetchall()
    conn.close()

    return jsonify([dict(r) for r in rows])


# 6. API: Generate AI Retention Email Draft
@app.route("/api/generate-email", methods=["POST"])
def generate_email():
    if "user_email" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json(silent=True) or {}
    customer_id = data.get("customer_id")

    conn = get_db()
    customer = conn.execute(
        "SELECT * FROM customers WHERE id = ? AND user_email = ?",
        (customer_id, session["user_email"]),
    ).fetchone()
    conn.close()

    if not customer:
        return jsonify({"error": "Customer not found."}), 404

    name = customer["name"]
    plan = customer["plan"]
    signal = customer["top_signal"]
    subject = f"We'd love to keep you on board, {name}"

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key and api_key != "your_gemini_api_key_here":
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            prompt = (
                f"Write a short, warm, empathetic SaaS customer retention email body "
                f"(no subject line, under 120 words) to {name}, who is on the {plan} plan. "
                f"Churn signal: {signal}. Offer a quick check-in call and a 20% loyalty discount for 3 months."
            )
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
            )
            return jsonify({"subject": subject, "body": response.text.strip()})
        except Exception:
            pass

    body = (
        f"Hi {name},\n\n"
        f"We noticed you might not be getting the full value out of your {plan} plan lately "
        f"({signal}). I'd love to personally help fix anything slowing you down.\n\n"
        f"As a thank-you for being with us, we'd be happy to offer 20% off your next 3 months "
        f"and a quick 10-minute setup call whenever works for you.\n\n"
        f"Best regards,\nThe ChurnCopilot Team"
    )
    return jsonify({"subject": subject, "body": body})


if __name__ == "__main__":
    app.run(debug=True, port=5000)