-- =============================================================================
-- SMARTCARE - Complete Schema Alignment Migration (004)
-- Target DBMS: PostgreSQL 14+
-- Adds ambulance_drivers, ambulances, appointments, appointment_slots, payments.
-- =============================================================================

CREATE TABLE IF NOT EXISTS ambulance_drivers (
    id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(64),
    hospital_id VARCHAR(64) REFERENCES hospitals(id) ON DELETE SET NULL,
    full_name VARCHAR(180) NOT NULL,
    phone VARCHAR(40) NOT NULL DEFAULT '',
    license_number VARCHAR(80) NOT NULL UNIQUE,
    verification_status VARCHAR(40) NOT NULL DEFAULT 'pending_verification',
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ambulances (
    id VARCHAR(64) PRIMARY KEY,
    vehicle_number VARCHAR(64) NOT NULL UNIQUE,
    ambulance_type VARCHAR(80) NOT NULL DEFAULT 'ALS (Advanced Life Support)',
    station_area VARCHAR(150) NOT NULL DEFAULT '',
    hospital_id VARCHAR(64) REFERENCES hospitals(id) ON DELETE SET NULL,
    driver_id VARCHAR(64) REFERENCES ambulance_drivers(id) ON DELETE SET NULL,
    equipment JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_available BOOLEAN NOT NULL DEFAULT TRUE,
    current_trip_id VARCHAR(64),
    gps_source VARCHAR(50) NOT NULL DEFAULT 'simulated_demo',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS appointments (
    id VARCHAR(64) PRIMARY KEY,
    patient_user_id VARCHAR(64) NOT NULL,
    patient_name VARCHAR(180) NOT NULL DEFAULT '',
    doctor_id VARCHAR(64),
    doctor_name VARCHAR(180) NOT NULL DEFAULT '',
    hospital_id VARCHAR(64) REFERENCES hospitals(id) ON DELETE SET NULL,
    hospital_name VARCHAR(255) NOT NULL DEFAULT '',
    department VARCHAR(120) NOT NULL DEFAULT '',
    appointment_date VARCHAR(20) NOT NULL,
    slot_time VARCHAR(20) NOT NULL,
    visit_type VARCHAR(30) NOT NULL DEFAULT 'in_person',
    fee_inr NUMERIC(10, 2) NOT NULL DEFAULT 0,
    payment_id VARCHAR(64),
    status VARCHAR(40) NOT NULL DEFAULT 'confirmed',
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_appointments_patient ON appointments (patient_user_id, appointment_date);

CREATE TABLE IF NOT EXISTS appointment_slots (
    id VARCHAR(120) PRIMARY KEY,
    doctor_id VARCHAR(64) NOT NULL,
    appointment_date VARCHAR(20) NOT NULL,
    slot_time VARCHAR(20) NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'available', -- available | reserved | booked
    reserved_by_user_id VARCHAR(64),
    appointment_id VARCHAR(64) REFERENCES appointments(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_doctor_date_slot UNIQUE (doctor_id, appointment_date, slot_time)
);

CREATE TABLE IF NOT EXISTS payments (
    id VARCHAR(64) PRIMARY KEY,
    patient_user_id VARCHAR(64) NOT NULL,
    razorpay_order_id VARCHAR(100) NOT NULL DEFAULT '',
    razorpay_payment_id VARCHAR(100) NOT NULL DEFAULT '',
    amount_inr NUMERIC(12, 2) NOT NULL DEFAULT 0,
    currency VARCHAR(10) NOT NULL DEFAULT 'INR',
    purpose VARCHAR(80) NOT NULL DEFAULT 'doctor_consultation',
    status VARCHAR(30) NOT NULL DEFAULT 'created',
    payment_mode VARCHAR(30) NOT NULL DEFAULT 'test_mode',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    verified_at TIMESTAMPTZ
);
