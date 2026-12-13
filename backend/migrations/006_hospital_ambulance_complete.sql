-- SMARTCARE Complete Hospital & Ambulance Data Integration Migration (006)

CREATE TABLE IF NOT EXISTS ambulance_providers (
    id VARCHAR(64) PRIMARY KEY,
    owner_user_id VARCHAR(64),
    organization_name VARCHAR(200) NOT NULL,
    provider_type VARCHAR(60) DEFAULT 'private_ems',
    registration_number VARCHAR(100) DEFAULT '',
    contact_phone VARCHAR(40) DEFAULT '',
    city VARCHAR(100) DEFAULT '',
    state VARCHAR(100) DEFAULT '',
    verification_status VARCHAR(40) DEFAULT 'pending_verification',
    is_verified BOOLEAN DEFAULT FALSE,
    is_mock_data BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS provider_id VARCHAR(64);
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS service_provider_name VARCHAR(200) DEFAULT '';
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS destination_hospital_name VARCHAR(255) DEFAULT '';
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS contact_phone VARCHAR(40) DEFAULT '';
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS current_lat DOUBLE PRECISION;
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS current_lng DOUBLE PRECISION;
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS last_gps_update TIMESTAMPTZ;
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS verification_status VARCHAR(40) DEFAULT 'pending_verification';
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS is_verified BOOLEAN DEFAULT FALSE;
ALTER TABLE ambulances ADD COLUMN IF NOT EXISTS is_mock_data BOOLEAN DEFAULT FALSE;
