-- SMARTCARE sourced hospital and staff provenance.
-- Apply against PostgreSQL before deploying the matching application version.
-- Existing hospital, doctor, department, and service rows are preserved.

ALTER TABLE hospital_sources
    ADD COLUMN IF NOT EXISTS source_url VARCHAR(1000) DEFAULT '';

ALTER TABLE hospitals
    ADD COLUMN IF NOT EXISTS verification_evidence_reference VARCHAR(1000) NOT NULL DEFAULT '';

ALTER TABLE hospital_verification
    ADD COLUMN IF NOT EXISTS evidence_reference VARCHAR(1000) NOT NULL DEFAULT '';

ALTER TABLE hospital_source_records
    ADD COLUMN IF NOT EXISTS source_url VARCHAR(1000) DEFAULT '';
ALTER TABLE hospital_source_records
    ADD COLUMN IF NOT EXISTS record_identifier_type VARCHAR(30) DEFAULT 'source_record_id';

ALTER TABLE hospital_departments
    ADD COLUMN IF NOT EXISTS source_key VARCHAR(60);
ALTER TABLE hospital_departments
    ADD COLUMN IF NOT EXISTS availability_status VARCHAR(20) NOT NULL DEFAULT 'unknown';

ALTER TABLE hospital_services
    ADD COLUMN IF NOT EXISTS source_key VARCHAR(60);

ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS source_key VARCHAR(60);
ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS source_record_id VARCHAR(180);
ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS source_url VARCHAR(1000) NOT NULL DEFAULT '';
ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS staff_verification_status VARCHAR(20) NOT NULL DEFAULT 'pending';
ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS professional_credential_status VARCHAR(20) NOT NULL DEFAULT 'pending';
ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS affiliation_verification_status VARCHAR(20) NOT NULL DEFAULT 'pending';
ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS public_profile_status VARCHAR(20) NOT NULL DEFAULT 'unknown';
ALTER TABLE doctors
    ADD COLUMN IF NOT EXISTS last_verified_at TIMESTAMPTZ;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_hospital_departments_source_key') THEN
        ALTER TABLE hospital_departments
            ADD CONSTRAINT fk_hospital_departments_source_key
            FOREIGN KEY (source_key) REFERENCES hospital_sources(source_key) ON DELETE SET NULL;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_hospital_services_source_key') THEN
        ALTER TABLE hospital_services
            ADD CONSTRAINT fk_hospital_services_source_key
            FOREIGN KEY (source_key) REFERENCES hospital_sources(source_key) ON DELETE SET NULL;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_doctors_source_key') THEN
        ALTER TABLE doctors
            ADD CONSTRAINT fk_doctors_source_key
            FOREIGN KEY (source_key) REFERENCES hospital_sources(source_key) ON DELETE SET NULL;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_hospital_departments_availability_status') THEN
        ALTER TABLE hospital_departments
            ADD CONSTRAINT ck_hospital_departments_availability_status
            CHECK (availability_status IN ('available', 'unavailable', 'unknown'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_doctors_staff_verification_status') THEN
        ALTER TABLE doctors
            ADD CONSTRAINT ck_doctors_staff_verification_status
            CHECK (staff_verification_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_doctors_professional_credential_status') THEN
        ALTER TABLE doctors
            ADD CONSTRAINT ck_doctors_professional_credential_status
            CHECK (professional_credential_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale', 'not_applicable'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_doctors_affiliation_verification_status') THEN
        ALTER TABLE doctors
            ADD CONSTRAINT ck_doctors_affiliation_verification_status
            CHECK (affiliation_verification_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_doctors_public_profile_status') THEN
        ALTER TABLE doctors
            ADD CONSTRAINT ck_doctors_public_profile_status
            CHECK (public_profile_status IN ('public', 'not_public', 'unknown'));
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_doctor_source_record
    ON doctors (hospital_id, source_key, source_record_id)
    WHERE source_key IS NOT NULL AND source_record_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS hospital_staff (
    id VARCHAR(64) PRIMARY KEY,
    hospital_id VARCHAR(64) NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    source_key VARCHAR(60) NOT NULL REFERENCES hospital_sources(source_key) ON DELETE RESTRICT,
    source_record_id VARCHAR(180) NOT NULL,
    source_url VARCHAR(1000) NOT NULL DEFAULT '',
    full_name VARCHAR(180) NOT NULL,
    designation VARCHAR(120) NOT NULL DEFAULT '',
    department VARCHAR(150) NOT NULL DEFAULT '',
    qualification VARCHAR(180) NOT NULL DEFAULT '',
    experience_years INTEGER,
    professional_registration_number VARCHAR(100) NOT NULL DEFAULT '',
    staff_verification_status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (staff_verification_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale')),
    professional_credential_status VARCHAR(20) NOT NULL DEFAULT 'not_applicable'
        CHECK (professional_credential_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale', 'not_applicable')),
    affiliation_verification_status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (affiliation_verification_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale')),
    public_profile_status VARCHAR(20) NOT NULL DEFAULT 'unknown'
        CHECK (public_profile_status IN ('public', 'not_public', 'unknown')),
    last_verified_at TIMESTAMPTZ,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_hospital_staff_source_record UNIQUE (hospital_id, source_key, source_record_id),
    CONSTRAINT ck_hospital_staff_experience_nonnegative CHECK (experience_years IS NULL OR experience_years >= 0)
);

CREATE INDEX IF NOT EXISTS ix_hospital_staff_hospital_department
    ON hospital_staff (hospital_id, department);
CREATE INDEX IF NOT EXISTS ix_hospital_staff_registration
    ON hospital_staff (professional_registration_number);

CREATE TABLE IF NOT EXISTS verification_history (
    id VARCHAR(64) PRIMARY KEY,
    entity_type VARCHAR(20) NOT NULL
        CHECK (entity_type IN ('hospital', 'doctor', 'staff')),
    entity_id VARCHAR(64) NOT NULL,
    verification_aspect VARCHAR(40) NOT NULL
        CHECK (verification_aspect IN ('facility', 'professional_credential', 'affiliation', 'staff_identity')),
    previous_status VARCHAR(40) NOT NULL DEFAULT 'pending',
    new_status VARCHAR(40) NOT NULL,
    evidence_reference VARCHAR(1000),
    checked_by_user_id VARCHAR(64),
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_verification_history_entity
    ON verification_history (entity_type, entity_id, verification_aspect, checked_at);
