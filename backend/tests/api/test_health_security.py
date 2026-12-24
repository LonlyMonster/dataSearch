from io import BytesIO
from pathlib import Path
from time import monotonic, sleep

import pytest
from clinical_data_app import main
from clinical_data_app.config import AppConfig
from clinical_data_app.database import Database
from clinical_data_app.security import AdminCredentials, AuthStore, password_digest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

ORIGIN = "https://test.local"
HEADERS = {"Origin": ORIGIN}
LOGIN = {"username": "test", "password": "example test account", "captcha": "AB23"}


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "render_captcha", lambda _code: b"test")
    monkeypatch.setattr("clinical_data_app.security.secrets.choice", lambda _choices: "A")
    now = [0]
    store = AuthStore(clock=lambda: now[0])
    salt = bytes(16)
    credentials = AdminCredentials("test", salt, password_digest(LOGIN["password"], salt))
    config = AppConfig("127.0.0.1", 8765, tmp_path, tmp_path / "data.db", tmp_path / "preflight")
    app = main.create_app(
        config, credentials, origin=ORIGIN, store=store,
        registry_path=Path(__file__).parents[2] / "resources/field_definitions.json",
    )
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, now, config


def login(client):
    assert client.post("/api/auth/captcha", headers=HEADERS).status_code == 200
    response = client.post("/api/auth/login", headers=HEADERS, json=LOGIN | {"captcha": "AAAA"})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    return client.get("/api/session").json()["csrfToken"]


def test_session_expiry_and_rejection_of_foreign_origin(context):
    client, now, _ = context
    assert client.get("/api/fields").status_code == 401
    csrf = login(client)
    assert client.post("/api/session/activity", headers={"Origin": "https://other.local"}).status_code == 403
    assert client.post("/api/session/activity", headers=HEADERS).status_code == 403
    now[0] = 1799
    assert client.get("/api/session").status_code == 200
    now[0] = 1800
    assert client.post(
        "/api/session/activity", headers=HEADERS | {"X-CSRF-Token": csrf}
    ).status_code == 401


def test_captcha_expires_and_is_consumed_on_failure(context):
    client, now, _ = context
    client.post("/api/auth/captcha", headers=HEADERS)
    now[0] = 60
    good = LOGIN | {"captcha": "AAAA"}
    assert client.post("/api/auth/login", headers=HEADERS, json=good).status_code == 401
    client.post("/api/auth/captcha", headers=HEADERS)
    assert client.post(
        "/api/auth/login", headers=HEADERS, json=good | {"password": "wrong"}
    ).status_code == 401
    assert client.post("/api/auth/login", headers=HEADERS, json=good).status_code == 401


def test_search_combines_exact_decimal_and_date_filters(context):
    client, _, config = context
    csrf = login(client)
    with Database(config.database_path).transaction() as connection:
        connection.executemany(
            "INSERT INTO records(col_002,col_013,col_017,col_027) VALUES (?,?,?,?)",
            [("测试甲", "H0000123", "2026-01-01", "68.200"),
             ("测试乙", "H0000456", "2026-01-02", "100.0")],
        )
    result = client.post(
        "/api/records/search", headers=HEADERS | {"X-CSRF-Token": csrf},
        json={
            "keyword": "测试", "surgeryDateFrom": "2026-01-01",
            "filters": [{"fieldCode": "col_027", "operator": "lt", "value": "100.00"}],
        },
    )
    assert result.status_code == 200
    assert result.headers["Cache-Control"] == "no-store"
    data = result.json()
    assert data["total"] == 1
    assert data["items"][0]["values"]["col_002"] == "测*"
    assert "col_027" not in data["items"][0]["values"]


def test_excel_upload_preflight_commit_and_query(context):
    client, _, _ = context
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    template = client.get("/api/imports/template.xlsx")
    assert template.status_code == 200
    workbook = load_workbook(BytesIO(template.content))
    workbook.active["M2"] = "H0000942"
    workbook.active["B2"] = "测试导入"
    data = BytesIO()
    workbook.save(data)
    workbook.close()
    upload = client.post("/api/imports/preflight", headers=headers,
                         files={"file": ("case.xlsx", data.getvalue())})
    assert upload.status_code == 202
    path = "/api/imports/" + upload.json()["preflightId"]

    def wait_for_status(expected):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            status = client.get(path).json()
            if status["status"] not in {"queued", "running", "committing"}:
                assert status["status"] == expected, status
                return status
            sleep(0.01)
        pytest.fail(f"等待 {expected} 超时")

    assert wait_for_status("ready")["created"] == 1
    assert client.post(path + "/commit", headers=headers, json={}).status_code == 202
    assert wait_for_status("committed")["batchId"] == 1
    result = client.post("/api/records/search", headers=headers, json={"keyword": "测试导入"})
    assert result.json()["total"] == 1

    exported = client.post("/api/exports", headers=headers, json={"keyword": "测试导入"})
    assert exported.status_code == 200
    assert "filename*=UTF-8" in exported.headers["Content-Disposition"]
    workbook = load_workbook(BytesIO(exported.content))
    try:
        assert workbook.active["M2"].value == "H0000942"
    finally:
        workbook.close()


def test_record_detail_edit_conflict_and_history(context):
    client, _, config = context
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    with Database(config.database_path).transaction() as conn:
        record_id = conn.execute(
            "INSERT INTO records(col_013,col_002,col_027) VALUES ('H0000001','测试姓名','68.200')"
        ).lastrowid
        conn.execute("INSERT INTO records(col_013) VALUES ('H0000002')")
        batch_id = conn.execute(
            "INSERT INTO import_batches(filename,status) VALUES ('synthetic.xlsx','committed')"
        ).lastrowid
        conn.execute(
            "INSERT INTO import_originals(batch_id,row_number,record_id,original_cells_json) "
            "VALUES (?,?,?,?)",
            (batch_id, 2, record_id, '{"col_027":{"raw":"68.200","number_format":"0.000"}}'),
        )
    path = f"/api/records/{record_id}"
    detail = client.get(path).json()
    assert detail["hospitalNo"] == "H0000001"
    assert len(detail["groups"]) == 18
    group = client.get(path + "/groups/patient_basic").json()
    assert next(field["value"] for field in group["items"] if field["fieldCode"] == "col_027") == "68.200"

    duplicate = client.patch(path, headers=headers, json={"version": 1, "values": {"col_013": "H0000002"}})
    assert duplicate.status_code == 409
    invalid = client.patch(path, headers=headers, json={"version": 1, "values": {"col_027": "no"}})
    assert invalid.status_code == 422 and "col_027" in invalid.json()["detail"]["fields"]
    changed = client.patch(path, headers=headers, json={"version": 1, "values": {"col_027": None}})
    assert changed.json() == {"id": record_id, "version": 2, "changed": 1}
    stale = client.patch(path, headers=headers, json={"version": 1, "values": {"col_027": "70.00"}})
    assert stale.status_code == 409
    unchanged = client.patch(path, headers=headers, json={"version": 2, "values": {"col_027": None}})
    assert unchanged.json()["version"] == 2

    original = client.get(f"{path}/originals/{batch_id}/patient_basic").json()
    assert next(
        field["original"]["raw"] for field in original["items"] if field["fieldCode"] == "col_027"
    ) == "68.200"
    saved = client.patch(path, headers=headers, json={"version": 2, "values": {"col_027": "70.00"}})
    assert saved.json()["version"] == 3
    history = client.get("/api/history?hospitalNo=H0000001&source=manual&limit=1").json()
    assert history["items"][0]["newValue"] == "70.00"
    earlier = client.get(f"{path}/history?cursor={history['nextCursor']}").json()
    assert earlier["items"][0]["oldValue"] == "68.200"
    assert earlier["items"][0]["newValue"] is None

    with Database(config.database_path).transaction() as conn:
        conn.execute("""
            CREATE TRIGGER test_history_failure BEFORE INSERT ON record_changes
            BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END
        """)
    failed = client.patch(path, headers=headers, json={"version": 3, "values": {"col_027": "71.00"}})
    assert failed.status_code == 500
    assert client.get(path).json()["version"] == 3
    last = client.get(path + "/history?limit=1").json()
    assert last["items"][0]["newValue"] == "70.00"
    assert client.get(path + "/groups/patient_basic").json()["version"] == 3


def test_saved_query_is_persisted_and_validated(context):
    client, _, config = context
    assert client.get("/api/saved-queries").status_code == 401
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    path = "/api/saved-queries"
    conditions = {
        "keyword": "演示", "surgeryDateFrom": "2026-01-05", "page": 4,
        "filters": [{"fieldCode": "col_027", "operator": "gte", "value": "60.00"}],
    }
    assert client.post(path, headers=headers, json={"name": "空条件", "conditions": {}}).status_code == 422
    body = {"name": "术后演示查询", "conditions": conditions}
    created = client.post(path, headers=headers, json=body)
    assert created.status_code == 201
    assert client.post(path, headers=headers, json=body).status_code == 409
    item = client.get(path).json()["items"][0]
    assert item == created.json()
    assert item["conditions"]["filters"] == conditions["filters"]
    assert item["conditions"]["surgeryDateFrom"] == "2026-01-05"
    assert "page" not in item["conditions"]
    with Database(config.database_path).transaction() as conn:
        assert conn.execute("SELECT name FROM saved_queries").fetchone()[0] == body["name"]
