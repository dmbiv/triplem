import requests

from forecast_bot import credits


class Resp:
    def __init__(self, payload, status=200):
        self.payload, self.status = payload, status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))

    def json(self):
        return self.payload


def test_key_status_parses_openrouter(monkeypatch):
    seen = {}

    def fake_get(url, headers, timeout):
        seen.update(url=url, auth=headers["Authorization"])
        return Resp({"data": {"usage": 12.5, "limit": 100, "limit_remaining": 87.5}})

    monkeypatch.setattr(credits.requests, "get", fake_get)
    s = credits.key_status("k")
    assert seen == {"url": credits.KEY_URL, "auth": "Bearer k"}
    assert (s.usage_usd, s.limit_usd, s.remaining_usd) == (12.5, 100.0, 87.5)


def test_key_status_none_on_error(monkeypatch):
    monkeypatch.setattr(credits.requests, "get", lambda *a, **k: Resp({}, 401))
    assert credits.key_status("k") is None


def test_enough_credit_and_spent():
    low = credits.KeyStatus(usage_usd=99, limit_usd=100, remaining_usd=1)
    assert not credits.enough_credit(low, 2)
    assert credits.enough_credit(None, 2)  # unknown: go ahead
    assert credits.enough_credit(credits.KeyStatus(1, None, None), 2)  # no limit set
    assert credits.spent(credits.KeyStatus(1.0, 100, 99), credits.KeyStatus(3.5, 100, 96.5)) == 2.5
    assert credits.spent(None, low) is None
