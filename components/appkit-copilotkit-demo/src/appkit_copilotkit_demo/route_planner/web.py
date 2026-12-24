"""HTTP access to the public map services."""

import httpx2

HTTP_TIMEOUT_S = 8.0


def http_client() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(timeout=HTTP_TIMEOUT_S)
