"""Africa's Talking SMS — synchronous, safe to call from FastAPI BackgroundTasks."""
import logging

import africastalking

from app.core.config import settings

logger = logging.getLogger(__name__)

_initialized = False


def _ensure_init() -> None:
    global _initialized
    if _initialized:
        return
    africastalking.initialize(settings.AT_USERNAME, settings.AT_API_KEY)
    _initialized = True


def send_sms(phone: str, message: str) -> dict:
    """Send one SMS. Returns the AT API response dict.

    Failures are logged, not raised — SMS is best-effort and must never
    roll back a financial transaction.
    """
    if not settings.AT_API_KEY:
        logger.warning("SMS skipped (no AT_API_KEY): %s -> %s", phone, message[:40])
        return {"Skipped": True}

    try:
        _ensure_init()
        sms = africastalking.SMS
        response = sms.send(message, [phone])
        logger.info("SMS sent to %s: %s", phone, response)
        return response
    except Exception as e:
        logger.error("SMS failed to %s: %s", phone, e)
        return {"Error": str(e)}
