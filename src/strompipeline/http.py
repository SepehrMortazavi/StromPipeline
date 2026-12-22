"""A small HTTP client that retries and respects the rate limits of public APIs."""

from collections.abc import Mapping
from types import TracebackType
from typing import Self

import httpx
import structlog
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

from strompipeline import __version__

log = structlog.get_logger()

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER_SECONDS = 300.0


def _is_transient(error: BaseException) -> bool:
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code in RETRY_STATUS
    return isinstance(error, httpx.TransportError)


_backoff = wait_random_exponential(multiplier=2, max=60)


def _wait(state: RetryCallState) -> float:
    """Wait as long as the server asks for, otherwise back off exponentially."""
    error = state.outcome.exception() if state.outcome else None
    if isinstance(error, httpx.HTTPStatusError):
        header = error.response.headers.get("Retry-After", "")
        if header.isdigit():
            return min(float(header) + 1, MAX_RETRY_AFTER_SECONDS)
    return float(_backoff(state))


def _log_retry(state: RetryCallState) -> None:
    error = state.outcome.exception() if state.outcome else None
    log.warning(
        "request failed, retrying",
        attempt=state.attempt_number,
        wait_seconds=round(state.upcoming_sleep, 1),
        error=str(error).splitlines()[0] if error else None,
    )


class ApiClient:
    def __init__(self, timeout_seconds: float, max_attempts: int) -> None:
        self._client = httpx.Client(
            timeout=timeout_seconds,
            headers={"User-Agent": f"StromPipeline/{__version__}"},
        )
        self._max_attempts = max_attempts

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._client.close()

    def get(self, url: str, params: Mapping[str, str]) -> bytes:
        for attempt in Retrying(
            retry=retry_if_exception(_is_transient),
            stop=stop_after_attempt(self._max_attempts),
            wait=_wait,
            before_sleep=_log_retry,
            reraise=True,
        ):
            with attempt:
                response = self._client.get(url, params=dict(params))
                response.raise_for_status()
        return response.content
