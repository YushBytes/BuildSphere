# Every known Figma tag pattern mapped to its full component blueprint.
# The classifier uses these as few-shot examples for Gemini.

TAG_BLUEPRINTS = {
    "#UserRegistration": {
        "component":       "RegistrationForm",
        "plugin":          "google_auth",
        "backend_action":  "create_user",
        "api_route":       "/api/auth",
        "db_table":        "users",
        "props":           ["email", "password", "name"],
        "description":     "Validated signup form wired to user DB"
    },
    "#UserLogin": {
        "component":       "LoginForm",
        "plugin":          "google_auth",
        "backend_action":  "authenticate_user",
        "api_route":       "/api/auth",
        "db_table":        "users",
        "props":           ["email", "password"],
        "description":     "Login form with Google OAuth option"
    },
    "#SecureDashboard": {
        "component":       "AuthGateWrapper",
        "plugin":          "google_auth",
        "backend_action":  "verify_session",
        "api_route":       "/api/session",
        "db_table":        "sessions",
        "props":           ["redirect_url", "role"],
        "description":     "Auth-gate that redirects to login if not authenticated"
    },
    "#PricingTier[Premium]": {
        "component":       "PricingTable",
        "plugin":          "subscription",
        "backend_action":  "fetch_stripe_prices",
        "api_route":       "/api/checkout",
        "db_table":        "subscriptions",
        "props":           ["tier", "price_id", "features"],
        "description":     "Stripe pricing table bound to Premium tier"
    },
    "#PricingTier[Basic]": {
        "component":       "PricingTable",
        "plugin":          "subscription",
        "backend_action":  "fetch_stripe_prices",
        "api_route":       "/api/checkout",
        "db_table":        "subscriptions",
        "props":           ["tier", "price_id", "features"],
        "description":     "Stripe pricing table bound to Basic tier"
    },
    "#BillingPortal": {
        "component":       "BillingPortal",
        "plugin":          "subscription",
        "backend_action":  "open_stripe_portal",
        "api_route":       "/api/checkout",
        "db_table":        "invoices",
        "props":           ["customer_id", "return_url"],
        "description":     "Stripe customer billing portal link"
    },
    "#DynamicInventory": {
        "component":       "InventoryTable",
        "plugin":          "inventory",
        "backend_action":  "fetch_inventory",
        "api_route":       "/api/products",
        "db_table":        "products",
        "props":           ["product_id", "stock_count", "category"],
        "description":     "Live inventory table with real-time DB render"
    },
    "#ProductCard": {
        "component":       "ProductCard",
        "plugin":          "inventory",
        "backend_action":  "fetch_product",
        "api_route":       "/api/products",
        "db_table":        "products",
        "props":           ["product_id", "name", "price", "image_url"],
        "description":     "Single product card with stock badge"
    },
    "#ClassCalendar": {
        "component":       "ClassCalendar",
        "plugin":          "class_scheduler",
        "backend_action":  "fetch_classes",
        "api_route":       "/api/classes",
        "db_table":        "classes",
        "props":           ["date", "class_id", "instructor", "slots_available"],
        "description":     "Weekly class calendar with booking slots"
    },
    "#BookingForm": {
        "component":       "BookingForm",
        "plugin":          "class_scheduler",
        "backend_action":  "create_booking",
        "api_route":       "/api/bookings",
        "db_table":        "bookings",
        "props":           ["class_id", "user_id", "booking_date"],
        "description":     "Class booking form linked to bookings DB"
    },
    "#WaiverForm": {
        "component":       "WaiverForm",
        "plugin":          "waiver_signature",
        "backend_action":  "submit_waiver",
        "api_route":       "/api/waivers",
        "db_table":        "waivers",
        "props":           ["user_id", "waiver_type", "signed_at"],
        "description":     "Digital waiver with e-signature pad"
    },
    "#AppointmentPicker": {
        "component":       "TimeSlotPicker",
        "plugin":          "booking",
        "backend_action":  "fetch_availability",
        "api_route":       "/api/appointments",
        "db_table":        "availability",
        "props":           ["date", "service_type", "duration_minutes"],
        "description":     "Time slot picker for service appointments"
    },
    "#EmailPreferences": {
        "component":       "EmailPreferences",
        "plugin":          "email_alerts",
        "backend_action":  "update_email_prefs",
        "api_route":       "/api/email",
        "db_table":        "email_logs",
        "props":           ["user_id", "frequency", "alert_types"],
        "description":     "User email notification preferences panel"
    },
    "#UserAvatar": {
        "component":       "UserAvatar",
        "plugin":          "google_auth",
        "backend_action":  "fetch_user_profile",
        "api_route":       "/api/user",
        "db_table":        "users",
        "props":           ["user_id", "avatar_url", "display_name"],
        "description":     "User avatar with profile dropdown"
    },
}

# Few-shot examples sent to Gemini so it understands the pattern
FEW_SHOT_EXAMPLES = [
    {
        "tag":            "#UserRegistration",
        "component":      "RegistrationForm",
        "plugin":         "google_auth",
        "backend_action": "create_user",
        "api_route":      "/api/auth",
        "db_table":       "users",
        "props":          ["email", "password", "name"],
        "description":    "Validated signup form wired to user DB"
    },
    {
        "tag":            "#PricingTier[Premium]",
        "component":      "PricingTable",
        "plugin":         "subscription",
        "backend_action": "fetch_stripe_prices",
        "api_route":      "/api/checkout",
        "db_table":       "subscriptions",
        "props":          ["tier", "price_id", "features"],
        "description":    "Stripe pricing table bound to Premium tier"
    },
    {
        "tag":            "#DynamicInventory",
        "component":      "InventoryTable",
        "plugin":         "inventory",
        "backend_action": "fetch_inventory",
        "api_route":      "/api/products",
        "db_table":       "products",
        "props":          ["product_id", "stock_count", "category"],
        "description":    "Live inventory table with real-time DB render"
    },
]