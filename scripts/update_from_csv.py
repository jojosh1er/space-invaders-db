#!/usr/bin/env python3
"""
update_from_csv.py
──────────────────
Met à jour invaders_master.json à partir d'un CSV de coordonnées manuelles.

Format CSV (séparateur ';', avec ou sans en-tête, lignes '#' ignorées) :
    invader_id;lat;lng
    PA_1228;48.856234;2.352890

Avec en-tête, une colonne d'adresse est lue si elle existe
(adresse_lue, address ou adresse) :
    invader_id;lat;lng;source_indice;adresse_lue;...
    PA_1601;48.855203;2.357982;;6 Rue de Jouy, 75004 Paris

Adresse de l'invader après import :
  - adresse saisie dans le CSV          -> address_source = 'manual'
  - sinon, géocodage inverse Nominatim  -> address_source = 'reverse_geocode'
    (numéro le plus proche : peut différer de quelques numéros)
  - sinon (--no-reverse ou échec)       -> adresse vidée
Dans tous les cas l'adresse précédente est gardée dans address_previous.

POURQUOI : jusqu'au 21/12/2026 seules lat/lng étaient importées ; PA_1601,
replacé rue de Jouy, affichait encore « Rue de Sévigné » lue par Vision.

Usage :
    python3 scripts/update_from_csv.py corrections.csv                  # dry-run
    python3 scripts/update_from_csv.py corrections.csv --apply          # écrit le master
    python3 scripts/update_from_csv.py corrections.csv --apply --no-reverse
"""

import csv
import json
import sys
import time
import shutil
import argparse
from pathlib import Path
from datetime import datetime

MASTER_FILE = Path("data/invaders_master.json")
HEADER_FIRST_CELLS = ('invader_id', 'id', 'invader')
ADDRESS_COLUMNS = ('adresse_lue', 'address', 'adresse')
NOMINATIM_REVERSE = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "InvaderHunter/5.0 (update_from_csv)"


def normalize_address(raw):
    """
    Adresse collée depuis Plans/Maps (plusieurs lignes, pays en fin) ->
    format du master : « 6 Rue de Jouy, 75004 Paris ».
    """
    if not raw:
        return ''
    parts = [p.strip() for p in raw.replace('\r', '\n').split('\n')]
    parts = [p for p in parts if p]
    if len(parts) > 1 and parts[-1].lower() in ('france', 'frankrijk', 'frankreich'):
        parts = parts[:-1]
    text = ', '.join(parts)
    return ' '.join(text.split())


def read_rows(csv_path):
    """Lit le CSV. Retourne (rows, warnings) ; row = {id, lat, lng, address}."""
    rows, warnings = [], []
    addr_col = None
    with open(csv_path, newline='', encoding='utf-8-sig') as f:
        reader = csv.reader(f, delimiter=';')
        for row in reader:
            line = reader.line_num
            if not row or not row[0].strip() or row[0].strip().startswith('#'):
                continue
            first = row[0].strip().lower()
            if first in HEADER_FIRST_CELLS:
                header = [c.strip().lower() for c in row]
                addr_col = next((header.index(c) for c in ADDRESS_COLUMNS if c in header), None)
                continue
            if len(row) < 3:
                warnings.append(f"⚠️  Ligne {line} ignorée (moins de 3 colonnes) : {row}")
                continue
            inv_id = row[0].strip().upper().replace('-', '_')
            try:
                lat = float(row[1].strip().replace(',', '.'))
                lng = float(row[2].strip().replace(',', '.'))
            except ValueError:
                warnings.append(f"⚠️  Ligne {line} ignorée (coordonnées vides ou invalides) : {inv_id}")
                continue
            address = ''
            if addr_col is not None and addr_col < len(row):
                address = normalize_address(row[addr_col])
            rows.append({'id': inv_id, 'lat': lat, 'lng': lng, 'address': address})
    return rows, warnings


def format_reverse(data):
    """Réponse Nominatim reverse -> « 16 Rue de Jouy, 75004 Paris »."""
    a = (data or {}).get('address') or {}
    street = ' '.join(x for x in (a.get('house_number'), a.get('road') or a.get('pedestrian')
                                  or a.get('footway') or a.get('square')) if x)
    place = a.get('city') or a.get('town') or a.get('village') or a.get('municipality') or ''
    locality = ' '.join(x for x in (a.get('postcode'), place) if x)
    parts = [p for p in (street, locality) if p]
    if not parts:
        return ''
    if a.get('country_code') and a['country_code'] != 'fr' and a.get('country'):
        parts.append(a['country'])
    return ', '.join(parts)


def reverse_geocode(lat, lng, get=None, sleep=time.sleep):
    """Adresse la plus proche via Nominatim ; '' en cas d'échec. 1 req/s max."""
    if get is None:
        import requests
        get = requests.get
    try:
        resp = get(NOMINATIM_REVERSE,
                   params={'lat': lat, 'lon': lng, 'format': 'json', 'zoom': 18,
                           'addressdetails': 1},
                   headers={'User-Agent': USER_AGENT}, timeout=15)
        sleep(1.1)
        if resp.status_code != 200:
            return ''
        return format_reverse(resp.json())
    except Exception:
        return ''


def apply_rows(db, rows, apply=False, reverse=True, get=None, sleep=time.sleep, verbose=True):
    """Applique les corrections sur db (liste). Retourne (updated_ids, not_found_ids)."""
    index = {}
    for i, inv in enumerate(db):
        inv_id = inv.get('id') or inv.get('name') or ''
        index[inv_id.strip().upper().replace('-', '_')] = i

    updated, not_found = [], []
    for row in rows:
        inv_id = row['id']
        if inv_id not in index:
            not_found.append(inv_id)
            print(f"❌ Non trouvé dans le master : {inv_id}")
            continue

        idx = index[inv_id]
        inv = db[idx]
        old_lat, old_lng = inv.get('lat'), inv.get('lng')
        old_src = inv.get('geo_source', 'N/A')
        old_addr = inv.get('address') or ''

        if row['address']:
            new_addr, addr_src = row['address'], 'manual'
        elif reverse:
            new_addr = reverse_geocode(row['lat'], row['lng'], get=get, sleep=sleep)
            addr_src = 'reverse_geocode' if new_addr else None
        else:
            new_addr, addr_src = '', None

        if apply:
            db[idx]['lat']            = row['lat']
            db[idx]['lng']            = row['lng']
            db[idx]['geo_source']     = 'manual'
            db[idx]['geo_confidence'] = 'high'
            db[idx]['geo_locked']     = True
            db[idx]['geo_lock_date']  = datetime.now().isoformat()
            db[idx]['geo_lock_reason']= 'manual_csv'
            db[idx]['location_unknown']    = False
            db[idx]['geo_search_exhausted']= False
            if old_addr and old_addr != new_addr:
                db[idx]['address_previous'] = old_addr
            db[idx]['address'] = new_addr
            if addr_src:
                db[idx]['address_source'] = addr_src
            else:
                db[idx].pop('address_source', None)

        updated.append(inv_id)
        if verbose or not apply:
            print(f"  {'✅' if apply else '🔍'} {inv_id}")
            print(f"      lat: {old_lat} → {row['lat']}")
            print(f"      lng: {old_lng} → {row['lng']}")
            print(f"      adresse: {old_addr or '(vide)'} → {new_addr or '(vide)'}"
                  f"{' [' + addr_src + ']' if addr_src else ''}")
            print(f"      source: {old_src} → manual/high/locked")
    return updated, not_found


def main():
    parser = argparse.ArgumentParser(description="Met à jour le master JSON depuis un CSV GPS")
    parser.add_argument('csv_file', help='Fichier CSV (invader_id;lat;lng[;...;adresse_lue])')
    parser.add_argument('--apply', action='store_true', help='Écrire les modifications (sans = dry-run)')
    parser.add_argument('--no-reverse', action='store_true',
                        help="Sans adresse dans le CSV : ne pas géocoder à l'envers (adresse vidée)")
    parser.add_argument('--verbose', '-v', action='store_true')
    args = parser.parse_args()

    csv_path = Path(args.csv_file)
    if not csv_path.exists():
        print(f"❌ CSV non trouvé : {csv_path}")
        sys.exit(1)
    if not MASTER_FILE.exists():
        print(f"❌ Master non trouvé : {MASTER_FILE}")
        sys.exit(1)

    rows, warnings = read_rows(csv_path)
    if args.verbose:
        for w in warnings:
            print(w)
    elif warnings:
        print(f"ℹ️  {len(warnings)} lignes sans coordonnées ignorées (--verbose pour le détail)")
    if not rows:
        print("❌ Aucune ligne valide dans le CSV")
        sys.exit(1)
    print(f"📋 {len(rows)} entrées lues depuis {csv_path}")

    with open(MASTER_FILE, encoding='utf-8-sig') as f:
        db = json.load(f)

    updated, not_found = apply_rows(db, rows, apply=args.apply, reverse=not args.no_reverse,
                                    verbose=args.verbose)

    print()
    if args.apply:
        print(f"✅ {len(updated)} invaders mis à jour")
    else:
        print(f"🔍 {len(updated)} invaders à mettre à jour (dry-run)")
    if not_found:
        print(f"❌ {len(not_found)} IDs non trouvés : {', '.join(not_found)}")

    if args.apply and updated:
        backup = MASTER_FILE.with_suffix(
            f".backup.{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        shutil.copy(MASTER_FILE, backup)
        print(f"💾 Backup → {backup}")
        with open(MASTER_FILE, 'w', encoding='utf-8') as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        print(f"✅ {MASTER_FILE} mis à jour")
    elif not args.apply:
        print("\n💡 Relancez avec --apply pour appliquer les changements")


if __name__ == '__main__':
    main()
