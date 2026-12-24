import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

REQUIRED_SQLITE_VERSION = "3.53.0"


def verify_sqlite_version(connection: sqlite3.Connection) -> None:
    actual = connection.execute("SELECT sqlite_version()").fetchone()[0]
    if actual != REQUIRED_SQLITE_VERSION:
        raise RuntimeError(f"需要 SQLite {REQUIRED_SQLITE_VERSION}，实际加载 {actual}")


class Database:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        with closing(sqlite3.connect(":memory:")) as probe:
            verify_sqlite_version(probe)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("PRAGMA recursive_triggers = ON")
        except BaseException:
            connection.close()
            raise
        return connection

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(self.connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
