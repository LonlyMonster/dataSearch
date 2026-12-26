import json
import logging
from datetime import UTC, datetime
from uuid import uuid4

logger = logging.getLogger("clinical_data_app")


def record_internal_error(error: Exception) -> str:
    diagnostic = uuid4().hex
    logger.error(json.dumps({
        "time": datetime.now(UTC).isoformat(),
        "level": "error",
        "event": "request_failed",
        "diagnosticId": diagnostic,
        "module": "api",
        "exceptionType": type(error).__name__,
    }))
    return diagnostic
