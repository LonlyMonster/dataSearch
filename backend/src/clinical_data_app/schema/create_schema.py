import sqlite3

from clinical_data_app.database import verify_sqlite_version
from clinical_data_app.fields.columns import TEMPLATE_COLUMN_COUNT
from clinical_data_app.fields.registry import FieldRegistry

def create_schema(connection: sqlite3.Connection, registry: FieldRegistry) -> None:
    verify_sqlite_version(connection)
    if len(registry) != TEMPLATE_COLUMN_COUNT:
        raise ValueError("数据库需要完整的模板字段字典")
    fields = [
        f'"{code}" TEXT NOT NULL UNIQUE CHECK (length(trim("{code}")) > 0)'
        if code == "col_013"
        else f'"{code}" TEXT'
        for code, field in registry.items() if field.alias_of is None
    ]
    connection.execute(f"""
        CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY,
            {", ".join(fields)},
            cell_formats_json TEXT NOT NULL DEFAULT '{{}}',
            version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_source TEXT
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS import_batches (
            id INTEGER PRIMARY KEY,
            filename TEXT NOT NULL,
            file_hash TEXT,
            started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            total_rows INTEGER NOT NULL DEFAULT 0,
            created INTEGER NOT NULL DEFAULT 0,
            updated INTEGER NOT NULL DEFAULT 0,
            unchanged INTEGER NOT NULL DEFAULT 0,
            warnings INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL CHECK (status = 'committed')
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS record_changes (
            id INTEGER PRIMARY KEY,
            record_id INTEGER NOT NULL REFERENCES records(id),
            hospital_no TEXT NOT NULL,
            field_code TEXT NOT NULL,
            field_name TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            old_format TEXT,
            new_format TEXT,
            source TEXT NOT NULL CHECK (source IN ('manual', 'import')),
            batch_id INTEGER REFERENCES import_batches(id),
            changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS import_originals (
            batch_id INTEGER NOT NULL REFERENCES import_batches(id),
            row_number INTEGER NOT NULL CHECK (row_number >= 2),
            record_id INTEGER NOT NULL REFERENCES records(id),
            original_cells_json TEXT NOT NULL,
            PRIMARY KEY (batch_id, row_number)
        )
    """)
    for table in ("import_originals", "record_changes"):
        for action in ("UPDATE", "DELETE"):
            connection.execute(f"""
                CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()}
                BEFORE {action} ON {table}
                BEGIN
                    SELECT RAISE(ABORT, 'History is append only');
                END
            """)
    for column in ("col_002", "col_005", "col_016", "col_017", "updated_at"):
        connection.execute(f"CREATE INDEX IF NOT EXISTS records_{column} ON records ({column})")
    connection.execute("""
        CREATE INDEX IF NOT EXISTS changes_by_record ON record_changes (record_id, id DESC)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS originals_by_record ON import_originals (record_id, batch_id)
    """)
