from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def build_plugin_client(tmp_path: Path) -> TestClient:
    return TestClient(
        create_app(
            Settings(
                database_url=f"sqlite:///{tmp_path / 'plugin-test.db'}",
                secret_key="test-secret-key",
                admin_password="admin-password-123",
                plugin_api_key="plugin-test-key",
                cors_origins=["http://localhost:5173"],
            )
        )
    )


def plugin_headers(qq: str = "12345678") -> dict[str, str]:
    return {
        "X-CHTNERAM-Plugin-Key": "plugin-test-key",
        "X-CHTNERAM-QQ": qq,
    }


def create_user(client: TestClient, name: str = "测试用户") -> str:
    login = client.post(
        "/api/v1/auth/login",
        json={"name": "admin", "password": "admin-password-123"},
    )
    auth = {"Authorization": f"Bearer {login.json()['access_token']}"}
    client.post("/api/v1/branches", json={"name": "市中分社"}, headers=auth)
    invitation = client.post("/api/v1/admin/invitations", json={}, headers=auth).json()["code"]
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "name": name,
            "campus": "市中分社",
            "password": "password-123",
            "invitation_code": invitation,
        },
    )
    assert registration.status_code == 201
    return auth["Authorization"].removeprefix("Bearer ")


def test_plugin_key_binding_and_audit_actor(tmp_path: Path) -> None:
    with build_plugin_client(tmp_path) as client:
        assert client.get("/api/v1/plugin/health").status_code == 401
        assert (
            client.get(
                "/api/v1/plugin/health",
                headers={"X-CHTNERAM-Plugin-Key": "wrong"},
            ).status_code
            == 401
        )
        assert client.get("/api/v1/plugin/health", headers=plugin_headers()).status_code == 200

        admin_token = create_user(client)
        payload = {"name": "氯化钠", "branch": "市中分社", "remaining": 1, "unit": "kg"}
        assert (
            client.post(
                "/api/v1/plugin/reagents", json=payload, headers=plugin_headers()
            ).status_code
            == 403
        )

        binding = client.post(
            "/api/v1/plugin/bind",
            json={"name": "测试用户"},
            headers=plugin_headers(),
        )
        assert binding.status_code == 200
        assert binding.json()["user"]["name"] == "测试用户"

        created = client.post("/api/v1/plugin/reagents", json=payload, headers=plugin_headers())
        assert created.status_code == 201

        listing = client.get("/api/v1/plugin/reagents", headers=plugin_headers()).json()
        assert listing["size"] == 10
        assert listing["total"] == 1

        operations = client.get(
            f"/api/v1/plugin/reagents/{created.json()['id']}/operations",
            headers=plugin_headers(),
        )
        assert operations.status_code == 200
        assert operations.json()[0]["action"] == "reagent.create"
        assert operations.json()[0]["user_name"] == "测试用户"

        overview = client.get(
            "/api/v1/stats/overview",
            headers={"Authorization": f"Bearer {admin_token}"},
        ).json()
        assert overview["recent_operations"][0]["user_name"] == "测试用户"


def test_existing_qq_binding_is_reused_and_cannot_be_claimed(tmp_path: Path) -> None:
    with build_plugin_client(tmp_path) as client:
        create_user(client, "用户甲")
        bind = client.post(
            "/api/v1/plugin/bind",
            json={"name": "用户甲"},
            headers=plugin_headers("87654321"),
        )
        assert bind.status_code == 200

        identity = client.get("/api/v1/plugin/me", headers=plugin_headers("87654321"))
        assert identity.json()["user"]["name"] == "用户甲"

        conflict = client.post(
            "/api/v1/plugin/bind",
            json={"name": "用户甲"},
            headers=plugin_headers("99999999"),
        )
        assert conflict.status_code == 409
