"""Cliente mínimo de la API pública de tienda.mercadona.es."""

from __future__ import annotations

import time
import uuid
from typing import Any

import requests

BASE_URL = "https://tienda.mercadona.es/api"


class MercadonaClient:
    def __init__(self, delay_seconds: float = 0.4, timeout: int = 30, max_retries: int = 4) -> None:
        self.delay_seconds = delay_seconds
        self.timeout = timeout
        self.max_retries = max_retries
        self.warehouse: str | None = None
        self.session = requests.Session()
        self.session.headers.update(
            {
                "accept": "application/json",
                "content-type": "application/json",
                "user-agent": "mercaproper/1.0",
                "x-customer-device-id": str(uuid.uuid4()),
            }
        )

    def set_postal_code(self, postal_code: str) -> str | None:
        response = self._request(
            "PUT", "/postal-codes/actions/change-pc/", json={"new_postal_code": postal_code}
        )
        self.warehouse = response.headers.get("x-customer-wh")
        return self.warehouse

    def categories(self) -> dict[str, Any]:
        return self._get("/categories/")

    def category(self, category_id: int) -> dict[str, Any]:
        return self._get(f"/categories/{category_id}/")

    def product(self, product_id: str) -> dict[str, Any] | None:
        try:
            return self._get(f"/products/{product_id}/")
        except requests.HTTPError as error:
            if getattr(error.response, "status_code", None) == 404:
                return None
            raise

    def _get(self, path: str) -> dict[str, Any]:
        params = {"lang": "es"}
        if self.warehouse:
            params["wh"] = self.warehouse
        return self._request("GET", path, params=params).json()

    def _request(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        url = f"{BASE_URL}{path}"
        for attempt in range(1, self.max_retries + 1):
            time.sleep(self.delay_seconds)
            try:
                response = self.session.request(method, url, timeout=self.timeout, **kwargs)
                response.raise_for_status()
                return response
            except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as error:
                status = getattr(getattr(error, "response", None), "status_code", None)
                retryable = status in {429, 500, 502, 503, 504} or not isinstance(
                    error, requests.HTTPError
                )
                if attempt == self.max_retries or not retryable:
                    raise
                wait = min(60, 2**attempt * 2)
                print(f"Fallo en {method} {path} ({error}); reintento en {wait}s")
                time.sleep(wait)
        raise RuntimeError("unreachable")
