from contextlib import closing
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


def login(client, password=LOGIN["password"]):
    assert client.post("/api/auth/captcha", headers=HEADERS).status_code == 200
    response = client.post("/api/auth/login", headers=HEADERS, json=LOGIN | {"captcha": "AAAA", "password": password})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    return client.get("/api/session").json()["csrfToken"]


def test_custom_export_and_persisted_presets(context):
    client, _, config = context
    assert client.get("/api/export-settings").status_code == 401
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    settings = client.get("/api/export-settings").json()
    codes = {field["code"] for field in settings["fields"]}
    assert {"col_002", "col_013", "col_017"} <= codes and "col_007" not in codes
    assert next(field for field in settings["fields"] if field["code"] == "col_063") == {
        "code": "col_063", "name": "TSH", "group": "术前检验", "subgroup": "甲状腺功能",
    }
    selection = ["col_017", "col_013"]
    payload = {"name": "住院日期", "fieldCodes": selection}
    response = client.post("/api/export-settings/presets", headers=headers, json=payload)
    assert response.status_code == 201
    assert response.json()["fieldCodes"] == ["col_013", "col_017"]
    assert client.get("/api/export-settings").json()["presets"] == [response.json()]
    assert client.post("/api/export-settings/presets", headers=headers, json=payload).status_code == 409
    preset_path = f"/api/export-settings/presets/{response.json()['id']}"
    assert client.delete(preset_path, headers=HEADERS).status_code == 403
    assert client.delete(preset_path, headers=headers).status_code == 204
    assert client.get("/api/export-settings").json()["presets"] == []

    with Database(config.database_path).transaction() as connection:
        connection.executemany(
            "INSERT INTO records(col_013, col_002, col_017) VALUES (?, ?, ?)",
            [("H001", "测试甲", "2026-01-02"), ("H002", "测试乙", "2026-01-03")],
        )
    response = client.post("/api/exports", headers=headers, json={"keyword": "H001", "fieldCodes": selection})
    assert response.status_code == 200
    with closing(load_workbook(BytesIO(response.content))) as book:
        sheet = book["Sheet1"]
        assert (sheet.max_row, sheet.max_column) == (2, 2)
        assert sheet["A1"].value == "A1.住院号"
        assert sheet["A2"].value == "H001" and sheet["A2"].data_type == "s"
        assert sheet["B2"].is_date
        assert sheet.auto_filter.ref == "A1:B2"
    for invalid in ([], ["col_007"], ["col_013", "col_013"], ["unknown"]):
        response = client.post("/api/exports", headers=headers, json={"fieldCodes": invalid})
        assert response.status_code == 422


def test_field_mapping_reads_all_original_template_columns(context):
    client, _, _ = context
    assert client.get("/api/field-mapping").status_code == 401
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    response = client.get("/api/field-mapping")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 630
    columns = {item["column"]: item for item in items}
    assert columns["M"] == {
        "column": "M", "header": "A1.住院号", "fieldCode": "col_013", "aliasOf": None, "ignored": False,
        "displayName": "A1.住院号",
    }
    assert columns["BK"]["header"] == "术前甲功TSH"
    assert columns["BK"]["displayName"] == "TSH"
    assert columns["WA"]["aliasOf"] == "col_013"
    assert columns["WA"]["displayName"] == columns["M"]["displayName"]
    assert columns["G"]["ignored"] is True
    assert client.post("/api/field-mapping", headers=headers, json={}).status_code == 405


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


def test_search_combines_text_and_date_filters(context):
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
            "filters": [{"fieldCode": "col_027", "operator": "eq", "value": "68.200"}],
        },
    )
    assert result.status_code == 200
    assert result.headers["Cache-Control"] == "no-store"
    data = result.json()
    assert data["total"] == 1
    assert data["items"][0]["values"]["col_002"] == "测试甲"
    assert data["items"][0]["values"]["col_013"] == "H0000123"
    assert "col_027" not in data["items"][0]["values"]


def test_password_change_reauthenticates_and_persists(context):
    client, _, config = context
    path = "/api/auth/password"
    new_password = "NewPass8"
    body = {"currentPassword": LOGIN["password"], "newPassword": new_password}
    assert client.post(path, headers=HEADERS, json=body).status_code == 401
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    assert client.post(path, headers=HEADERS, json=body).status_code == 403
    assert client.post(path, headers=headers, json=body | {"newPassword": new_password[:-1]}).status_code == 422
    assert client.post(path, headers=headers, json=body | {"currentPassword": "wrong"}).status_code == 422
    old_cookie = client.cookies.get(main.SESSION_COOKIE)
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == 204
    assert client.cookies.get(main.SESSION_COOKIE) is None
    assert client.get("/api/session", headers={"Cookie": f"{main.SESSION_COOKIE}={old_cookie}"}).status_code == 401
    assert client.post("/api/auth/captcha", headers=HEADERS).status_code == 200
    assert client.post("/api/auth/login", headers=HEADERS, json=LOGIN | {"captcha": "AAAA"}).status_code == 401

    salt = bytes(16)
    initial = AdminCredentials("test", salt, password_digest(LOGIN["password"], salt))
    restarted = main.create_app(config, initial, origin=ORIGIN,
                                registry_path=Path(__file__).parents[2] / "resources/field_definitions.json")
    with TestClient(restarted, base_url=ORIGIN) as after_restart:
        assert login(after_restart, new_password)


def test_excel_upload_preflight_commit_and_query(context):
    client, _, config = context
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    template = client.get("/api/imports/template.xlsx")
    assert template.status_code == 200
    workbook = load_workbook(BytesIO(template.content))
    workbook.active["M2"] = "H0000942"
    workbook.active["B2"] = "测试导入"
    for column, value in zip("GHIJKL", (12.5, "测试地址", "=1+1", "#DIV/0!", "测试联系人", "测试关系"), strict=True):
        workbook.active[f"{column}1"] = None
        workbook.active[f"{column}2"] = value
    workbook.active["H3"] = "只有忽略字段的行"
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

    preview = wait_for_status("ready")
    assert (preview["created"], preview["totalRows"], preview["errors"], preview["warnings"]) == (1, 1, 0, 0)
    assert client.post(path + "/commit", headers=headers, json={}).status_code == 202
    assert wait_for_status("committed")["batchId"] == 1
    result = client.post("/api/records/search", headers=headers, json={"keyword": "测试导入"})
    assert result.json()["total"] == 1
    codes = {f"col_{index:03d}" for index in range(7, 13)}
    with closing(Database(config.database_path).connect()) as connection:
        row = connection.execute("SELECT * FROM records").fetchone()
        record_id = row["id"]
        assert all(row[code] is None for code in codes)

    base = f"/api/records/{record_id}"
    assert client.get("/api/history").json()["items"] == []
    assert client.get(f"{base}/history").json()["items"] == []
    items = client.get(f"{base}/groups/patient_basic").json()["items"]
    excluded = {item["fieldCode"] for item in items if item.get("readOnly") and item["value"] is None}
    assert excluded == codes
    assert client.get(f"{base}/originals").status_code == 404
    assert client.get(f"{base}/originals/1/patient_basic").status_code == 404
    response = client.patch(base, headers=headers, json={"version": 1, "values": {"col_007": "测试值"}})
    assert response.status_code == 422

    exported = client.post("/api/exports", headers=headers, json={"keyword": "测试导入"})
    assert exported.status_code == 200
    assert "filename*=UTF-8" in exported.headers["Content-Disposition"]
    workbook = load_workbook(BytesIO(exported.content))
    try:
        assert workbook.active["M2"].value == "H0000942"
    finally:
        workbook.close()

    replacement = load_workbook(BytesIO(template.content))
    replacement.active["M2"] = "H0000942"
    replacement.active["B2"] = "测试再次导入"
    update = BytesIO()
    replacement.save(update)
    replacement.close()
    started = client.post("/api/imports/preflight", headers=headers,
                          files={"file": ("复核后导入.xlsx", update.getvalue())})
    assert started.status_code == 202
    path = "/api/imports/" + started.json()["preflightId"]
    assert wait_for_status("ready")["updated"] == 1
    assert client.post(path + "/commit", headers=headers, json={}).status_code == 202
    assert wait_for_status("committed")["batchId"] == 2
    for history_path in ("/api/history?source=import", f"{base}/history"):
        history = client.get(history_path).json()["items"]
        assert history[0]["newValue"] == "测试再次导入"
        assert history[0]["importFilename"] == "复核后导入.xlsx"
        assert history[0]["batchId"] == 2
        assert history[0]["actorId"] == client.get("/api/session").json()["id"]


def test_history_distinguishes_reused_username(context):
    client, _, config = context
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    original = client.get("/api/session").json()["id"]
    database = Database(config.database_path)
    with database.transaction() as db:
        record = db.execute("INSERT INTO records(col_013) VALUES ('H123')").lastrowid

    def change(version, value):
        response = client.patch(f"/api/records/{record}", headers=headers,
                                json={"version": version, "values": {"col_002": value}})
        assert response.status_code == 200

    change(1, "甲")
    with database.transaction() as db:
        db.execute("UPDATE users SET deleted=1 WHERE id=?", (original,))
        replacement = db.execute(
            "INSERT INTO users(username,password_hash,role,must_change) "
            "SELECT username,password_hash,role,0 FROM users WHERE id=?", (original,)
        ).lastrowid
    headers["X-CSRF-Token"] = login(client)
    change(2, "乙")
    items = client.get("/api/history?actor=test").json()["items"]
    assert [item["actorId"] for item in items] == [replacement, original]
    filtered = client.get(f"/api/history?actorId={original}").json()["items"]
    assert [item["newValue"] for item in filtered] == ["甲"]


def test_record_detail_edit_conflict_and_history(context):
    client, _, config = context
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    with Database(config.database_path).transaction() as conn:
        record_id = conn.execute(
            "INSERT INTO records(col_013,col_002,col_027) VALUES ('H0000001','测试姓名','68.200')"
        ).lastrowid
        conn.execute("INSERT INTO records(col_013) VALUES ('H0000002')")
    path = f"/api/records/{record_id}"
    detail = client.get(path).json()
    assert detail["hospitalNo"] == "H0000001"
    assert len(detail["groups"]) == 24
    assert sum(group["size"] for group in detail["groups"]) == 624
    by_group = {entry["code"]: entry for entry in detail["groups"]}
    assert by_group["postop_mechanical_support"]["size"] == 15
    assert by_group["other_surgery"]["size"] == 4
    preop = client.get(path + "/groups/preop_labs").json()["items"]
    assert [field["displayName"] for field in preop if field["subgroup"] == "甲状腺功能"] == [
        "TSH", "T3", "FT3", "T4", "FT4",
    ]
    postop = client.get(path + "/groups/postop_labs").json()["items"]
    assert [field["fieldCode"] for field in postop if field["subgroup"] is None] == ["col_113"]
    postop_checks = client.get(path + "/groups/postop_checks").json()["items"]
    followup = next(field for field in postop_checks if field["fieldCode"] == "col_001")
    assert (followup["displayName"], followup["subgroup"]) == ("彩超随访日期", "心脏超声")
    ecg_followup = client.get(path + "/groups/ecg_followup").json()["items"]
    assert all(field["fieldCode"] != "col_001" for field in ecg_followup)
    group = client.get(path + "/groups/patient_basic").json()
    assert next(field["value"] for field in group["items"] if field["fieldCode"] == "col_027") == "68.200"

    duplicate = client.patch(path, headers=headers, json={"version": 1, "values": {"col_013": "H0000002"}})
    assert duplicate.status_code == 409
    invalid = client.patch(path, headers=headers, json={"version": 1, "values": {"col_017": "无效日期"}})
    assert invalid.status_code == 422 and "col_017" in invalid.json()["detail"]["fields"]
    changed = client.patch(path, headers=headers, json={"version": 1, "values": {"col_027": None}})
    assert changed.json() == {"id": record_id, "version": 2, "changed": 1}
    stale = client.patch(path, headers=headers, json={"version": 1, "values": {"col_027": "70.00"}})
    assert stale.status_code == 409
    unchanged = client.patch(path, headers=headers, json={"version": 2, "values": {"col_027": None}})
    assert unchanged.json()["version"] == 2

    saved = client.patch(path, headers=headers, json={"version": 2, "values": {"col_027": "未测"}})
    assert saved.json()["version"] == 3
    history = client.get("/api/history?hospitalNo=H0000001&source=manual&limit=1").json()
    assert history["items"][0]["newValue"] == "未测"
    assert history["items"][0]["importFilename"] is None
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
    assert last["items"][0]["newValue"] == "未测"
    assert client.get(path + "/groups/patient_basic").json()["version"] == 3


def test_saved_query_is_persisted_and_validated(context):
    client, _, config = context
    assert client.get("/api/saved-queries").status_code == 401
    headers = HEADERS | {"X-CSRF-Token": login(client)}
    path = "/api/saved-queries"
    conditions = {
        "keyword": "演示", "surgeryDateFrom": "2026-01-05", "page": 4,
        "filters": [{"fieldCode": "col_027", "operator": "contains", "value": "60.00"}],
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
    second = client.post(path, headers=headers, json=body | {"name": "另一项查询"}).json()
    target = f"{path}/{second['id']}"
    assert client.delete(target, headers=HEADERS).status_code == 403
    assert client.delete(target, headers=headers).status_code == 204
    replacement = client.post(path, headers=headers, json=body | {"name": "另一项查询"}).json()
    assert replacement["id"] > second["id"]
    assert client.delete(target, headers=headers).status_code == 204
    assert {saved["id"] for saved in client.get(path).json()["items"]} == {item["id"], replacement["id"]}



def test_draft_validation_search_conflicts_and_submission(context):
    client, _, config = context
    headers = HEADERS | {"X-CSRF-Token": login(client)}

    def post(path, body):
        return client.post("/api/" + path, headers=headers, json=body)

    number = {"hospitalNo": "000123"}
    draft_id = post("drafts", number).json()["id"]
    path = f"drafts/{draft_id}"
    assert post("drafts/check", number).json()["draftId"] == draft_id
    assert post("drafts", number).status_code == 409
    assert post("records/search", {}).json()["total"] == 0
    detail = client.get("/api/" + path).json()
    assert len(detail["groups"]) == 24
    assert sum(len(group["items"]) for group in detail["groups"]) == 624

    def save(group, revision, values):
        return client.patch(f"/api/{path}/groups/{group}", headers=headers,
                            json={"values": values, "revision": revision})

    result = save("patient_basic", 0, {"col_002": "测试甲", "col_015": "待测"}).json()
    assert result["values"]["col_015"] == "待测" and "col_015" in result["errors"]
    assert save("patient_basic", 0, {"col_002": "过期"}).status_code == 409
    assert save("patient_basic", 1, {"col_007": "不可写"}).status_code == 422
    assert save("hospitalization", 0, {"col_016": "2026-01-05"}).status_code == 200
    assert post(path + "/submit?version=2", {}).status_code == 409
    assert post(path + "/submit?version=3", {}).status_code == 422
    result = post("drafts/search", {"keyword": "测试", "owner": "test", "sortField": "col_015"}).json()
    assert result["items"][0]["values"]["invalid"] == 1
    assert result["items"][0]["values"]["filled"] == "2/24"
    save("patient_basic", 1, {"col_015": "1980-09-12"})
    result = post(path + "/submit?version=4", {}).json()
    assert result["hospitalNo"] == "000123"
    assert post("drafts/search", {}).json()["total"] == 0
    assert post(path + "/submit?version=4", {}).status_code == 404
    assert client.get("/api/history").json()["items"] == []
    record = "/api/records/" + str(result["id"])
    assert client.get(record).json()["creator"] == "test"
    client.patch(record, headers=headers, json={"version": 1, "values": {"col_002": "修改"}})
    assert client.get("/api/history?actor=test").json()["items"][0]["actor"] == "test"
    assert post("drafts", number).status_code == 409
    draft_id = post("drafts", {"hospitalNo": "B"}).json()["id"]
    path = f"drafts/{draft_id}"
    with Database(config.database_path).transaction() as db:
        db.execute("INSERT INTO records(col_013,last_source) VALUES ('B','import')")
    assert post(path + "/submit?version=1", {}).status_code == 409
    assert save("hospitalization", 0, {"col_013": "C"}).status_code == 200
    assert post(path + "/submit?version=2", {}).status_code == 200


def test_user_isolation_and_admin_takeover(context):
    client, _, config = context
    admin = HEADERS | {"X-CSRF-Token": login(client)}
    account = {"username": "nurse", "password": "initial123", "role": "user"}
    user_id = client.post("/api/users", headers=admin, json=account).json()["id"]
    user_path = f"/api/users/{user_id}"
    client.post("/api/drafts", headers=admin, json={"hospitalNo": "A"})
    with Database(config.database_path).transaction() as db:
        db.execute("INSERT INTO records(col_013) VALUES ('R1')")
        # A draft owned by a user before the read-only role was introduced.
        db.execute("INSERT INTO drafts(owner_id,editor,updated,col_013,filled) "
                   "VALUES (?, 'nurse', CURRENT_TIMESTAMP, 'B', 1)", (user_id,))
    presets = "/api/export-settings/presets"
    queries = "/api/saved-queries"
    preset = {"name": "常用", "fieldCodes": ["col_013"]}
    query = {"name": "常用", "conditions": {"keyword": "R1"}}
    admin_preset = client.post(presets, headers=admin, json=preset).json()
    admin_query = client.post(queries, headers=admin, json=query).json()

    def signin(password):
        client.post("/api/auth/captcha", headers=HEADERS)
        response = client.post("/api/auth/login", headers=HEADERS, json={
            "username": "nurse", "password": password, "captcha": "AAAA",
        })
        assert response.status_code == 200
        return HEADERS | {"X-CSRF-Token": client.get("/api/session").json()["csrfToken"]}

    first = signin("initial123")
    assert client.get("/api/session").json()["mustChange"]
    assert client.get("/api/fields").status_code == 403
    assert client.post("/api/auth/password", headers=first, json={
        "currentPassword": "initial123", "newPassword": "changed123",
    }).status_code == 204
    normal = signin("changed123")
    for path in ("users", "imports/template.xlsx", "drafts/1", "drafts/2", "history",
                 "records/1/history", "field-mapping", "saved-queries?scope=drafts"):
        assert client.get("/api/" + path).status_code == 403
    for path in ("drafts/search", "drafts", "drafts/check", "drafts/2/submit?version=1"):
        assert client.post("/api/" + path, headers=normal, json={}).status_code == 403
    assert client.patch("/api/records/1", headers=normal, json={
        "version": 1, "values": {"col_013": "R2"},
    }).status_code == 403
    assert client.get("/api/records/1").json()["hospitalNo"] == "R1"
    assert client.get("/api/records/1/groups/hospitalization").status_code == 200
    assert client.post("/api/records/search", headers=normal, json={}).json()["total"] == 1
    for options in ({}, {"keyword": "R1", "fieldCodes": ["col_013"]}):
        assert client.post("/api/exports", headers=normal, json=options).status_code == 200
    assert client.get("/api/export-settings").json()["presets"] == []
    assert client.get(queries).json()["items"] == []
    personal = client.post(presets, headers=normal, json=preset).json()
    personal_query = client.post(queries, headers=normal, json=query).json()
    client.delete(f"{presets}/{admin_preset['id']}", headers=normal)
    client.delete(f"{queries}/{admin_query['id']}", headers=normal)
    admin = HEADERS | {"X-CSRF-Token": login(client)}
    assert client.get("/api/export-settings").json()["presets"] == [admin_preset]
    assert client.get(queries).json()["items"] == [admin_query]
    client.delete(f"{presets}/{personal['id']}", headers=admin)
    client.delete(f"{queries}/{personal_query['id']}", headers=admin)
    signin("changed123")
    assert client.get("/api/export-settings").json()["presets"] == [personal]
    assert client.get(queries).json()["items"] == [personal_query]
    admin = HEADERS | {"X-CSRF-Token": login(client)}
    assert client.patch(user_path, headers=admin, json={"enabled": False}).status_code == 204
    assert client.delete(user_path, headers=admin).status_code == 204
    assert client.post("/api/users", headers=admin, json=account).json()["id"] != user_id
    result = client.post("/api/drafts/search", headers=admin, json={"owner": "nurse"}).json()
    assert result["items"][0]["values"]["owner"] == "nurse（已删除）"
    assert client.delete("/api/drafts/2?version=1", headers=admin).status_code == 204
    with closing(Database(config.database_path).connect()) as db:
        assert db.execute("SELECT actor FROM draft_deletions").fetchone()[0] == "test"



def test_default_admin_first_login_and_restart(tmp_path, monkeypatch):
    monkeypatch.delenv("CLINICAL_ADMIN_PASSWORD_HASH", raising=False)
    monkeypatch.setattr("clinical_data_app.security.secrets.choice", lambda _choices: "A")
    config = AppConfig("127.0.0.1", 8765, tmp_path, tmp_path / "test.db", tmp_path / "preflight")
    for password, forced in [("admin123", True), ("updated123", False)]:
        with TestClient(main.create_app(config, origin=ORIGIN), base_url=ORIGIN) as client:
            client.post("/api/auth/captcha", headers=HEADERS)
            result = client.post("/api/auth/login", headers=HEADERS, json={
                "username": "admin", "password": password, "captcha": "AAAA",
            })
            assert result.status_code == 200
            session = client.get("/api/session").json()
            assert session["mustChange"] is forced
            if forced:
                assert client.get("/api/users").status_code == 403
                headers = HEADERS | {"X-CSRF-Token": session["csrfToken"]}
                assert client.post("/api/auth/password", headers=headers, json={
                    "currentPassword": password, "newPassword": "updated123",
                }).status_code == 204
            else:
                assert client.get("/api/users").status_code == 200
