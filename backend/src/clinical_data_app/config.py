import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppConfig:
    host: str
    port: int
    data_dir: Path
    database_path: Path
    preflight_dir: Path

    @classmethod
    def from_environment(cls) -> "AppConfig":
        data_dir = Path(os.environ["CLINICAL_DATA_DIR"]).expanduser().resolve()
        return cls(
            host="127.0.0.1",
            port=int(os.environ.get("CLINICAL_DATA_PORT", "8765")),
            data_dir=data_dir,
            database_path=data_dir / "clinical-data.sqlite3",
            preflight_dir=data_dir / "preflight",
        )
