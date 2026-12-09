"""API tests use fake responses: no internet, no waiting (sleep is replaced by a list)."""
import json

import pytest
import requests

from etl import extract_api as api


class FakeResponse:
    def __init__(self, status=200, payload=None, bad_json=False):
        self.status_code, self._payload, self._bad_json = status, payload, bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self._payload


def holidays(year=2016):
    return [{"date": f"{year}-01-01", "name": "New Year's Day", "global": True},
            {"date": f"{year}-07-04", "name": "Independence Day", "global": True}]


@pytest.fixture
def fake_api(monkeypatch):
    """fake_api(r1, r2, ...): successive answers (a response or an exception). Returns the call log."""
    def install(*outcomes):
        calls = []

        def fake_get(url, timeout=None):
            calls.append((url, timeout))
            outcome = outcomes[min(len(calls) - 1, len(outcomes) - 1)]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        monkeypatch.setattr(api.requests, "get", fake_get)
        return calls
    return install


def fetch(sleeps, **kw):
    return api.fetch_holidays(2016, base_url="http://api.test", country="US", timeout=5, sleep=sleeps.append, **kw)


def test_success_returns_the_holidays(fake_api):
    calls, sleeps = fake_api(FakeResponse(200, holidays())), []
    assert len(fetch(sleeps)) == 2
    assert len(calls) == 1 and sleeps == []
    assert calls[0] == ("http://api.test/PublicHolidays/2016/US", 5)


def test_server_errors_are_retried_with_growing_waits(fake_api):
    calls, sleeps = fake_api(FakeResponse(500), FakeResponse(500), FakeResponse(200, holidays())), []
    assert len(fetch(sleeps)) == 2
    assert len(calls) == 3 and sleeps == [1, 2]


def test_gives_up_after_four_attempts(fake_api):
    calls, sleeps = fake_api(FakeResponse(503)), []
    with pytest.raises(api.ApiUnavailableError, match="4 attempts"):
        fetch(sleeps)
    assert len(calls) == 4 and sleeps == [1, 2, 4]


def test_too_many_requests_is_retried(fake_api):
    calls, sleeps = fake_api(FakeResponse(429), FakeResponse(200, holidays())), []
    assert len(fetch(sleeps)) == 2 and len(calls) == 2


def test_client_error_fails_at_once_without_retrying(fake_api):
    calls, sleeps = fake_api(FakeResponse(404)), []
    with pytest.raises(api.ApiClientError, match="404"):
        fetch(sleeps)
    assert len(calls) == 1 and sleeps == []


@pytest.mark.parametrize("error", [requests.Timeout(), requests.ConnectionError()])
def test_timeouts_and_connection_errors_are_retried(fake_api, error):
    calls, sleeps = fake_api(error), []
    with pytest.raises(api.ApiUnavailableError):
        fetch(sleeps)
    assert len(calls) == 4 and sleeps == [1, 2, 4]


def test_recovers_after_a_timeout(fake_api):
    calls, sleeps = fake_api(requests.Timeout(), FakeResponse(200, holidays())), []
    assert len(fetch(sleeps)) == 2 and sleeps == [1]


@pytest.mark.parametrize("response,message", [
    (FakeResponse(200, bad_json=True), "not valid JSON"),
    (FakeResponse(200, []), "empty list"),
    (FakeResponse(200, {"a": 1}), "expected a JSON list"),
    (FakeResponse(200, [{"date": "2016-01-01"}]), "'date' and 'name'"),
    (FakeResponse(200, [{"date": "01/01/2016", "name": "x"}]), "bad holiday date"),
    (FakeResponse(200, holidays(1999)), "asked for 2016"),
    (FakeResponse(204), "unexpected HTTP 204"),
])
def test_bad_answers_are_data_errors_and_are_not_retried(fake_api, response, message):
    calls, sleeps = fake_api(response), []
    with pytest.raises(api.ApiDataError, match=message):
        fetch(sleeps)
    assert len(calls) == 1 and sleeps == []


def test_settings_come_from_the_environment(fake_api, monkeypatch):
    monkeypatch.setenv("HOLIDAY_API_BASE_URL", "http://env.test/api/")
    monkeypatch.setenv("API_TIMEOUT_SECONDS", "3")
    calls = fake_api(FakeResponse(200, holidays()))
    api.fetch_holidays(2016, sleep=[].append)
    assert calls[0] == ("http://env.test/api/PublicHolidays/2016/US", 3.0)


def test_second_call_uses_the_cache_file(fake_api, tmp_path):
    calls = fake_api(FakeResponse(200, holidays()))
    api.get_holidays(2016, staging_dir=tmp_path, base_url="http://api.test", sleep=[].append)
    api.get_holidays(2016, staging_dir=tmp_path, base_url="http://api.test", sleep=[].append)
    assert len(calls) == 1 and (tmp_path / "holidays_2016.json").exists()


def test_refresh_ignores_the_cache(fake_api, tmp_path):
    calls = fake_api(FakeResponse(200, holidays()))
    api.get_holidays(2016, staging_dir=tmp_path, base_url="http://api.test", sleep=[].append)
    api.get_holidays(2016, refresh=True, staging_dir=tmp_path, base_url="http://api.test", sleep=[].append)
    assert len(calls) == 2


def test_a_corrupt_cache_file_is_fetched_again(fake_api, tmp_path):
    (tmp_path / "holidays_2016.json").write_text("garbage")
    calls = fake_api(FakeResponse(200, holidays()))
    assert len(api.get_holidays(2016, staging_dir=tmp_path, base_url="http://api.test", sleep=[].append)) == 2
    assert len(calls) == 1 and json.loads((tmp_path / "holidays_2016.json").read_text())


def test_the_cache_covers_an_api_outage(fake_api, tmp_path):
    (tmp_path / "holidays_2016.json").write_text(json.dumps(holidays()))
    calls = fake_api(FakeResponse(503))
    assert len(api.get_holidays(2016, staging_dir=tmp_path, base_url="http://api.test", sleep=[].append)) == 2
    assert calls == []


def test_an_outage_without_a_cache_fails_and_leaves_no_cache_file(fake_api, tmp_path):
    fake_api(FakeResponse(503))
    with pytest.raises(api.ApiUnavailableError):
        api.get_holidays(2016, staging_dir=tmp_path, base_url="http://api.test", sleep=[].append)
    assert list(tmp_path.iterdir()) == []
