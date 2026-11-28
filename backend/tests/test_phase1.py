import pytest

from app.db.session import SessionLocal
from app.models import AuditLog, ProductCategory, RuleVersion, User
from app.services.rule_compiler import RuleCompilationError, compile_yaml_rules


def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"


def test_seeded_data():
    with SessionLocal() as db:
        assert db.query(User).count() >= 2
        assert db.query(ProductCategory).count() == 4
        rv = db.query(RuleVersion).first()
        assert rv is not None
        assert rv.version == "2.0.0"
        assert len(rv.compiled_ast["nodes"]) == 11


def test_login_and_rbac(client):
    bad = client.post("/api/v1/auth/login", json={"email": "officer@iris.gov.in", "password": "wrong"})
    assert bad.status_code == 401

    officer_res = client.post(
        "/api/v1/auth/login",
        json={"email": "officer@iris.gov.in", "password": "Officer@123"},
    )
    assert officer_res.status_code == 200
    officer_token = officer_res.json()["access_token"]
    assert officer_res.json()["role"] == "OFFICER"

    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {officer_token}"})
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "officer@iris.gov.in"

    # Officer cannot access admin endpoint
    forbidden = client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {officer_token}"})
    assert forbidden.status_code == 403

    # Admin login & create user
    admin_res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@iris.gov.in", "password": "Admin@123"},
    )
    assert admin_res.status_code == 200
    admin_token = admin_res.json()["access_token"]

    users_res = client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {admin_token}"})
    assert users_res.status_code == 200
    assert len(users_res.json()) >= 2

    created = client.post(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": "officer2@iris.gov.in",
            "full_name": "Officer Two",
            "password": "Password@123",
            "role_name": "OFFICER",
        },
    )
    assert created.status_code == 201
    assert created.json()["role"] == "OFFICER"

    with SessionLocal() as db:
        logs = db.query(AuditLog).all()
        actions = [l.action for l in logs]
        assert "USER_LOGIN" in actions
        assert "ADMIN_CREATE_USER" in actions


def test_rule_compiler_rejects_invalid_yaml():
    with pytest.raises(RuleCompilationError):
        compile_yaml_rules("rule_set:\n  code: X\nversion: 1.0\n")
