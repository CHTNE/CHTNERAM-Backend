import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.main import create_app
from app.models import QQBranchBinding, Reagent
from scripts.migrate_astrbot_data import migrate


def build_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        secret_key="test-secret-key",
        admin_password="admin-password-123",
        cors_origins=["http://localhost:5173"],
    )
    return TestClient(create_app(settings))


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_complete_reagent_and_user_flow(tmp_path: Path) -> None:
    with build_client(tmp_path) as client:
        assert client.get("/api/v1/health").json() == {"status": "ok"}

        admin_login = client.post(
            "/api/v1/auth/login", json={"name": "admin", "password": "admin-password-123"}
        )
        assert admin_login.status_code == 200
        admin_token = admin_login.json()["access_token"]

        invitation = client.post(
            "/api/v1/admin/invitations",
            json={"max_uses": 1, "expires_in_days": 30},
            headers=auth_header(admin_token),
        )
        assert invitation.status_code == 201

        register = client.post(
            "/api/v1/auth/register",
            json={
                "name": "测试用户",
                "campus": "市中校区",
                "password": "test-password-123",
                "invitation_code": invitation.json()["code"],
            },
        )
        assert register.status_code == 201
        user_token = register.json()["access_token"]
        user_headers = auth_header(user_token)

        for name in ("市中分社", "历下分社"):
            response = client.post(
                "/api/v1/branches", json={"name": name}, headers=user_headers
            )
            assert response.status_code == 201

        profile = client.patch(
            "/api/v1/auth/me",
            json={"qq": "123456789", "default_branch": "市中分社"},
            headers=user_headers,
        )
        assert profile.status_code == 200
        assert profile.json()["qq"] == "123456789"

        created = client.post(
            "/api/v1/reagents",
            json={
                "name": "氯化钠",
                "branch": "市中分社",
                "remaining": 1,
                "unit": "kg",
                "purity": "AR",
                "manufacturer": "国药",
            },
            headers=user_headers,
        )
        assert created.status_code == 201
        reagent_id = created.json()["id"]

        taken = client.post(
            f"/api/v1/reagents/{reagent_id}/take",
            json={"quantity": 250, "unit": "g"},
            headers=user_headers,
        )
        assert taken.status_code == 200
        assert taken.json()["remaining"] == 0.75

        returned = client.post(
            f"/api/v1/reagents/{reagent_id}/return",
            json={"quantity": 250, "unit": "g"},
            headers=user_headers,
        )
        assert returned.json()["remaining"] == 1.0

        moved = client.post(
            f"/api/v1/reagents/{reagent_id}/move",
            json={"destination_branch": "历下分社", "quantity": 500, "unit": "g"},
            headers=user_headers,
        )
        assert moved.status_code == 200
        assert moved.json()["branch"] == "历下分社"
        assert moved.json()["remaining"] == 0.5

        listing = client.get("/api/v1/reagents", headers=user_headers).json()
        assert listing["total"] == 2

        overview = client.get("/api/v1/stats/overview", headers=user_headers)
        assert overview.status_code == 200
        assert overview.json()["reagent_count"] == 2
        assert len(overview.json()["recent_operations"]) >= 5


def test_invitation_is_required_and_single_use(tmp_path: Path) -> None:
    with build_client(tmp_path) as client:
        invalid = client.post(
            "/api/v1/auth/register",
            json={
                "name": "无邀请码",
                "campus": "校区",
                "password": "password-123",
                "invitation_code": "INVALID",
            },
        )
        assert invalid.status_code == 400

        token = client.post(
            "/api/v1/auth/login", json={"name": "admin", "password": "admin-password-123"}
        ).json()["access_token"]
        invitation = client.post(
            "/api/v1/admin/invitations", json={}, headers=auth_header(token)
        ).json()["code"]
        first = client.post(
            "/api/v1/auth/register",
            json={
                "name": "用户一",
                "campus": "校区",
                "password": "password-123",
                "invitation_code": invitation,
            },
        )
        second = client.post(
            "/api/v1/auth/register",
            json={
                "name": "用户二",
                "campus": "校区",
                "password": "password-123",
                "invitation_code": invitation,
            },
        )
        assert first.status_code == 201
        assert second.status_code == 400


def test_migrates_plugin_json_and_legacy_fields(tmp_path: Path) -> None:
    plugin_data = tmp_path / "plugin-data"
    plugin_data.mkdir()
    (plugin_data / "branches.json").write_text(
        json.dumps(["市中分社"], ensure_ascii=False), encoding="utf-8"
    )
    (plugin_data / "reagents.json").write_text(
        json.dumps(
            [
                {
                    "id": "a1b2c3d4",
                    "name": "硫酸铜",
                    "branch": "市中分社",
                    "stock": 500,
                    "spec_unit": "g",
                    "purity": "AR",
                    "manufacturer": "国药",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (plugin_data / "bindings.json").write_text(
        json.dumps({"12345678": "市中分社"}, ensure_ascii=False), encoding="utf-8"
    )
    database_url = f"sqlite:///{tmp_path / 'migrated.db'}"
    result = migrate(plugin_data, database_url)
    assert result["reagents"] == 1
    assert result["bindings"] == 1

    with Session(create_engine(database_url)) as db:
        reagent = db.scalar(select(Reagent).where(Reagent.id == "a1b2c3d4"))
        binding = db.get(QQBranchBinding, "12345678")
        assert reagent is not None
        assert reagent.remaining == 500
        assert reagent.unit == "g"
        assert binding is not None
        assert binding.branch == "市中分社"
