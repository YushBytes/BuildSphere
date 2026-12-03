PLUGIN_BLUEPRINTS = {
    "subscription": {
        "description": "Stripe subscription billing with pricing tiers",
        "db_tables": ["subscriptions", "invoices"],
        "ui_components": ["PricingTable", "BillingPortal"],
        "api_routes": ["/api/checkout", "/api/webhooks"],
        "env_vars": ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"]
    },
    "google_auth": {
        "description": "Google OAuth 2.0 login and session management",
        "db_tables": ["users", "sessions"],
        "ui_components": ["LoginButton", "UserAvatar"],
        "api_routes": ["/api/auth", "/api/session"],
        "env_vars": ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"]
    },
    "class_scheduler": {
        "description": "Bookable class/appointment scheduling system",
        "db_tables": ["classes", "bookings"],
        "ui_components": ["ClassCalendar", "BookingForm"],
        "api_routes": ["/api/classes", "/api/bookings"],
        "env_vars": []
    },
    "inventory": {
        "description": "Product inventory with real-time stock tracking",
        "db_tables": ["products", "inventory_logs"],
        "ui_components": ["InventoryTable", "ProductCard"],
        "api_routes": ["/api/products"],
        "env_vars": []
    },
    "waiver_signature": {
        "description": "Digital waiver and e-signature for liability forms",
        "db_tables": ["waivers", "signatures"],
        "ui_components": ["WaiverForm", "SignaturePad"],
        "api_routes": ["/api/waivers"],
        "env_vars": []
    },
    "email_alerts": {
        "description": "Transactional email via SendGrid on DB events",
        "db_tables": ["email_logs"],
        "ui_components": ["EmailPreferences"],
        "api_routes": ["/api/email"],
        "env_vars": ["SENDGRID_API_KEY"]
    },
    "booking": {
        "description": "Appointment booking for services or consultations",
        "db_tables": ["appointments", "availability"],
        "ui_components": ["BookingCalendar", "TimeSlotPicker"],
        "api_routes": ["/api/appointments"],
        "env_vars": []
    }
}

VALID_PLUGINS = set(PLUGIN_BLUEPRINTS.keys())

VALID_BUSINESS_TYPES = {
    "gym", "ecommerce", "saas", "restaurant", "consulting", "blog", "other"
}

# Not read by any code path today — parse_intent() gets its plugin list from
# the LLM, not this table. Kept intentionally as the default-plugins-per-
# business-type product knowledge for a future fallback/recommendation path.
BUSINESS_TO_PLUGINS = {
    "gym":        ["google_auth", "subscription", "class_scheduler", "waiver_signature"],
    "ecommerce":  ["google_auth", "subscription", "inventory", "email_alerts"],
    "saas":       ["google_auth", "subscription", "email_alerts"],
    "restaurant": ["google_auth", "booking", "email_alerts"],
    "consulting": ["google_auth", "booking", "waiver_signature"],
    "blog":       ["google_auth", "email_alerts"],
}