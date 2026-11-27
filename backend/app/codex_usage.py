"""Malá ochrana budoucího Codex klienta. Nečte přihlašovací údaje ani nic nespouští."""

from datetime import datetime
from threading import Lock
from time import monotonic, time

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool


DAILY_BUDGET_PERCENT = 20
LOW_BALANCE_CUTOFF_PERCENT = 20
MAX_AGE_SECONDS = 60


class ProviderModel(BaseModel):
    # Nová nesouvisející pole poskytovatele neukládáme (např. accountId/credits).
    model_config = ConfigDict(extra="ignore", frozen=True)


class QuotaWindow(ProviderModel):
    usedPercent: float = Field(ge=0, le=100, allow_inf_nan=False, strict=True)
    windowDurationMins: int | None = Field(default=None, gt=0, strict=True)
    resetsAt: int | None = Field(default=None, gt=0, strict=True)


class SpendingLimit(ProviderModel):
    remainingPercent: float = Field(ge=0, le=100, allow_inf_nan=False, strict=True)
    resetsAt: int = Field(gt=0, strict=True)


class QuotaBucket(ProviderModel):
    primary: QuotaWindow | None = None
    secondary: QuotaWindow | None = None
    individualLimit: SpendingLimit | None = None
    spendControlReached: StrictBool | None = None
    rateLimitReachedType: str | None = Field(default=None, max_length=100)


class ProviderLimits(ProviderModel):
    ordinaryUsageAllowed: StrictBool | None = None
    rateLimits: QuotaBucket
    rateLimitsByLimitId: dict[str, QuotaBucket] | None = Field(default=None, max_length=32)


class UsageReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    observed_at: datetime
    limits: ProviderLimits


_lock = Lock()
_report: UsageReport | None = None
_received_at = 0.0


def record_usage(report: UsageReport):
    """Přijímá úplný čerstvý read od důvěryhodného lokálního agenta, ne UI."""
    if report.observed_at.utcoffset() is None:
        raise HTTPException(422, "Cas spotreby musi obsahovat casove pasmo.")
    age = time() - report.observed_at.timestamp()
    if not -5 <= age <= 30:
        raise HTTPException(422, "Je nutny novy account/rateLimits/read.")
    global _report, _received_at
    with _lock:
        if _report is not None and report.observed_at <= _report.observed_at:
            raise HTTPException(409, "Zastarala zprava o spotrebe.")
        _report = report
        _received_at = monotonic()
    return usage_status()


def usage_status():
    with _lock:
        report, received_at = _report, _received_at
    result = {"allowed": False, "reason": "unknown",
              # Starší pole zůstává pro kompatibilitu: jde jen o dodatečnou pojistku.
              "reserve_percent": LOW_BALANCE_CUTOFF_PERCENT,
              "daily_budget_percent": DAILY_BUDGET_PERCENT,
              "daily_budget_status": "unavailable", "daily_budget_remaining_percent": None,
              "remaining_percent": None, "daily_remaining_percent": None,
              "windows": [], "observed_at": None,
              "max_age_seconds": MAX_AGE_SECONDS, "source": "codex_app_server"}
    if report is None:
        return result
    result["observed_at"] = report.observed_at.isoformat()
    limits = report.limits
    buckets = (limits.rateLimitsByLimitId if limits.rateLimitsByLimitId is not None
               else {"codex": limits.rateLimits})
    incomplete = False
    provider_blocked = limits.ordinaryUsageAllowed is False
    for bucket_id, bucket in buckets.items():
        provider_blocked |= bucket.spendControlReached is True or bucket.rateLimitReachedType is not None
        for name in ("primary", "secondary", "individualLimit"):
            window = getattr(bucket, name)
            if window is None:
                continue
            duration = window.windowDurationMins if isinstance(window, QuotaWindow) else None
            remaining = 100 - window.usedPercent if isinstance(window, QuotaWindow) else window.remainingPercent
            incomplete |= window.resetsAt is None or (isinstance(window, QuotaWindow) and duration is None)
            result["windows"].append({"id": f"{bucket_id}:{name}", "duration_minutes": duration,
                                      "remaining_percent": remaining, "resets_at": window.resetsAt})
        incomplete |= bucket.primary is None and bucket.secondary is None
    if result["windows"]:
        result["remaining_percent"] = min(window["remaining_percent"] for window in result["windows"])
    daily = [window["remaining_percent"] for window in result["windows"] if window["duration_minutes"] == 1440]
    if daily:
        result["daily_remaining_percent"] = min(daily)
    # Žádné automatické zvýšení procent po reset čase. Vždy potřebujeme nový read.
    if monotonic() - received_at > MAX_AGE_SECONDS or time() - report.observed_at.timestamp() > MAX_AGE_SECONDS:
        result["reason"] = "stale"
    elif provider_blocked:
        result["reason"] = "provider_blocked"
    elif incomplete or not result["windows"] or limits.ordinaryUsageAllowed is not True:
        result["reason"] = "unknown"
    elif any(window["resets_at"] <= time() for window in result["windows"]):
        result["reason"] = "expired"
    elif result["remaining_percent"] <= LOW_BALANCE_CUTOFF_PERCENT:
        result["reason"] = "reserve"
    else:
        # Hlavní pravidlo: projekt smí spotřebovat nejvýše 20 % CELÉHO denního
        # přídělu účtu. Procenta 5h/týdenních oken nejsou jeho náhrada a jejich
        # změna neprokazuje spotřebu projektu. Zatím chybí skutečná denní kapacita,
        # trvalé účtování projektu i rezervace maximální ceny požadavku.
        # Samotný zdravý účet proto nesmí zapnout automatické požadavky.
        result["reason"] = "daily_budget_unavailable"
    return result


def require_usage():
    status = usage_status()
    if not status["allowed"]:
        code = 429 if status["reason"] in ("reserve", "provider_blocked") else 503
        raise HTTPException(code, detail=status)

