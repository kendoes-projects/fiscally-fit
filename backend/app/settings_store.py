from sqlalchemy.orm import Session

from .access import owner
from .models import Setting

# Settings that belong to each person rather than to the whole app.
PER_USER = {"wrap_done_personal", "wrap_done_house", "simplefin_access_url", "last_sync_at", "last_sync_status", "last_sync_attempt_at", "ntfy_url",
            "ntfy_topic", "ntfy_token", "notify_enabled", "digest_hour", "large_charge", "receipt_min",
            "receipt_categories", "notify_large", "notify_receipts", "notify_digest", "notify_settle", "notify_sync",
            "last_digest", "notify_budget", "notify_wrap", "wrap_day", "wrap_hour", "loan_plan", "auto_plan", "house_share", "csv_cleanup_last", "full_review_last", "low_balance", "last_lowbal", "lowbal_checked", "notify_lowbal", "set_asides_seeded", "car", "budget_plan", "budget_moves", "wealth_prefs", "tax_contrib", "scenarios", "sts_horizon", "sts_hold", "anomaly_seen", "notify_anomaly", "anomaly_ok", "ai_privacy", "ai_privacy_amounts", "ai_privacy_words", "idle_minutes", "lock_minutes", "pin_hash", "new_device_alert",
            # each person's own bigger-model (API) setup: their key, their bill, their choices
            "cloud_provider", "cloud_base_url", "cloud_model", "cloud_api_key", "cloud_routes"}


def _key(key: str, uid: int | None = None) -> str:
    if key in PER_USER:
        uid = uid if uid is not None else owner()
        return f"u{uid}:{key}"
    return key


def get(db: Session, key: str, default: str | None = None, uid: int | None = None) -> str | None:
    row = db.get(Setting, _key(key, uid))
    return row.value if row and row.value is not None else default


def put(db: Session, key: str, value: str | None, uid: int | None = None) -> None:
    k = _key(key, uid)
    row = db.get(Setting, k)
    if row:
        row.value = value
    else:
        db.add(Setting(key=k, value=value))
