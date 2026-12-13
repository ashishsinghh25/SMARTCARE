import os
import shutil
import tempfile
from datetime import date, timedelta

# Tests never touch the real data in backend/storage: they use a throw-away SQLite file, a throw-away
# vault and no legacy JSON import. These variables must be set before the app is imported.
_TEST_DIR = tempfile.mkdtemp(prefix="smartcare-tests-")
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TEST_DIR, "smartcare_test.db").replace("\\", "/")
os.environ["LOCAL_VAULT_PATH"] = os.path.join(_TEST_DIR, "vault")
os.environ["LOCAL_STORE_PATH"] = os.path.join(_TEST_DIR, "legacy_store_not_used.json")
os.environ["LEGACY_JSON_AUTO_IMPORT"] = "false"
os.environ["DOCUMENT_STORE_BACKEND"] = "sql"
os.environ.setdefault("OSM_ENABLE_EXTERNAL_APIS", "false")
os.environ["LOCAL_ROADS_ENABLED"] = "false"  # test_local_roads.py switches the stored roads on
# The suite logs in many times from one address; rate-limit tests switch limits on explicitly.
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["OTP_DEMO_MODE"] = "true"

import pytest  # noqa: E402

from app import create_app  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.db.session import engine, seed_hfr_database  # noqa: E402
from app.services.firebase_service import firebase_gw  # noqa: E402
from app.services.seed_service import seed_demo_data  # noqa: E402
from app.services.user_service import create_user, get_user  # noqa: E402
from app.utils.rate_limit import limiter  # noqa: E402
from app.utils.security import hash_password  # noqa: E402

TEST_DATA_DIR = _TEST_DIR


def day(n: int) -> str:
    """The date n days from now. Bookings in the past are refused, so tests never use fixed dates."""
    return (date.today() + timedelta(days=n)).isoformat()


# The seed never creates a super admin (master prompt section 23). Tests that need one use this
# account, created only in the throw-away test database.
TEST_SUPER_ADMIN_ID = "user-test-superadmin"
TEST_SUPER_ADMIN_EMAIL = "test.superadmin@example.org"
TEST_PASSWORD = "SmartCare@2026"


def _ensure_test_super_admin() -> None:
    if get_user(TEST_SUPER_ADMIN_ID) is None:
        create_user(
            user_id=TEST_SUPER_ADMIN_ID,
            email=TEST_SUPER_ADMIN_EMAIL,
            phone=None,
            password_hash=hash_password(TEST_PASSWORD),
            full_name="Test Super Admin",
            role="super_admin",
            verification_status="verified",
            is_verified=True,
            approved_roles=["super_admin"],
        )


@pytest.fixture(scope="session")
def app():
    firebase_gw.store.disable_persistence()
    firebase_gw.store.reset()
    Base.metadata.drop_all(bind=engine)
    application = create_app(seed=True)
    application.config["TESTING"] = True
    _ensure_test_super_admin()
    yield application
    engine.dispose()
    shutil.rmtree(_TEST_DIR, ignore_errors=True)


@pytest.fixture
def restored_database(app):
    """For tests that change shared demo data: afterwards every table holds the same rows as before."""
    tables = [t for t in Base.metadata.sorted_tables]
    with engine.connect() as db:
        rows = {t.name: [dict(r) for r in db.execute(t.select()).mappings()] for t in tables}
    yield
    with engine.begin() as db:
        for table in reversed(tables):
            db.execute(table.delete())
        for table in tables:
            if rows[table.name]:
                db.execute(table.insert(), rows[table.name])


@pytest.fixture
def client(app):
    seed_demo_data()
    seed_hfr_database()
    limiter.reset()
    return app.test_client()
