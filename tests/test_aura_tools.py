import json
from types import SimpleNamespace

import httpx
import pytest

from aura_tools import notify, web_search

LITE_PAGE = """
<a rel="nofollow" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fgold&amp;rut=x" class='result-link'>Gold price today</a>
<td class='result-snippet'>Gold is <b>250</b> SAR per gram.</td>
<a rel="nofollow" href="https://duckduckgo.com/y.js?ad=1" class='result-link'>Advert</a>
<a rel="nofollow" href="https://www.news.example/markets" class='result-link'>Markets</a>
<td class='result-snippet'>Markets were calm.</td>
"""


def test_recognises_quick_and_deep_searches_in_both_languages():
    assert web_search.asked("search for the gold price today") == ("quick", "the gold price today")
    assert web_search.asked("Aura, search deeply for the latest Python release?") == ("deep", "the latest Python release")
    assert web_search.asked("ابحث عن سعر الذهب") == ("quick", "سعر الذهب")
    assert web_search.asked("ابحث بعمق عن سعر الذهب") == ("deep", "سعر الذهب")


def test_leaves_site_and_file_searches_to_other_tools():
    assert web_search.asked("search for cats on youtube") is None
    assert web_search.asked("search for the file report") is None
    assert web_search.asked("what time is it") is None


def test_parses_results_and_drops_adverts():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text=LITE_PAGE)))
    found = web_search.results("gold", client)
    assert [r["url"] for r in found] == ["https://example.com/gold", "https://www.news.example/markets"]
    assert found[0]["snippet"] == "Gold is 250 SAR per gram."


def test_answer_names_its_sources():
    def ollama(request):
        assert "Gold is 250" in json.loads(request.content)["prompt"]
        return httpx.Response(200, json={"response": "Gold is 250 SAR a gram."})
    client = httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(ollama))
    found = [{"title": "Gold", "url": "https://www.example.com/a", "snippet": "Gold is 250 SAR per gram."}]
    assert web_search.answer("gold price", found, "model", client).endswith("Sources: example.com")


def test_nothing_runs_without_approval():
    assert web_search.search("search for gold", approve=lambda kind, query: False) is None


def test_deep_search_allows_only_web_tools():
    seen = {}
    def runner(args, **kwargs):
        seen["args"] = args
        return SimpleNamespace(stdout=json.dumps({"result": "An answer."}))
    assert web_search.deep("python release", runner=runner) == "An answer."
    assert seen["args"][seen["args"].index("--allowedTools") + 1] == "WebSearch,WebFetch"


@pytest.fixture
def notifier(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"to_email": "owner@example.com", "to_phone": "+15550000000",
                                    "email": {"from": "bot@example.com", "app_password": "x"},
                                    "whatsapp": {"callmebot_apikey": "k"}}), encoding="utf-8")
    return notify.Notifier(settings, daily_cap=2)


class FakeSMTP:
    def __init__(self):
        self.sent = []
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
    def login(self, user, password):
        pass
    def send_message(self, message):
        self.sent.append(message)


def test_email_goes_only_to_the_owner_and_the_log_keeps_no_text(notifier):
    smtp = FakeSMTP()
    assert notifier.send("hello there", "email", smtp=smtp) == {"sent": "email"}
    assert smtp.sent[0]["To"] == "owner@example.com"
    assert "hello" not in notifier.log_path.read_text(encoding="utf-8")


def test_whatsapp_uses_the_owner_number(notifier):
    seen = {}
    def gateway(request):
        seen["phone"] = request.url.params["phone"]
        return httpx.Response(200, text="Message queued")
    notifier.send("hi", "whatsapp", client=httpx.Client(transport=httpx.MockTransport(gateway)))
    assert seen["phone"] == "+15550000000"


def test_daily_cap_and_missing_setup(notifier, tmp_path):
    notifier.send("1", "email", smtp=FakeSMTP())
    notifier.send("2", "email", smtp=FakeSMTP())
    with pytest.raises(notify.NotifyRefused, match="daily_cap"):
        notifier.send("3", "email", smtp=FakeSMTP())
    empty = notify.Notifier(tmp_path / "missing.json")
    assert empty.ready() == {"email": False, "whatsapp": False}
    with pytest.raises(notify.NotifyRefused, match="email_not_set_up"):
        empty.send("x", "email")
