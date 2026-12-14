from __future__ import annotations

import os
from typing import Any


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float = 0.0) -> float:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return float(str(value).strip())
    except Exception:
        return default


def _scrub_request_data(event, hint):
    request = event.get('request') or {}
    route = str(event.get('transaction') or '')
    url = str(request.get('url') or '')
    if any(path in url or path in route for path in ('/pay/', '/api/payment-links/')):
        return None
    request.pop('cookies', None)
    if isinstance(request.get('headers'), dict):
        request['headers'] = {
            name: value for name, value in request['headers'].items()
            if name.lower() not in ('cookie', 'set-cookie')
        }
    if '/api/payments/webhook/flutterwave/' in url:
        request.pop('data', None)
    return event


def init_sentry(*, debug: bool = False) -> bool:
    dsn = str(os.environ.get("SENTRY_DSN", "") or "").strip()
    if not dsn:
        return False

    try:
        import sentry_sdk
        from sentry_sdk.integrations.celery import CeleryIntegration
        from sentry_sdk.integrations.django import DjangoIntegration
    except Exception:
        return False

    environment = str(
        os.environ.get("SENTRY_ENVIRONMENT")
        or ("development" if debug else "production")
    ).strip()
    release = str(os.environ.get("SENTRY_RELEASE", "") or "").strip() or None
    traces_sample_rate = _env_float("SENTRY_TRACES_SAMPLE_RATE", 0.0)
    profiles_sample_rate = _env_float("SENTRY_PROFILES_SAMPLE_RATE", 0.0)
    send_default_pii = _env_bool("SENTRY_SEND_DEFAULT_PII", False)

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release,
        send_default_pii=send_default_pii,
        before_send=_scrub_request_data,
        before_send_transaction=_scrub_request_data,
        traces_sample_rate=traces_sample_rate,
        profiles_sample_rate=profiles_sample_rate,
        integrations=[
            DjangoIntegration(),
            CeleryIntegration(),
        ],
    )
    return True
