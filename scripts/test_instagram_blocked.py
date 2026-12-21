#!/usr/bin/env python3
"""
Test hors ligne de l'arret explicite quand Instagram bloque la recherche
(instagram_context_enricher.py). Aucun appel reseau : les reponses HTTP sont
simulees.

Cas du 19/12/2026 : l'API repondait HTTP 200 + {"status": "fail"} et le batch
comptait des « aucun post » ; meme #paris renvoyait 0 resultat.

Usage :  python3 scripts/test_instagram_blocked.py      (ou pytest)
"""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# instagrapi / dotenv ne sont pas necessaires pour ce test : bouchons s'ils
# manquent (sur le Mac ils sont installes, les vrais modules sont utilises).
for name, attrs in {
    "dotenv": {"load_dotenv": lambda *a, **k: None},
    "instagrapi": {"Client": object},
    "instagrapi.exceptions": {"LoginRequired": Exception, "ChallengeRequired": Exception},
}.items():
    try:
        __import__(name)
    except ImportError:
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules[name] = mod

import instagram_context_enricher as ice  # noqa: E402


class FakeResp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = {}
        self.text = str(payload)

    def json(self):
        return self._payload


FAIL = {"message": "Une erreur s'est produite. Veuillez réessayer.",
        "status": "fail", "status_code": 400}
ONE_POST = {"status": "ok", "sections": [
    {"layout_content": {"medias": [{"media": {"pk": "1", "caption": {"text": "x"}}}]}}]}


def with_fake_http(post_payload, fn):
    import requests
    saved = (requests.Session.get, requests.Session.post, ice.time.sleep)

    def fake_get(self, url, *a, **k):
        self.cookies.set("csrftoken", "tok")
        return FakeResp(200, {})

    def fake_post(self, url, *a, **k):
        return FakeResp(200, post_payload)

    requests.Session.get, requests.Session.post = fake_get, fake_post
    ice.time.sleep = lambda s: None
    try:
        return fn()
    finally:
        requests.Session.get, requests.Session.post, ice.time.sleep = saved


def test_status_fail_raises():
    try:
        with_fake_http(FAIL, lambda: ice._web_search_hashtag("sid", "PA_1228", 5))
    except ice.InstagramBlocked as e:
        assert "status=fail" in str(e)
    else:
        raise AssertionError("status=fail doit lever InstagramBlocked")


def test_normal_response_still_parsed():
    medias = with_fake_http(ONE_POST, lambda: ice._web_search_hashtag("sid", "PA_1228", 5))
    assert len(medias) >= 1


def _run_batch_with(payload, tmp):
    master = [{"id": "BDA_07", "city": "BDA", "geo_source": "city_center"}]
    cache = tmp / "instagram_cache.json"
    master_path = tmp / "invaders_master.json"
    master_path.write_text("[]", encoding="utf-8")
    saved = (ice.load_master, ice.find_master_json, ice.get_client, ice.fetch_invader_posts)
    fetched = []
    ice.load_master = lambda: master
    ice.find_master_json = lambda: master_path
    ice.get_client = lambda: object()
    ice.fetch_invader_posts = lambda cl, i: fetched.append(i) or []
    args = types.SimpleNamespace(retry_low_confidence=False, city=None, limit=None,
                                 dry_run=False, verbose=False, no_vision=True,
                                 min_cache_age_days=30)
    try:
        with_fake_http(payload, lambda: ice.run_batch(args))
    finally:
        ice.load_master, ice.find_master_json, ice.get_client, ice.fetch_invader_posts = saved
    return fetched, cache


def test_batch_stops_before_any_invader_when_canary_blocked():
    import io, contextlib, tempfile
    with tempfile.TemporaryDirectory() as d:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fetched, cache = _run_batch_with(FAIL, Path(d))
        assert fetched == [], fetched
        assert not cache.exists(), "le cache ne doit pas etre ecrit"
        assert "bloquée" in out.getvalue()


def test_batch_runs_when_canary_ok():
    import io, contextlib, tempfile
    with tempfile.TemporaryDirectory() as d:
        with contextlib.redirect_stdout(io.StringIO()):
            fetched, _ = _run_batch_with(ONE_POST, Path(d))
        assert fetched == ["BDA_07"], fetched


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print(f"OK  {t.__name__}")
    print(f"{len(tests)} tests passes")
