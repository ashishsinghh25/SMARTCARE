-- =============================================================================
-- SMARTCARE - Google Maps Platform & Live Ambulance Tracking (003)
-- Target DBMS: PostgreSQL 14+
-- Adds google_place_id on hospitals and creates hospital_locations,
-- hospital_place_ids, ambulance_locations, ambulance_requests,
-- ambulance_tracking_sessions, location_updates, route_information,
-- and hospital_services.
-- =============================================================================

ALTER TABLE hospitals
    ADD COLUMN IF NOT EXISTS google_place_id VARCHAR(128) UNIQUE;

CREATE TABLE IF NOT EXISTS hospital_locations (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL UNIQUE REFERENCES hospitals(id) ON DELETE CASCADE,
    formatted_address TEXT NOT NULL DEFAULT '',
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    viewport_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    geocoding_source VARCHAR(60) NOT NULL DEFAULT 'mock_seeded',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS hospital_place_ids (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    google_place_id VARCHAR(128) NOT NULL UNIQUE,
    place_types JSONB NOT NULL DEFAULT '[]'::jsonb,
    rating DOUBLE PRECISION,
    user_ratings_total INTEGER NOT NULL DEFAULT 0,
    business_status VARCHAR(60) NOT NULL DEFAULT 'OPERATIONAL',
    last_fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS hospital_services (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    service_name VARCHAR(160) NOT NULL,
    specialty_category VARCHAR(120) NOT NULL DEFAULT 'General',
    is_emergency_capable BOOLEAN NOT NULL DEFAULT FALSE,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    source VARCHAR(60) NOT NULL DEFAULT 'hospital_submitted',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ambulance_locations (
    id VARCHAR(64) PRIMARY KEY,
    ambulance_id VARCHAR(64) NOT NULL UNIQUE,
    vehicle_number VARCHAR(64) NOT NULL,
    driver_user_id VARCHAR(64),
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    speed_kmh DOUBLE PRECISION NOT NULL DEFAULT 0,
    heading_deg INTEGER NOT NULL DEFAULT 0,
    gps_source VARCHAR(50) NOT NULL DEFAULT 'simulated_demo',
    gps_label VARCHAR(60) NOT NULL DEFAULT 'DEMO / SIMULATED',
    is_available BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ambulance_requests (
    id VARCHAR(64) PRIMARY KEY,
    patient_user_id VARCHAR(64) NOT NULL,
    category VARCHAR(80) NOT NULL DEFAULT 'medical_emergency',
    severity VARCHAR(40) NOT NULL DEFAULT 'critical',
    pickup_lat DOUBLE PRECISION NOT NULL,
    pickup_lng DOUBLE PRECISION NOT NULL,
    pickup_address TEXT NOT NULL DEFAULT '',
    matched_hospital_id VARCHAR(64) REFERENCES hospitals(id) ON DELETE SET NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'requested',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ambulance_tracking_sessions (
    id VARCHAR(64) PRIMARY KEY,
    trip_id VARCHAR(64) NOT NULL UNIQUE,
    request_id VARCHAR(64) REFERENCES ambulance_requests(id) ON DELETE SET NULL,
    ambulance_id VARCHAR(64) NOT NULL,
    driver_user_id VARCHAR(64),
    patient_user_id VARCHAR(64) NOT NULL,
    hospital_id VARCHAR(64) REFERENCES hospitals(id) ON DELETE SET NULL,
    status VARCHAR(40) NOT NULL DEFAULT 'assigned',
    tracking_active BOOLEAN NOT NULL DEFAULT TRUE,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS location_updates (
    id VARCHAR(64) PRIMARY KEY,
    session_id VARCHAR(64) NOT NULL REFERENCES ambulance_tracking_sessions(id) ON DELETE CASCADE,
    ambulance_id VARCHAR(64) NOT NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    speed_kmh DOUBLE PRECISION NOT NULL DEFAULT 0,
    heading_deg INTEGER NOT NULL DEFAULT 0,
    gps_source VARCHAR(50) NOT NULL DEFAULT 'simulated_demo',
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_location_updates_session ON location_updates (session_id, recorded_at DESC);

CREATE TABLE IF NOT EXISTS route_information (
    id VARCHAR(64) PRIMARY KEY,
    session_id VARCHAR(64) REFERENCES ambulance_tracking_sessions(id) ON DELETE SET NULL,
    origin_lat DOUBLE PRECISION NOT NULL,
    origin_lng DOUBLE PRECISION NOT NULL,
    destination_lat DOUBLE PRECISION NOT NULL,
    destination_lng DOUBLE PRECISION NOT NULL,
    travel_mode VARCHAR(30) NOT NULL DEFAULT 'DRIVE',
    distance_meters INTEGER NOT NULL DEFAULT 0,
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    encoded_polyline TEXT NOT NULL DEFAULT '',
    waypoints_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    provider VARCHAR(50) NOT NULL DEFAULT 'haversine_fallback',
    calculated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
