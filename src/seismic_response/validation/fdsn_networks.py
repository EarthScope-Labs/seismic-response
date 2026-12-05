"""Look up registered epochs of FDSN network codes with the FDSN networks web service.

Temporary network codes are reused over time, so a code is disambiguated by the
start year of its registered epoch, e.g. ``5D`` operating in 2025 is ``5D2021``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from .exceptions import TemporaryNetworkLookupError

LOGGER = logging.getLogger(__name__)

DEFAULT_URL = "https://www.fdsn.org/ws/networks/1/query"
#: Environment variable that overrides the service URL.
URL_ENV = "FDSN_NETWORKS_URL"
DEFAULT_MAX_RETRIES = 5
DEFAULT_BACKOFF = 0.5
TIMEOUT = 10.0
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def resolve_url() -> str:
    return os.environ.get(URL_ENV) or DEFAULT_URL


class FDSNNetworkService:
    def __init__(
        self,
        base_url: str | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff: float = DEFAULT_BACKOFF,
    ) -> None:
        self.base_url = base_url or resolve_url()
        self.max_retries = max_retries
        self.backoff = backoff
        # Each code is queried once; a failed query is remembered and not retried.
        self._cache: dict[str, list | TemporaryNetworkLookupError] = {}

    def start_year(self, net_code: str, start_date: date) -> int:
        """Start year of the latest registered epoch of ``net_code`` starting on or before ``start_date``.

        Raises :class:`TemporaryNetworkLookupError` if the service cannot be queried or
        no registered epoch qualifies.
        """
        networks = self.network_epochs(net_code)
        year = select_start_year(networks, net_code, start_date)
        if year is None:
            msg = (
                f"No FDSN-registered epoch for temporary network {net_code} "
                f"starts on or before {start_date.isoformat()}"
            )
            LOGGER.error(msg)
            raise TemporaryNetworkLookupError(msg)
        return year

    def network_epochs(self, net_code: str) -> list:
        """The ``networks`` array for ``net_code``; empty for HTTP 204 and 404.

        Retries with exponential backoff on connection errors and on HTTP 429, 500,
        502, 503 and 504. Results and failures are cached, so each code is queried at
        most once per service instance.
        """
        cached = self._cache.get(net_code)
        if isinstance(cached, TemporaryNetworkLookupError):
            LOGGER.debug("Network %s lookup failed earlier: %s", net_code, cached)
            raise TemporaryNetworkLookupError(str(cached))
        if cached is not None:
            return cached
        try:
            networks = self._fetch(net_code)
        except TemporaryNetworkLookupError as exc:
            self._cache[net_code] = exc
            raise
        self._cache[net_code] = networks
        return networks

    def _fetch(self, net_code: str) -> list:
        separator = "&" if "?" in self.base_url else "?"
        url = f"{self.base_url}{separator}fdsn_code={urllib.parse.quote(net_code, safe='')}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})

        attempt = 0
        while True:
            can_retry = attempt < self.max_retries
            try:
                status, body = self._get(request)
                if status not in RETRY_STATUS_CODES or not can_retry:
                    break
                LOGGER.warning(
                    "GET of URL %s returned status code %d; retrying (%d of %d)",
                    url, status, attempt + 1, self.max_retries,
                )  # fmt: skip
            except OSError as exc:
                if not can_retry:
                    LOGGER.error("GET of URL %s raised exception %s", url, exc)
                    raise TemporaryNetworkLookupError(
                        f"Unable to query FDSN networks service for network {net_code}: {exc}"
                    ) from exc
                LOGGER.warning(
                    "GET of URL %s raised exception %s; retrying (%d of %d)",
                    url, exc, attempt + 1, self.max_retries,
                )  # fmt: skip
            delay = self.backoff * (1 << attempt)
            if delay > 0:
                time.sleep(delay)
            attempt += 1

        if status in (204, 404):
            LOGGER.warning("GET of URL %s returned status code %d", url, status)
            networks: list = []
        elif status != 200:
            msg = f"GET of URL {url} returned status code {status}"
            LOGGER.error(msg)
            raise TemporaryNetworkLookupError(msg)
        else:
            networks = parse_networks(body, net_code)
        LOGGER.info("GET of URL %s returned %d network epoch(s): %s", url, len(networks), networks)
        return networks

    @staticmethod
    def _get(request: urllib.request.Request) -> tuple[int, str]:
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
                return response.status, response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, exc.read().decode("utf-8", errors="replace")


def parse_networks(body: str, net_code: str) -> list:
    """The ``networks`` array of a service response body."""
    try:
        root = json.loads(body)
    except ValueError as exc:
        raise TemporaryNetworkLookupError(
            f"FDSN networks service returned invalid JSON for network {net_code}"
        ) from exc
    networks = root.get("networks") if isinstance(root, dict) else None
    if not isinstance(networks, list):
        raise TemporaryNetworkLookupError(
            f"FDSN networks service returned unexpected JSON for network {net_code}: {body}"
        )
    return networks


def select_start_year(networks: list | None, net_code: str, start_date: date | None) -> int | None:
    """Year of the latest ``start_date`` on or before ``start_date`` among entries for ``net_code``.

    Entries for another code, or without a parseable start_date, are ignored.
    """
    if not isinstance(networks, list) or start_date is None:
        return None
    best: date | None = None
    for entry in networks:
        if not isinstance(entry, dict):
            LOGGER.warning("Ignoring non-object network entry for %s: %s", net_code, entry)
            continue
        code = entry.get("fdsn_code")
        if code is not None and str(code).lower() != net_code.lower():
            continue
        text = str(entry.get("start_date") or "")[:10]
        try:
            epoch_start = date.fromisoformat(text) if _DATE_RE.fullmatch(text) else None
        except ValueError:
            epoch_start = None
        if epoch_start is None:
            LOGGER.warning("Ignoring network entry for %s with bad start_date: %s", net_code, entry)
            continue
        if epoch_start <= start_date and (best is None or epoch_start > best):
            best = epoch_start
    return None if best is None else best.year
