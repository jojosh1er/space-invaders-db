#!/usr/bin/env python3
"""
Test hors ligne du filtre de precision Nominatim (geolocate_missing.py).

Cas du 21/12/2026 : BDA_03 (« rte Fee ae bas eee ») et BDA_08
(« eI aaa ana AUT ANB ver ») ont ete geocodes sur « Bermuda », l'ile entiere,
et notes medium. Le chemin OCR exige desormais le niveau rue (place_rank 26) ;
Vision, qui geocode volontairement des quartiers, n'est pas filtre.

Les reponses Nominatim sont simulees : aucun appel reseau.

Usage :  python3 scripts/test_ocr_precision.py      (ou pytest)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import geolocate_missing as gm  # noqa: E402

# Formes reelles des reponses Nominatim (format=json, addressdetails=1)
BERMUDA_ISLAND = {"lat": "32.3040", "lon": "-64.7563", "class": "place", "type": "island",
                  "addresstype": "island", "place_rank": 17, "display_name": "Bermuda"}
HAMILTON_CITY = {"lat": "32.2943", "lon": "-64.7853", "class": "place", "type": "city",
                 "addresstype": "city", "place_rank": 16, "display_name": "Hamilton, Bermuda"}
FRONT_STREET = {"lat": "32.2919", "lon": "-64.7820", "class": "highway", "type": "primary",
                "addresstype": "road", "place_rank": 26,
                "display_name": "Front Street, Hamilton, Bermuda"}
PEMBROKE_PARISH = {"lat": "32.3010", "lon": "-64.7900", "class": "boundary",
                   "type": "administrative", "addresstype": "county", "place_rank": 12,
                   "display_name": "Pembroke Parish, Bermuda"}
NO_RANK_ISLAND = {k: v for k, v in BERMUDA_ISLAND.items() if k != "place_rank"}
NO_RANK_SHOP = {"lat": "32.3270", "lon": "-64.8340", "class": "shop", "type": "gift",
                "display_name": "Gift Shop, Dockyard, Bermuda"}

ocr = gm.ImageOCRAnalyzer(verbose=False)


def pick(results, min_rank):
    return ocr._pick_best_nominatim_result(results, "BDA", min_rank)


def test_island_rejected_at_street_level():
    assert pick([BERMUDA_ISLAND], 26) is None


def test_city_and_parish_rejected_at_street_level():
    assert pick([HAMILTON_CITY], 26) is None
    assert pick([PEMBROKE_PARISH], 26) is None


def test_street_accepted():
    geo = pick([BERMUDA_ISLAND, FRONT_STREET], 26)
    assert geo and abs(geo["lat"] - 32.2919) < 1e-6


def test_without_rank_uses_type():
    assert pick([NO_RANK_ISLAND], 26) is None
    assert pick([NO_RANK_SHOP], 26) is not None


def test_vision_path_unchanged():
    # Sans min_place_rank (appels Vision), un quartier ou une ville reste accepte.
    assert pick([HAMILTON_CITY], None) is not None
    assert pick([BERMUDA_ISLAND], None) is not None


def test_ocr_analyze_requires_street_level(monkeypatch=None):
    # Le chemin OCR complet, Tesseract et telechargement simules.
    calls = []

    class Stub(gm.ImageOCRAnalyzer):
        def download_image(self, url):
            return object()

        def extract_text_with_preprocessing(self, image, lang="eng"):
            return {"rte Fee ae bas eee"}

        def find_addresses_in_text(self, text, city_name=None, city_code=None):
            return ["rte Fee ae bas eee, Bermuda"]

        def geocode_address(self, address, city_code=None, min_place_rank=None):
            calls.append(min_place_rank)
            return self._pick_best_nominatim_result([BERMUDA_ISLAND], city_code, min_place_rank)

    saved = (gm.TESSERACT_AVAILABLE, gm.PIL_AVAILABLE)
    gm.TESSERACT_AVAILABLE, gm.PIL_AVAILABLE = True, True
    try:
        res = Stub().analyze("http://example.invalid/x.jpg", "Bermuda", "BDA")
    finally:
        gm.TESSERACT_AVAILABLE, gm.PIL_AVAILABLE = saved
    assert calls == [26], calls
    assert res["found"] is False, res


def test_bermuda_country_filter():
    # 'bm' doit etre transmis a Nominatim (countrycodes) pour les Bermudes.
    seen = {}

    class Resp:
        status_code = 200

        @staticmethod
        def json():
            return []

    def fake_get(url, params=None, headers=None, timeout=None):
        seen.setdefault("countrycodes", params.get("countrycodes"))
        return Resp()

    saved_get, saved_sleep = gm.requests.get, gm.time.sleep
    gm.requests.get, gm.time.sleep = fake_get, (lambda s: None)
    try:
        ocr.geocode_address("Front Street", city_code="BDA", min_place_rank=26)
    finally:
        gm.requests.get, gm.time.sleep = saved_get, saved_sleep
    assert seen.get("countrycodes") == "bm", seen


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print(f"OK  {t.__name__}")
    print(f"{len(tests)} tests passes")
