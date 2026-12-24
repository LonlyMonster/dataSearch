from clinical_data_app.config import AppConfig


def test_default_config_binds_loopback_and_separates_data_dir(tmp_path, monkeypatch):
    directory = tmp_path.resolve() / "data"
    monkeypatch.setenv("CLINICAL_DATA_DIR", str(directory))
    monkeypatch.delenv("CLINICAL_DATA_PORT", raising=False)

    config = AppConfig.from_environment()

    assert config.host == "127.0.0.1"
    assert config.port == 8765
    assert config.data_dir == directory
    assert config.database_path == directory / "clinical-data.sqlite3"
    assert config.preflight_dir == directory / "preflight"
