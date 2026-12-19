#!/usr/bin/env python3
"""
Test hors ligne de parse_cities_html (update_from_spotter.py).

La fixture reproduit le HTML SERIALISE de villes.php tel que le rend
page.content() : le site ecrit href="javascript:envoi("BDA")", et la
serialisation transforme les guillemets internes en &quot;. C'est ce qui
rendait --discover-new muet (constate le 2026-12-19, Bermudes / BDA).

Usage :  python scripts/test_discover_cities.py      (ou pytest)
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_from_spotter import parse_cities_html  # noqa: E402

FIXTURE = """
<html><body>
<a href="javascript:envoi(&quot;SP&quot;)">São Paulo</a> (52 / 52)<br>
<img src="nav/drap_Bermudes.png"> Bermudes<br>
<a href="javascript:envoi(&quot;BDA&quot;)"><img src="nav/drap_Bermudes.png"></a>
<a href="javascript:envoi(&quot;BDA&quot;)">Bermuda</a> (47 / 47)<br>
<a href="javascript:envoi(&quot;BT&quot;)">Bhutan</a> (11 / 11)<br>
<a href='javascript:envoi("PA")'>Paris</a><br>
<a href="#" onclick="envoi('SPACE')">Space</a><br>
</body></html>
"""

# Ancienne regex (Pattern 1), conservee ici pour prouver la regression.
OLD_PATTERN_1 = r'javascript:envoi\([\'"]([A-Za-z0-9_]+)[\'"]\)'


def test_old_regex_misses_serialized_quotes():
    serialized_only = FIXTURE.split("<a href='javascript")[0]
    assert re.findall(OLD_PATTERN_1, serialized_only, re.IGNORECASE) == []


def test_bermuda_discovered_with_name():
    found = parse_cities_html(FIXTURE)
    assert found.get("BDA") == "Bermuda", found


def test_flag_link_does_not_erase_name():
    # Le lien drapeau (sans texte) precede le lien nomme : le nom doit gagner.
    assert parse_cities_html(FIXTURE)["BDA"] == "Bermuda"


def test_all_quote_styles():
    found = parse_cities_html(FIXTURE)
    assert set(found) == {"SP", "BDA", "BT", "PA", "SPACE"}, found
    assert found["SP"] == "São Paulo"
    assert found["PA"] == "Paris"
    assert found["SPACE"] == "Space"


def test_empty_input():
    assert parse_cities_html("") == {}
    assert parse_cities_html(None) == {}


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print(f"OK  {t.__name__}")
    print(f"{len(tests)} tests passes")
