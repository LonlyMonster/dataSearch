import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from clinical_data_app.database import Database
from clinical_data_app.fields.registry import load_registry
from clinical_data_app.schema.migrations import migrate


@pytest.fixture
def database(tmp_path):
    registry = load_registry(Path(__file__).parents[2] / "resources/field_definitions.json")
    database = Database(tmp_path / "clinical.sqlite3")
    migrate(database, registry)
    migrate(database, registry)
    return database


def test_schema_contains_502_business_columns_and_unique_hospital_number(database):
    with closing(database.connect()) as connection:
        columns = {row["name"]: row["type"] for row in connection.execute(
            "PRAGMA table_info(records)"
        )}
        assert all(columns[f"col_{index:03d}"] == "TEXT" for index in range(1, 503))
        connection.execute("INSERT INTO records (col_013, col_027) VALUES ('H001', '68.200')")
        assert connection.execute("SELECT col_027 FROM records").fetchone()[0] == "68.200"
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO records (col_013) VALUES ('H001')")


def test_transaction_rolls_back_all_tables(database):
    with pytest.raises(RuntimeError, match="injected failure"), database.transaction() as conn:
        conn.execute("INSERT INTO records (col_013) VALUES ('H001')")
        conn.execute("INSERT INTO import_batches (filename, status) VALUES ('sample.xlsx', 'committed')")
        raise RuntimeError("injected failure")
    with closing(database.connect()) as connection:
        assert connection.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 0


def test_original_values_cannot_be_overwritten_or_deleted(database):
    with database.transaction() as connection:
        record_id = connection.execute(
            "INSERT INTO records (col_013, col_027) VALUES ('H001', '68.200')"
        ).lastrowid
        batch_id = connection.execute(
            "INSERT INTO import_batches (filename, status) VALUES ('sample.xlsx', 'committed')"
        ).lastrowid
        original = '{"col_027":{"raw":"68.200"}}'
        params = (batch_id, 2, record_id, original)
        connection.execute("INSERT INTO import_originals VALUES (?, ?, ?, ?)", params)
        connection.execute("UPDATE records SET col_027 = '68.20' WHERE id = ?", (record_id,))

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE import_originals SET original_cells_json = '{}'")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM import_originals")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT OR REPLACE INTO import_originals VALUES (?, ?, ?, ?)",
                (batch_id, 2, record_id, "{}"),
            )
        assert connection.execute("SELECT original_cells_json FROM import_originals").fetchone()[
            0
        ] == original


@pytest.mark.parametrize("version", ["3.49.1", "3.53.1"])
def test_unapproved_version_cannot_create_database(tmp_path, monkeypatch, version):
    from clinical_data_app import database

    monkeypatch.setattr(database, "REQUIRED_SQLITE_VERSION", version)
    path = tmp_path / "wrong-version.sqlite3"
    with pytest.raises(RuntimeError, match="3.53.0"):
        Database(path).connect()
    assert not path.exists()
