from fastapi.testclient import TestClient

import app.core.content as content
import app.core.services as services
import app.main as main
from app.main import app


def _login(client: TestClient) -> str:
    response = client.post("/login", data={"username": "admin", "password": "admin"})
    token_marker = 'name="csrf_token" value="'
    assert token_marker in response.text
    return response.text.split(token_marker, 1)[1].split('"', 1)[0]


def test_login_required_for_dashboard() -> None:
    client = TestClient(app, follow_redirects=False)
    response = client.get("/")
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_development_login_and_dashboard() -> None:
    client = TestClient(app)
    response = client.post("/login", data={"username": "admin", "password": "admin"})
    assert response.status_code == 200
    assert "ManageBoard" in response.text
    assert "粉色外壳" in response.text


def test_service_not_found_returns_404() -> None:
    client = TestClient(app)
    client.post("/login", data={"username": "admin", "password": "admin"})
    response = client.get("/functions/not-real")
    assert response.status_code == 404


def test_post_action_requires_csrf() -> None:
    client = TestClient(app)
    client.post("/login", data={"username": "admin", "password": "admin"})
    response = client.post("/api/services/proxy/restart", data={})
    assert response.status_code in (403, 422)


def test_invalid_action_is_forbidden() -> None:
    client = TestClient(app)
    csrf_token = _login(client)
    response = client.post(
        "/api/services/proxy/delete",
        data={"csrf_token": csrf_token},
    )
    assert response.status_code == 403


def test_notes_create_and_edit(tmp_path, monkeypatch) -> None:
    notes_root = tmp_path / "notes"
    storage_root = tmp_path / "storage"
    monkeypatch.setattr(content, "NOTES_ROOT", notes_root)
    monkeypatch.setattr(content, "STORAGE_ROOT", storage_root)
    monkeypatch.setattr(main, "NOTES_ROOT", notes_root)

    client = TestClient(app)
    csrf_token = _login(client)
    response = client.post(
        "/notes/create",
        data={
            "csrf_token": csrf_token,
            "title": "部署记录",
            "folder": "server",
            "content": "# hello",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert (notes_root / "server" / "部署记录.md").read_text(encoding="utf-8") == "# hello"

    edit = client.get("/notes/edit?path=server/%E9%83%A8%E7%BD%B2%E8%AE%B0%E5%BD%95.md")
    assert edit.status_code == 200
    assert "# hello" in edit.text


def test_notes_reject_path_traversal(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(content, "NOTES_ROOT", tmp_path / "notes")
    client = TestClient(app)
    _login(client)

    response = client.get("/notes/edit?path=../secret.md")
    assert response.status_code == 400


def test_storage_upload_and_download(tmp_path, monkeypatch) -> None:
    notes_root = tmp_path / "notes"
    storage_root = tmp_path / "storage"
    monkeypatch.setattr(content, "NOTES_ROOT", notes_root)
    monkeypatch.setattr(content, "STORAGE_ROOT", storage_root)

    client = TestClient(app)
    csrf_token = _login(client)
    response = client.post(
        "/storage/upload",
        data={"csrf_token": csrf_token, "folder": "docs"},
        files={"file": ("readme.txt", b"hello storage", "text/plain")},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert (storage_root / "docs" / "readme.txt").read_bytes() == b"hello storage"

    download = client.get("/storage/download?path=docs/readme.txt")
    assert download.status_code == 200
    assert download.content == b"hello storage"


def test_service_detail_shows_external_config_link() -> None:
    client = TestClient(app)
    _login(client)
    response = client.get("/functions/sillytavern")
    assert response.status_code == 200
    assert "打开 SillyTavern 配置界面" in response.text
    assert "http://127.0.0.1:8001" in response.text


def test_service_config_requires_csrf() -> None:
    client = TestClient(app)
    _login(client)
    response = client.post("/functions/claude-code/config", data={"ANTHROPIC_API_KEY": "secret"})
    assert response.status_code in (403, 422)


def test_service_config_save_whitelisted_fields(tmp_path, monkeypatch) -> None:
    settings_path = tmp_path / "service-settings.yml"
    monkeypatch.setattr(services, "SETTINGS_PATH", settings_path)

    client = TestClient(app)
    csrf_token = _login(client)
    response = client.post(
        "/functions/claude-code/config",
        data={
            "csrf_token": csrf_token,
            "ANTHROPIC_API_KEY": "sk-ant-test",
            "ANTHROPIC_BASE_URL": "https://example.test",
            "NOT_ALLOWED": "ignored",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    saved = settings_path.read_text(encoding="utf-8")
    assert "ANTHROPIC_API_KEY: sk-ant-test" in saved
    assert "ANTHROPIC_BASE_URL: https://example.test" in saved
    assert "NOT_ALLOWED" not in saved
