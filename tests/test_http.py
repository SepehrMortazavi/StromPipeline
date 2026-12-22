import httpx
import pytest
import respx

from strompipeline.http import ApiClient

URL = "https://api.example.org/data"


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    recorded: list[float] = []
    monkeypatch.setattr("tenacity.nap.time.sleep", recorded.append)
    return recorded


@respx.mock
def test_waits_as_long_as_the_server_asks(waits: list[float]) -> None:
    respx.get(URL).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "30"}),
            httpx.Response(200, content=b"ok"),
        ]
    )
    with ApiClient(5, 3) as api:
        assert api.get(URL, {"a": "1"}) == b"ok"
    assert waits == [31]


@respx.mock
def test_retries_connection_errors(waits: list[float]) -> None:
    respx.get(URL).mock(side_effect=[httpx.ConnectError("down"), httpx.Response(200)])
    with ApiClient(5, 3) as api:
        api.get(URL, {})
    assert len(waits) == 1


@respx.mock
def test_gives_up_after_the_last_attempt(waits: list[float]) -> None:
    route = respx.get(URL).mock(return_value=httpx.Response(503))
    with ApiClient(5, 3) as api, pytest.raises(httpx.HTTPStatusError):
        api.get(URL, {})
    assert route.call_count == 3
    assert len(waits) == 2


@respx.mock
def test_does_not_repeat_a_wrong_request(waits: list[float]) -> None:
    route = respx.get(URL).mock(return_value=httpx.Response(404))
    with ApiClient(5, 3) as api, pytest.raises(httpx.HTTPStatusError):
        api.get(URL, {})
    assert route.call_count == 1
    assert waits == []
