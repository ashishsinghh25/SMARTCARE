-- SMARTCARE Nationwide All-India Hospital Database Migration (005)
-- Covers all 28 States + 8 Union Territories LGD reference data,
-- 5 explicit nationwide verification statuses, and bulk CSV/JSON import batch tracking.

ALTER TABLE hospitals ADD COLUMN IF NOT EXISTS state_lgd_code VARCHAR(10) DEFAULT '';
ALTER TABLE hospitals ADD COLUMN IF NOT EXISTS district_lgd_code VARCHAR(16) DEFAULT '';
ALTER TABLE hospitals ADD COLUMN IF NOT EXISTS diagnostic_services JSONB DEFAULT '[]'::jsonb;
ALTER TABLE hospitals ADD COLUMN IF NOT EXISTS bed_capacity_verified INTEGER;
ALTER TABLE hospitals ADD COLUMN IF NOT EXISTS appointment_available BOOLEAN DEFAULT FALSE;
ALTER TABLE hospitals ADD COLUMN IF NOT EXISTS nationwide_status VARCHAR(40) DEFAULT 'Pending verification';
ALTER TABLE hospitals ADD COLUMN IF NOT EXISTS last_verified_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_hospitals_state_district ON hospitals (state, district);
CREATE INDEX IF NOT EXISTS idx_hospitals_nationwide_status ON hospitals (nationwide_status);
CREATE INDEX IF NOT EXISTS idx_hospitals_ownership ON hospitals (ownership_type);

CREATE TABLE IF NOT EXISTS india_locations (
    id VARCHAR(64) PRIMARY KEY,
    state_name VARCHAR(120) NOT NULL,
    state_lgd_code VARCHAR(10) NOT NULL,
    is_union_territory BOOLEAN DEFAULT FALSE,
    district_name VARCHAR(120) NOT NULL,
    district_lgd_code VARCHAR(16) NOT NULL,
    CONSTRAINT uq_india_state_district UNIQUE (state_name, district_name)
);

CREATE INDEX IF NOT EXISTS idx_india_locations_state ON india_locations (state_name);

CREATE TABLE IF NOT EXISTS hospital_import_batches (
    id VARCHAR(64) PRIMARY KEY,
    admin_user_id VARCHAR(64) NOT NULL,
    source_name VARCHAR(100) NOT NULL,
    file_format VARCHAR(20) NOT NULL,
    state_filter VARCHAR(120) DEFAULT '',
    total_rows INTEGER DEFAULT 0,
    imported_count INTEGER DEFAULT 0,
    updated_count INTEGER DEFAULT 0,
    duplicate_count INTEGER DEFAULT 0,
    rejected_count INTEGER DEFAULT 0,
    rejected_rows JSONB DEFAULT '[]'::jsonb,
    status VARCHAR(30) DEFAULT 'completed',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
