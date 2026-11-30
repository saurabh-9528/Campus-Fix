import math
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.security import create_access_token, get_password_hash
from db.database import Base, get_db
from main import app
from models.user import RoleEnum, User
from schemas.complaint import ComplaintCreate

engine = create_engine(
    "sqlite:///./test_complaint_coordinates.db",
    connect_args={"check_same_thread": False},
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    admin = User(
        email="coord_admin@test.com",
        full_name="Coord Admin",
        password_hash=get_password_hash("password123"),
        role=RoleEnum.admin,
        is_active=True,
        account_status="active",
    )
    student = User(
        email="coord_student@test.com",
        full_name="Coord Student",
        password_hash=get_password_hash("password123"),
        role=RoleEnum.student,
        student_id="STU_COORD_1",
        is_active=True,
        account_status="active",
    )
    staff_assigned = User(
        email="coord_staff_1@test.com",
        full_name="Assigned Staff",
        password_hash=get_password_hash("password123"),
        role=RoleEnum.staff,
        employee_id="EMP_COORD_1",
        department="Water",
        is_active=True,
        account_status="active",
        must_change_password=False,
    )
    staff_other = User(
        email="coord_staff_2@test.com",
        full_name="Other Staff",
        password_hash=get_password_hash("password123"),
        role=RoleEnum.staff,
        employee_id="EMP_COORD_2",
        department="Water",
        is_active=True,
        account_status="active",
        must_change_password=False,
    )
    db.add_all([admin, student, staff_assigned, staff_other])
    db.commit()
    db.close()

    yield

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _get_user(email: str) -> User:
    db = TestingSessionLocal()
    try:
        return db.query(User).filter(User.email == email).first()
    finally:
        db.close()


def _headers(email: str) -> dict[str, str]:
    user = _get_user(email)
    token = create_access_token(data={"sub": str(user.id), "role": user.role.value})
    return {"Authorization": f"Bearer {token}"}


def test_student_complaint_with_valid_coordinates_and_staff_flow():
    student_headers = _headers("coord_student@test.com")
    admin_headers = _headers("coord_admin@test.com")
    staff1 = _get_user("coord_staff_1@test.com")
    staff1_headers = _headers("coord_staff_1@test.com")
    staff2_headers = _headers("coord_staff_2@test.com")

    # 1 & 2. Student creates complaint with valid coordinates; persisted & returned
    create_res = client.post(
        "/api/v1/complaints/student/",
        headers=student_headers,
        json={
            "title": "Water cooler leak",
            "description": "Pipe leaking near ground floor",
            "category": "water",
            "location": "Hostel Block A - Ground Floor",
            "latitude": 28.54512,
            "longitude": 77.19265,
            "priority": "high",
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["location"] == "Hostel Block A - Ground Floor"
    assert created["latitude"] == pytest.approx(28.54512)
    assert created["longitude"] == pytest.approx(77.19265)
    complaint_id = created["id"]

    # 7. Admin assigns complaint to staff_assigned; coordinates preserved
    assign_res = client.patch(
        f"/api/v1/admin/complaints/{complaint_id}/assign",
        headers=admin_headers,
        json={"staff_id": staff1.id},
    )
    assert assign_res.status_code == 200
    assigned_data = assign_res.json()
    assert assigned_data["latitude"] == pytest.approx(28.54512)
    assert assigned_data["longitude"] == pytest.approx(77.19265)

    # 8. Assigned Staff retrieves exact coordinates
    staff_res = client.get(
        f"/api/v1/staff/complaints/{complaint_id}",
        headers=staff1_headers,
    )
    assert staff_res.status_code == 200
    staff_data = staff_res.json()
    assert staff_data["location"] == "Hostel Block A - Ground Floor"
    assert staff_data["latitude"] == pytest.approx(28.54512)
    assert staff_data["longitude"] == pytest.approx(77.19265)

    # 9. Unassigned / other Staff receives 404
    other_res = client.get(
        f"/api/v1/staff/complaints/{complaint_id}",
        headers=staff2_headers,
    )
    assert other_res.status_code == 404


def test_legacy_complaint_without_coordinates_remains_functional():
    student_headers = _headers("coord_student@test.com")
    admin_headers = _headers("coord_admin@test.com")
    staff1 = _get_user("coord_staff_1@test.com")
    staff1_headers = _headers("coord_staff_1@test.com")

    # 3 & 10. Omitting both coordinates works seamlessly
    create_res = client.post(
        "/api/v1/complaints/student/",
        headers=student_headers,
        json={
            "title": "Broken fan",
            "description": "Fan not spinning in room 204",
            "category": "electrical",
            "location": "Academic Block Room 204",
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["latitude"] is None
    assert created["longitude"] is None

    assign_res = client.patch(
        f"/api/v1/admin/complaints/{created['id']}/assign",
        headers=admin_headers,
        json={"staff_id": staff1.id},
    )
    assert assign_res.status_code == 200

    staff_res = client.get(
        f"/api/v1/staff/complaints/{created['id']}",
        headers=staff1_headers,
    )
    assert staff_res.status_code == 200
    assert staff_res.json()["latitude"] is None
    assert staff_res.json()["longitude"] is None


def test_coordinate_validation_rejects_invalid_and_partial_inputs():
    student_headers = _headers("coord_student@test.com")

    # 4. Out-of-range latitude/longitude rejected
    for lat, lng in [(-90.1, 77.0), (90.1, 77.0), (28.5, -180.1), (28.5, 180.1)]:
        res = client.post(
            "/api/v1/complaints/student/",
            headers=student_headers,
            json={
                "title": "Bad coords",
                "description": "Testing out of range",
                "category": "other",
                "location": "Campus",
                "latitude": lat,
                "longitude": lng,
            },
        )
        assert res.status_code == 422

    # 6. Only one coordinate supplied rejected
    for payload in [
        {"latitude": 28.545},
        {"longitude": 77.192},
    ]:
        res = client.post(
            "/api/v1/complaints/student/",
            headers=student_headers,
            json={
                "title": "Partial coords",
                "description": "Testing partial coordinates",
                "category": "other",
                "location": "Campus",
                **payload,
            },
        )
        assert res.status_code == 422

    # 5. NaN and Infinity rejected
    for bad_val in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValidationError):
            ComplaintCreate(
                title="Non-finite",
                description="Testing NaN/Inf",
                category="other",
                location="Campus",
                latitude=bad_val,
                longitude=77.19,
            )
        with pytest.raises(ValidationError):
            ComplaintCreate(
                title="Non-finite",
                description="Testing NaN/Inf",
                category="other",
                location="Campus",
                latitude=28.54,
                longitude=bad_val,
            )
