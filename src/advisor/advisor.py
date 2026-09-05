import os
import re
import json
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-2.0-flash")

BUSINESS_ADVICE = {
    "gym": [
        {"plugin": "waiver_signature", "suggestion": "Add Digital Waiver — gyms need liability waivers before training.", "priority": "high"},
        {"plugin": "class_scheduler",  "suggestion": "Add Class Scheduler — let members book yoga or HIIT classes online.", "priority": "high"},
        {"plugin": "email_alerts",     "suggestion": "Add Email Alerts — send class reminders and renewal notices.", "priority": "medium"},
    ],
    "restaurant": [
        {"plugin": "booking",      "suggestion": "Add Table Booking — let customers reserve tables online 24/7.", "priority": "high"},
        {"plugin": "email_alerts", "suggestion": "Add Email Alerts — send booking confirmations and offers.", "priority": "medium"},
    ],
    "ecommerce": [
        {"plugin": "inventory",    "suggestion": "Add Inventory Tracking — monitor stock and get low-stock alerts.", "priority": "high"},
        {"plugin": "email_alerts", "suggestion": "Add Email Alerts — send order confirmations and shipping updates.", "priority": "high"},
        {"plugin": "subscription", "suggestion": "Add Subscriptions — offer monthly boxes or premium membership.", "priority": "medium"},
    ],
    "saas": [
        {"plugin": "subscription", "suggestion": "Add Stripe Subscriptions — essential for SaaS monthly billing.", "priority": "high"},
        {"plugin": "email_alerts", "suggestion": "Add Email Alerts — send trial expiry and feature announcements.", "priority": "high"},
    ],
    "consulting": [
        {"plugin": "booking",          "suggestion": "Add Appointment Booking — let clients schedule consultations.", "priority": "high"},
        {"plugin": "waiver_signature", "suggestion": "Add Digital Waivers — get clients to sign NDAs online.", "priority": "medium"},
    ],
    "blog": [
        {"plugin": "email_alerts", "suggestion": "Add Email Newsletters — notify subscribers of new posts.", "priority": "high"},
        {"plugin": "subscription", "suggestion": "Add paid membership — offer premium content behind a paywall.", "priority": "medium"},
    ],
}


def get_local_advice(manifest):
    business_type    = manifest.get("business_type", "other")
    existing_plugins = set(manifest.get("plugins", []))
    advice_list      = BUSINESS_ADVICE.get(business_type, [])
    return [a for a in advice_list if a["plugin"] not in existing_plugins]


def get_ai_advice(manifest):
    business_type = manifest.get("business_type", "other")
    business_name = manifest.get("business_name", "your business")
    plugins       = manifest.get("plugins", [])
    prompt = (
        f"You are a business advisor for LaunchPad AI.\n"
        f"Founder is building: {business_name} ({business_type})\n"
        f"Selected plugins: {plugins}\n\n"
        f"Available plugins not yet selected:\n"
        f"- subscription, class_scheduler, inventory, waiver_signature, email_alerts, booking\n\n"
        f"Give 2 specific suggestions for plugins they should add.\n"
        f"Return ONLY this JSON, no markdown:\n"
        f'{{"business_summary":"one sentence","growth_tip":"one tip","missing_plugins":[{{"plugin":"name","reason":"reason","priority":"high or medium"}}]}}'
    )
    try:
        response = model.generate_content(prompt)
        raw      = response.text.strip()
        raw      = re.sub(r"^```(?:json)?", "", raw).strip()
        raw      = re.sub(r"```$", "", raw).strip()
        return json.loads(raw)
    except Exception:
        local = get_local_advice(manifest)
        return {
            "business_summary": f"A {business_type} business called {business_name}",
            "growth_tip":       "Focus on customer retention with automated email follow-ups.",
            "missing_plugins":  local,
        }


def advise(manifest):
    local_advice = get_local_advice(manifest)
    ai_advice    = get_ai_advice(manifest)
    return {
        "business_name":     manifest.get("business_name"),
        "business_type":     manifest.get("business_type"),
        "current_plugins":   manifest.get("plugins", []),
        "local_suggestions": local_advice,
        "ai_advice":         ai_advice,
        "total_suggestions": len(local_advice),
    }
