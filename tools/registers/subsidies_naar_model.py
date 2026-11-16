#!/usr/bin/env python3
"""Subsidies van het Rijk (Rijksfinanciën) → het model: welk ministerie welke denktank of
maatschappelijke organisatie subsidieert (eigenaar 2026-11-16, "bouw alles": de geldregisters voor
'Wie betaalt' bij een geciteerde deskundige).

subsidies.py leest 'Financiële instrumenten': per ontvanger en begrotingshoofdstuk het bedrag per
jaar. Dit script kiest wat telt en plant, zonder AI:
  - ministerie → ontvanger: `financiering`, mechanisme `overheidssubsidie_denktank` (een denktank of
    kennisinstituut) of `overheidssubsidie_ngo` (een maatschappelijke organisatie, ngo, stichting,
    belangenclub of vakbond), met het bedrag per jaar in `functie`, het eerste jaar als begin en het
    laatste als einde (geen einde als dat het laatste jaar van de uitgave is). Elk record (één
    ontvanger bij één hoofdstuk) is een argument met de recordregel als citaat; een bestaand
    financieringsverband tussen hetzelfde ministerie en dezelfde organisatie krijgt de records als
    extra bron.
  - alleen organisaties die al in het model staan, van de soorten in ONTVANGER_TYPES. Geen nieuwe
    knopen: het bestand noemt 130.000 ontvangers, van vereniging tot bakker. Bedrijven, media,
    onderwijs en overheden niet (andere mechanismen of de structuur van de staat).
  - koppelen, nooit op een losse naam: dezelfde naam zonder rechtsvorm en lidwoord (subsidies.kern;
    'Stichting Cordaid' = 'Cordaid'; een toevoeging tussen haakjes alleen als het een afkorting is),
    uniek in het model, of de knoop die koppelingen.json voor het
    KvK-nummer vastlegt ('subsidies_organisaties'). Noemt het bestand onder die naam meer dan één
    KvK-nummer, dan is het een naamgenoot: alleen het rapport, tot koppelingen.json kiest.
  - drempel: samen minstens DREMPEL (× € 1.000) van dat ministerie, anders alleen het rapport.
  - generieke steun (corona: TOGS, TVL, TONK, NOW, en compensatie voor getroffen sectoren) is geen
    band met dat ministerie: een record waarvan alle regelingen zo heten telt niet.
Het rapport (data/registers/subsidies/rapport_<datum>.json + rapport.md) geeft per ontvanger in het
model het totaal per ministerie, wat wel gekoppeld is maar onder een uitgesloten soort valt, en de
naamgenoten.

Gebruik:
    python3 tools/registers/subsidies.py haal
    python3 tools/registers/subsidies_naar_model.py                 # droogloop + rapport
    python3 tools/registers/subsidies_naar_model.py --indienen
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import subsidies  # noqa: E402
import tk_naar_model as tkm  # noqa: E402
from common import namen_van  # noqa: E402
from naar_model import TOKEN, Rest  # noqa: E402

DB_PATH = tkm.ROOT / "data" / "propaganda_model.db"
CLUSTER = "register:subsidies"
MECH_DENKTANK = "overheidssubsidie_denktank"
MECH_NGO = "overheidssubsidie_ngo"
RELATIE = "financiering"
ONTVANGER_TYPES = ("denktank", "ngo", "stichting", "lobbygroep", "vakbond", "burgerinitiatief")
DENKTANK_ROLLEN = ("denktank", "kennisinstituut")
# Rollen die geen maatschappelijke organisatie zijn, ook als het type 'stichting' is
UITGESLOTEN_ROLLEN = ("borgingsstichting", "administratiekantoor", "mediaorganisatie", "mediaeigenaar",
                      "overnamevehikel", "omroepkoepel")
# Koepels van medeoverheden (zoals agenda_naar_model.KOEPELS): geld van het Rijk aan de VNG is geld
# voor gemeenten, geen financiering van een maatschappelijke organisatie
KOEPELS = {"vng", "vereniging van nederlandse gemeenten", "ipo", "interprovinciaal overleg",
           "unie van waterschappen"}
DREMPEL = 25.0               # × € 1.000 per ministerie over alle jaren
MAX_PER_VERBAND = 4
TOP = 40
GENERIEKE_STEUN = re.compile(
    r"\b(togs|tvl|tonk|now|tozo|tegemoetkoming (vaste lasten|ondernemers|schade)|getroffen sectoren|"
    r"corona|covid|steunpakket|compensatie (omzet|vaste lasten))\b", re.I)


class Plan(tkm.Plan):
    def __init__(self, data: dict, conn: sqlite3.Connection, koppelingen: dict | None = None):
        super().__init__({"uitgave": data["uitgave"], "personen": {}, "records": {}}, conn, koppelingen)
        self.sub = data
        self.mech.update(self._ids("mechanisms", (MECH_DENKTANK, MECH_NGO)))
        self.ministerie = {w: e for e, w in conn.execute("""
            SELECT x.entity_id, x.waarde FROM externe_ids x JOIN entities e ON e.id = x.entity_id
            WHERE x.stelsel = 'oo' AND NOT e.vervangen AND e.status <> 'afgewezen'""")}
        self.hand = subsidies.koppelingen()
        # ontvangers: organisaties van de toegestane soorten, op hun kern (uniek in het hele model)
        rollen = {i: n for i, n in conn.execute("SELECT id, name FROM roles")}
        self.ontvanger_rol: dict[int, str] = {}
        per_kern: dict[str, set[int]] = defaultdict(set)
        for i, n, t, rol in conn.execute(
                "SELECT id, name, type, primary_role_id FROM entities WHERE type <> 'persoon' "
                "AND NOT vervangen AND status <> 'afgewezen'"):
            for k in subsidies.model_kernen(n):
                per_kern[k].add(i)
            self.ontvanger_rol[i] = rollen.get(rol, "")
        self.op_kern = {k: next(iter(v)) for k, v in per_kern.items() if len(v) == 1}
        self.dubbele_kern = {k for k, v in per_kern.items() if len(v) > 1}
        # bestaande financieringsverbanden (bron, doel) en wat ze al uit dit register citeren
        self.bestaand: dict[tuple[int, int], int] = {}
        for rid, s, t in conn.execute("""SELECT id, source_id, target_id FROM relations
                WHERE relation_type = ? AND NOT vervangen AND status <> 'afgewezen'""", (RELATIE,)):
            self.bestaand.setdefault((s, t), rid)
        self.geciteerd: dict[int, set[str]] = defaultdict(set)
        for rid, sec in conn.execute("""SELECT a.relation_id, c.section FROM citations c
                JOIN arguments a ON a.id = c.argument_id
                WHERE c.page LIKE 'subsidies/%' AND a.relation_id IS NOT NULL"""):
            self.geciteerd[rid].add(sec)
        self.paren_recs: dict[tuple[int, int], list[dict]] = defaultdict(list)
        self.extra_bron: list[dict] = []
        self.analyse: list[dict] = []
        self.uitgesloten_soort: list[dict] = []
        self.naamgenoten: list[dict] = []

    # ── koppelen ───────────────────────────────────────────────────────────
    def _ontvanger(self, rec: dict, kvk_per_kern: dict[str, set[str]]) -> int | None:
        if rec["kvk"] and rec["kvk"] in self.hand:
            return self.hand[rec["kvk"]]
        k = subsidies.kern_register(rec["ontvanger"])
        eid = self.op_kern.get(k)
        if eid is None:
            if k in self.dubbele_kern:
                self.tel["overgeslagen: naam van meer knopen in het model"] += 1
            return None
        if len(kvk_per_kern.get(k, ())) > 1:
            self.naamgenoten.append({"ontvanger": rec["ontvanger"], "model": self.org[eid][0], "id": eid,
                                     "kvk": sorted(kvk_per_kern[k]), "totaal": rec["totaal"]})
            self.tel["overgeslagen: naamgenoot (meer KvK-nummers onder deze naam)"] += 1
            return None
        return eid

    def _mechanisme(self, eid: int) -> str | None:
        naam, typ, laag = self.org[eid]
        rol = self.ontvanger_rol.get(eid, "")
        if laag or typ not in ONTVANGER_TYPES or rol in UITGESLOTEN_ROLLEN \
                or set(namen_van(naam)) & KOEPELS:
            return None
        return MECH_DENKTANK if typ == "denktank" or rol in DENKTANK_ROLLEN else MECH_NGO

    # ── plannen ────────────────────────────────────────────────────────────
    def maak(self):
        recs = list(self.sub["records"].values())
        kvk_per_kern: dict[str, set[str]] = defaultdict(set)
        for r in recs:
            if r["kvk"]:
                kvk_per_kern[subsidies.kern_register(r["ontvanger"])].add(r["kvk"])
        laatste_jaar = self.sub["jaren"][1]
        for rec in recs:
            self.tel["records"] += 1
            eid = self._ontvanger(rec, kvk_per_kern)
            if eid is None:
                continue
            self.tel["records: ontvanger in het model"] += 1
            if not self._mechanisme(eid):
                self.uitgesloten_soort.append({"ontvanger": rec["ontvanger"], "model": self.org[eid][0],
                                               "type": self.org[eid][1], "ministerie": rec["ministerie"],
                                               "totaal": rec["totaal"]})
                self.tel[f"overgeslagen: soort {self.org[eid][1]}"] += 1
                continue
            if all(subsidies_generiek(n) for n, _ in rec["regelingen"]):
                self.tel["overgeslagen: alleen generieke steun (corona)"] += 1
                continue
            mid = self.ministerie.get(rec["oo"])
            if not mid:
                self.tel[f"overgeslagen: ministerie oo:{rec['oo']} niet in het model"] += 1
                continue
            self.paren_recs[(mid, eid)].append(rec)
        for (mid, eid), lijst in self.paren_recs.items():
            lijst.sort(key=lambda r: (-r["totaal"], r["sleutel"]))
            per_jaar: dict[str, float] = defaultdict(float)
            for r in lijst:
                for j, b in r["per_jaar"].items():
                    per_jaar[j] += b
            totaal = round(sum(per_jaar.values()), 3)
            a = {"ministerie": self.org[mid][0], "ministerie_id": mid, "ontvanger": self.org[eid][0],
                 "ontvanger_id": eid, "mechanisme": self._mechanisme(eid), "totaal": totaal,
                 "per_jaar": {j: round(b, 3) for j, b in sorted(per_jaar.items())},
                 "van": min(per_jaar), "tot": max(per_jaar), "citaat": lijst[0]["regel"], "status": None}
            self.analyse.append(a)
            rid = self.bestaand.get((mid, eid))
            if rid:
                nieuw = [r for r in lijst if r["sleutel"] not in self.geciteerd.get(rid, set())][:MAX_PER_VERBAND]
                a["status"] = "versterkt" if nieuw else "bestaand verband (al geciteerd)"
                a["relation_id"] = rid
                for r in nieuw:
                    self.extra_bron.append(self._arg(mid, eid, r, rid))
                self.tel["paar: bestaand verband, extra bron" if nieuw else "paar: al geciteerd"] += 1
                continue
            if totaal < DREMPEL:
                a["status"] = "rapport: onder de drempel"
                self.tel["paar: onder de drempel (rapport)"] += 1
                continue
            a["status"] = "nieuw"
            functie = "Subsidie volgens Rijksfinanciën: " + "; ".join(
                f"{j} {subsidies.euro(b)}" for j, b in a["per_jaar"].items() if b)
            voor = len(self.relaties)
            self._rel(("bestaand", mid), ("bestaand", eid), RELATIE, a["mechanisme"], lijst[0],
                      self._claim(lijst[0]), functie=functie[:200], start=a["van"],
                      eind=None if a["tot"] >= laatste_jaar else a["tot"])
            if len(self.relaties) > voor:
                self.relaties[-1]["argumenten"] = [self._arg(mid, eid, r, None) for r in lijst[:MAX_PER_VERBAND]]
                self.tel["paar: nieuw verband"] += 1
        self.analyse.sort(key=lambda a: -a["totaal"])
        self.klem()
        self._zelfcontrole()
        return self

    def _claim(self, r: dict) -> str:
        jaren = "; ".join(f"{j} {subsidies.euro(b)}" for j, b in r["per_jaar"].items())
        return (f"Volgens Rijksfinanciën (Financiële instrumenten {self.sub['jaren'][0]}–{self.sub['jaren'][1]}, "
                f"begrotingshoofdstuk {r['hoofdstuk']} {r['hoofdstuknaam']}) kreeg {r['ontvanger']} subsidie van het "
                f"ministerie van {r['ministerie']}: {jaren}.")

    def _arg(self, mid: int, eid: int, r: dict, rid: int | None) -> dict:
        return {"bron": ("bestaand", mid), "doel": ("bestaand", eid), "relation_id": rid, "sleutel": r["sleutel"],
                "regel": r["regel"], "claim": self._claim(r), "rec": r}

    def _zelfcontrole(self):
        """Wat de registercheck zou afkeuren, wordt niet gepland (subsidies.controleer)."""
        def ok(arg):
            mid, eid = arg["bron"][1], arg["doel"][1]
            eind = [{"id": mid, "name": self.org[mid][0], "type": self.org[mid][1],
                     "ids": {("oo", w) for w, e in self.ministerie.items() if e == mid}},
                    {"id": eid, "name": self.org[eid][0], "type": self.org[eid][1], "ids": set()}]
            reden = subsidies.controleer(self.sub, arg["sleutel"], arg["rec"], RELATIE, eind)
            if reden:
                self.tel[f"zelfcontrole: {reden[:70]}"] += 1
            return not reden
        self.extra_bron = [a for a in self.extra_bron if ok(a)]
        for r in self.relaties:
            r["argumenten"] = [a for a in r.get("argumenten", []) if ok(a)]
        self.relaties = [r for r in self.relaties if r["argumenten"]]


def subsidies_generiek(regeling: str) -> bool:
    return bool(GENERIEKE_STEUN.search(regeling or ""))


class Indiener(tkm.Indiener):
    """Eén bron voor de uitgave; per verband meer argumenten (een record per hoofdstuk)."""

    def __init__(self, plan: Plan, rest, log=print):
        super().__init__(plan, rest, log, bron=subsidies, cluster=CLUSTER)
        self.bron_id: int | None = None

    def bron(self) -> int:
        if self.bron_id is None:
            d = self.p.sub
            status, res = self.rest("POST", "/api/sources", {
                "title": d["titel"], "source_type": "dataset", "publisher": subsidies.UITGEVER,
                "date_published": d["uitgave"], "cluster_key": self.cluster,
                "location": {"type": "url", "value": d["url"]},
                "reliability_voorgesteld": "primair", "onderwerp_voorgesteld": "nl_systeem"})
            if status not in (200, 201):
                raise SystemExit(f"bron registreren faalde: {status} {res}")
            self.bron_id = res["id"]
        return self.bron_id

    def _argument(self, rid: int, a: dict):
        status, res = self.rest("POST", "/api/arguments", {
            "relation_id": rid, "claim": a["claim"], "stance": "supporting",
            # elk record is een eigen feit: een tweede hoofdstuk van hetzelfde ministerie (Cordaid onder
            # V en XVII) lijkt op het eerste, maar is geen duplicaat
            "negeer_duplicaten": True,
            "citations": [{"source_id": self.bron(), "quote": a["regel"], "methode": "officieel_register_scrape",
                           "section": a["sleutel"], "page": f"{subsidies.BRON}/{self.p.uitgave}",
                           "context": self.p.sub["pagina"]}]})
        self.tel["argument" if status == 201 else f"argument fout {status}"] += 1
        if status != 201:
            self.log(f"  ✗ argument {a['sleutel']} op #{rid}: {status} {res.get('error')}")

    def relaties(self, bron_id: int | None = None):
        for r in self.p.relaties:
            s, t = self._id(r["bron"]), self._id(r["doel"])
            if (s, t, r["type"]) in self.bestaande_relaties:
                self.tel["relatie bestond"] += 1
                continue
            body = {"source_id": s, "target_id": t, "relation_type": r["type"],
                    "mechanism_id": self.p.mech[r["mechanisme"]]}
            for veld, waarde in (("functie", r["functie"]), ("active_from", r["start"]), ("active_until", r["eind"])):
                if waarde:
                    body[veld] = waarde
            status, res = self.rest("POST", "/api/relations", body)
            if status != 201:
                self.tel[f"relatie fout {status}"] += 1
                self.log(f"  ✗ relatie financiering {s}→{t}: {status} {res.get('error')}")
                continue
            self.tel["relatie nieuw"] += 1
            self.bestaande_relaties.add((s, t, r["type"]))
            for a in r["argumenten"]:
                self._argument(res["id"], a)
        for a in self.p.extra_bron:
            self._argument(a["relation_id"], a)


# ── rapport ─────────────────────────────────────────────────────────────────
def rapport(plan: Plan) -> dict:
    return {
        "uitgave": plan.uitgave, "jaren": plan.sub["jaren"], "sha256": plan.sub["sha256"], "url": plan.sub["url"],
        "records": len(plan.sub["records"]),
        "nieuwe_verbanden": len(plan.relaties),
        "argumenten_op_nieuwe_verbanden": sum(len(r["argumenten"]) for r in plan.relaties),
        "extra_bronnen_op_bestaande_verbanden": len(plan.extra_bron),
        "telling": {k: v for k, v in sorted(plan.tel.items()) if v},
        "per_ontvanger": plan.analyse,
        "gekoppeld_maar_andere_soort": sorted(plan.uitgesloten_soort, key=lambda x: -x["totaal"]),
        "naamgenoten": sorted(plan.naamgenoten, key=lambda x: -x["totaal"]),
    }


def rapport_md(rap: dict) -> str:
    e = subsidies.euro
    r = ["# Subsidies van het Rijk aan organisaties in het model", "",
         f"Uitgave {rap['uitgave']} (Financiële instrumenten {rap['jaren'][0]}–{rap['jaren'][1]}). Nieuwe verbanden: "
         f"{rap['nieuwe_verbanden']} (argumenten {rap['argumenten_op_nieuwe_verbanden']}) · extra bronnen op "
         f"bestaande verbanden: {rap['extra_bronnen_op_bestaande_verbanden']}.", "",
         "| ministerie | ontvanger | mechanisme | totaal | jaren | status |", "|---|---|---|---|---|---|"]
    for a in rap["per_ontvanger"]:
        r.append(f"| {a['ministerie']} | {a['ontvanger']} | {a['mechanisme']} | {e(a['totaal'])} | "
                 f"{a['van']}–{a['tot']} | {a['status']} |")
    if rap["gekoppeld_maar_andere_soort"]:
        r += ["", "## Gekoppeld, maar geen denktank of maatschappelijke organisatie (niet gepland)", ""]
        r += [f"- {x['ontvanger']} = {x['model']} ({x['type']}), {x['ministerie']}: {e(x['totaal'])}"
              for x in rap["gekoppeld_maar_andere_soort"][:TOP]]
    if rap["naamgenoten"]:
        r += ["", "## Naamgenoten: meer KvK-nummers onder deze naam (koppelingen.json 'subsidies_organisaties')", ""]
        r += [f"- {x['ontvanger']} ~ {x['model']} (#{x['id']}): KvK {', '.join(x['kvk'])}, {e(x['totaal'])}"
              for x in rap["naamgenoten"]]
    r += ["", "## Telling", ""] + [f"- {k}: {v}" for k, v in rap["telling"].items()]
    return "\n".join(r) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--uitgave")
    ap.add_argument("--haal", action="store_true", help="eerst een nieuwe uitgave ophalen")
    ap.add_argument("--indienen", action="store_true")
    a = ap.parse_args()
    if a.haal:
        print(f"nieuw: {subsidies.haal().name}")
    if not subsidies.uitgaven():
        raise SystemExit("nog geen uitgave; eerst: python3 tools/registers/subsidies.py haal")
    data = subsidies.lees_uitgave(a.uitgave or subsidies.uitgaven()[-1].stem.split("_", 1)[1])
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    koppelingen = json.loads(tkm.KOPPELINGEN.read_text(encoding="utf-8")) if tkm.KOPPELINGEN.exists() else {}
    plan = Plan(data, conn, koppelingen).maak()
    rap = rapport(plan)
    datum = datetime.date.today().isoformat()
    (subsidies.MAP / f"rapport_{datum}.json").write_text(json.dumps(rap, ensure_ascii=False, indent=1), encoding="utf-8")
    (subsidies.MAP / "rapport.md").write_text(rapport_md(rap), encoding="utf-8")
    print(json.dumps({k: rap[k] for k in ("nieuwe_verbanden", "argumenten_op_nieuwe_verbanden",
                                          "extra_bronnen_op_bestaande_verbanden", "telling")}, ensure_ascii=False, indent=1))
    for x in rap["per_ontvanger"][:TOP]:
        print(f"  {subsidies.euro(x['totaal']):>16}  {x['ministerie']} → {x['ontvanger']}  [{x['status']}]")
    if not a.indienen:
        print(f"\n(droogloop — niets ingediend; rapport in {subsidies.MAP}/rapport_{datum}.json en rapport.md)")
        return
    ind = Indiener(plan, Rest(TOKEN.read_text().strip()))
    ind.relaties()
    print(json.dumps(dict(sorted(ind.tel.items())), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
