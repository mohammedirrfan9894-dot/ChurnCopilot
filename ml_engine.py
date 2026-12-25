import math

def predict_churn(login_drop_pct, support_tickets, last_active_days, monthly_spend):
    """Returns (probability_pct, risk_level, top_reason) using pure Python logistic model."""
    login_drop_pct = float(login_drop_pct)
    support_tickets = int(support_tickets)
    last_active_days = int(last_active_days)
    monthly_spend = float(monthly_spend)

    # Weighted risk score (logistic regression formula)
    z = (
        -3.2
        + (login_drop_pct * 0.045)
        + (support_tickets * 0.55)
        + (last_active_days * 0.05)
        - (monthly_spend * 0.002)
    )
    prob = round((1 / (1 + math.exp(-z))) * 100, 1)

    if prob >= 70:
        risk_level = "High"
    elif prob >= 40:
        risk_level = "Medium"
    else:
        risk_level = "Low"

    if login_drop_pct >= 50:
        top_reason = f"Usage dropped by {int(login_drop_pct)}%"
    elif support_tickets >= 3:
        top_reason = f"High support tickets ({int(support_tickets)})"
    elif last_active_days >= 20:
        top_reason = f"Inactive for {int(last_active_days)} days"
    else:
        top_reason = "Healthy engagement pattern"

    return prob, risk_level, top_reason