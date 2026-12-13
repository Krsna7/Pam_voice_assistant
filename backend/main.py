import csv
import hmac
import json
import logging
import os
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel


logger = logging.getLogger("ivr-backend")


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if not os.getenv("BACKEND_API_KEY", "").strip():
        logger.warning("BACKEND_API_KEY is not set: the API accepts requests without authentication")
    yield


app = FastAPI(title="IVR Backend API", version="1.0.0", lifespan=_lifespan)


class CaseCreateRequest(BaseModel):
    call_id: str
    customer_id: str = ""
    phone_number: str = ""
    reason: str


class CaseCreateResponse(BaseModel):
    case_id: str


class CustomerLookupResponse(BaseModel):
    registered: bool
    customer_id: str = ""
    account_status: str = ""
    customer_name: str = ""


def _active_statuses() -> set[str]:
    """Account statuses that count as registered (REGISTERED_STATUSES, comma separated; default: active).

    A suspended or closed account is in the CSV but must not pass the caller-ID check.
    """
    raw = os.getenv("REGISTERED_STATUSES", "active")
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _normalize_phone(raw: str) -> str:
    """Canonical E.164 number ('+12125550101'), or '' if it is not a valid number.

    A leading '+' or '00' means the caller gave the country code. Otherwise DEFAULT_COUNTRY_CODE
    (env, default 1) is assumed. +1 numbers follow the North American plan (10 digits, area code
    and exchange cannot start with 0 or 1). Other countries get a length check (8-15 digits).
    Same rule as src/tools.py normalize_phone_number (tests check they agree).
    """
    text = str(raw or "").strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    if text.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    else:
        cc = "".join(ch for ch in os.getenv("DEFAULT_COUNTRY_CODE", "1") if ch.isdigit()) or "1"
        if cc == "1":
            if len(digits) == 10:
                digits = "1" + digits
            elif not (len(digits) == 11 and digits[0] == "1"):
                return ""  # without a '+', a +1 default accepts only North American shapes
        elif not digits.startswith(cc) or len(digits) <= 10:
            digits = cc + digits.lstrip("0")
    if not 8 <= len(digits) <= 15 or digits[0] == "0":
        return ""
    if digits[0] == "1" and (len(digits) != 11 or digits[1] in "01" or digits[4] in "01"):
        return ""
    return "+" + digits


def _csv_path() -> Path:
    # same variable the agent reads; REGISTERED_NUMBERS_CSV is the old name, still accepted
    raw = (
        os.getenv("REGISTERED_NUMBERS_FILE")
        or os.getenv("REGISTERED_NUMBERS_CSV")
        or "data/registered_numbers.csv"
    ).strip()
    path_obj = Path(raw)
    if path_obj.is_absolute():
        return path_obj
    return Path.cwd() / raw


def _cases_path() -> Path:
    raw = os.getenv("CASES_STORE_PATH", "data/cases.jsonl").strip()
    path_obj = Path(raw)
    if path_obj.is_absolute():
        return path_obj
    return Path.cwd() / raw


_cache_lock = threading.Lock()
_cache: dict[str, Any] = {"key": None, "customers": {}}


def _load_customers() -> dict[str, dict[str, str]]:
    """Customers from the CSV, re-read only when the file (path, size or modified time) changes."""
    path_obj = _csv_path()
    try:
        st = path_obj.stat()
        key = (str(path_obj), st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        return {}
    with _cache_lock:
        if _cache["key"] != key:
            _cache["customers"] = _read_customers(path_obj)
            _cache["key"] = key
        return _cache["customers"]


def _read_customers(path_obj: Path) -> dict[str, dict[str, str]]:
    customers: dict[str, dict[str, str]] = {}
    with path_obj.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader, start=1):
            phone = _normalize_phone(
                row.get("phone_number") or row.get("phone") or row.get("number") or ""
            )
            if not phone:
                continue
            name = str(row.get("customer_name") or row.get("name") or "").strip()
            customer_id = str(row.get("customer_id") or "").strip() or f"CUST-{idx:05d}"
            account_status = str(row.get("account_status") or "").strip() or "active"
            customers[phone] = {
                "customer_id": customer_id,
                "account_status": account_status,
                "customer_name": name,
            }
    return customers


def _check_api_key(authorization: str | None = Header(default=None)) -> None:
    expected = os.getenv("BACKEND_API_KEY", "").strip()
    if not expected:
        return
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    expected_header = f"Bearer {expected}"
    # constant-time comparison, so response timing does not reveal the key
    if not hmac.compare_digest(authorization.strip().encode(), expected_header.encode()):
        raise HTTPException(status_code=401, detail="Invalid API key")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/customers/lookup", response_model=CustomerLookupResponse)
def customers_lookup(
    phone: str = Query(..., description="Phone number to verify"),
    _: None = Depends(_check_api_key),
) -> CustomerLookupResponse:
    phone_digits = _normalize_phone(phone)
    if not phone_digits:
        return CustomerLookupResponse(registered=False)

    customers = _load_customers()
    found = customers.get(phone_digits)
    if not found:
        return CustomerLookupResponse(registered=False)

    status = found["account_status"].strip().lower()
    return CustomerLookupResponse(
        registered=status in _active_statuses(),
        customer_id=found["customer_id"],
        account_status=found["account_status"],
        customer_name=found["customer_name"],
    )


@app.post("/cases", response_model=CaseCreateResponse)
def create_case(payload: CaseCreateRequest, _: None = Depends(_check_api_key)) -> CaseCreateResponse:
    case_id = f"CASE-{uuid.uuid4().hex[:10].upper()}"
    record: dict[str, Any] = {
        "case_id": case_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "call_id": payload.call_id,
        "customer_id": payload.customer_id,
        "phone_number": _normalize_phone(payload.phone_number),
        "reason": payload.reason,
    }
    out_path = _cases_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return CaseCreateResponse(case_id=case_id)
