"""Optional helpers that use a language model: your local Ollama by default, or a bigger hosted model
(Claude, OpenAI or any OpenAI-compatible API) for the features you choose.

The model never calculates money and never changes data on its own:
- category suggestions are shown for the user to accept;
- questions and monthly summaries are answered from numbers this app has already worked out.
"""
import json
import time
from datetime import date

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, settings_store
from .access import account_clause, category_clause
from .house import month_summary, people
from .models import Account, Category, Transaction
from .stats import add_months, summarize

TIMEOUT = httpx.Timeout(180.0, connect=10.0)


class AIError(Exception):
    pass


FEATURES = {"categorize": "Sorting transactions into categories", "ask": "Answering your questions",
            "review": "Month-in-review summaries", "receipts": "Reading receipt photos"}
PROVIDERS = {"anthropic": ("Claude (Anthropic)", "https://api.anthropic.com"),
             "openai": ("OpenAI", "https://api.openai.com/v1"),
             "compatible": ("Other OpenAI-compatible API", "")}


def get_settings(db: Session) -> dict:
    local = {
        "url": settings_store.get(db, "ollama_url", config.OLLAMA_URL),
        "model": settings_store.get(db, "ollama_model", config.OLLAMA_MODEL),
        "enabled": settings_store.get(db, "ollama_enabled", "false") == "true",
    }
    cloud = cloud_settings(db)
    vision = bool(settings_store.get(db, "ollama_vision_model", ""))
    ready = {}
    for f in FEATURES:
        if cloud["routes"].get(f) == "cloud":
            ready[f] = cloud["ready"]
        else:
            ready[f] = local["enabled"] and (vision if f == "receipts" else bool(local["model"]))
    return {**local, "cloud": {k: cloud[k] for k in ("provider", "model", "ready", "routes")}, "ready": ready,
            "available": local["enabled"] or cloud["ready"]}


# ---------- hosted models (optional) ----------

def _key(db: Session) -> str:
    from .security import decrypt
    raw = settings_store.get(db, "cloud_api_key", "") or ""
    return (decrypt(raw) or "") if raw else ""


CLOUD_KEYS = ("cloud_provider", "cloud_base_url", "cloud_model", "cloud_api_key", "cloud_routes")


def _move_shared_setup(db: Session) -> None:
    """The bigger-model setup used to be shared and admin-only; it now belongs to each person.
    Hand an old shared setup to the first admin (who set it up) once."""
    from .models import Setting, User
    old = [db.get(Setting, k) for k in CLOUD_KEYS]
    if not any(r is not None and r.value for r in old):
        return
    admin = db.scalar(select(User).where(User.is_admin.is_(True)).order_by(User.id))
    if admin is not None:
        for k, r in zip(CLOUD_KEYS, old):
            if r is not None and r.value and not settings_store.get(db, k, uid=admin.id):
                settings_store.put(db, k, r.value, uid=admin.id)
    for r in old:
        if r is not None:
            db.delete(r)
    db.commit()


def cloud_settings(db: Session) -> dict:
    _move_shared_setup(db)
    provider = settings_store.get(db, "cloud_provider", "") or ""
    base = settings_store.get(db, "cloud_base_url", "") or ""
    model = settings_store.get(db, "cloud_model", "") or ""
    key = _key(db)
    try:
        routes = json.loads(settings_store.get(db, "cloud_routes", "") or "{}")
    except ValueError:
        routes = {}
    routes = {f: ("cloud" if routes.get(f) == "cloud" else "local") for f in FEATURES}
    ready = bool(provider in PROVIDERS and model and key and (provider != "compatible" or base))
    raw = settings_store.get(db, "cloud_api_key", "") or ""
    key_error = ("Your saved API key can't be unlocked. This happens when the container's APP_SECRET changes, "
                 "for example after recreating it with different settings. Paste the key again, and keep APP_SECRET "
                 "the same in the finance-app container settings.") if raw and not key else ""
    return {"provider": provider, "base_url": base, "model": model, "key_set": bool(key), "key_error": key_error,
            "key_hint": ("…" + key[-4:]) if len(key) > 8 else ("set" if key else ""),
            "routes": routes, "ready": ready, "features": FEATURES,
            "providers": {k: {"name": v[0], "base_url": v[1]} for k, v in PROVIDERS.items()}}


def save_cloud(db: Session, provider: str | None = None, base_url: str | None = None, model: str | None = None,
               api_key: str | None = None, routes: dict | None = None) -> dict:
    from .security import encrypt
    if provider is not None:
        if provider and provider not in PROVIDERS:
            raise AIError("Unknown provider")
        settings_store.put(db, "cloud_provider", provider)
    if base_url is not None:
        settings_store.put(db, "cloud_base_url", base_url.strip().rstrip("/"))
    if model is not None:
        settings_store.put(db, "cloud_model", model.strip())
    if api_key is not None:  # "" clears it; leave out to keep the saved key
        settings_store.put(db, "cloud_api_key", encrypt(api_key.strip()) if api_key.strip() else "")
    if routes is not None:
        settings_store.put(db, "cloud_routes", json.dumps({f: ("cloud" if routes.get(f) == "cloud" else "local")
                                                           for f in FEATURES}))
    db.commit()
    return cloud_settings(db)


def route(db: Session, feature: str | None) -> str:
    if not feature:
        return "local"
    return cloud_settings(db)["routes"].get(feature, "local")


def _base(provider: str, base_url: str) -> str:
    return (base_url or PROVIDERS[provider][1]).rstrip("/")


def _http_error(exc: httpx.HTTPError, who: str) -> AIError:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        try:
            detail = exc.response.json()
            detail = (detail.get("error") or {}).get("message") if isinstance(detail.get("error"), dict) else detail.get("error") or detail
        except ValueError:
            detail = exc.response.text[:200]
        hint = {401: "The API key was rejected.", 403: "This key isn't allowed to use that model.",
                404: "That model name wasn't found.", 429: "Rate limit or credit limit reached."}.get(code, "")
        return AIError(f"{who} answered {code}. {hint} {str(detail)[:200]}".strip())
    return AIError(f"Couldn't reach {who}: {exc}")


def list_cloud_models(provider: str, base_url: str, api_key: str, client: httpx.Client | None = None) -> list[str]:
    if provider not in PROVIDERS:
        raise AIError("Pick a provider first")
    client = client or httpx.Client(timeout=httpx.Timeout(15.0))
    base = _base(provider, base_url)
    try:
        if provider == "anthropic":
            resp = client.get(base + "/v1/models", params={"limit": 100},
                              headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"})
        else:
            resp = client.get(base + "/models", headers={"Authorization": f"Bearer {api_key}"})
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise _http_error(exc, PROVIDERS[provider][0]) from exc
    return sorted({m.get("id") for m in resp.json().get("data", []) if m.get("id")})


_NO_FORCED_TOOL: set[str] = set()  # models that refused tool_choice "tool" (checked once per server start)
_ANSWER_VIA_TOOL = "Always give your final answer by calling the `answer` tool exactly once. Don't reply with plain text."


def _json_in(text: str) -> str | None:
    """Pull a JSON object out of a text reply (with or without ```json fences)."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[-1]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.dumps(json.loads(text[start:end + 1]))
    except ValueError:
        return None


LAST_FILTER: dict[int, dict] = {}  # per person: what the privacy filter swapped on their last AI request


def _filtered(db: Session, cloud: bool, send, system: str, user: str, schema: dict | None) -> str:
    """Run `send(system, user)` through the privacy filter (if it's on for this kind of model) and translate the answer back."""
    from datetime import datetime as _dt

    from . import privacy
    from .access import owner
    mask = privacy.for_request(db, cloud)
    if mask is None:
        return send(system, user)
    out = send(mask.hide(system), mask.hide(user))
    LAST_FILTER[owner() or 0] = {**mask.summary(), "at": _dt.now().isoformat(timespec="seconds"), "model": "hosted" if cloud else "local"}
    return mask.show_json(out) if schema else mask.show(out)


def cloud_chat(db: Session, system: str, user: str, schema: dict | None = None, images: list[tuple[str, str]] | None = None,
               client: httpx.Client | None = None, timeout: float | None = None) -> str:
    return _filtered(db, True, lambda s, u: _cloud_chat(db, s, u, schema, images, client, timeout), system, user, schema)


def _cloud_chat(db: Session, system: str, user: str, schema: dict | None = None, images: list[tuple[str, str]] | None = None,
                client: httpx.Client | None = None, timeout: float | None = None) -> str:
    """One request to the hosted model. `images` are (media type, base64) pairs. Returns text (JSON text with a schema)."""
    cfg = cloud_settings(db)
    if not cfg["ready"]:
        raise AIError("The bigger model isn't set up. Add a provider, API key and model in Settings → AI.")
    provider, model, key = cfg["provider"], cfg["model"], _key(db)
    base = _base(provider, cfg["base_url"])
    client = client or httpx.Client(timeout=httpx.Timeout(timeout or 180.0, connect=10.0))
    who = PROVIDERS[provider][0]
    try:
        if provider == "anthropic":
            content: list[dict] = [{"type": "image", "source": {"type": "base64", "media_type": mt, "data": b64}}
                                   for mt, b64 in images or []]
            content.append({"type": "text", "text": user})
            body: dict = {"model": model, "max_tokens": 4096, "messages": [{"role": "user", "content": content}]}
            if system:
                body["system"] = system
            headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
            if schema:
                body["tools"] = [{"name": "answer", "description": "Give the answer in this exact shape.", "input_schema": schema}]
                forced = model not in _NO_FORCED_TOOL
                body["tool_choice"] = {"type": "tool", "name": "answer"} if forced else {"type": "auto"}
                if not forced:
                    body["system"] = (system + "\n\n" if system else "") + _ANSWER_VIA_TOOL
            resp = client.post(base + "/v1/messages", json=body, headers=headers)
            if schema and resp.status_code == 400 and "tool_choice" in resp.text:
                # Some models won't be forced to use a tool: ask nicely instead, and remember for this model.
                _NO_FORCED_TOOL.add(model)
                body["tool_choice"] = {"type": "auto"}
                body["system"] = (system + "\n\n" if system else "") + _ANSWER_VIA_TOOL
                resp = client.post(base + "/v1/messages", json=body, headers=headers)
            resp.raise_for_status()
            blocks = resp.json().get("content", [])
            if schema:
                for b in blocks:
                    if b.get("type") == "tool_use":
                        return json.dumps(b.get("input") or {})
                found = _json_in("".join(b.get("text", "") for b in blocks if b.get("type") == "text"))
                if found is not None:
                    return found
                raise AIError("The model didn't return the expected format. Try again or pick another model.")
            return "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()

        parts: list[dict] = [{"type": "image_url", "image_url": {"url": f"data:{mt};base64,{b64}"}} for mt, b64 in images or []]
        msgs = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": (parts + [{"type": "text", "text": user}]) if parts else user}]
        body = {"model": model, "messages": msgs}
        headers = {"Authorization": f"Bearer {key}"}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        resp = client.post(base + "/chat/completions", json=body, headers=headers)
        if schema and resp.status_code == 400:  # some compatible APIs don't take json_schema: ask for plain JSON
            body["response_format"] = {"type": "json_object"}
            msgs[-1]["content"] = (user if not parts else parts + [{"type": "text", "text": user}])
            hint = "\n\nReply with only a JSON object matching this JSON schema:\n" + json.dumps(schema)
            if isinstance(msgs[-1]["content"], str):
                msgs[-1]["content"] += hint
            else:
                msgs[-1]["content"][-1]["text"] += hint
            resp = client.post(base + "/chat/completions", json=body, headers=headers)
        resp.raise_for_status()
        return (resp.json()["choices"][0]["message"].get("content") or "").strip()
    except httpx.HTTPError as exc:
        raise _http_error(exc, who) from exc
    except (KeyError, IndexError, ValueError) as exc:
        raise AIError(f"{who} sent an answer this app couldn't read.") from exc


def test_cloud(db: Session) -> dict:
    t0 = time.monotonic()
    text = _cloud_chat(db, "", "Reply with just the word OK.", timeout=60)
    return {"ok": True, "reply": text[:80], "seconds": round(time.monotonic() - t0, 1), "model": cloud_settings(db)["model"]}


def save_settings(db: Session, url: str | None, model: str | None, enabled: bool | None) -> dict:
    if url is not None:
        settings_store.put(db, "ollama_url", url.strip().rstrip("/"))
    if model is not None:
        settings_store.put(db, "ollama_model", model.strip())
    if enabled is not None:
        settings_store.put(db, "ollama_enabled", "true" if enabled else "false")
    db.commit()
    return get_settings(db)


def list_models(url: str, client: httpx.Client | None = None) -> list[str]:
    client = client or httpx.Client(timeout=httpx.Timeout(10.0))
    try:
        resp = client.get(url.rstrip("/") + "/api/tags")
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise AIError(f"Couldn't reach Ollama at {url}: {exc}") from exc
    return sorted(m["name"] for m in resp.json().get("models", []))


def chat(db: Session, system: str, user: str, schema: dict | None = None, client: httpx.Client | None = None,
         timeout: float | None = None, feature: str | None = None, use: str | None = None) -> str:
    """Send to the model chosen for this feature: local Ollama unless the feature (or this one request,
    via `use`) is set to the bigger hosted model."""
    if (use or route(db, feature)) == "cloud":
        return cloud_chat(db, system, user, schema, client=None, timeout=timeout)
    return _filtered(db, False, lambda s, u: _local_chat(db, s, u, schema, client, timeout), system, user, schema)


def _local_chat(db: Session, system: str, user: str, schema: dict | None = None, client: httpx.Client | None = None,
                timeout: float | None = None) -> str:
    cfg = get_settings(db)
    if not cfg["enabled"] or not cfg["model"]:
        raise AIError("Local AI is off. Turn it on and pick a model in Settings.")
    body = {"model": cfg["model"], "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": 0.1, "num_ctx": 8192}}
    if schema:
        body["format"] = schema
    client = client or httpx.Client(timeout=timeout or TIMEOUT)
    last = ""
    # a 500 from Ollama is usually memory: try once more with a smaller context window before giving up
    for ctx in (8192, 4096):
        body["options"]["num_ctx"] = ctx
        try:
            resp = client.post(cfg["url"] + "/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise AIError(f"Ollama at {cfg['url']} took too long to answer. The model may still be loading - "
                          "try again in a minute, or pick a smaller model in Settings → AI.") from exc
        except httpx.HTTPError as exc:
            raise AIError(f"Couldn't reach Ollama at {cfg['url']}: {exc}. Is the Ollama container running?") from exc
        if resp.status_code < 400:
            return resp.json().get("message", {}).get("content", "").strip()
        try:
            last = str(resp.json().get("error") or resp.text)[:300]
        except ValueError:
            last = resp.text[:300]
        low = last.lower()
        if resp.status_code == 404 or "not found" in low or "pull" in low:
            raise AIError(f"Ollama doesn't have the model \"{cfg['model']}\". Pick one it has in Settings → AI, "
                          f"or download it on the server: docker exec -it ollama ollama pull {cfg['model']}")
        if not any(w in low for w in ("memory", "oom", "cuda", "resources", "killed", "terminated", "llama runner")):
            break
    hint = ""
    low = last.lower()
    if any(w in low for w in ("memory", "oom", "cuda", "resources", "killed", "terminated", "llama runner")):
        hint = (" It ran out of memory: pick a smaller model in Settings → AI (for example a 3B-4B one), "
                "or stop other things using the GPU/RAM.")
    raise AIError(f"Ollama ({cfg['model']}) returned an error: {last or resp.status_code}.{hint}")


# ---------- category suggestions ----------

def suggest_categories(db: Session, book: str, limit: int = 25, client=None, use: str | None = None) -> list[dict]:
    txs = list(db.scalars(select(Transaction).join(Account).where(
        account_clause(Account, book), Transaction.category_id.is_(None), Transaction.duplicate_of.is_(None))
        .order_by(Transaction.posted.desc()).limit(limit)))
    return classify_transactions(db, book, txs, client, use=use)


def classify_transactions(db: Session, book: str, txs: list, client=None, timeout: float | None = None,
                          use: str | None = None) -> list[dict]:
    """Ask the local model to sort these transactions; returns [{transaction_id, category_id, category, confidence}]."""
    if not txs:
        return []
    cats = list(db.scalars(select(Category).where(category_clause(Category, book))))
    names = {c.name: c for c in cats}
    examples, seen = [], set()
    for t in db.scalars(select(Transaction).join(Account).where(
            account_clause(Account, book), Transaction.category_id.is_not(None)).order_by(Transaction.posted.desc()).limit(400)):
        key = (t.payee or t.description).lower()
        if key not in seen and t.category:
            seen.add(key)
            examples.append(f"- {t.payee or t.description} ({'in' if t.amount > 0 else 'out'}) -> {t.category.name}")
        if len(examples) >= 40:
            break
    cat_lines = "\n".join(f"- {c.name} ({c.kind})" for c in cats)
    tx_lines = "\n".join(f'{t.id}: "{t.description}" amount {"-" if t.amount < 0 else ""}${abs(t.amount):,.2f} on {t.posted}' for t in txs)
    schema = {"type": "object", "properties": {"suggestions": {"type": "array", "items": {
        "type": "object", "properties": {"id": {"type": "integer"},
                                         "category": {"type": "string", "enum": list(names) + ["Unsure"]},
                                         "confidence": {"type": "number"}},
        "required": ["id", "category", "confidence"]}}}, "required": ["suggestions"]}
    system = ("You sort bank transactions into a fixed list of categories for a personal finance app. "
              "Use only category names from the list. Negative amounts are money out, positive are money in. "
              "Give a confidence from 0 to 1. If you can't tell, answer Unsure.")
    user = (f"Categories:\n{cat_lines}\n\nHow this person has sorted similar things before:\n"
            f"{chr(10).join(examples) or '(none yet)'}\n\nSort these transactions (id: description):\n{tx_lines}")
    raw = chat(db, system, user, schema, client, timeout, feature="categorize", use=use)
    try:
        items = json.loads(raw).get("suggestions", [])
    except (json.JSONDecodeError, AttributeError) as exc:
        raise AIError("The model's answer couldn't be read. Try again or pick a different model.") from exc
    valid_ids = {t.id for t in txs}
    out = []
    for it in items:
        c = names.get(it.get("category"))
        if c and it.get("id") in valid_ids:
            try:
                conf = max(0.0, min(1.0, float(it.get("confidence", 0.5))))
            except (TypeError, ValueError):
                conf = 0.5
            out.append({"transaction_id": it["id"], "category_id": c.id, "category": c.name, "confidence": round(conf, 2)})
    return out


DEEP_BATCH = 40
DEEP_MAX = 160          # per request; the page asks for the next round until everything is sorted


def _norm_payee(t) -> str:
    import re
    raw = (t.payee or t.description or "").lower()
    raw = re.sub(r"[#*]\s*\d+|\d{3,}|\b(pos|debit|purchase|ach|card|pmt|payment)\b", " ", raw)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z& ]", " ", raw)).strip()[:40] or raw[:40]


def _trusted(t) -> bool:
    """Categories a person chose or confirmed (older ones, from before the app noted the source, count too)."""
    return bool(t.category_manual or t.cat_source in (None, "manual", "rule", "history", "import") or (t.cat_source == "ai" and t.reviewed))


def _deep_sort_query(book: str, scope: str):
    """What the bigger model should look at: transactions with no category, and (scope="unsure") also the
    ones the quick sort guessed without much confidence that nobody has checked yet."""
    q = select(Transaction).join(Account).where(account_clause(Account, book), Transaction.duplicate_of.is_(None))
    if scope == "unsure":
        q = q.where((Transaction.category_id.is_(None)) |
                    ((Transaction.cat_source == "ai") & (Transaction.reviewed.is_not(True)) &
                     ((Transaction.cat_confidence.is_(None)) | (Transaction.cat_confidence < 0.8))))
    else:
        q = q.where(Transaction.category_id.is_(None))
    return q


def deep_sort_targets(db: Session, book: str, scope: str = "uncategorized", offset: int = 0) -> list:
    """One round of what the bigger model should look at, newest first (`offset` = rounds already looked at)."""
    q = _deep_sort_query(book, scope).order_by(Transaction.posted.desc(), Transaction.id.desc())
    return list(db.scalars(q.offset(max(offset, 0)).limit(DEEP_MAX)))


def deep_sort_count(db: Session, book: str, scope: str = "uncategorized") -> int:
    from sqlalchemy import func
    return db.scalar(select(func.count()).select_from(_deep_sort_query(book, scope).subquery())) or 0


def deep_sort(db: Session, book: str, scope: str = "uncategorized", ids: list[int] | None = None,
              offset: int = 0) -> dict:
    """Have the bigger hosted model sort transactions using everything you've taught the app: how you've sorted
    each place before, typical amounts, which account, and how you use each category. Returns suggestions only."""
    import statistics
    from collections import Counter, defaultdict
    from difflib import SequenceMatcher

    if not cloud_settings(db)["ready"]:
        raise AIError("Set up a bigger model in Settings → AI first.")
    targets = deep_sort_targets(db, book, scope, offset) if not ids else list(db.scalars(
        select(Transaction).join(Account).where(account_clause(Account, book), Transaction.id.in_(ids))))
    if not targets:
        return {"suggestions": [], "looked_at": 0, "model": cloud_settings(db)["model"]}
    cats = list(db.scalars(select(Category).where(category_clause(Category, book))))
    by_name = {c.name: c for c in cats}
    target_ids = {t.id for t in targets}

    # Your trusted history: what you (or rules / your reviews) decided, never unchecked AI guesses
    hist = [t for t in db.scalars(select(Transaction).join(Account).where(
        account_clause(Account, book), Transaction.category_id.is_not(None), Transaction.duplicate_of.is_(None))
        .order_by(Transaction.posted.desc()).limit(4000)) if t.id not in target_ids and _trusted(t) and t.category]
    per_payee: dict[str, list] = defaultdict(list)
    per_cat: dict[int, list] = defaultdict(list)
    for t in hist:
        per_payee[_norm_payee(t)].append(t)
        per_cat[t.category_id].append(float(t.amount))

    def money_s(x: float) -> str:
        return f"{'+' if x > 0 else '-'}${abs(x):,.2f}"

    cat_lines = []
    for c in sorted(cats, key=lambda c: -len(per_cat.get(c.id, []))):
        amts = per_cat.get(c.id, [])
        use = f"used {len(amts)}x, typical {money_s(statistics.median(amts))}" if amts else "not used yet"
        cat_lines.append(f"- {c.name} [{c.kind}{', ' + c.group_name if c.group_name else ''}] ({use})")

    payee_rows = sorted(per_payee.items(), key=lambda kv: -len(kv[1]))[:220]
    payee_lines = []
    for key, ts in payee_rows:
        counts = Counter(t.category.name for t in ts)
        dist = ", ".join(f"{n} x{k}" for n, k in counts.most_common(3))
        payee_lines.append(f"- {key} | {len(ts)} times | {dist} | typical {money_s(statistics.median(float(t.amount) for t in ts))}")

    def near(t) -> list[str]:
        key = _norm_payee(t)
        scored = []
        for k, ts in per_payee.items():
            sc = 1.0 if k == key else SequenceMatcher(None, k, key).ratio()
            if sc >= 0.55:
                scored.append((sc, k, ts))
        scored.sort(key=lambda x: -x[0])
        out = []
        for _sc, _k, ts in scored[:4]:
            ex = ts[0]
            out.append(f"{ex.payee or ex.description} {money_s(float(ex.amount))} on {ex.posted:%b %d} ({ex.account.label}) -> {ex.category.name}")
        return out

    names = list(by_name) + ["Unsure"]
    schema = {"type": "object", "properties": {"suggestions": {"type": "array", "items": {
        "type": "object", "properties": {
            "id": {"type": "integer"}, "category": {"type": "string", "enum": names},
            "confidence": {"type": "number"}, "reason": {"type": "string", "description": "a few words, e.g. 'always Dining at Chipotle'"}},
        "required": ["id", "category", "confidence", "reason"]}}}, "required": ["suggestions"]}
    system = ("You categorize bank transactions for one person's finance app. Learn how THIS person sorts things from "
              "their history and follow their habits even when another category might seem more natural. Use only the "
              "given category names. Money out is negative, money in is positive; never put money in into a spending "
              "category or money out into an income category unless their history does it. Consider the store, the "
              "amount (the same store can mean different things at different amounts), the account and the date. "
              "Confidence is 0-1; below 0.5 answer Unsure. Give a short reason a person can check.")
    context = (f"CATEGORIES (how they use them):\n{chr(10).join(cat_lines)}\n\n"
               f"THEIR HISTORY BY PLACE (place | times | categories | typical amount):\n{chr(10).join(payee_lines) or '(no history yet)'}")
    suggestions = []
    for i in range(0, len(targets), DEEP_BATCH):
        batch = targets[i:i + DEEP_BATCH]
        blocks = []
        for t in batch:
            similar = near(t)
            blocks.append(f"[{t.id}] {t.payee or ''} | raw: \"{t.description}\" | {money_s(float(t.amount))} | "
                          f"{t.posted:%a %b %d %Y} | account: {t.account.label} ({t.account.type})"
                          + (f" | now in: {t.category.name} (unchecked guess)" if t.category else "")
                          + ("\n   similar before: " + "; ".join(similar) if similar else ""))
        raw = cloud_chat(db, system, context + "\n\nSORT THESE:\n" + "\n".join(blocks), schema, timeout=240)
        try:
            items = json.loads(raw).get("suggestions", [])
        except (ValueError, AttributeError) as exc:
            raise AIError("The model's answer couldn't be read. Try again.") from exc
        by_id = {t.id: t for t in batch}
        for it in items:
            t = by_id.get(it.get("id"))
            c = by_name.get(it.get("category"))
            if not t or not c or c.id == t.category_id:
                continue
            try:
                conf = max(0.0, min(1.0, float(it.get("confidence", 0.5))))
            except (TypeError, ValueError):
                conf = 0.5
            suggestions.append({"transaction_id": t.id, "payee": t.payee or t.description, "description": t.description,
                                "amount": float(t.amount), "posted": t.posted.isoformat(), "account": t.account.label,
                                "current": t.category.name if t.category else None,
                                "category_id": c.id, "category": c.name, "color": c.color,
                                "confidence": round(conf, 2), "reason": str(it.get("reason") or "")[:140]})
    suggestions.sort(key=lambda x: -x["confidence"])
    return {"suggestions": suggestions, "looked_at": len(targets), "model": cloud_settings(db)["model"],
            "history_used": len(hist)}


# ---------- facts the model reads (all numbers computed here) ----------

def _month_lines(db: Session, book: str, months: int = 24) -> list[str]:
    today = date.today().replace(day=1)
    lines = []
    for i in range(months - 1, -1, -1):
        start = add_months(today, -i)
        s = summarize(db, book, start, add_months(start, 1))
        if not s["transaction_count"]:
            continue
        cats = "; ".join(f"{c['name']} ${c['amount']:,.2f}" for c in s["by_category"])
        lines.append(f"{start:%B %Y}: spent ${s['spending']:,.2f}" +
                     (f", income ${s['income']:,.2f}" if book == "personal" else "") +
                     (" (so far)" if i == 0 else "") + f". By category: {cats or 'none'}")
    return lines


def _year_lines(db: Session, book: str) -> list[str]:
    y = date.today().year
    lines = []
    for year in (y - 1, y):
        s = summarize(db, book, date(year, 1, 1), date(year + 1, 1, 1))
        if s["transaction_count"]:
            cats = "; ".join(f"{c['name']} ${c['amount']:,.2f}" for c in s["by_category"])
            lines.append(f"{year} total{' so far' if year == y else ''}: spent ${s['spending']:,.2f}. "
                         f"By category: {cats}")
    return lines


def _house_lines(db: Session, months: int = 12) -> list[str]:
    p = people()
    today = date.today().replace(day=1)
    lines = []
    for i in range(months - 1, -1, -1):
        d = add_months(today, -i)
        m = month_summary(db, d.year, d.month)
        if m["total"]:
            lines.append(f"{d:%B %Y}: {p['a']}'s share ${m['share']['a']:,.2f}, {p['b']}'s share ${m['share']['b']:,.2f}, "
                         f"{p['a']} put in ${m['contributed']['a']:,.2f}, {p['b']} put in ${m['contributed']['b']:,.2f}")
    return lines


def ask(db: Session, book: str, question: str, client=None, use: str | None = None) -> str:
    p = people()
    facts = ["MONTHLY TOTALS", *_month_lines(db, book), "", "YEARLY TOTALS", *_year_lines(db, book)]
    if book == "house":
        facts += ["", f"SHARED BILLS SPLIT BETWEEN {p['a'].upper()} AND {p['b'].upper()}", *_house_lines(db)]
    system = (f"You answer questions about the user's own {'household (shared apartment)' if book == 'house' else 'personal'} "
              "finances. Use ONLY the facts provided. Quote dollar amounts exactly as written in the facts; "
              "do not add up or estimate numbers that aren't listed. If the facts don't contain the answer, say what "
              "is missing. Answer in 1-4 short sentences, plain text, no markdown.")
    return chat(db, system, "FACTS\n" + "\n".join(facts) + f"\n\nQUESTION: {question.strip()}", client=client,
                feature="ask", use=use)


def month_review(db: Session, book: str, year: int, month: int, client=None, use: str | None = None) -> str:
    start = date(year, month, 1)
    cur = summarize(db, book, start, add_months(start, 1))
    prev = summarize(db, book, add_months(start, -1), start)
    ly = summarize(db, book, add_months(start, -12), add_months(start, -11))
    pc = {c["name"]: c["amount"] for c in prev["by_category"]}
    lc = {c["name"]: c["amount"] for c in ly["by_category"]}
    changes = []
    for c in cur["by_category"]:
        before = pc.get(c["name"], 0.0)
        diff = round(c["amount"] - before, 2)
        pct = f" ({diff / before * 100:+.0f}%)" if before else ""
        same = f"; same month last year ${lc[c['name']]:,.2f}" if c["name"] in lc else ""
        changes.append((abs(diff), f"{c['name']}: ${c['amount']:,.2f}, last month ${before:,.2f}, change ${diff:+,.2f}{pct}{same}"))
    changes.sort(reverse=True)
    facts = [f"Month: {start:%B %Y}", f"Total spent: ${cur['spending']:,.2f} (last month ${prev['spending']:,.2f}"
             + (f", same month last year ${ly['spending']:,.2f})" if ly["transaction_count"] else ")")]
    if book == "personal":
        facts.append(f"Income: ${cur['income']:,.2f}; left over: ${cur['net']:,.2f}")
    else:
        m = month_summary(db, year, month)
        p = people()
        facts.append(f"{p['a']}'s share ${m['share']['a']:,.2f}, still owes ${m['owed']['a']:,.2f}; "
                     f"{p['b']}'s share ${m['share']['b']:,.2f}, still owes ${m['owed']['b']:,.2f}")
    facts.append("Biggest changes by category:")
    facts += [line for _, line in changes[:6]]
    system = ("Write a short, friendly month-in-review for the user's own finances: 3 to 5 sentences, plain text, "
              "no markdown, no advice lectures. Use only the facts given and quote numbers exactly as written; "
              "don't calculate new numbers.")
    return chat(db, system, "\n".join(facts), client=client, feature="review", use=use)
