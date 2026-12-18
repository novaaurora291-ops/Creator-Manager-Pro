"""v1.49.0 Caption card API keys: balance lookups + the DeepSeek key test. Qt-free.

Ported from the read-only Clipro clone (``core/api_balance.py``, ``modules/caption_layers.test_deepseek_key``);
``requests`` replaced by ``urllib`` (CMP has no ``requests`` dependency).

- ``fetch_balance(key, provider)`` -> (amount text, detail): DeepSeek ``GET /user/balance``; OpenRouter (keys
  ``sk-or-...``) ``GET /api/v1/credits`` (credits - usage). "auto" tries DeepSeek first, then OpenRouter.
- ``test_deepseek_key(key, model)`` -> (message, models, balance text): ``GET /models`` + the balance.

The key is sent only in the Authorization header and never appears in errors, logs or return values.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

TIMEOUT = 15
_SYM = {"USD": "$", "CNY": "¥", "EUR": "€", "GBP": "£"}
DEEPSEEK_BALANCE_URL = "https://api.deepseek.com/user/balance"
DEEPSEEK_MODELS_URL = "https://api.deepseek.com/models"
OPENROUTER_CREDITS_URL = "https://openrouter.ai/api/v1/credits"


class BalanceError(RuntimeError):
    pass


def money(amount, currency: str = "USD") -> str:
    try:
        value = float(amount)
    except (TypeError, ValueError):
        value = 0.0
    code = (currency or "USD").upper()
    symbol = _SYM.get(code)
    return f"{symbol}{value:,.2f}" if symbol else f"{value:,.2f} {code}"


def _get_json(url: str, key: str, name: str, timeout: int = TIMEOUT, opener=None) -> dict:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:  # noqa: S310 - https API
            return json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise BalanceError(f"{name}: invalid API key ({error.code})") from None
        raise BalanceError(f"{name}: HTTP {error.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise BalanceError(f"{name}: network error ({getattr(error, 'reason', type(error).__name__)})") from None
    except ValueError:
        raise BalanceError(f"{name}: invalid answer") from None


def deepseek_balance(key: str, opener=None) -> tuple[str, str]:
    data = _get_json(DEEPSEEK_BALANCE_URL, key, "DeepSeek", opener=opener) or {}
    infos = data.get("balance_infos") or []
    if not infos:
        return money(0), "DeepSeek balance: 0"
    info = next((i for i in infos if str(i.get("currency", "")).upper() == "USD"), infos[0])
    text = money(info.get("total_balance"), info.get("currency"))
    detail = "DeepSeek balance: " + ", ".join(f"{i.get('total_balance')} {i.get('currency')}" for i in infos)
    if not data.get("is_available", True):
        detail += "  (not enough balance, recharge)"
    return text, detail


def openrouter_balance(key: str, opener=None) -> tuple[str, str]:
    data = (_get_json(OPENROUTER_CREDITS_URL, key, "OpenRouter", opener=opener) or {}).get("data") or {}
    left = float(data.get("total_credits") or 0) - float(data.get("total_usage") or 0)
    return money(max(left, 0.0)), f"OpenRouter credits left: {left:.4f} USD"


def fetch_balance(key: str, provider: str = "auto", opener=None) -> tuple[str, str]:
    key = (key or "").strip()
    if not key:
        raise BalanceError("API key is empty")
    if provider == "deepseek":
        return deepseek_balance(key, opener)
    if provider == "openrouter" or key.startswith("sk-or-"):
        return openrouter_balance(key, opener)
    errors = []
    for function in (deepseek_balance, openrouter_balance):
        try:
            return function(key, opener)
        except BalanceError as error:
            errors.append(str(error))
    raise BalanceError(" | ".join(errors) or "balance not available")


def test_deepseek_key(key: str, model: str = "", opener=None) -> tuple[str, list[str], str]:
    """(message, models, balance text). Raises BalanceError on a bad key / network error."""
    key = (key or "").strip()
    if not key:
        raise BalanceError("API key is empty")
    data = _get_json(DEEPSEEK_MODELS_URL, key, "DeepSeek", timeout=20, opener=opener)
    models = [str(m.get("id")) for m in data.get("data", []) if m.get("id")]
    message = f"Connected. Models: {', '.join(models) or '?'}"
    if model and models and model not in models:
        message += f"  |  model '{model}' is not offered any more"
    balance = ""
    try:
        balance, detail = deepseek_balance(key, opener)
        message += "  |  " + detail
    except BalanceError:
        pass
    return message, models, balance
