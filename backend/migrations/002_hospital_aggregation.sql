-- =============================================================================
-- SMARTCARE - Hospital Data Aggregation & Automatic Import System (002)
-- Target DBMS: PostgreSQL 14+
-- Extends hospitals and adds hospital_sources, hospital_source_records,
-- hospital_sync_logs, and disease_specialty_mappings.
-- =============================================================================

ALTER TABLE hospitals
    ADD COLUMN IF NOT EXISTS accreditation_info JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS field_sources JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS data_origin_tier VARCHAR(40) NOT NULL DEFAULT 'hospital_submitted';

CREATE TABLE IF NOT EXISTS hospital_sources (
    id VARCHAR(64) PRIMARY KEY,
    source_key VARCHAR(60) NOT NULL UNIQUE, -- abdm_hfr | google_places | nha_pmjay | ogd_directory | nabh_accreditation | official_website
    display_name VARCHAR(180) NOT NULL,
    source_tier VARCHAR(50) NOT NULL, -- official_registry | public_directory | accreditation_body | hospital_website
    auth_type VARCHAR(60) NOT NULL DEFAULT 'api_key',
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    rate_limit_per_min INTEGER NOT NULL DEFAULT 30,
    cache_ttl_seconds INTEGER NOT NULL DEFAULT 300,
    license_notes TEXT NOT NULL DEFAULT '',
    last_scheduled_sync_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS hospital_source_records (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) REFERENCES hospitals(id) ON DELETE SET NULL,
    source_key VARCHAR(60) NOT NULL REFERENCES hospital_sources(source_key) ON DELETE CASCADE,
    external_record_id VARCHAR(180) NOT NULL,
    raw_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    normalized_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    match_confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    match_reason VARCHAR(255) NOT NULL DEFAULT '',
    duplicate_candidate_hospital_id VARCHAR(64) REFERENCES hospitals(id) ON DELETE SET NULL,
    import_status VARCHAR(40) NOT NULL DEFAULT 'pending_import', -- pending_import | imported | duplicate_flagged | merged | failed | rejected
    is_mock_data BOOLEAN NOT NULL DEFAULT TRUE,
    verification_status VARCHAR(40) NOT NULL DEFAULT 'unverified',
    error_message TEXT NOT NULL DEFAULT '',
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    imported_at TIMESTAMPTZ,
    CONSTRAINT uq_source_external_record UNIQUE (source_key, external_record_id)
);

CREATE INDEX IF NOT EXISTS idx_source_records_status ON hospital_source_records (import_status);

CREATE TABLE IF NOT EXISTS hospital_sync_logs (
    id VARCHAR(64) PRIMARY KEY,
    source_key VARCHAR(60) NOT NULL,
    sync_trigger VARCHAR(40) NOT NULL DEFAULT 'manual', -- manual | scheduled | retry
    mode_used VARCHAR(30) NOT NULL DEFAULT 'mock', -- live | mock
    query_params JSONB NOT NULL DEFAULT '{}'::jsonb,
    records_discovered INTEGER NOT NULL DEFAULT 0,
    records_imported INTEGER NOT NULL DEFAULT 0,
    duplicates_flagged INTEGER NOT NULL DEFAULT 0,
    records_failed INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(40) NOT NULL DEFAULT 'success',
    error_message TEXT NOT NULL DEFAULT '',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS disease_specialty_mappings (
    id VARCHAR(64) PRIMARY KEY,
    disease_id VARCHAR(64) NOT NULL REFERENCES diseases(id) ON DELETE CASCADE,
    specialty_name VARCHAR(150) NOT NULL,
    relevance_note TEXT NOT NULL DEFAULT '',
    CONSTRAINT uq_disease_specialty UNIQUE (disease_id, specialty_name)
);
