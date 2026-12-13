# Compulsory 5-tier data honesty labels (Section 31)
DATA_LIVE = "LIVE INTEGRATION"
DATA_VERIFIED_PROVIDER = "VERIFIED PROVIDER DATA"
DATA_USER_ENTERED = "USER-ENTERED DATA"
DATA_SIMULATED = "SIMULATED DEMONSTRATION DATA"
DATA_UNAVAILABLE = "UNAVAILABLE / NOT CONNECTED"

ALLOWED_STAFF_SUBROLES = {
    "nurse",
    "receptionist",
    "lab_technician",
    "pharmacist",
    "hospital_coordinator",
    "ambulance_driver",
}

# Only for the demo account that runs the simulated ambulances. It cannot be chosen at registration.
STAFF_DEMO_FLEET = "demo_fleet_operator"

ALLOWED_THEMES = {"light", "dark", "system"}

SUPPORTED_LANGUAGES = {
    "en": "English",
    "hi": "Hindi",
    "kn": "Kannada",
    "ta": "Tamil",
    "te": "Telugu",
    "ml": "Malayalam",
    "bn": "Bengali",
}
