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
        if versions - {1, 2, 3}:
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
