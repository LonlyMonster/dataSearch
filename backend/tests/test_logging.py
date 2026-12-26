from clinical_data_app.logging_config import record_internal_error


def test_technical_log_excludes_exception_message(caplog):
    sensitive = "测试姓名，测试标识号，测试手机号，Excel患者行"
    diagnostic = record_internal_error(ValueError(sensitive))
    assert diagnostic in caplog.text
    assert "ValueError" in caplog.text
    assert sensitive not in caplog.text
