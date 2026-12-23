"""The sheet, Telegram, repeats, Workday and the cloud run. Nothing here touches the internet."""

import pytest

from jobfinder.net import FetchError


def test_too_many_requests_waits_as_asked(monkeypatch):
    import io
    import urllib.error
    from jobfinder import net
    waits = []

    def refuse(*_, **__):
        raise urllib.error.HTTPError("https://x", 429, "slow down", {"Retry-After": "7"}, io.BytesIO())
    monkeypatch.setattr(net.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(net.time, "sleep", waits.append)
    with pytest.raises(FetchError, match="429"):
        net.fetch("https://x")
    assert waits == [7, 7]
    with pytest.raises(FetchError) as refused:
        net.fetch("https://x", retries=0)
    assert refused.value.status == 429 and len(waits) == 2
