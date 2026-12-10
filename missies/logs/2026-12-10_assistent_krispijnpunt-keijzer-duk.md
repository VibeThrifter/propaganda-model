# Missielog — assistent, Krispijnpunt-uitzending over Keijzer, Duk en de Israëlreis

- **Datum:** 2026-12-10
- **Account:** `assistent` (bijdrager; alles `voorgesteld`)
- **Aanleiding:** de eigenaar gaf (vanuit de nieuws-app-sessie) de live-uitzending van Krispijnpunt van 9 december 2026
  (YouTube DCM00COLmHo, 3 u 43) en vroeg alle verbanden eruit te halen en "op een propere manier" in het model te zetten;
  aanwijzingen mogen erin met lage zekerheid.
- **Werkwijze:** het volledige transcript (202k tekens) doorgelezen: 132 beweerde verbanden, 46 buiten scope
  (buitenland, privé, al bekend). Alle 116 binnen scope staan als claims van het kanaal in `data/kanalen/kanalen.db`
  (item 1319; manifesten `verwerkt/2026-12-10_r1*.json`): dat is de laag met lage zekerheid, toegeschreven aan
  Krispijnpunt, en de sync stuurt ze naar de nieuws-scout. Daarnaast per thema getoetst tegen openbare bronnen; alleen
  wat een bron letterlijk draagt is ingediend (citaten tegen de ruwe pagina gecontroleerd).

## Ingediend (alles `voorgesteld`)
- `data/scout/keijzer-duk-israelreis-r1.json` — rel. 8984–8989: ambassade → Pouw-Verweij (betaalde reis 6–11 dec),
  ambassade → Duk (namen voor de reis), Bakker → BNNVARA, Moes → Project2029, Speyerbach → Stichting Democratische
  Vernieuwing, die stichting → Keijzer (congres Cultuurdefensie 17-09-2026).
- `…-r2-keijzer.json` — bestuur Project2029 (Zwaan secretaris, Pluymaekers penningmeester, Pouw-Verweij
  vicevoorzitter tot 9-12-2026), Pouw-Verweij lid, Roos lid + eigen stichting, Roos FvD 2019–2020, Van Haga BVNL
  (lid, bestuur 2021–2025), Pluymaekers → De Nieuwe Denktank.
- `…-r2-israel.json` + `…-r2-israel-video.json` — Dafna Danenberg (hoofd Public Diplomacy) → ambassade, Jeffrey
  Schipper → Israël Inside, Duk → Bakker (flak: dreiging via de Raad voor de Journalistiek), plus argumenten op 8985
  (BNNVARA-persbericht, Duk zelf in de opname; tegen: ambassade zegt dat Duk de reis niet organiseerde).
- `…-r2-media.json` — Tom Staal → GeenStijl (verleden), Vandaag Inside → Tom Staal, argumenten op 2220 (De Liever →
  NieuwRechts) en 8992.

## Niet bevestigd (blijven claims van het kanaal)
Speyerbach als beleidsmedewerker van Keijzer en haar sollicitaties bij BBB/JA21; Keijzers druk op De Nieuwe Wereld; de
WhatsApp-groep en het hotelaanbod (Minke de Wilde); Vrijplaats Media en de financiers (Van Lawick van Pabst, Van 't Hag,
Egeria) — het domein vrijplaatsmedia.nl staat sinds 8-12-2026 in quarantaine bij SIDN; Maartje Bronkhorst bij
Markuszower; Marieke Smits bij RTL/VVD; Stolk en "Vivienne" op de reis; Roos bij Ben-Gvir; De Liever bij Heritage en De
Nieuwe Denktank; Duk als mede-initiatiefnemer van een persconferentie met de ambassade (alleen een bezoek in november
2023 gevonden).

## Open punten
- Rel. 8985: begin staat op 2026-11; volgens BNNVARA gingen de uitnodigingen in oktober uit (datumzoeker).
- Bakkers video heet "Uitgenodigd voor een 'propagandareis' naar Israël (ik zei ja)": of zij meeging is niet getoetst;
  geen geschenk-relatie ingediend.
- Naast de inhoud: de kanalen-monitor is opgeschaald (lezer elke 2 uur, 10 items, Sonnet; sync elke 4 uur;
  transcript tot 300k tekens; `prive` smaller in de lezersbrief; MAX_OPEN_KANAAL 20).
