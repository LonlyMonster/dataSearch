from clinical_data_app.database import Database
from clinical_data_app.fields.registry import FieldRegistry

from .create_schema import create_schema


def migrate(database: Database, registry: FieldRegistry) -> None:
    with database.transaction() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        versions = {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}
        if versions - {1, 2, 3, 4, 5, 6, 7, 8}:
            raise RuntimeError("数据库包含应用不支持的迁移版本")
        if 1 not in versions:
            create_schema(connection, registry)
            connection.execute("INSERT INTO schema_migrations (version) VALUES (1)")
        if 2 not in versions:
            for index, columns in (
                ("history_chronological", "changed_at DESC, id DESC"),
                ("history_record_chronological", "record_id, changed_at DESC, id DESC"),
                ("history_hospital_chronological", "hospital_no, changed_at DESC, id DESC"),
            ):
                connection.execute(f"CREATE INDEX IF NOT EXISTS {index} ON record_changes ({columns})")
            connection.execute("INSERT INTO schema_migrations (version) VALUES (2)")
        if 3 not in versions:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS saved_queries (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    conditions_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            connection.execute("INSERT INTO schema_migrations (version) VALUES (3)")
        if 4 not in versions:
            existing_columns = {row["name"] for row in connection.execute("PRAGMA table_info(records)")}
            for code, field in registry.items():
                if code not in existing_columns and field.alias_of is None:
                    connection.execute(f'ALTER TABLE records ADD COLUMN "{code}" TEXT')
            connection.execute("INSERT INTO schema_migrations (version) VALUES (4)")
        if 5 not in versions:
            connection.execute("ALTER TABLE saved_queries RENAME TO saved_queries_previous")
            connection.execute("""
                CREATE TABLE saved_queries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    conditions_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            connection.execute("""
                INSERT INTO saved_queries (id, name, conditions_json, created_at)
                SELECT id, name, conditions_json, created_at FROM saved_queries_previous
            """)
            connection.execute("DROP TABLE saved_queries_previous")
            connection.execute("INSERT INTO schema_migrations (version) VALUES (5)")
        if 6 not in versions:
            connection.execute("""
                CREATE TABLE admin_password (
                    username TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL
                )
            """)
            connection.execute("INSERT INTO schema_migrations (version) VALUES (6)")
        if 7 not in versions:
            connection.execute("""
                CREATE TABLE export_presets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    field_codes_json TEXT NOT NULL
                )
            """)
            connection.execute("INSERT INTO schema_migrations (version) VALUES (7)")
        if 8 not in versions:
            connection.execute("DROP TABLE IF EXISTS import_originals")
            connection.execute("INSERT INTO schema_migrations (version) VALUES (8)")
