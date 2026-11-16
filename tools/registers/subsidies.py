"""Subsidies van het Rijk (Rijksfinanciën, 'Financiële instrumenten') — uitgave ophalen en lezen
(eigenaar 2026-11-16: "bouw alles", geldregisters voor 'Wie betaalt').

Het ministerie van Financiën publiceert op rijksfinancien.nl per begrotingsjaar wie geld van het
Rijk kreeg: per regel het begrotingshoofdstuk, het artikel, het instrument (subsidie, bijdrage,
bekostiging, lening), de regeling, de ontvanger met KvK-nummer, rechtsvorm en plaats, en het bedrag
(× € 1.000). Natuurlijke personen staan er geanonimiseerd in. Eén bestand voor 2017–2024 (2026-11-16):
https://www.rijksfinancien.nl/sites/default/files/bestanden/open_data/Financiele_instrumenten_2017-2024.csv
(het oude adres gaf in oktober 404). De bewaarde uitgave is dat bestand zelf
(data/registers/subsidies/subsidies_<datum>.csv + .sha256 + .json met de vindplaats).

Alleen het instrument 'Subsidies (regelingen)' telt: een bijdrage aan een medeoverheid, zbo of
agentschap en de bekostiging van onderwijs zijn de structuur van de staat, geen financiering van
een organisatie buiten de staat. Een record is één ontvanger bij één begrotingshoofdstuk (dus bij
één ministerie), over alle jaren: sleutel 'sub:<hoofdstuk>:kvk<nummer>:<hash van de naam>' (zonder
KvK-nummer 'sub:<hoofdstuk>:<hash>'; instituten van één rechtspersoon delen een KvK-nummer). De
recordregel (het citaat in het model) noemt het hoofdstuk, de
ontvanger met KvK-nummer en plaats, het bedrag per jaar en de grootste regelingen; scripts/
registercheck.py leidt haar opnieuw af uit de bewaarde uitgave.

Geen schrijfacties op het model (dat doet subsidies_naar_model.py via de REST-API).

    python3 tools/registers/subsidies.py haal
    python3 tools/registers/subsidies.py lees [--uitgave JJJJ-MM-DD]
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, _afkorting, download, schoon, sha256_bestand, sleutel  # noqa: E402

BRON = "subsidies"
MAP = DATA / BRON
URL = ("https://www.rijksfinancien.nl/sites/default/files/bestanden/open_data/"
       "Financiele_instrumenten_2017-2024.csv")
PAGINA = "https://www.rijksfinancien.nl/open-data/Financi%C3%ABle%20Instrumenten"
UITGEVER = "Ministerie van Financiën (Rijksfinanciën)"
TITEL = "Rijksfinanciën, Financiële instrumenten {jaren} (uitgave {uitgave})"
INSTRUMENT = "Subsidies (regelingen)"
KOLOMMEN = ("Begrotingsjaar", "Begrotingshoofdstuk", "Begrotingsnaam", "Instrument", "Regeling", "Ontvanger",
            "Bedrag (x1000)", "KVKnummer", "Rechtsvorm", "Plaats")
MIN_RIJEN = 100000          # minder = een halve download; zo'n uitgave lezen we niet
MAX_REGELINGEN = 3          # de grootste regelingen in de recordregel
# Geanonimiseerde ontvangers en natuurlijke personen komen nooit in een record
ANONIEM = re.compile(r"^geanonimiseerde ontvanger", re.I)
PRIVÉ_RECHTSVORM = re.compile(r"natuurlijk persoon|eenmanszaak", re.I)

# Begrotingshoofdstuk → het ministerie dat de subsidie verstrekt (oo-id in het register van
# overheidsorganisaties). Met de hand nagelopen tegen de Rijksbegroting (2026-11-16):
# IV Koninkrijksrelaties en XVIII Wonen en Rijksdienst vallen onder BZK, XVII (Buitenlandse Handel en
# Ontwikkelingssamenwerking) onder Buitenlandse Zaken, het Mobiliteits-/Infrastructuurfonds (A) en
# het Deltafonds (J) onder IenW, het Diergezondheidsfonds (F) onder LNV, het
# Defensiematerieelbegrotingsfonds (K) onder Defensie. Gemeente-, Provincie- en BES-fonds (B, C, H)
# zijn geld voor medeoverheden: niet.
MINISTERIES = {
    "III": ("Algemene Zaken", "123"),
    "IV": ("Binnenlandse Zaken en Koninkrijksrelaties", "9632"),
    "V": ("Buitenlandse Zaken", "2515"),
    "VI": ("Justitie en Veiligheid", "11906"),
    "VII": ("Binnenlandse Zaken en Koninkrijksrelaties", "9632"),
    "VIII": ("Onderwijs, Cultuur en Wetenschap", "71852"),
    "IX": ("Financiën", "68820"),
    "X": ("Defensie", "4958"),
    "XII": ("Infrastructuur en Waterstaat", "112773"),
    "XIII": ("Economische Zaken", "10621"),
    "XIV": ("Landbouw, Visserij, Voedselzekerheid en Natuur", "22387697"),
    "XV": ("Sociale Zaken en Werkgelegenheid", "19087"),
    "XVI": ("Volksgezondheid, Welzijn en Sport", "8591"),
    "XVII": ("Buitenlandse Zaken", "2515"),
    "XVIII": ("Binnenlandse Zaken en Koninkrijksrelaties", "9632"),
    "A": ("Infrastructuur en Waterstaat", "112773"),
    "J": ("Infrastructuur en Waterstaat", "112773"),
    "F": ("Landbouw, Visserij, Voedselzekerheid en Natuur", "22387697"),
    "K": ("Defensie", "4958"),
}
VORM_W = re.compile(r"\b(stichting|stg|vereniging|cooperatie\w*|koninklijke|b\s?v|n\s?v|bv|nv|u\s?a|ua|the|de|het)\b")


class FormaatFout(Exception):
    """De uitgave heeft niet de kolommen of rijen die deze lezer verwacht."""


def kern(naam: str) -> str:
    """'Stichting Cordaid' ~ 'Cordaid', 'Vereniging VO-raad' ~ 'VO-raad': zonder rechtsvorm en
    lidwoord, hoofdletter- en leestekenongevoelig."""
    s = sleutel(naam)
    return " ".join(VORM_W.sub(" ", s).split()) or s


def kern_register(naam: str) -> str:
    """De kern van een registernaam zonder wat tussen haakjes staat, ook als het bestand de naam
    afkapt: 'Stichting Hivos (Humanistisch Instituut voor Ontwikkelings S' → 'hivos'."""
    return kern(re.sub(r"\s*\(.*$", "", naam or "")) or kern(naam)


def model_kernen(naam: str) -> set[str]:
    """De kernen waaronder een knoop een ontvanger is: de hele naam, en de naam zonder haakjes
    alleen als er een afkorting tussen staat ('Vereniging van Nederlandse Gemeenten (VNG)'). Een
    toevoeging die een naamgenoot onderscheidt ('KERN (Bergen (L))', 'Radar
    (consumentenprogramma)') maakt de kale naam juist niet van deze knoop."""
    uit = {kern(naam)}
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", naam or "")
    if m:
        hoofd, toevoeging = m.group(1), m.group(2)
        if _afkorting(toevoeging) and not _afkorting(hoofd):
            uit.add(kern(hoofd))                      # 'Vereniging van Nederlandse Gemeenten (VNG)'
        elif _afkorting(hoofd) and "(" not in toevoeging and len(toevoeging.split()) >= 2 \
                and toevoeging[:1].isupper():
            uit.add(kern(toevoeging))                 # 'CPB (Centraal Planbureau)'
    return {k for k in uit if len(k) >= 3}


def zelfde_ontvanger(registernaam: str, modelnaam: str) -> bool:
    """De ontvanger uit het record is deze knoop: dezelfde kern (subsidies.kern_register tegen
    subsidies.model_kernen)."""
    kernen = model_kernen(modelnaam)
    return kern_register(registernaam) in kernen or kern(registernaam) in kernen


def euro(duizend: float) -> str:
    """12345.6 (× € 1.000) → '€ 12.345.600'."""
    return "€ " + f"{round(duizend * 1000):,}".replace(",", ".")


def _bedrag(tekst: str) -> float:
    t = schoon(tekst).replace(".", "").replace(",", ".") if "," in (tekst or "") else schoon(tekst)
    try:
        return float(t or 0)
    except ValueError as e:
        raise FormaatFout(f"bedrag '{tekst}' is geen getal") from e


# ── ophalen ─────────────────────────────────────────────────────────────────
def haal() -> Path:
    vandaag = date.today().isoformat()
    pad = MAP / f"subsidies_{vandaag}.csv"
    download(URL, pad, timeout=600)
    lees(pad)  # een uitgave die niet te lezen is, bewaren we niet
    (MAP / f"subsidies_{vandaag}.sha256").write_text(sha256_bestand(pad) + "\n")
    (MAP / f"subsidies_{vandaag}.json").write_text(json.dumps(
        {"url": URL, "pagina": PAGINA, "opgehaald": vandaag}, ensure_ascii=False, indent=1), encoding="utf-8")
    return pad


def uitgaven() -> list[Path]:
    return sorted(MAP.glob("subsidies_????-??-??.csv"))


def pad_van(uitgave: str) -> Path:
    return MAP / f"subsidies_{uitgave}.csv"


# ── lezen ───────────────────────────────────────────────────────────────────
def _ontvanger_sleutel(hoofdstuk: str, naam: str, kvk: str) -> str:
    """Eén ontvanger: KvK-nummer én naam, want instituten van één rechtspersoon delen een nummer
    (het Rathenau Instituut en het NIOD staan onder dat van de KNAW)."""
    h = hashlib.sha256(kern_register(naam).encode()).hexdigest()[:12]
    return f"sub:{hoofdstuk.lower()}:" + (f"kvk{kvk}:" if kvk else "") + h


def _kvk(tekst: str) -> str:
    cijfers = re.sub(r"\D", "", tekst or "")
    return cijfers.zfill(8) if 6 <= len(cijfers) <= 8 else ""


def lees(pad: Path) -> dict:
    """→ {bron, uitgave, sha256, jaren, records{sleutel: rec}}. Elk record: hoofdstuk, ministerie,
    oo (van het ministerie), ontvanger, kvk, plaats, rechtsvorm, per_jaar{jaar: × € 1.000},
    regelingen[(naam, × € 1.000)], totaal, van, tot, regel."""
    groepen: dict[str, dict] = {}
    rijen = 0
    jaren: set[str] = set()
    with open(pad, encoding="utf-8-sig", newline="") as f:
        lezer = csv.DictReader(f, delimiter=";")
        if not set(KOLOMMEN) <= set(lezer.fieldnames or ()):
            raise FormaatFout(f"kolommen ontbreken: {sorted(set(KOLOMMEN) - set(lezer.fieldnames or ()))}")
        for r in lezer:
            rijen += 1
            jaar = schoon(r["Begrotingsjaar"])
            if re.fullmatch(r"20\d\d", jaar):
                jaren.add(jaar)
            if schoon(r["Instrument"]) != INSTRUMENT:
                continue
            hoofdstuk = schoon(r["Begrotingshoofdstuk"]).upper()
            naam = schoon(r["Ontvanger"])
            if hoofdstuk not in MINISTERIES or not naam or ANONIEM.match(naam) \
                    or PRIVÉ_RECHTSVORM.search(r["Rechtsvorm"] or ""):
                continue
            kvk = _kvk(r["KVKnummer"])
            s = _ontvanger_sleutel(hoofdstuk, naam, kvk)
            g = groepen.setdefault(s, {"hoofdstuk": hoofdstuk, "kvk": kvk, "namen": defaultdict(float),
                                       "plaatsen": defaultdict(float), "rechtsvormen": defaultdict(float),
                                       "begrotingsnamen": {}, "per_jaar": defaultdict(float),
                                       "regelingen": defaultdict(float)})
            bedrag = _bedrag(r["Bedrag (x1000)"])
            # de schrijfwijze, plaats en rechtsvorm van het nieuwste jaar winnen (dan het bedrag)
            gewicht = int(jaar) * 1e12 + bedrag if jaar.isdigit() else bedrag
            g["namen"][naam] = max(g["namen"][naam], gewicht)
            if schoon(r["Plaats"]):
                g["plaatsen"][schoon(r["Plaats"]).title()] = max(g["plaatsen"][schoon(r["Plaats"]).title()], gewicht)
            if schoon(r["Rechtsvorm"]):
                g["rechtsvormen"][schoon(r["Rechtsvorm"])] = max(g["rechtsvormen"][schoon(r["Rechtsvorm"])], gewicht)
            g["begrotingsnamen"][jaar] = schoon(r["Begrotingsnaam"])
            g["per_jaar"][jaar] += bedrag
            g["regelingen"][schoon(r["Regeling"]) or "onbekende regeling"] += bedrag
    if rijen < MIN_RIJEN:
        raise FormaatFout(f"maar {rijen} rijen in {pad.name}")
    eerste, laatste = (min(jaren), max(jaren)) if jaren else ("", "")
    uitgave = pad.stem.split("_", 1)[1]
    records = {}
    for s, g in groepen.items():
        per_jaar = {j: round(b, 3) for j, b in sorted(g["per_jaar"].items()) if round(b, 3)}
        if not per_jaar or sum(per_jaar.values()) <= 0:
            continue
        ontvanger = max(g["namen"].items(), key=lambda kv: (kv[1], kv[0]))[0]
        plaats = max(g["plaatsen"].items(), key=lambda kv: (kv[1], kv[0]))[0] if g["plaatsen"] else ""
        rechtsvorm = max(g["rechtsvormen"].items(), key=lambda kv: (kv[1], kv[0]))[0] if g["rechtsvormen"] else ""
        regelingen = sorted(((n, round(b, 3)) for n, b in g["regelingen"].items() if round(b, 3) > 0),
                            key=lambda kv: (-kv[1], kv[0]))
        ministerie, oo_id = MINISTERIES[g["hoofdstuk"]]
        hoofdstuknaam = g["begrotingsnamen"][max(g["begrotingsnamen"])]
        wie = ", ".join(x for x in ((f"KvK {g['kvk']}" if g["kvk"] else ""), plaats) if x)
        meer = len(regelingen) - MAX_REGELINGEN
        regel = (f"Rijksfinanciën, Financiële instrumenten {eerste}–{laatste} · begrotingshoofdstuk "
                 f"{g['hoofdstuk']} {hoofdstuknaam} · subsidie aan {ontvanger}" + (f" ({wie})" if wie else "")
                 + " · " + "; ".join(f"{j}: {euro(b)}" for j, b in per_jaar.items())
                 + " · regelingen: " + "; ".join(n for n, _ in regelingen[:MAX_REGELINGEN])
                 + (f" en {meer} andere" if meer > 0 else ""))
        records[s] = {"sleutel": s, "soort": "subsidie", "hoofdstuk": g["hoofdstuk"], "hoofdstuknaam": hoofdstuknaam,
                      "ministerie": ministerie, "oo": oo_id, "ontvanger": ontvanger,
                      "namen": sorted(g["namen"]), "kvk": g["kvk"], "plaats": plaats, "rechtsvorm": rechtsvorm,
                      "per_jaar": per_jaar, "totaal": round(sum(per_jaar.values()), 3),
                      "van": min(per_jaar), "tot": max(per_jaar), "regelingen": regelingen,
                      "regel": regel}
    return {"bron": BRON, "uitgave": uitgave, "sha256": sha256_bestand(pad), "bestand": str(pad),
            "jaren": [eerste, laatste], "rijen": rijen, "url": URL, "pagina": PAGINA,
            "titel": TITEL.format(jaren=f"{eerste}–{laatste}", uitgave=uitgave), "records": records}


_CACHE: dict[str, dict] = {}


def lees_uitgave(uitgave: str) -> dict | None:
    if uitgave in _CACHE:
        return _CACHE[uitgave]
    pad = pad_van(uitgave)
    if not pad.exists():
        return None
    vast = MAP / f"subsidies_{uitgave}.sha256"
    if vast.exists() and vast.read_text().strip() != sha256_bestand(pad):
        raise FormaatFout(f"sha256 van uitgave {uitgave} klopt niet meer met het vastgelegde")
    data = lees(pad)
    _CACHE[uitgave] = data
    return data


def record(uitgave: str, sleutel_r: str) -> dict | None:
    data = lees_uitgave(uitgave)
    return None if data is None else data["records"].get(sleutel_r)


def koppelingen() -> dict[str, int]:
    """KvK-nummer → entiteit-id, met de hand nagelopen in koppelingen.json ('subsidies_organisaties'):
    voor een ontvanger die onder een andere naam in het model staat."""
    pad = Path(__file__).resolve().parent / "koppelingen.json"
    if not pad.exists():
        return {}
    return {k: int(v) for k, v in json.loads(pad.read_text(encoding="utf-8")).get("subsidies_organisaties", {}).items()
            if not k.startswith("_")}


def controleer(data: dict, sleutel_r: str, rec: dict, relatie_type: str,
               eindpunten: list[dict]) -> str | None:
    """Ministerie → ontvanger ('financiering'): de bron is het ministerie van het hoofdstuk (zijn
    oo-id), het doel de ontvanger uit het record (dezelfde naam zonder rechtsvorm, of de knoop die
    koppelingen.json voor het KvK-nummer vastlegt); nooit een persoon."""
    if relatie_type != "financiering":
        return f"verbandsoort '{relatie_type}' hoort niet bij een subsidie"
    bron, doel = eindpunten
    if ("oo", rec["oo"]) not in bron["ids"]:
        return f"de bron '{bron['name']}' is niet het ministerie van {rec['ministerie']} (oo:{rec['oo']})"
    if doel.get("type") == "persoon":
        return "een persoon is nooit de ontvanger van een organisatierecord"
    hand = koppelingen().get(rec["kvk"]) if rec["kvk"] else None
    if hand is not None and doel.get("id") == hand:
        return None
    if not any(zelfde_ontvanger(n, doel["name"]) for n in rec["namen"]):
        return f"het doel '{doel['name']}' is niet de ontvanger {rec['ontvanger']}"
    return None


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Subsidies van het Rijk (Rijksfinanciën) ophalen/lezen")
    ap.add_argument("actie", choices=["haal", "lees"])
    ap.add_argument("--uitgave")
    a = ap.parse_args()
    if a.actie == "haal":
        print(haal())
    else:
        d = lees(pad_van(a.uitgave) if a.uitgave else uitgaven()[-1])
        print(json.dumps({"uitgave": d["uitgave"], "jaren": d["jaren"], "rijen": d["rijen"],
                          "records": len(d["records"]),
                          "voorbeeld": [r["regel"] for r in list(d["records"].values())[:3]]},
                         ensure_ascii=False, indent=1))
