def test_health_and_integrations(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["app"] == "SMARTCARE"
    assert data["tagline"] == "One Platform. Complete Healthcare. Smarter Decisions."

    integ = client.get("/api/system/integrations")
    assert integ.status_code == 200
    assert len(integ.get_json()["integrations"]) >= 5


def test_role_based_registration_and_security_guards(client):
    # 1. Patient registration
    p_res = client.post(
        "/api/auth/register",
        json={
            "role": "patient",
            "full_name": "Riya Patel",
            "email": "riya@example.com",
            "phone": "+919900110011",
            "password": "Password@123",
            "address": "MG Road, Bengaluru",
        },
    )
    assert p_res.status_code == 201
    p_data = p_res.get_json()
    assert p_data["user"]["role"] == "patient"
    assert p_data["user"]["verification_status"] == "verified"

    # 2. Doctor self-registration starts as pending_verification
    d_res = client.post(
        "/api/auth/register",
        json={
            "role": "doctor",
            "full_name": "Dr. Sneha Iyer",
            "email": "sneha.doc@example.com",
            "password": "Password@123",
            "medical_registration_number": "KMC-90811",
            "speciality": "Dermatology",
            "consultation_fee": 600,
        },
    )
    assert d_res.status_code == 201
    assert d_res.get_json()["user"]["verification_status"] == "pending_verification"
    assert d_res.get_json()["user"]["is_verified"] is False

    # 3. Hospital registration starts as pending_verification
    h_res = client.post(
        "/api/auth/register",
        json={
            "role": "hospital_admin",
            "full_name": "Kiran Shetty",
            "hospital_name": "City Heart Institute",
            "email": "cityheart@example.com",
            "password": "Password@123",
            "hospital_registration_number": "KA-REG-5544",
        },
    )
    assert h_res.status_code == 201
    assert h_res.get_json()["user"]["verification_status"] == "pending_verification"

    # 4. Staff registration without valid invite code is rejected
    bad_staff = client.post(
        "/api/auth/register",
        json={
            "role": "hospital_staff",
            "full_name": "Nurse Anita",
            "email": "anita@example.com",
            "password": "Password@123",
            "staff_subrole": "nurse",
            "invite_code": "INVALID-CODE",
        },
    )
    assert bad_staff.status_code == 403

    # Valid invite code from seeded hospital succeeds
    good_staff = client.post(
        "/api/auth/register",
        json={
            "role": "hospital_staff",
            "full_name": "Nurse Anita",
            "email": "anita@example.com",
            "password": "Password@123",
            "staff_subrole": "nurse",
            "invite_code": "HOSP1-STAFF-2026",
        },
    )
    assert good_staff.status_code == 201

    # 5. Super admin self-registration is strictly blocked
    admin_attempt = client.post(
        "/api/auth/register",
        json={
            "role": "super_admin",
            "full_name": "Hacker",
            "email": "hacker@example.com",
            "password": "Password@123",
        },
    )
    assert admin_attempt.status_code == 403


def test_login_otp_and_theme_preference(client):
    login = client.post(
        "/api/auth/login",
        json={"identifier": "demo.patient@example.org", "password": "SmartCare@2026"},
    )
    assert login.status_code == 200
    token = login.get_json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Theme switch
    t_res = client.patch("/api/auth/theme", headers=headers, json={"theme_preference": "dark"})
    assert t_res.status_code == 200
    assert t_res.get_json()["user"]["theme_preference"] == "dark"

    # OTP flow
    otp_req = client.post("/api/auth/verify", json={"action": "request", "identifier": "demo.patient@example.org"})
    assert otp_req.status_code == 200
    code = otp_req.get_json()["dev_otp_preview"]

    otp_ok = client.post(
        "/api/auth/verify",
        json={"action": "confirm", "identifier": "demo.patient@example.org", "otp_code": code},
    )
    assert otp_ok.status_code == 200
    assert otp_ok.get_json()["verified"] is True

    # Wrong password returns clear user-facing error message
    bad_pw = client.post("/api/auth/login", json={"identifier": "demo.patient@example.org", "password": "WrongPassword999"})
    assert bad_pw.status_code == 401
    assert bad_pw.get_json()["error"] == "Incorrect email or password."

    # Doctor & Hospital Admin login + protected dashboard access + logout
    for email, role in [("demo.doctor@example.org", "doctor"), ("demo.hospital@example.org", "hospital_admin")]:
        lres = client.post("/api/auth/login", json={"identifier": email, "password": "SmartCare@2026"})
        assert lres.status_code == 200
        assert lres.get_json()["user"]["role"] == role

    prof = client.get("/api/auth/profile", headers=headers)
    assert prof.status_code == 200
    assert prof.get_json()["user"]["email"] == "demo.patient@example.org"

    lo = client.post("/api/auth/logout", headers=headers)
    assert lo.status_code == 200
    assert lo.get_json()["status"] == "logged_out"

    # Unauthenticated access to protected route is blocked
    unauth = client.get("/api/patients/profile")
    assert unauth.status_code == 401
