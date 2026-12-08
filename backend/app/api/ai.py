import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import access, ai, privacy
from ..db import get_db
from .deps import admin_user, ai_call, check_book, current_user
from .schemas import AISettingsBody, AskBody, CloudAIBody, ReviewBody

log = logging.getLogger("finance")
router = APIRouter()

class PrivacyBody(BaseModel):
    mode: str | None = None
    amounts: bool | None = None
    words: str | None = None

@router.get("/api/ai/privacy")
def privacy_get(db: Session = Depends(get_db), _=Depends(current_user)):
    return {**privacy.settings(db), "last": ai.LAST_FILTER.get(access.owner() or 0)}

@router.put("/api/ai/privacy")
def privacy_put(body: PrivacyBody, db: Session = Depends(get_db), _=Depends(current_user)):
    return privacy.save(db, body.mode, body.amounts, body.words)

@router.get("/api/ai/privacy/preview")
def privacy_preview(db: Session = Depends(get_db), _=Depends(current_user)):
    return privacy.preview(db)

# Plaid (a second way to bring in bank data, next to SimpleFIN)

@router.get("/api/ai/settings")
def ai_settings(db: Session = Depends(get_db), _=Depends(current_user)):
    return ai.get_settings(db)

@router.put("/api/ai/settings")
def ai_save(body: AISettingsBody, db: Session = Depends(get_db), _=Depends(admin_user)):
    return ai.save_settings(db, body.url, body.model, body.enabled)

@router.post("/api/ai/models")
def ai_models(body: AISettingsBody, db: Session = Depends(get_db), _=Depends(admin_user)):
    url = body.url or ai.get_settings(db)["url"]
    return {"models": ai_call(lambda: ai.list_models(url))}

def ai_use(use: str | None) -> str | None:
    return use if use in ("local", "cloud") else None

@router.post("/api/ai/suggest")
def ai_suggest(book: str, use: str | None = None, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    return ai_call(lambda: ai.suggest_categories(db, book, use=ai_use(use)))

@router.get("/api/ai/deep-sort/count")
def ai_deep_sort_count(book: str, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    return {"uncategorized": ai.deep_sort_count(db, book, "uncategorized"),
            "unsure": ai.deep_sort_count(db, book, "unsure"), "per_round": ai.DEEP_MAX,
            "ready": ai.cloud_settings(db)["ready"], "model": ai.cloud_settings(db)["model"]}

@router.post("/api/ai/deep-sort")
def ai_deep_sort(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    book = str(body.get("book") or "")
    check_book(book)
    scope = "unsure" if body.get("scope") == "unsure" else "uncategorized"
    ids = [int(i) for i in body.get("ids") or []][:200] or None
    offset = max(int(body.get("offset") or 0), 0)
    return ai_call(lambda: ai.deep_sort(db, book, scope, ids, offset))

# bring in history from a CSV (bank export, Rocket Money, Mint, Monarch, Copilot…), skipping anything already here
@router.post("/api/ai/ask")
def ai_ask(body: AskBody, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(body.book)
    if not body.question.strip():
        raise HTTPException(400, "Ask a question")
    return {"answer": ai_call(lambda: ai.ask(db, body.book, body.question, use=ai_use(body.use)))}

@router.post("/api/ai/review")
def ai_review(body: ReviewBody, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(body.book)
    return {"text": ai_call(lambda: ai.month_review(db, body.book, body.year, body.month, use=ai_use(body.use)))}

# bigger hosted model (optional; local Ollama stays the default). Each person sets up their own key.
@router.get("/api/ai/cloud")
def ai_cloud(db: Session = Depends(get_db), _=Depends(current_user)):
    return ai.cloud_settings(db)

@router.put("/api/ai/cloud")
def ai_cloud_save(body: CloudAIBody, db: Session = Depends(get_db), _=Depends(current_user)):
    return ai_call(lambda: ai.save_cloud(db, body.provider, body.base_url, body.model, body.api_key, body.routes))

@router.post("/api/ai/cloud/models")
def ai_cloud_models(body: CloudAIBody, db: Session = Depends(get_db), _=Depends(current_user)):
    cfg = ai.cloud_settings(db)
    provider = body.provider or cfg["provider"]
    base = body.base_url if body.base_url is not None else cfg["base_url"]
    key = body.api_key or ai._key(db)
    if not key:
        raise HTTPException(400, "Enter your API key first")
    return {"models": ai_call(lambda: ai.list_cloud_models(provider, base, key))}

@router.post("/api/ai/cloud/test")
def ai_cloud_test(db: Session = Depends(get_db), _=Depends(current_user)):
    return ai_call(lambda: ai.test_cloud(db))

# household: upkeep reminders
