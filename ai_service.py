import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

def generate_retention_email(customer_name, plan_type, monthly_spend, risk_level, top_reason):
    """Generates a personalized B2B retention email using Gemini API (with a clean fallback)."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    prompt = f"""
You are a senior Customer Success Manager for a B2B SaaS company.
Write a short, polite, high-converting retention email (under 120 words) for a customer who may churn.

Customer Details:
- Name: {customer_name}
- Plan: {plan_type} (${monthly_spend}/month)
- Churn Risk: {risk_level}
- Primary Signal: {top_reason}

Rules:
1. Include a clear Subject line.
2. Address the specific issue empathetically without sounding robotic or saying "our AI detected you might churn".
3. Offer a quick 15-minute check-in call or tailored help.
4. Keep the tone formal, helpful, and concise.
"""

    if api_key and api_key != "your_gemini_api_key_here":
        try:
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )
            if response and response.text:
                return response.text.strip()
        except Exception as e:
            print("Gemini API error, using fallback template:", e)

    return (
        f"Subject: Quick check-in on your {plan_type} workspace, {customer_name}\n\n"
        f"Hi {customer_name},\n\n"
        f"I noticed {top_reason.lower()} on your {plan_type} account recently, and I wanted to personally check in to make sure everything is running smoothly for your team.\n\n"
        f"We'd love to help you get the most value from your subscription. Would you be open to a quick 15-minute call this week to troubleshoot anything or review best practices?\n\n"
        f"Best regards,\nCustomer Success Team"
    )