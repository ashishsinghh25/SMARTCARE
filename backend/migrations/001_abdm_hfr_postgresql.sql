-- =============================================================================
-- SMARTCARE - ABDM Health Facility Registry (HFR) PostgreSQL Migration (001)
-- Target DBMS: PostgreSQL 14+
-- Contains all 12 core relational tables with deduplication constraints & indexes.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. hospitals
CREATE TABLE IF NOT EXISTS hospitals (
    id VARCHAR(64) PRIMARY KEY,
    hfr_facility_id VARCHAR(64) UNIQUE,
    name VARCHAR(255) NOT NULL,
    facility_type VARCHAR(80) NOT NULL DEFAULT 'Hospital',
    ownership_type VARCHAR(60) NOT NULL DEFAULT 'Private', -- Government | Private | Trust
    address TEXT NOT NULL DEFAULT '',
    state VARCHAR(100) NOT NULL DEFAULT '',
    district VARCHAR(100) NOT NULL DEFAULT '',
    city VARCHAR(100) NOT NULL DEFAULT '',
    pincode VARCHAR(12) NOT NULL DEFAULT '',
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    phone VARCHAR(40) NOT NULL DEFAULT '',
    email VARCHAR(180) NOT NULL DEFAULT '',
    website VARCHAR(255) NOT NULL DEFAULT '',
    registered_specialties JSONB NOT NULL DEFAULT '[]'::jsonb,
    verification_status VARCHAR(40) NOT NULL DEFAULT 'pending_review',
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    source_type VARCHAR(40) NOT NULL DEFAULT 'hospital_submitted', -- abdm_hfr_live | abdm_hfr_mock | hospital_submitted
    is_mock_data BOOLEAN NOT NULL DEFAULT FALSE,
    legacy_hospital_id VARCHAR(64),
    last_sync_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_hospitals_state_city ON hospitals (state, district, city);
CREATE INDEX IF NOT EXISTS idx_hospitals_pincode ON hospitals (pincode);
CREATE INDEX IF NOT EXISTS idx_hospitals_ownership ON hospitals (ownership_type);
CREATE INDEX IF NOT EXISTS idx_hospitals_geo ON hospitals (latitude, longitude);

-- 2. hospital_facility_identifiers (prevents duplicate facility registrations)
CREATE TABLE IF NOT EXISTS hospital_facility_identifiers (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    identifier_type VARCHAR(40) NOT NULL, -- ABDM_HFR_ID | ROHINI_ID | NIN_ID | STATE_REG_NO
    identifier_value VARCHAR(120) NOT NULL,
    issuing_authority VARCHAR(120) NOT NULL DEFAULT '',
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    verified_status VARCHAR(40) NOT NULL DEFAULT 'unverified',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_hospital_identifier UNIQUE (identifier_type, identifier_value)
);

-- 3. hospital_departments
CREATE TABLE IF NOT EXISTS hospital_departments (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    name VARCHAR(150) NOT NULL,
    head_doctor_name VARCHAR(150) NOT NULL DEFAULT '',
    floor_or_wing VARCHAR(80) NOT NULL DEFAULT '',
    is_24x7 BOOLEAN NOT NULL DEFAULT FALSE,
    data_source VARCHAR(40) NOT NULL DEFAULT 'hospital_submitted',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. hospital_specialties
CREATE TABLE IF NOT EXISTS hospital_specialties (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    specialty_name VARCHAR(150) NOT NULL,
    specialty_code VARCHAR(60) NOT NULL DEFAULT '',
    source_type VARCHAR(40) NOT NULL DEFAULT 'hospital_submitted', -- hfr_registry | hospital_submitted
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. diseases
CREATE TABLE IF NOT EXISTS diseases (
    id VARCHAR(64) PRIMARY KEY,
    name VARCHAR(180) NOT NULL UNIQUE,
    icd10_code VARCHAR(32) NOT NULL DEFAULT '',
    category VARCHAR(100) NOT NULL DEFAULT 'General',
    description TEXT NOT NULL DEFAULT ''
);

-- 6. hospital_treatments (SMARTCARE verified hospital-submitted treatments; NOT from HFR)
CREATE TABLE IF NOT EXISTS hospital_treatments (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    disease_id VARCHAR(64) REFERENCES diseases(id) ON DELETE SET NULL,
    department_id VARCHAR(64) REFERENCES hospital_departments(id) ON DELETE SET NULL,
    treatment_name VARCHAR(200) NOT NULL,
    procedure_summary TEXT NOT NULL DEFAULT '',
    estimated_min_cost_inr NUMERIC(12, 2) NOT NULL DEFAULT 0,
    estimated_max_cost_inr NUMERIC(12, 2) NOT NULL DEFAULT 0,
    exclusions TEXT NOT NULL DEFAULT '',
    verification_status VARCHAR(40) NOT NULL DEFAULT 'pending_review',
    data_source VARCHAR(40) NOT NULL DEFAULT 'hospital_submitted',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. doctors
CREATE TABLE IF NOT EXISTS doctors (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    user_id VARCHAR(64),
    hpr_id VARCHAR(64),
    full_name VARCHAR(180) NOT NULL,
    medical_registration_number VARCHAR(100) NOT NULL DEFAULT '',
    qualification VARCHAR(180) NOT NULL DEFAULT '',
    specialty VARCHAR(150) NOT NULL DEFAULT '',
    experience_years INTEGER NOT NULL DEFAULT 0,
    consultation_fee_inr NUMERIC(10, 2) NOT NULL DEFAULT 0,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. hospital_facilities (ICU, NICU, Blood Bank, Cath Lab, CT/MRI, Oxygen, etc.)
CREATE TABLE IF NOT EXISTS hospital_facilities (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    facility_name VARCHAR(150) NOT NULL,
    category VARCHAR(60) NOT NULL DEFAULT 'equipment', -- icu | diagnostic | blood_bank | equipment
    capacity_count INTEGER NOT NULL DEFAULT 0,
    is_available BOOLEAN NOT NULL DEFAULT TRUE,
    notes TEXT NOT NULL DEFAULT '',
    data_source VARCHAR(40) NOT NULL DEFAULT 'hospital_submitted',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. hospital_emergency_services
CREATE TABLE IF NOT EXISTS hospital_emergency_services (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL UNIQUE REFERENCES hospitals(id) ON DELETE CASCADE,
    emergency_24x7 BOOLEAN NOT NULL DEFAULT FALSE,
    trauma_level VARCHAR(40) NOT NULL DEFAULT 'Basic',
    icu_beds_total INTEGER NOT NULL DEFAULT 0,
    icu_beds_available INTEGER NOT NULL DEFAULT 0,
    emergency_beds_total INTEGER NOT NULL DEFAULT 0,
    ventilators_available INTEGER NOT NULL DEFAULT 0,
    blood_bank_available BOOLEAN NOT NULL DEFAULT FALSE,
    ambulance_available BOOLEAN NOT NULL DEFAULT FALSE,
    emergency_phone VARCHAR(40) NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 10. hospital_verification
CREATE TABLE IF NOT EXISTS hospital_verification (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    hfr_facility_id VARCHAR(64),
    verification_status VARCHAR(40) NOT NULL DEFAULT 'pending_review',
    abdm_registry_match BOOLEAN NOT NULL DEFAULT FALSE,
    reviewed_by_user_id VARCHAR(64),
    review_notes TEXT NOT NULL DEFAULT '',
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    verified_at TIMESTAMPTZ
);

-- 11. hospital_admins
CREATE TABLE IF NOT EXISTS hospital_admins (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    user_id VARCHAR(64) NOT NULL,
    full_name VARCHAR(180) NOT NULL,
    email VARCHAR(180) NOT NULL DEFAULT '',
    phone VARCHAR(40) NOT NULL DEFAULT '',
    designation VARCHAR(120) NOT NULL DEFAULT 'Hospital Administrator',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 12. hospital_api_sync_logs
CREATE TABLE IF NOT EXISTS hospital_api_sync_logs (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) REFERENCES hospitals(id) ON DELETE SET NULL,
    sync_type VARCHAR(50) NOT NULL, -- search | facility_fetch | scheduled_sync | manual_verify
    abdm_mode VARCHAR(30) NOT NULL DEFAULT 'mock', -- mock | sandbox | production
    request_id VARCHAR(80) NOT NULL,
    endpoint_called VARCHAR(255) NOT NULL DEFAULT '',
    http_status INTEGER,
    records_fetched INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(40) NOT NULL DEFAULT 'success',
    error_message TEXT NOT NULL DEFAULT '',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
