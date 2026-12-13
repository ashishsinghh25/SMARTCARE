from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    CheckConstraint,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UtcDateTime(TypeDecorator):
    """A moment in time, always UTC and always with its time zone.

    SQLite forgets the zone, so a time read back used to look like local time and was shown 5.5 hours
    off in India. PostgreSQL keeps it. With this type both behave the same.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(timezone.utc) if value is not None and value.tzinfo else value

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


class Base(DeclarativeBase):
    pass


class Hospital(Base):
    __tablename__ = "hospitals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hfr_facility_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    google_place_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    facility_type: Mapped[str] = mapped_column(String(80), default="Hospital")
    ownership_type: Mapped[str] = mapped_column(String(60), default="Private", index=True)
    address: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(100), default="", index=True)
    district: Mapped[str] = mapped_column(String(100), default="", index=True)
    city: Mapped[str] = mapped_column(String(100), default="", index=True)
    pincode: Mapped[str] = mapped_column(String(12), default="", index=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    phone: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(180), default="")
    website: Mapped[str] = mapped_column(String(255), default="")
    registered_specialties: Mapped[list] = mapped_column(JSON, default=list)
    verification_status: Mapped[str] = mapped_column(String(40), default="pending_review")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    source_type: Mapped[str] = mapped_column(String(40), default="hospital_submitted")
    is_mock_data: Mapped[bool] = mapped_column(Boolean, default=False)
    accreditation_info: Mapped[dict] = mapped_column(JSON, default=dict)
    field_sources: Mapped[dict] = mapped_column(JSON, default=dict)
    data_origin_tier: Mapped[str] = mapped_column(String(40), default="hospital_submitted")
    legacy_hospital_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state_lgd_code: Mapped[str] = mapped_column(String(10), default="", index=True)
    district_lgd_code: Mapped[str] = mapped_column(String(16), default="", index=True)
    diagnostic_services: Mapped[list] = mapped_column(JSON, default=list)
    bed_capacity_verified: Mapped[int | None] = mapped_column(Integer, nullable=True)
    appointment_available: Mapped[bool] = mapped_column(Boolean, default=False)
    nationwide_status: Mapped[str] = mapped_column(String(40), default="Pending verification", index=True)
    verification_evidence_reference: Mapped[str] = mapped_column(String(1000), default="")
    last_verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    # Stage 5 (migration 0004): entered by the hospital's administrator; null = not provided.
    opening_hours: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)

    identifiers = relationship("HospitalFacilityIdentifier", back_populates="hospital", cascade="all, delete-orphan")
    departments = relationship("HospitalDepartment", back_populates="hospital", cascade="all, delete-orphan")
    specialties = relationship("HospitalSpecialty", back_populates="hospital", cascade="all, delete-orphan")
    treatments = relationship("HospitalTreatment", back_populates="hospital", cascade="all, delete-orphan")
    doctors = relationship("Doctor", back_populates="hospital", cascade="all, delete-orphan")
    staff_members = relationship("HospitalStaff", back_populates="hospital", cascade="all, delete-orphan")
    facilities = relationship("HospitalFacility", back_populates="hospital", cascade="all, delete-orphan")
    emergency_service = relationship("HospitalEmergencyService", back_populates="hospital", uselist=False, cascade="all, delete-orphan")
    verifications = relationship("HospitalVerification", back_populates="hospital", cascade="all, delete-orphan")
    admins = relationship("HospitalAdmin", back_populates="hospital", cascade="all, delete-orphan")


class HospitalFacilityIdentifier(Base):
    __tablename__ = "hospital_facility_identifiers"
    __table_args__ = (UniqueConstraint("identifier_type", "identifier_value", name="uq_hospital_identifier"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    identifier_type: Mapped[str] = mapped_column(String(40), nullable=False)
    identifier_value: Mapped[str] = mapped_column(String(120), nullable=False)
    issuing_authority: Mapped[str] = mapped_column(String(120), default="")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_status: Mapped[str] = mapped_column(String(40), default="unverified")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)

    hospital = relationship("Hospital", back_populates="identifiers")


class HospitalDepartment(Base):
    __tablename__ = "hospital_departments"
    __table_args__ = (
        CheckConstraint(
            "availability_status IN ('available', 'unavailable', 'unknown')",
            name="ck_hospital_department_availability",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    head_doctor_name: Mapped[str] = mapped_column(String(150), default="")
    floor_or_wing: Mapped[str] = mapped_column(String(80), default="")
    is_24x7: Mapped[bool] = mapped_column(Boolean, default=False)
    data_source: Mapped[str] = mapped_column(String(40), default="hospital_submitted")
    source_key: Mapped[str | None] = mapped_column(String(60), ForeignKey("hospital_sources.source_key", ondelete="SET NULL"), nullable=True)
    availability_status: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)

    hospital = relationship("Hospital", back_populates="departments")


class HospitalSpecialty(Base):
    __tablename__ = "hospital_specialties"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    specialty_name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    specialty_code: Mapped[str] = mapped_column(String(60), default="")
    source_type: Mapped[str] = mapped_column(String(40), default="hospital_submitted")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)

    hospital = relationship("Hospital", back_populates="specialties")


class Disease(Base):
    __tablename__ = "diseases"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    icd10_code: Mapped[str] = mapped_column(String(32), default="")
    category: Mapped[str] = mapped_column(String(100), default="General")
    description: Mapped[str] = mapped_column(Text, default="")


class HospitalTreatment(Base):
    __tablename__ = "hospital_treatments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    disease_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("diseases.id", ondelete="SET NULL"), nullable=True)
    department_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospital_departments.id", ondelete="SET NULL"), nullable=True)
    treatment_name: Mapped[str] = mapped_column(String(200), nullable=False)
    procedure_summary: Mapped[str] = mapped_column(Text, default="")
    estimated_min_cost_inr: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    estimated_max_cost_inr: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    exclusions: Mapped[str] = mapped_column(Text, default="")
    verification_status: Mapped[str] = mapped_column(String(40), default="pending_review")
    data_source: Mapped[str] = mapped_column(String(40), default="hospital_submitted")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)

    hospital = relationship("Hospital", back_populates="treatments")
    disease = relationship("Disease")


class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (
        UniqueConstraint("hospital_id", "source_key", "source_record_id", name="uq_doctor_source_record"),
        CheckConstraint(
            "staff_verification_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale')",
            name="ck_doctor_staff_verification_status",
        ),
        CheckConstraint(
            "professional_credential_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale', 'not_applicable')",
            name="ck_doctor_credential_status",
        ),
        CheckConstraint(
            "affiliation_verification_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale')",
            name="ck_doctor_affiliation_status",
        ),
        CheckConstraint(
            "public_profile_status IN ('public', 'not_public', 'unknown')",
            name="ck_doctor_public_profile_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hpr_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    medical_registration_number: Mapped[str] = mapped_column(String(100), default="")
    qualification: Mapped[str] = mapped_column(String(180), default="")
    specialty: Mapped[str] = mapped_column(String(150), default="")
    experience_years: Mapped[int] = mapped_column(Integer, default=0)
    consultation_fee_inr: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    source_key: Mapped[str | None] = mapped_column(String(60), ForeignKey("hospital_sources.source_key", ondelete="SET NULL"), nullable=True)
    source_record_id: Mapped[str | None] = mapped_column(String(180), nullable=True)
    source_url: Mapped[str] = mapped_column(String(1000), default="")
    staff_verification_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    professional_credential_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    affiliation_verification_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    public_profile_status: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)

    hospital = relationship("Hospital", back_populates="doctors")


class HospitalFacility(Base):
    __tablename__ = "hospital_facilities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    facility_name: Mapped[str] = mapped_column(String(150), nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="equipment")
    capacity_count: Mapped[int] = mapped_column(Integer, default=0)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    data_source: Mapped[str] = mapped_column(String(40), default="hospital_submitted")
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)

    hospital = relationship("Hospital", back_populates="facilities")


class HospitalEmergencyService(Base):
    __tablename__ = "hospital_emergency_services"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), unique=True, nullable=False)
    emergency_24x7: Mapped[bool] = mapped_column(Boolean, default=False)
    trauma_level: Mapped[str] = mapped_column(String(40), default="Basic")
    icu_beds_total: Mapped[int] = mapped_column(Integer, default=0)
    icu_beds_available: Mapped[int] = mapped_column(Integer, default=0)
    emergency_beds_total: Mapped[int] = mapped_column(Integer, default=0)
    ventilators_available: Mapped[int] = mapped_column(Integer, default=0)
    blood_bank_available: Mapped[bool] = mapped_column(Boolean, default=False)
    ambulance_available: Mapped[bool] = mapped_column(Boolean, default=False)
    emergency_phone: Mapped[str] = mapped_column(String(40), default="")
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)

    hospital = relationship("Hospital", back_populates="emergency_service")


class HospitalVerification(Base):
    __tablename__ = "hospital_verification"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    hfr_facility_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(40), default="pending_review")
    abdm_registry_match: Mapped[bool] = mapped_column(Boolean, default=False)
    evidence_reference: Mapped[str] = mapped_column(String(1000), default="")
    reviewed_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    review_notes: Mapped[str] = mapped_column(Text, default="")
    submitted_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)

    hospital = relationship("Hospital", back_populates="verifications")


class HospitalAdmin(Base):
    __tablename__ = "hospital_admins"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    email: Mapped[str] = mapped_column(String(180), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    designation: Mapped[str] = mapped_column(String(120), default="Hospital Administrator")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)

    hospital = relationship("Hospital", back_populates="admins")


class HospitalApiSyncLog(Base):
    __tablename__ = "hospital_api_sync_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True)
    sync_type: Mapped[str] = mapped_column(String(50), nullable=False)
    abdm_mode: Mapped[str] = mapped_column(String(30), default="mock")
    request_id: Mapped[str] = mapped_column(String(80), nullable=False)
    endpoint_called: Mapped[str] = mapped_column(String(255), default="")
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    records_fetched: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(40), default="success")
    error_message: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    synced_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)


class HospitalSource(Base):
    __tablename__ = "hospital_sources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_key: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(180), nullable=False)
    source_tier: Mapped[str] = mapped_column(String(50), nullable=False)
    auth_type: Mapped[str] = mapped_column(String(60), default="api_key")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    rate_limit_per_min: Mapped[int] = mapped_column(Integer, default=30)
    cache_ttl_seconds: Mapped[int] = mapped_column(Integer, default=300)
    source_url: Mapped[str] = mapped_column(String(1000), default="")
    license_notes: Mapped[str] = mapped_column(Text, default="")
    last_scheduled_sync_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)


class HospitalSourceRecord(Base):
    __tablename__ = "hospital_source_records"
    __table_args__ = (UniqueConstraint("source_key", "external_record_id", name="uq_source_external_record"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True)
    source_key: Mapped[str] = mapped_column(String(60), ForeignKey("hospital_sources.source_key", ondelete="CASCADE"), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(180), nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    normalized_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    match_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    match_reason: Mapped[str] = mapped_column(String(255), default="")
    duplicate_candidate_hospital_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True)
    import_status: Mapped[str] = mapped_column(String(40), default="pending_import", index=True)
    is_mock_data: Mapped[bool] = mapped_column(Boolean, default=True)
    verification_status: Mapped[str] = mapped_column(String(40), default="unverified")
    error_message: Mapped[str] = mapped_column(Text, default="")
    source_url: Mapped[str] = mapped_column(String(1000), default="")
    record_identifier_type: Mapped[str] = mapped_column(String(30), default="source_record_id")
    fetched_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    imported_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class HospitalStaff(Base):
    __tablename__ = "hospital_staff"
    __table_args__ = (
        UniqueConstraint("hospital_id", "source_key", "source_record_id", name="uq_hospital_staff_source_record"),
        CheckConstraint(
            "staff_verification_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale')",
            name="ck_hospital_staff_verification_status",
        ),
        CheckConstraint(
            "professional_credential_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale', 'not_applicable')",
            name="ck_hospital_staff_credential_status",
        ),
        CheckConstraint(
            "affiliation_verification_status IN ('pending', 'verified', 'unverified', 'rejected', 'stale')",
            name="ck_hospital_staff_affiliation_status",
        ),
        CheckConstraint(
            "public_profile_status IN ('public', 'not_public', 'unknown')",
            name="ck_hospital_staff_public_profile_status",
        ),
        Index("ix_hospital_staff_hospital_department", "hospital_id", "department"),
        Index("ix_hospital_staff_registration", "professional_registration_number"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    source_key: Mapped[str] = mapped_column(String(60), ForeignKey("hospital_sources.source_key", ondelete="RESTRICT"), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(180), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), default="")
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    designation: Mapped[str] = mapped_column(String(120), default="")
    department: Mapped[str] = mapped_column(String(150), default="")
    qualification: Mapped[str] = mapped_column(String(180), default="")
    experience_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    professional_registration_number: Mapped[str] = mapped_column(String(100), default="")
    staff_verification_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    professional_credential_status: Mapped[str] = mapped_column(String(20), default="not_applicable", nullable=False)
    affiliation_verification_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    public_profile_status: Mapped[str] = mapped_column(String(20), default="unknown", nullable=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    # Stage 5 (migration 0004)
    staff_role: Mapped[str | None] = mapped_column(String(60), nullable=True)
    contact: Mapped[str | None] = mapped_column(String(120), nullable=True)
    employment_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    data_classification: Mapped[str | None] = mapped_column(String(30), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow, nullable=False)

    hospital = relationship("Hospital", back_populates="staff_members")


class VerificationHistory(Base):
    __tablename__ = "verification_history"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('hospital', 'doctor', 'staff')",
            name="ck_verification_history_entity_type",
        ),
        CheckConstraint(
            "verification_aspect IN ('facility', 'professional_credential', 'affiliation', 'staff_identity')",
            name="ck_verification_history_aspect",
        ),
        Index("ix_verification_history_entity", "entity_type", "entity_id", "verification_aspect", "checked_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    verification_aspect: Mapped[str] = mapped_column(String(40), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(40), default="pending")
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence_reference: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    checked_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    checked_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, nullable=False)


class HospitalSyncLog(Base):
    __tablename__ = "hospital_sync_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_key: Mapped[str] = mapped_column(String(60), nullable=False)
    sync_trigger: Mapped[str] = mapped_column(String(40), default="manual")
    mode_used: Mapped[str] = mapped_column(String(30), default="mock")
    query_params: Mapped[dict] = mapped_column(JSON, default=dict)
    records_discovered: Mapped[int] = mapped_column(Integer, default=0)
    records_imported: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_flagged: Mapped[int] = mapped_column(Integer, default=0)
    records_failed: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(40), default="success")
    error_message: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    synced_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)


class DiseaseSpecialtyMapping(Base):
    __tablename__ = "disease_specialty_mappings"
    __table_args__ = (UniqueConstraint("disease_id", "specialty_name", name="uq_disease_specialty"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    disease_id: Mapped[str] = mapped_column(String(64), ForeignKey("diseases.id", ondelete="CASCADE"), nullable=False)
    specialty_name: Mapped[str] = mapped_column(String(150), nullable=False)
    relevance_note: Mapped[str] = mapped_column(Text, default="")


class HospitalLocation(Base):
    __tablename__ = "hospital_locations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), unique=True, nullable=False)
    formatted_address: Mapped[str] = mapped_column(Text, default="")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    viewport_json: Mapped[dict] = mapped_column(JSON, default=dict)
    geocoding_source: Mapped[str] = mapped_column(String(60), default="mock_seeded")
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)


class HospitalPlaceId(Base):
    __tablename__ = "hospital_place_ids"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    google_place_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    place_types: Mapped[list] = mapped_column(JSON, default=list)
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    user_ratings_total: Mapped[int] = mapped_column(Integer, default=0)
    business_status: Mapped[str] = mapped_column(String(60), default="OPERATIONAL")
    last_fetched_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)


class HospitalService(Base):
    __tablename__ = "hospital_services"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False)
    service_name: Mapped[str] = mapped_column(String(160), nullable=False)
    specialty_category: Mapped[str] = mapped_column(String(120), default="General")
    is_emergency_capable: Mapped[bool] = mapped_column(Boolean, default=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(60), default="hospital_submitted")
    source_key: Mapped[str | None] = mapped_column(String(60), ForeignKey("hospital_sources.source_key", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)


class AmbulanceLocation(Base):
    __tablename__ = "ambulance_locations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ambulance_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    vehicle_number: Mapped[str] = mapped_column(String(64), nullable=False)
    driver_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    speed_kmh: Mapped[float] = mapped_column(Float, default=0.0)
    heading_deg: Mapped[int] = mapped_column(Integer, default=0)
    gps_source: Mapped[str] = mapped_column(String(50), default="simulated_demo")
    gps_label: Mapped[str] = mapped_column(String(60), default="DEMO / SIMULATED")
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)


class AmbulanceRequest(Base):
    __tablename__ = "ambulance_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    patient_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default="medical_emergency")
    severity: Mapped[str] = mapped_column(String(40), default="critical")
    pickup_lat: Mapped[float] = mapped_column(Float, nullable=False)
    pickup_lng: Mapped[float] = mapped_column(Float, nullable=False)
    pickup_address: Mapped[str] = mapped_column(Text, default="")
    matched_hospital_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="requested")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)


class AmbulanceBooking(Base):
    __tablename__ = "ambulance_bookings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    booking_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    patient_user_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    emergency_type: Mapped[str] = mapped_column(String(80), nullable=False)
    pickup_lat: Mapped[float] = mapped_column(Float, nullable=False)
    pickup_lng: Mapped[float] = mapped_column(Float, nullable=False)
    pickup_address: Mapped[str] = mapped_column(Text, nullable=False)
    destination_hospital_id: Mapped[str] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="RESTRICT"), nullable=False)
    ambulance_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("ambulances.id", ondelete="SET NULL"), nullable=True, index=True)
    driver_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("ambulance_drivers.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="requested", nullable=False, index=True)
    cancellation_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow, nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)

    events = relationship(
        "AmbulanceBookingEvent",
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="AmbulanceBookingEvent.created_at",
    )


class AmbulanceBookingEvent(Base):
    __tablename__ = "ambulance_booking_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    booking_id: Mapped[str] = mapped_column(String(64), ForeignKey("ambulance_bookings.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(40), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    to_status: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, nullable=False)

    booking = relationship("AmbulanceBooking", back_populates="events")


class AmbulanceTrackingSession(Base):
    __tablename__ = "ambulance_tracking_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    trip_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    request_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("ambulance_requests.id", ondelete="SET NULL"), nullable=True)
    ambulance_id: Mapped[str] = mapped_column(String(64), nullable=False)
    driver_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    patient_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    hospital_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="assigned")
    tracking_active: Mapped[bool] = mapped_column(Boolean, default=True)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    # Stage 6 (migration 0005): what the driver's device last reported, and when the last real fix was taken.
    gps_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    gps_status_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    last_location_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class LocationUpdate(Base):
    __tablename__ = "location_updates"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), ForeignKey("ambulance_tracking_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    ambulance_id: Mapped[str] = mapped_column(String(64), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    speed_kmh: Mapped[float] = mapped_column(Float, default=0.0)
    heading_deg: Mapped[int] = mapped_column(Integer, default=0)
    gps_source: Mapped[str] = mapped_column(String(50), default="simulated_demo")
    recorded_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    # Stage 6 (migration 0005): device accuracy radius, the device's own fix time, and whether the
    # device reported a speed at all (speed_kmh is stored as 0 when it did not).
    accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    device_timestamp: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    speed_reported: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class RouteInformation(Base):
    __tablename__ = "route_information"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("ambulance_tracking_sessions.id", ondelete="SET NULL"), nullable=True)
    origin_lat: Mapped[float] = mapped_column(Float, nullable=False)
    origin_lng: Mapped[float] = mapped_column(Float, nullable=False)
    destination_lat: Mapped[float] = mapped_column(Float, nullable=False)
    destination_lng: Mapped[float] = mapped_column(Float, nullable=False)
    travel_mode: Mapped[str] = mapped_column(String(30), default="DRIVE")
    distance_meters: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    encoded_polyline: Mapped[str] = mapped_column(Text, default="")
    waypoints_json: Mapped[list] = mapped_column(JSON, default=list)
    provider: Mapped[str] = mapped_column(String(50), default="haversine_fallback")
    calculated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)


class AmbulanceProvider(Base):
    __tablename__ = "ambulance_providers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    organization_name: Mapped[str] = mapped_column(String(200), nullable=False)
    provider_type: Mapped[str] = mapped_column(String(60), default="private_ems")
    registration_number: Mapped[str] = mapped_column(String(100), default="")
    contact_phone: Mapped[str] = mapped_column(String(40), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    state: Mapped[str] = mapped_column(String(100), default="")
    verification_status: Mapped[str] = mapped_column(String(40), default="pending_verification")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_mock_data: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    # Migration 0006: details published by a real operator. Null always means "not stated / not known".
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    service_area: Mapped[str | None] = mapped_column(String(200), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    available_24x7: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    hospital_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # hospital that runs the service
    phone_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    listing_source: Mapped[str | None] = mapped_column(String(40), nullable=True)  # "directory_listing" or null


class AmbulanceDriver(Base):
    __tablename__ = "ambulance_drivers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hospital_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), default="")
    license_number: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="pending_verification")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)


class AmbulanceUnit(Base):
    __tablename__ = "ambulances"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    vehicle_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    ambulance_type: Mapped[str] = mapped_column(String(80), default="ALS (Advanced Life Support)")
    station_area: Mapped[str] = mapped_column(String(150), default="")
    hospital_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True)
    driver_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("ambulance_drivers.id", ondelete="SET NULL"), nullable=True)
    equipment: Mapped[list] = mapped_column(JSON, default=list)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    current_trip_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gps_source: Mapped[str] = mapped_column(String(50), default="simulated_demo")
    provider_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("ambulance_providers.id", ondelete="SET NULL"), nullable=True)
    service_provider_name: Mapped[str] = mapped_column(String(200), default="")
    destination_hospital_name: Mapped[str] = mapped_column(String(255), default="")
    contact_phone: Mapped[str] = mapped_column(String(40), default="")
    current_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_gps_update: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(40), default="pending_verification")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_mock_data: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)


class AppointmentRecord(Base):
    __tablename__ = "appointments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    patient_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    patient_name: Mapped[str] = mapped_column(String(180), default="")
    doctor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    doctor_name: Mapped[str] = mapped_column(String(180), default="")
    hospital_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("hospitals.id", ondelete="SET NULL"), nullable=True)
    hospital_name: Mapped[str] = mapped_column(String(255), default="")
    department: Mapped[str] = mapped_column(String(120), default="")
    appointment_date: Mapped[str] = mapped_column(String(20), nullable=False)
    slot_time: Mapped[str] = mapped_column(String(20), nullable=False)
    visit_type: Mapped[str] = mapped_column(String(30), default="in_person")
    fee_inr: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="confirmed")
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)


class AppointmentSlotRecord(Base):
    __tablename__ = "appointment_slots"
    __table_args__ = (UniqueConstraint("doctor_id", "appointment_date", "slot_time", name="uq_doctor_date_slot"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    doctor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    appointment_date: Mapped[str] = mapped_column(String(20), nullable=False)
    slot_time: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="available")
    reserved_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    appointment_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)


class PaymentRecord(Base):
    __tablename__ = "payments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    patient_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    razorpay_order_id: Mapped[str] = mapped_column(String(100), default="")
    razorpay_payment_id: Mapped[str] = mapped_column(String(100), default="")
    amount_inr: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    currency: Mapped[str] = mapped_column(String(10), default="INR")
    purpose: Mapped[str] = mapped_column(String(80), default="doctor_consultation")
    status: Mapped[str] = mapped_column(String(30), default="created")
    payment_mode: Mapped[str] = mapped_column(String(30), default="test_mode")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)


class IndiaLocation(Base):
    __tablename__ = "india_locations"
    __table_args__ = (UniqueConstraint("state_name", "district_name", name="uq_india_state_district"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    state_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    state_lgd_code: Mapped[str] = mapped_column(String(10), nullable=False)
    is_union_territory: Mapped[bool] = mapped_column(Boolean, default=False)
    district_name: Mapped[str] = mapped_column(String(120), nullable=False)
    district_lgd_code: Mapped[str] = mapped_column(String(16), nullable=False)


class HospitalImportBatch(Base):
    __tablename__ = "hospital_import_batches"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    admin_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    file_format: Mapped[str] = mapped_column(String(20), nullable=False)
    state_filter: Mapped[str] = mapped_column(String(120), default="")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected_rows: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(30), default="completed")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)


class UserAccount(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str | None] = mapped_column(String(180), unique=True, nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    role: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    approved_roles: Mapped[list] = mapped_column(JSON, default=list)
    verification_status: Mapped[str] = mapped_column(String(40), default="pending_verification")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    preferred_language: Mapped[str] = mapped_column(String(16), default="en")
    theme_preference: Mapped[str] = mapped_column(String(16), default="system")
    extra_data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow)


# ---------------------------------------------------------------------------------------------
# Stage 2: persistence consolidation (Alembic revision 0002_document_store)
# ---------------------------------------------------------------------------------------------


class DocumentRecord(Base):
    """One document of the app's document collections.

    These collections (appointments, profiles, records metadata, notifications, ...) used to live in
    the single JSON file storage/dev_firestore.json. They now live in this table so that every piece
    of application data is in one SQL database (SQLite locally, PostgreSQL/Neon in production).
    `id` preserves insertion order, which the JSON store also preserved.
    """

    __tablename__ = "app_documents"
    __table_args__ = (
        UniqueConstraint("collection", "doc_id", name="uq_app_documents_collection_doc"),
        Index("ix_app_documents_collection_id", "collection", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    collection: Mapped[str] = mapped_column(String(120), nullable=False)
    doc_id: Mapped[str] = mapped_column(String(255), nullable=False)
    data: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, onupdate=_utcnow, nullable=False)


class LegacyImportRun(Base):
    """Audit trail of one-time imports from the legacy JSON store (the source file is never modified)."""

    __tablename__ = "legacy_import_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="completed", nullable=False)
    trigger: Mapped[str] = mapped_column(String(30), default="cli", nullable=False)
    documents_in_source: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    documents_inserted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    documents_already_present: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    documents_conflicting: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rtdb_paths_in_source: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rtdb_paths_inserted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    collection_stats: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    conflicts: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    verification: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UtcDateTime(), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class SeedMarker(Base):
    """Records which demo/reference seed sections have been applied to this database.

    Each section runs once. A database seeded before markers existed is recognised by its rows, so
    sections that never ran (for example the ambulance fleet) are backfilled without duplicating or
    resurrecting anything else.
    """

    __tablename__ = "seed_markers"

    section: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    rows_inserted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    applied_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=_utcnow, nullable=False)

