"""Canonieke definitie van de onbewaakte achtergrond-agents + hun schema.

Eén bron van waarheid, gedeeld door:
  * `deploy/launchd/genereer_launchd.py` (bouwt de macOS LaunchAgent-plists);
  * `server.py` (toont het agents-paneel + de schema-editor op /beheer).

Het **schema** is bewust simpel: een **interval** — elke X minuten, uur of dagen (of
'uit'). Per agent een dict:

    {"eenheid": "minuut", "elke": 30, "aan": true} # elke 30 minuten
    {"eenheid": "uur", "elke": 6, "aan": true}     # elke 6 uur
    {"eenheid": "dag", "elke": 2, "aan": true}     # elke 2 dagen
    {"eenheid": "dag", "elke": 1, "aan": false}    # uit

`interval_seconden()` vertaalt dat naar een launchd `StartInterval` (seconden), of None
bij 'uit'. Overrides leven in `data/agent_schedules.json` (per label); ontbreekt dat
bestand of een key, dan geldt de default hieronder. Stdlib-only.

launchd's `StartInterval` vuurt elke N seconden vanaf het laden (niet klok-gebonden);
slaapt de Mac, dan draait de gemiste job één keer bij het ontwaken. Elke keer dat je
het schema opslaat + toepast wordt de teller opnieuw gezet — bij zeldzame edits geen
punt.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCHEDULES_PATH = ROOT / "data" / "agent_schedules.json"

# Model + reasoning-effort voor de claude-agents (eigenaarskeuze juli 2026: Opus + high
# voor allemaal). De generator geeft dit door als `--model`/`--effort` aan agent_runner;
# de kale scripts (archiveer/voorspellingen) draaien geen claude en negeren dit.
AGENT_MODEL = "opus"
AGENT_EFFORT = "high"

EENHEDEN = ["minuut", "uur", "dag"]          # + 'uit' via aan=False
SECONDEN = {"minuut": 60, "uur": 3600, "dag": 86400}
MAX_ELKE = {"minuut": 1440, "uur": 168, "dag": 365}   # bovengrens per eenheid (defensief)
MIN_ELKE_MINUUT = 5   # onder de 5 min: een ronde (≈10 min claude) is niet eens klaar

# Canonieke agent-lijst. `label` = de naam in data/agent_runs.jsonl én de config-key.
# `soort`: runner (token-agent) | leesagent (--geen-token) | script (kaal, geen claude).
#
# Opgeschoond 2026-10-07 ("geen humans in de loop, gestroomlijnd, duidelijk, geen gaten"): wat
# hier 'aan' staat, draait; de rest staat bewust uit. Eén ronde beslist alles wat binnenkomt
# (automatische-beoordeling, elk uur: bronzoeker, bronchecker, smaadtoets, aanklager,
# immuunpoort, verificatie, mechanismen, RfC's, bronklassen, goedkeuren, opruimen,
# archiveren); twee onderzoeksagents leveren werk aan voor het nieuws. Vervangen en daarom uit
# de lijst: verificatie-agent (→ bronchecker in de ronde), de losse dagelijkse aanklager (→ de
# ronde start hem zelf, alleen als er werk is), documentalist (→ bronzoeker), reviewbeoordelaar
# (→ de ronde beslist zelf), archiveer (→ stap 13 van de ronde) en nieuws-autokeur (→ de ronde
# keurt goed, na een onafhankelijke broncheck). De nieuws-aggregator start geen rondes meer:
# zij zet alleen doelen klaar (nieuws_doelen, nieuws_voorrang), dit model plant het werk.
AGENTS = [
    {"naam": "automatische-beoordeling", "label": "automatische-beoordeling", "soort": "script",
     "spec": ["scripts/automatische_beoordeling.py", "--once"], "timeout": 4500,
     "omschrijving": "De ronde die alles beslist: bronzoeker, bronchecker, smaadtoets, "
                     "aanklager, immuunpoort, verificatie, mechanismen, RfC's, bronklassen, "
                     "goedkeuren, opruimen, archiveren",
     "default": {"eenheid": "uur", "elke": 1, "aan": True}},
    # Epic 12 "Wie is dit?": namen uit het nieuws uitzoeken (wachtrij nieuws_doelen). Draait
    # alleen als er open doelen zijn (anders exit 0 zonder claude), hooguit 6 rondes per dag
    # (max 3 doelen per ronde: de instroom is ~12 per dag) en alleen 08–22 uur; één tegelijk.
    {"naam": "nieuws-scout", "label": "nieuws-scout", "soort": "runner",
     "spec": ["--agent", "nieuws-scout", "--label", "nieuws-scout",
              "--brief", "missies/nieuws_scout_brief.md", "--alleen-bij-open-doelen",
              "--max-rondes-per-dag", "6", "--actieve-uren", "8-22"], "timeout": 2400,
     "omschrijving": "Wie is dit? — namen uit het nieuws uitzoeken (wachtrij nieuws_doelen)",
     "default": {"eenheid": "uur", "elke": 2, "aan": True}},
    # Nieuws-aggregator Story 14.13 ("dun bewijs"): bewijs vóór én tegen voor dun onderbouwde
    # verbanden die lezers in het nieuws zien (wachtrij nieuws_doelen, soort 'relatie'; de
    # nieuws-app zet er hooguit 6 per dag klaar, 2 per ronde → 3 rondes per dag).
    {"naam": "nieuws-bewijs", "label": "nieuws-bewijs", "soort": "runner",
     "spec": ["--agent", "nieuws-bewijs", "--label", "nieuws-bewijs",
              "--brief", "missies/nieuws_bewijs_brief.md", "--alleen-bij-open-doelen",
              "--doel-soort", "relatie", "--max-rondes-per-dag", "3",
              "--actieve-uren", "8-22"], "timeout": 2700,
     "omschrijving": "Dun bewijs — bewijs vóór en tegen voor verbanden uit het nieuws",
     "default": {"eenheid": "uur", "elke": 2, "aan": True}},
    # Uitbreiding C (2026-10-07): de registers bijwerken (overheidsorganisaties, Tweede Kamer,
    # Europees Parlement, lobbyisten). Nieuwe uitgaven ophalen, nieuwe feiten indienen, afgelopen
    # ambten afsluiten; deterministisch, geen claude. De uurronde controleert (registercheck) en
    # keurt goed.
    {"naam": "registers-sync", "label": "registers-sync", "soort": "script",
     "spec": ["scripts/registers_sync.py"], "timeout": 5400,
     "omschrijving": "Registers bijwerken: nieuwe uitgaven, nieuwe ambten en functies, afgelopen ambten",
     "default": {"eenheid": "dag", "elke": 7, "aan": True}},
    # Eigenaar 2026-10-19 ("openlobby … interessante connecties minen zonder te bedelven in
    # onbelangrijke afspraken"): nieuwe weekagenda's van bewindspersonen ophalen; herhaalde
    # gesprekken met een bekende organisatie worden 'lobbyt' → ministerie, of een extra bron op
    # dat verband. Geen claude; de registercheck controleert. Zie tools/registers/agenda_naar_model.py.
    {"naam": "agenda-sync", "label": "agenda-sync", "soort": "script",
     "spec": ["tools/registers/agenda_naar_model.py", "--haal", "--indienen"], "timeout": 3600,
     "omschrijving": "Agenda's van bewindspersonen: nieuwe weken, lobbycontacten als verband of bron",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
    # Eigenaar 2026-10-19 ("doe hetzelfde … voor openrechtspraak.nl"): het nevenfunctieregister
    # van de Rechtspraak via Open Rechtspraak; ophalen duurt ~60 min. Zie
    # tools/registers/rechtspraak_naar_model.py.
    {"naam": "rechtspraak-sync", "label": "rechtspraak-sync", "soort": "script",
     "spec": ["tools/registers/rechtspraak_naar_model.py", "--haal", "--indienen"], "timeout": 7200,
     "omschrijving": "Nevenfunctieregister Rechtspraak (Open Rechtspraak): nevenbetrekkingen en loopbaan van rechters",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
    {"naam": "tk-inspraak-sync", "label": "tk-inspraak-sync", "soort": "script",
     "spec": ["tools/registers/tk_inspraak_naar_model.py", "--haal", "--indienen"], "timeout": 3600,
     "omschrijving": "Inspraak bij Kamercommissies: position papers, genodigden en briefings van organisaties",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
    {"naam": "staatscourant-sync", "label": "staatscourant-sync", "soort": "script",
     "spec": ["tools/registers/staatscourant_naar_model.py", "--haal", "--indienen"], "timeout": 3600,
     "omschrijving": "Benoemingen uit de Staatscourant (KB en ministerieel besluit): persoon → organisatie",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
    {"naam": "giften-sync", "label": "giften-sync", "soort": "script",
     "spec": ["tools/registers/giften_naar_model.py", "--haal", "--indienen"], "timeout": 1800,
     "omschrijving": "Giften aan politieke partijen (Wfpp-overzichten BZK): gever → partij als verband of bron",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
    {"naam": "ep-netwerk-sync", "label": "ep-netwerk-sync", "soort": "script",
     "spec": ["tools/registers/ep_netwerk_naar_model.py", "--haal", "--indienen"], "timeout": 3600,
     "omschrijving": "EP open data + verklaringen en vergaderingen van Nederlandse Europarlementariërs",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
    {"naam": "afm-sync", "label": "afm-sync", "soort": "script",
     "spec": ["tools/registers/afm_naar_model.py", "--haal", "--indienen"], "timeout": 3600,
     "omschrijving": "AFM-registers: aandeelhouders ≥ 3% en bestuurders van beursondernemingen in het model",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
    # Eigenaar 2026-10-09: de redactieleiding van de acht hoofdbronnen en hun partijbanden elk
    # kwartaal opnieuw laten uitzoeken (redacties veranderen). Dagelijks gecontroleerd; zet
    # alleen doelen in nieuws_doelen die > 90 dagen geleden afgerond zijn (de nieuws-scout pakt
    # ze op). Geen claude.
    {"naam": "redactieleiding", "label": "redactieleiding", "soort": "script",
     "spec": ["scripts/nieuws_redactieleiding_doelen.py", "--periodiek"], "timeout": 300,
     "omschrijving": "Redactieleiding van de hoofdbronnen elk kwartaal opnieuw in de wachtrij",
     "default": {"eenheid": "dag", "elke": 1, "aan": True}},
    # Eigenaar 2026-10-14 ("hoe zorgen we ervoor dat dat goed verloopt, alle integratie"): elke
    # nacht alle testsuites (eigen tijdelijke DB's), validate_model --strict en een rooktest tegen
    # de live server (alleen lezen). Resultaat in data/integratiecontrole.json → /beheer. Geen
    # claude. Een gemiste run (Mac sliep) draait bij het ontwaken.
    {"naam": "integratiecontrole", "label": "integratiecontrole", "soort": "script",
     "spec": ["scripts/integratiecontrole.py"], "timeout": 7200,
     "omschrijving": "Integratiecontrole: testsuites, strenge validatie en een live rooktest",
     "default": {"eenheid": "dag", "elke": 1, "aan": True}},
    # Eigenaar 2026-10-19 ("om de x tijd bepaalde social media accounts of blogs of youtubers
    # minen naar verbanden … dagelijks"): de kanalen-monitor. De sync (geen claude) leest het
    # manifest van de lezer in, haalt nieuwe items op, zet kanaal-/netwerkdoelen klaar voor de
    # nieuws-scout en schrijft de uitkomsten terug; de lezer (alleen-lezen, alleen als er
    # ongelezen items zijn) haalt de beweerde verbanden uit de items. Zie scripts/kanalen.py.
    {"naam": "kanalen-sync", "label": "kanalen-sync", "soort": "script",
     "spec": ["scripts/kanalen.py", "sync"], "timeout": 3600,
     "omschrijving": "Kanalen: items ophalen, claims inlezen, doelen klaarzetten, uitkomsten terug",
     "default": {"eenheid": "uur", "elke": 4, "aan": True}},
    # Opgeschaald 2026-12-10 (eigenaar: "schaal maar op"): eens per dag draaide in de praktijk
    # eens per week (de dagteller viel vaak buiten 08–22) met 8 items per ronde, en er lagen
    # 1.078 ongelezen items. Nu elke 2 uur, tot 7 rondes per dag van 10 items, op Sonnet +
    # medium zoals de nieuws-scout: de sync weigert elk citaat dat niet letterlijk in het item
    # staat, dus het lezen vraagt geen Opus.
    {"naam": "kanalen-lezer", "label": "kanalen-lezer", "soort": "leesagent",
     "spec": ["--geen-token", "--label", "kanalen-lezer",
              "--brief", "missies/kanalen_lezer_brief.md", "--alleen-bij-kanaal-items",
              "--max-rondes-per-dag", "7", "--actieve-uren", "8-22"], "timeout": 2400,
     "model": "sonnet", "effort": "medium",
     "omschrijving": "Kanalen: beweerde verbanden uit posts, artikelen en video's halen",
     "default": {"eenheid": "uur", "elke": 2, "aan": True}},
    # Uit: geen onderdeel van de beoordeling (inhoud en meters). Aan te zetten op /beheer.
    {"naam": "monitor", "label": "monitor-agent", "soort": "runner",
     "spec": ["--agent", "monitor-agent", "--label", "monitor-agent",
              "--brief", "missies/monitor_brief.md"], "timeout": 1800,
     "omschrijving": "Drogreden-/logica-controle van het hele model (uit)",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
    {"naam": "scout", "label": "scout-agent", "soort": "runner",
     "spec": ["--agent", "scout-agent", "--label", "scout-agent",
              "--brief", "missies/scout_brief.md"], "timeout": 2400,
     "omschrijving": "Nieuwe entiteiten/relaties uit de onderzoeksagenda (uit)",
     "default": {"eenheid": "dag", "elke": 90, "aan": False}},
    {"naam": "criticus", "label": "criticus-agent", "soort": "runner",
     "spec": ["--agent", "criticus-agent", "--label", "criticus-agent",
              "--brief", "missies/criticus_brief.md"], "timeout": 2400,
     "omschrijving": "Red team — valt de zwakste claims aan (uit)",
     "default": {"eenheid": "dag", "elke": 90, "aan": False}},
    {"naam": "ideoloog", "label": "ideoloog", "soort": "runner",
     "spec": ["--agent", "assistent", "--label", "ideoloog",
              "--brief", "missies/ideoloog_brief.md"], "timeout": 1800,
     "omschrijving": "Politieke kleurmeter — richting-signalen (uit)",
     "default": {"eenheid": "dag", "elke": 30, "aan": False}},
    {"naam": "doelgroep", "label": "doelgroep", "soort": "runner",
     "spec": ["--agent", "assistent", "--label", "doelgroep",
              "--brief", "missies/doelgroep_brief.md"], "timeout": 1800,
     "omschrijving": "Welstandsmeter + bereikmeter (uit)",
     "default": {"eenheid": "dag", "elke": 30, "aan": False}},
    # Voorspellingen: de eerste deadline is 2027-03-01; tot dan is er niets te resolven
    {"naam": "resolutie", "label": "voorspelling-resolutie", "soort": "leesagent",
     "spec": ["--geen-token", "--label", "voorspelling-resolutie",
              "--brief", "missies/voorspelling_resolutie_brief.md"], "timeout": 1800,
     "omschrijving": "Voorspelling-resolutie-voorstellen (uit tot de eerste deadline)",
     "default": {"eenheid": "dag", "elke": 30, "aan": False}},
    {"naam": "voorspellingen-regen", "label": "voorspellingen-regen", "soort": "script",
     "spec": ["scripts/voorspellingen.py"], "timeout": 600,
     "omschrijving": "Brier-kalibratie herrekenen (geen claude; uit tot de eerste deadline)",
     "default": {"eenheid": "dag", "elke": 7, "aan": False}},
]

AGENT_BY_LABEL = {a["label"]: a for a in AGENTS}


def interval_seconden(schema):
    """Vriendelijk schema → launchd StartInterval (int seconden) of None bij 'uit'."""
    if not schema or not schema.get("aan", True):
        return None
    eenheid = schema.get("eenheid", "dag")
    if eenheid not in SECONDEN:
        return None
    elke = int(schema.get("elke", 1) or 1)
    return max(1, elke) * SECONDEN[eenheid]


def cadans_tekst(schema):
    """Mensleesbare samenvatting, bv. 'elke 6 uur', 'elke 2 dagen' of 'uit'."""
    if not schema or not schema.get("aan", True):
        return "uit"
    eenheid = schema.get("eenheid", "dag")
    if eenheid not in SECONDEN:
        return "uit"
    elke = int(schema.get("elke", 1) or 1)
    if eenheid == "minuut":
        return f"elke {elke} minuut" if elke == 1 else f"elke {elke} minuten"
    if eenheid == "uur":
        return f"elke {elke} uur"
    return f"elke {elke} dag" if elke == 1 else f"elke {elke} dagen"


def _valideer(schema):
    """Normaliseer + begrens een ingediend schema (defensief; UI kan van alles sturen)."""
    if not isinstance(schema, dict):
        return {"eenheid": "dag", "elke": 1, "aan": False}
    eenheid = schema.get("eenheid")
    if eenheid not in EENHEDEN:
        eenheid = "dag"
    try:
        elke = int(schema.get("elke", 1))
    except (TypeError, ValueError):
        elke = 1
    ondergrens = MIN_ELKE_MINUUT if eenheid == "minuut" else 1
    elke = max(ondergrens, min(MAX_ELKE[eenheid], elke))
    aan = bool(schema.get("aan", True))
    return {"eenheid": eenheid, "elke": elke, "aan": aan}


def laad_overrides(path=SCHEDULES_PATH):
    """Lees data/agent_schedules.json (label → schema). Leeg/kapot = {}."""
    try:
        p = Path(path)
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def effectief_schema(label, overrides=None):
    """Default van de agent, overschreven door de config voor dat label."""
    if overrides is None:
        overrides = laad_overrides()
    a = AGENT_BY_LABEL.get(label, {})
    schema = dict(a.get("default", {"eenheid": "dag", "elke": 1, "aan": False}))
    if label in overrides and isinstance(overrides[label], dict):
        schema.update(overrides[label])
    return schema


def alle_effectief(overrides=None):
    """Lijst van alle agents met hun effectieve schema + meta (voor de UI/generator)."""
    if overrides is None:
        overrides = laad_overrides()
    uit = []
    for a in AGENTS:
        schema = effectief_schema(a["label"], overrides)
        uit.append({**a, "schema": schema, "cadans": cadans_tekst(schema)})
    return uit


def schrijf_overrides(nieuwe, path=SCHEDULES_PATH):
    """Valideer + schrijf de per-label overrides. Alleen bekende labels; genormaliseerd."""
    schoon = {}
    for label, schema in (nieuwe or {}).items():
        if label in AGENT_BY_LABEL:
            schoon[label] = _valideer(schema)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(schoon, ensure_ascii=False, indent=2), encoding="utf-8")
    return schoon
