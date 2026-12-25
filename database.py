import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash

DB_NAME = "churn.db"

def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # 1. Users Table (Login/Signup)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 2. Customers Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            email TEXT,
            plan_type TEXT,
            monthly_spend REAL DEFAULT 0,
            signup_date TEXT,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    """)

    # 3. Usage Metrics Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS usage_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            login_drop_pct REAL DEFAULT 0,
            support_tickets INTEGER DEFAULT 0,
            last_active_days INTEGER DEFAULT 0,
            FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
        )
    """)

    # 4. ML Predictions Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            churn_probability REAL NOT NULL,
            risk_level TEXT NOT NULL,
            top_reason TEXT,
            predicted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
        )
    """)

    # 5. GenAI Retention Actions Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS retention_actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            ai_email_draft TEXT NOT NULL,
            status TEXT DEFAULT 'Draft',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
        )
    """)

    conn.commit()
    conn.close()

def create_user(name, email, password):
    conn = get_db()
    try:
        pw_hash = generate_password_hash(password)
        conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email.lower().strip(), pw_hash)
        )
        conn.commit()
        return True, "Account created successfully!"
    except sqlite3.IntegrityError:
        return False, "An account with this email already exists."
    finally:
        conn.close()

def verify_user(email, password):
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE email = ?", (email.lower().strip(),)
    ).fetchone()
    conn.close()

    if user and check_password_hash(user["password_hash"], password):
        return dict(user)
    return None


def get_dashboard_data(user_id):
    conn = get_db()
    rows = conn.execute("""
        SELECT 
            c.id, c.name, c.email, c.plan_type, c.monthly_spend,
            u.login_drop_pct, u.support_tickets, u.last_active_days,
            p.churn_probability, p.risk_level, p.top_reason
        FROM customers c
        LEFT JOIN usage_metrics u ON c.id = u.customer_id
        LEFT JOIN predictions p ON c.id = p.customer_id
        WHERE c.user_id = ?
        ORDER BY p.churn_probability DESC
    """, (user_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def clear_user_customers(user_id):
    conn = get_db()
    conn.execute("DELETE FROM customers WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()