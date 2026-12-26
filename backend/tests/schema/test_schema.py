import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from clinical_data_app.database import Database
from clinical_data_app.fields.registry import load_registry
from clinical_data_app.record_service import history_rows
from clinical_data_app.schema.migrations import migrate


@pytest.fixture
def database(tmp_path):
    registry = load_registry(Path(__file__).parents[2] / "resources/field_definitions.json")
    database = Database(tmp_path / "clinical.sqlite3")
    migrate(database, registry)
    migrate(database, registry)
    return database


def test_schema_contains_current_business_columns_and_unique_hospital_number(database):
    with closing(database.connect()) as connection:
        columns = {row["name"]: row["type"] for row in connection.execute(
            "PRAGMA table_info(records)"
        )}
        registry = load_registry(Path(__file__).parents[2] / "resources/field_definitions.json")
        assert {code for code in columns if code.startswith("col_")} == {
            code for code, field in registry.items() if field.alias_of is None
        }
        connection.execute("INSERT INTO records (col_013, col_027) VALUES ('H001', '68.200')")
        assert connection.execute("SELECT col_027 FROM records").fetchone()[0] == "68.200"
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO records (col_013) VALUES ('H001')")


def test_migration_preserves_unambiguous_legacy_actors(database):
    registry = load_registry(Path(__file__).parents[2] / "resources/field_definitions.json")
    with database.transaction() as db:
        db.execute("DELETE FROM schema_migrations WHERE version=11")
        db.execute("DROP TABLE legacy_actors")
        db.execute("ALTER TABLE record_changes DROP COLUMN actor_id")
        db.execute("ALTER TABLE import_batches DROP COLUMN actor_id")
        db.executemany(
            "INSERT INTO users(username,deleted,role,password_hash) VALUES (?,?,'user','')",
            [("old", 1), ("shared", 1), ("shared", 0)],
        )
        db.execute("INSERT INTO records(col_013) VALUES ('H1')")
        db.executemany(
            "INSERT INTO record_changes(record_id,hospital_no,field_code,field_name,source,actor) "
            "VALUES (1,'H1','col_002','姓名','manual',?)", [("old",), ("shared",)],
        )
    migrate(database, registry)
    with database.transaction() as db:
        db.execute("INSERT INTO users(username,role,password_hash) VALUES ('old','user','')")
        rows = history_rows(db, limit=10, cursor=None, filters=[], params=[])["items"]
        assert [(row["actor"], row["actorId"]) for row in rows] == [("shared", None), ("old", 1)]


def test_transaction_rolls_back_all_tables(database):
    with pytest.raises(RuntimeError, match="injected failure"), database.transaction() as conn:
        conn.execute("INSERT INTO records (col_013) VALUES ('H001')")
        conn.execute("INSERT INTO import_batches (filename, status) VALUES ('sample.xlsx', 'committed')")
        raise RuntimeError("injected failure")
    with closing(database.connect()) as connection:
        assert connection.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 0


def test_upgrade_adds_new_column_without_remapping_old_values(database):
    registry = load_registry(Path(__file__).parents[2] / "resources/field_definitions.json")
    new_code = next(field.field_code for field in registry.values() if field.excel_column == "EQ")
    with database.transaction() as connection:
        connection.execute(f'ALTER TABLE records DROP COLUMN "{new_code}"')
        connection.execute("ALTER TABLE records ADD COLUMN col_111 TEXT")
        connection.execute("DELETE FROM schema_migrations WHERE version = 4")
        connection.execute("INSERT INTO records(col_013, col_111, col_449) VALUES ('H1', '123.40', '窦性心律')")
    migrate(database, registry)
    migrate(database, registry)
    with closing(database.connect()) as connection:
        migrated = connection.execute(f'SELECT col_111, col_449, "{new_code}" FROM records').fetchone()
        assert tuple(migrated) == ("123.40", "窦性心律", None)


def test_upgrade_removes_only_original_snapshots(database):
    registry = load_registry(Path(__file__).parents[2] / "resources/field_definitions.json")
    with database.transaction() as connection:
        connection.execute("DELETE FROM schema_migrations WHERE version = 8")
        record_id = connection.execute(
            "INSERT INTO records (col_013, col_027) VALUES ('H001', '68.200')"
        ).lastrowid
        batch_id = connection.execute(
            "INSERT INTO import_batches (filename, status) VALUES ('sample.xlsx', 'committed')"
        ).lastrowid
        connection.execute("""
            CREATE TABLE import_originals (
                batch_id INTEGER NOT NULL REFERENCES import_batches(id),
                row_number INTEGER NOT NULL,
                record_id INTEGER NOT NULL REFERENCES records(id),
                original_cells_json TEXT NOT NULL,
                PRIMARY KEY (batch_id, row_number)
            )
        """)
        connection.execute("CREATE INDEX originals_by_record ON import_originals(record_id, batch_id)")
        connection.execute("""
            CREATE TRIGGER import_originals_no_delete BEFORE DELETE ON import_originals
            BEGIN SELECT RAISE(ABORT, 'History is append only'); END
        """)
        connection.execute("INSERT INTO import_originals VALUES (?, ?, ?, ?)",
                           (batch_id, 2, record_id, '{"col_027":{"raw":"68.20"}}'))
        connection.execute(
            "INSERT INTO record_changes(record_id,hospital_no,field_code,field_name,old_value,new_value,source,batch_id) "
            "VALUES (?,'H001','col_027','体重','68.20','68.200','import',?)", (record_id, batch_id),
        )

    migrate(database, registry)
    migrate(database, registry)
    with closing(database.connect()) as connection:
        assert connection.execute(
            "SELECT name FROM sqlite_schema WHERE name IN ('import_originals', 'originals_by_record', "
            "'import_originals_no_delete')"
        ).fetchall() == []
        assert connection.execute("SELECT col_027 FROM records").fetchone()[0] == "68.200"
        assert tuple(connection.execute("""
            SELECT c.old_value, c.new_value, b.filename
            FROM record_changes c JOIN import_batches b ON b.id=c.batch_id
        """).fetchone()) == ("68.20", "68.200", "sample.xlsx")
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        with pytest.raises(sqlite3.IntegrityError, match="History is append only"):
            connection.execute("DELETE FROM record_changes")


@pytest.mark.parametrize("version", ["3.49.1", "3.53.1"])
def test_unapproved_version_cannot_create_database(tmp_path, monkeypatch, version):
    from clinical_data_app import database

    monkeypatch.setattr(database, "REQUIRED_SQLITE_VERSION", version)
    path = tmp_path / "wrong-version.sqlite3"
    with pytest.raises(RuntimeError, match="3.53.0"):
        Database(path).connect()
    assert not path.exists()
