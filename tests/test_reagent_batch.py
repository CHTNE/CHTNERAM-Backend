from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def build_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'batch-test.db'}",
        secret_key="batch-test-secret",
        admin_password="batch-test-admin-password",
        cors_origins=["http://localhost"],
    )
    return TestClient(create_app(settings))


def admin_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"name": "admin", "password": "batch-test-admin-password"},
    )
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_batch_import_is_atomic_and_supports_duplicate_modes(tmp_path: Path) -> None:
    with build_client(tmp_path) as client:
        headers = admin_headers(client)
        assert (
            client.post(
                "/api/v1/branches",
                json={"name": "测试分社"},
                headers=headers,
            ).status_code
            == 201
        )

        imported = client.post(
            "/api/v1/reagents/batch",
            json={
                "items": [
                    {
                        "name": "氯化钠",
                        "branch": "测试分社",
                        "remaining": 500,
                        "unit": "g",
                        "purity": "AR",
                    },
                    {
                        "name": "氯化钠",
                        "branch": "测试分社",
                        "remaining": 1,
                        "unit": "kg",
                        "duplicate_mode": "create_copy",
                    },
                ]
            },
            headers=headers,
        )
        assert imported.status_code == 201
        assert imported.json()["created"] == 2
        assert imported.json()["overwritten"] == 0
        assert [item["name"] for item in imported.json()["items"]] == ["氯化钠", "氯化钠-1"]

        rejected = client.post(
            "/api/v1/reagents/batch",
            json={
                "items": [
                    {
                        "name": "不应保留",
                        "branch": "测试分社",
                        "remaining": 1,
                        "unit": "g",
                    },
                    {
                        "name": "氯化钠",
                        "branch": "测试分社",
                        "remaining": 2,
                        "unit": "g",
                    },
                ]
            },
            headers=headers,
        )
        assert rejected.status_code == 409

        listing = client.get("/api/v1/reagents", headers=headers).json()
        assert listing["total"] == 2
        assert {item["name"] for item in listing["items"]} == {"氯化钠", "氯化钠-1"}
