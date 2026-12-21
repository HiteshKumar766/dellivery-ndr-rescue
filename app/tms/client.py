import asyncio
import hashlib
import logging
import random
import time
from collections import deque
from typing import Any, Dict, List, Optional

import httpx

from app.config import settings

logger = logging.getLogger("tms_client")


class PerKeyRateLimiter:
    """Sliding-window async rate limiter: max 28 requests per 60s per API key."""

    def __init__(self, max_requests: int = 28, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: Dict[str, deque] = {}
        self._locks: Dict[str, asyncio.Lock] = {}

    def _get_lock(self, key: str) -> asyncio.Lock:
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
            self._buckets[key] = deque()
        return self._locks[key]

    async def acquire(self, api_key: str) -> None:
        lock = self._get_lock(api_key)
        async with lock:
            bucket = self._buckets[api_key]
            now = time.monotonic()
            while bucket and now - bucket[0] >= self.window_seconds:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                wait_for = self.window_seconds - (now - bucket[0]) + 0.1
                if wait_for > 0:
                    logger.info("Rate limit reached; waiting %.2fs", wait_for)
                    await asyncio.sleep(wait_for)
                now = time.monotonic()
                while bucket and now - bucket[0] >= self.window_seconds:
                    bucket.popleft()

            bucket.append(time.monotonic())


# Shared across the whole app so concurrent eval/ops requests respect the 30 RPM cap per key
_shared_rate_limiter = PerKeyRateLimiter(max_requests=28, window_seconds=60.0)


def make_idempotency_key(awb: str, action: str, payload: Dict[str, Any]) -> str:
    """Deterministic idempotency key so retries of the same logical action never double-book."""
    canonical = f"{awb}:{action}:{sorted(payload.items())}"
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
    return f"ndr-{action}-{digest}"


class TMSClient:
    """Resilient async client for Dellivery Mock TMS API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        max_retries: int = 5,
        timeout: float = 15.0,
    ):
        self.api_key = api_key or settings.tms_api_key
        self.base_url = (base_url or settings.tms_base_url).rstrip("/")
        self.max_retries = max_retries
        self.timeout = timeout

    def _headers(self, idempotency_key: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        require_auth: bool = True,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = self._headers(idempotency_key) if require_auth else {"Content-Type": "application/json"}
        last_error: Optional[Exception] = None

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for attempt in range(1, self.max_retries + 1):
                if require_auth:
                    await _shared_rate_limiter.acquire(self.api_key)

                try:
                    resp = await client.request(
                        method=method,
                        url=url,
                        params=params,
                        json=json_body,
                        headers=headers,
                    )

                    if resp.status_code == 429:
                        retry_after = float(resp.headers.get("Retry-After", "2"))
                        sleep_s = min(retry_after, 15.0) + random.uniform(0.1, 0.5)
                        logger.warning("TMS 429 on %s %s; sleeping %.2fs (attempt %d)", method, path, sleep_s, attempt)
                        await asyncio.sleep(sleep_s)
                        continue

                    if 500 <= resp.status_code < 600:
                        sleep_s = min(0.5 * (2 ** (attempt - 1)), 8.0) + random.uniform(0.05, 0.3)
                        logger.warning("TMS %d on %s %s; retrying in %.2fs (attempt %d)", resp.status_code, method, path, sleep_s, attempt)
                        await asyncio.sleep(sleep_s)
                        continue

                    resp.raise_for_status()
                    return resp.json() if resp.content else {}

                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_error = exc
                    sleep_s = min(0.5 * (2 ** (attempt - 1)), 8.0) + random.uniform(0.05, 0.3)
                    logger.warning("TMS network error on %s %s (%s); retrying in %.2fs", method, path, type(exc).__name__, sleep_s)
                    await asyncio.sleep(sleep_s)

        raise RuntimeError(f"TMS request failed after {self.max_retries} attempts: {method} {path} ({last_error})")

    # --- Sandbox & Read Endpoints ---

    async def create_sandbox_tenant(self, name: str) -> Dict[str, Any]:
        return await self._request("POST", "/v1/sandbox/tenants", json_body={"name": name}, require_auth=False)

    async def create_sandbox_ndr(
        self, reason_code: str, language: str = "en", customer_name: str = "Test Customer"
    ) -> Dict[str, Any]:
        return await self._request(
            "POST",
            "/v1/sandbox/ndr",
            json_body={"reason_code": reason_code, "language": language, "customer_name": customer_name},
        )

    async def get_ndr_by_awb(self, awb: str) -> Optional[Dict[str, Any]]:
        data = await self._request("GET", "/v1/ndr", params={"awb": awb})
        items = data.get("items") or data.get("data") or data.get("ndrs") or []
        if isinstance(data, list):
            items = data
        return items[0] if items else (data if data.get("awb") else None)

    async def list_all_ndrs(self, status: str = "open", per_page: int = 50, max_pages: int = 20) -> List[Dict[str, Any]]:
        """Paginates through /v1/ndr until next_page is null."""
        all_items: List[Dict[str, Any]] = []
        page: Optional[int] = 1

        while page is not None and page <= max_pages:
            data = await self._request(
                "GET", "/v1/ndr", params={"status": status, "page": page, "per_page": per_page}
            )
            items = data.get("items") or data.get("data") or data.get("ndrs") or []
            all_items.extend(items)
            next_page = data.get("next_page")
            if not next_page or not items:
                break
            page = int(next_page)

        return all_items

    async def get_shipment(self, awb: str) -> Dict[str, Any]:
        return await self._request("GET", f"/v1/shipments/{awb}")

    async def check_pincode(self, pincode: str) -> Dict[str, Any]:
        return await self._request("GET", f"/v1/pincodes/{pincode}")

    # --- Idempotent Write Endpoints (with Lost-Response Reconciliation) ---

    async def _idempotent_write(
        self, awb: str, action: str, path: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        idem_key = make_idempotency_key(awb, action, payload)
        try:
            return await self._request("POST", path, json_body=payload, idempotency_key=idem_key)
        except RuntimeError:
            # Lost-response reconciliation: check TMS shipment state before giving up
            logger.warning("Write %s for %s failed/timed out; verifying shipment state in TMS", action, awb)
            shipment = await self.get_shipment(awb)
            timeline = shipment.get("timeline") or []
            if any(action in str(ev).lower() for ev in timeline):
                logger.info("Reconciliation confirmed %s already persisted for %s", action, awb)
                return {"reconciled": True, "shipment": shipment}
            raise

    async def schedule_reattempt(self, awb: str, date_str: str, slot: str, note: str = "") -> Dict[str, Any]:
        payload = {"date": date_str, "slot": slot, "note": note}
        return await self._idempotent_write(awb, "reattempt", f"/v1/shipments/{awb}/reattempt", payload)

    async def update_address(
        self, awb: str, line1: str, landmark: str, city: str, pincode: str
    ) -> Dict[str, Any]:
        payload = {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}
        return await self._idempotent_write(awb, "address", f"/v1/shipments/{awb}/address", payload)

    async def switch_to_prepaid(self, awb: str) -> Dict[str, Any]:
        payload = {"mode": "prepaid"}
        return await self._idempotent_write(awb, "prepaid", f"/v1/shipments/{awb}/payment-mode", payload)

    async def confirm_rto(self, awb: str, reason: str) -> Dict[str, Any]:
        payload = {"reason": reason}
        return await self._idempotent_write(awb, "rto", f"/v1/shipments/{awb}/rto", payload)

    async def opt_out(self, awb: str) -> Dict[str, Any]:
        return await self._idempotent_write(awb, "opt_out", f"/v1/shipments/{awb}/opt-out", {})