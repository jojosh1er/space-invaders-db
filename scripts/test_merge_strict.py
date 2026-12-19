#!/usr/bin/env python3
"""
Test hors ligne de merge_with_updated(strict=...) (geolocate_missing.py).

Cas tires du 19/12/2026 : en CI, un retry pouvait remplacer une position BDA
remise en file par le centre de Hamilton, a confiance egale ('low' = 'low').

Usage :  python3 scripts/test_merge_strict.py      (ou pytest)
"""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from geolocate_missing import merge_with_updated  # noqa: E402

HAMILTON = (32.2949, -64.7830)


def entry(id_, lat, lng, source, conf, **kw):
    d = {"id": id_, "city": id_.split("_")[0], "lat": lat, "lng": lng,
         "geo_source": source, "geo_confidence": conf}
    d.update(kw)
    return d


def run_merge(master, geolocated, strict):
    with tempfile.TemporaryDirectory() as tmp:
        m, g = Path(tmp) / "master.json", Path(tmp) / "geo.json"
        m.write_text(json.dumps(master), encoding="utf-8")
        g.write_text(json.dumps(geolocated), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            merge_with_updated(str(g), updated_file=str(m), strict=strict)
        return {x["id"]: x for x in json.loads(m.read_text(encoding="utf-8"))}


# Position BDA remise en file, et le repli centre-ville que la CI produit
# quand elle ne trouve rien (geolocate_missing, "Fallback 3").
QUEUED = entry("BDA_07", 32.30223, -64.77411, "vision_district", "low", location_unknown=True)
FALLBACK = entry("BDA_07", *HAMILTON, "city_center", "low",
                 location_unknown=False, geo_search_exhausted=True)


def test_strict_fallback_never_overwrites_real_position():
    out = run_merge([QUEUED], [FALLBACK], strict=True)["BDA_07"]
    assert (out["lat"], out["lng"]) == (32.30223, -64.77411), out
    assert out["geo_source"] == "vision_district"


def test_strict_failed_retry_marks_exhausted_keeps_queue_flag():
    out = run_merge([QUEUED], [FALLBACK], strict=True)["BDA_07"]
    assert out["geo_search_exhausted"] is True
    assert out.get("geo_search_date")
    # L'enrichisseur Instagram selectionne sur location_unknown : il doit rester.
    assert out["location_unknown"] is True


def test_strict_equal_tier_keeps_original():
    other = entry("BDA_07", 32.25, -64.82, "vision", "low", location_unknown=False)
    out = run_merge([QUEUED], [other], strict=True)["BDA_07"]
    assert (out["lat"], out["lng"]) == (32.30223, -64.77411), out
    assert out["geo_search_exhausted"] is True


def test_strict_better_tier_is_accepted():
    better = entry("BDA_07", 32.2933, -64.7849, "vision", "medium",
                   location_unknown=False, geo_search_exhausted=False)
    out = run_merge([QUEUED], [better], strict=True)["BDA_07"]
    assert (out["lat"], out["lng"]) == (32.2933, -64.7849)
    assert out["geo_confidence"] == "medium"
    assert out["location_unknown"] is False


def test_strict_real_position_replaces_city_center_at_equal_tier():
    # Cas PA_1599 : pose au centre de Paris, la CI trouve une vraie position.
    at_center = entry("PA_1599", 48.8566, 2.3522, "city_center", "low")
    found = entry("PA_1599", 48.8526, 2.3074, "vision", "low")
    out = run_merge([at_center], [found], strict=True)["PA_1599"]
    assert (out["lat"], out["lng"]) == (48.8526, 2.3074)


def test_strict_zero_coords_always_replaced():
    zero = entry("LAP_99", 0, 0, "unknown", None)
    found = entry("LAP_99", 67.0, 25.0, "vision", "low")
    out = run_merge([zero], [found], strict=True)["LAP_99"]
    assert (out["lat"], out["lng"]) == (67.0, 25.0)


def test_strict_untouched_entry_not_marked():
    # Une entree deja bien placee, ni en file ni au centre : rien a marquer.
    good = entry("PA_1", 48.85, 2.35, "vision", "medium")
    worse = entry("PA_1", 48.86, 2.36, "vision", "low")
    out = run_merge([good], [worse], strict=True)["PA_1"]
    assert (out["lat"], out["lng"]) == (48.85, 2.35)
    assert not out.get("geo_search_exhausted")


def test_local_mode_unchanged_equal_tier_replaces():
    # Comportement local inchange (requeue compte dessus).
    other = entry("BDA_07", 32.25, -64.82, "vision", "low", location_unknown=False)
    out = run_merge([QUEUED], [other], strict=False)["BDA_07"]
    assert (out["lat"], out["lng"]) == (32.25, -64.82)


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print(f"OK  {t.__name__}")
    print(f"{len(tests)} tests passes")
