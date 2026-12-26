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
        if versions - {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11}:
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

        if 9 not in versions:
            connection.execute("""
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL,
                    password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','user')),
                    enabled INTEGER NOT NULL DEFAULT 1, must_change INTEGER NOT NULL DEFAULT 1,
                    deleted INTEGER NOT NULL DEFAULT 0, generation INTEGER NOT NULL DEFAULT 1
                )
            """)
            connection.execute("CREATE UNIQUE INDEX active_username ON users(username) WHERE deleted=0")
            connection.execute("ALTER TABLE saved_queries RENAME TO legacy_queries")
            connection.execute("""
                CREATE TABLE saved_queries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL,
                    scope TEXT NOT NULL, name TEXT NOT NULL, conditions_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(owner_id,scope,name)
                )
            """)
            connection.execute("INSERT INTO saved_queries SELECT id,1,'records',name,conditions_json,"
                               "created_at FROM legacy_queries")
            connection.execute("DROP TABLE legacy_queries")
            connection.execute("ALTER TABLE records ADD COLUMN creator TEXT")
            connection.execute("ALTER TABLE record_changes ADD COLUMN actor TEXT")
            connection.execute("ALTER TABLE import_batches ADD COLUMN actor TEXT")
            columns = ", ".join(f'"{code}" TEXT' for code, f in registry.items()
                                if not f.alias_of and code != "col_013")
            connection.execute(f"""
                CREATE TABLE drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL REFERENCES users(id),
                    editor TEXT NOT NULL, updated TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
                    revisions TEXT NOT NULL DEFAULT '{{}}', errors TEXT NOT NULL DEFAULT '{{}}',
                    invalid_values TEXT NOT NULL DEFAULT '{{}}', filled INTEGER NOT NULL, invalid INTEGER NOT NULL DEFAULT 0,
                    col_013 TEXT NOT NULL UNIQUE, {columns}
                )
            """)
            connection.execute("CREATE INDEX drafts_owner ON drafts(owner_id, updated DESC)")
            connection.execute("""
                CREATE TABLE draft_deletions (
                    draft_id INTEGER PRIMARY KEY, hospital_no TEXT NOT NULL, owner_id INTEGER NOT NULL,
                    actor TEXT NOT NULL, deleted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            connection.execute("INSERT INTO schema_migrations (version) VALUES (9)")
        if 10 not in versions:
            # Global presets have no reliable owner. Keep them outside personal settings.
            connection.execute("ALTER TABLE export_presets RENAME TO legacy_export_presets")
            connection.execute("""
                CREATE TABLE export_presets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id INTEGER NOT NULL REFERENCES users(id),
                    name TEXT NOT NULL,
                    field_codes_json TEXT NOT NULL,
                    UNIQUE(owner_id, name)
                )
            """)
            connection.execute("INSERT INTO schema_migrations (version) VALUES (10)")
        if 11 not in versions:
            for table in ("record_changes", "import_batches"):
                connection.execute(
                    f"ALTER TABLE {table} ADD COLUMN actor_id INTEGER REFERENCES users(id)"
                )
            # Snapshot only unambiguous names, including deleted accounts. History is append-only.
            connection.execute("""
                CREATE TABLE legacy_actors (
                    username TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id)
                )
            """)
            connection.execute("""
                INSERT INTO legacy_actors(username, user_id)
                SELECT username, MIN(id) FROM users GROUP BY username HAVING COUNT(*) = 1
            """)
            connection.execute("INSERT INTO schema_migrations (version) VALUES (11)")
