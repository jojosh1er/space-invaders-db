#!/usr/bin/env python3
"""
Test hors ligne de update_from_csv.py : lecture de l'adresse et géocodage
inverse (Nominatim simulé, aucun appel réseau).

Lignes réelles du 21/12/2026 (corrections_manuelles_BDA_LAP.csv), adresses
collées depuis Plans sur trois lignes, fins de ligne mixtes CRLF/LF.

Usage :  python3 scripts/test_update_from_csv.py      (ou pytest)
"""
import contextlib
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_from_csv as u  # noqa: E402

CSV_TEXT = (
    "# Remplir lat;lng (point decimal) pour les invaders localises.;;;;;;;;\r\n"
    "invader_id;lat;lng;source_indice;adresse_lue;priorite;motif;position_actuelle;adresse_actuelle;photo_lieu\r\n"
    "LAP_87;;;;;1;position partagee;66.50227,25.73033;~Rovaniemi centre, Lapland;x\r\n"
    'PA_1599;48.851582;2.310667;;"37 Avenue Duquesne\n75007 Paris\nFrance";1;nouveau;48.85261,2.30744;Avenue Duquesne;x\r\n'
    'PA_1600;48.855746;2.357374;;"21 Rue François Miron\n75004 Paris\nFrance";1;nouveau;48.85593,2.35531;Rue François Miron;x\r\n'
    'PA_1601;48.855203; 2.357982;;"6 Rue de Jouy\n75004 Paris\nFrance";1;nouveau;48.85508,2.36166;Rue de Sévigné;x\r\n'
    "PA_1700;48.85;2.35;;;1;sans adresse;;;x\r\n"
)


def master():
    return [
        {"id": "PA_1599", "lat": 48.8526, "lng": 2.3074, "address": "Avenue Duquesne, 75007 Paris × Avenue de Lowendal"},
        {"id": "PA_1600", "lat": 48.8559, "lng": 2.3553, "address": "Rue François Miron, 75004 Paris"},
        {"id": "PA_1601", "lat": 48.8550, "lng": 2.3616, "address": "Rue de Sévigné, 75004 Paris"},
        {"id": "PA_1700", "lat": 48.80, "lng": 2.30, "address": "Ancienne adresse Vision"},
        {"id": "BDA_01", "lat": 32.3, "lng": -64.8, "address": "Bonefish Bar & Grill"},
    ]


def read_fixture(text=CSV_TEXT):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "c.csv"
        p.write_bytes(text.encode("utf-8"))
        return u.read_rows(p)


class Resp:
    def __init__(self, payload, status=200):
        self.status_code, self._p = status, payload

    def json(self):
        return self._p


JOUY = {"address": {"house_number": "16", "road": "Rue de Jouy", "postcode": "75004",
                    "city": "Paris", "country": "France", "country_code": "fr"}}
BDA = {"address": {"road": "Front Street", "town": "Hamilton", "postcode": "HM 12",
                   "country": "Bermuda", "country_code": "bm"}}


def run(rows, db, **kw):
    with contextlib.redirect_stdout(io.StringIO()):
        return u.apply_rows(db, rows, sleep=lambda s: None, **kw)


def test_reads_multiline_address_and_skips_empty_rows():
    rows, warnings = read_fixture()
    by = {r["id"]: r for r in rows}
    assert set(by) == {"PA_1599", "PA_1600", "PA_1601", "PA_1700"}, by
    assert by["PA_1601"]["address"] == "6 Rue de Jouy, 75004 Paris"
    assert by["PA_1600"]["address"] == "21 Rue François Miron, 75004 Paris"
    assert by["PA_1601"]["lng"] == 2.357982
    assert by["PA_1700"]["address"] == ""
    assert any("LAP_87" in w for w in warnings)


def test_three_column_csv_still_works():
    rows, _ = read_fixture("PA_1577;48.894069;2.386794;;;;\n")
    assert rows == [{"id": "PA_1577", "lat": 48.894069, "lng": 2.386794, "address": ""}]


def test_bom_from_excel():
    rows, _ = read_fixture("\ufeff" + CSV_TEXT)
    assert len(rows) == 4


def test_apply_sets_manual_address_and_keeps_previous():
    rows, _ = read_fixture()
    db = master()
    run(rows, db, apply=True, get=lambda *a, **k: Resp(JOUY))
    x = next(i for i in db if i["id"] == "PA_1601")
    assert x["address"] == "6 Rue de Jouy, 75004 Paris"
    assert x["address_source"] == "manual"
    assert x["address_previous"] == "Rue de Sévigné, 75004 Paris"
    assert (x["lat"], x["lng"], x["geo_source"], x["geo_locked"]) == (48.855203, 2.357982, "manual", True)


def test_missing_address_uses_reverse_geocode():
    rows, _ = read_fixture()
    db = master()
    calls = []
    run(rows, db, apply=True, get=lambda *a, **k: calls.append(k.get("params")) or Resp(JOUY))
    x = next(i for i in db if i["id"] == "PA_1700")
    assert x["address"] == "16 Rue de Jouy, 75004 Paris"
    assert x["address_source"] == "reverse_geocode"
    assert x["address_previous"] == "Ancienne adresse Vision"
    assert len(calls) == 1, "seule la ligne sans adresse interroge Nominatim"


def test_reverse_failure_or_disabled_clears_address():
    rows, _ = read_fixture()
    db = master()
    run(rows, db, apply=True, get=lambda *a, **k: Resp({}, status=503))
    x = next(i for i in db if i["id"] == "PA_1700")
    assert x["address"] == "" and "address_source" not in x
    assert x["address_previous"] == "Ancienne adresse Vision"
    db = master()
    run(rows, db, apply=True, reverse=False)
    assert next(i for i in db if i["id"] == "PA_1700")["address"] == ""


def test_dry_run_writes_nothing():
    rows, _ = read_fixture()
    db = master()
    run(rows, db, apply=False, get=lambda *a, **k: Resp(JOUY))
    assert db == master()


def test_format_reverse_outside_france():
    assert u.format_reverse(BDA) == "Front Street, HM 12 Hamilton, Bermuda"
    assert u.format_reverse(JOUY) == "16 Rue de Jouy, 75004 Paris"
    assert u.format_reverse({}) == ""


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print(f"OK  {t.__name__}")
    print(f"{len(tests)} tests passes")
