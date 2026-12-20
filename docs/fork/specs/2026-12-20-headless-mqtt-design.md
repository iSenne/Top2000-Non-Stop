# Top 2000 Non-Stop headless op Kubernetes, met MQTT — ontwerp

Status: ontwerp, 2026-12-20. Fork: `github.com/iSenne/Top2000-Non-Stop`, upstream
`github.com/bovaha/Top2000-Non-Stop` (basis: `1a2531e`, v1.5.4; de proef draaide op `5afa181`, v1.5.3).

## Waarom

De fork wil reclameblokken op NPO Radio 2 (Top 2000, 25–31 dec) en NPO 3FM (Serious Request,
18–24 dec) automatisch laten vervangen door een Spotify-playlist op zijn Sonos-speakers, zonder
Windows- of Android-app en zonder dat er een browser open hoeft te staan. De app moet in een container draaien (Docker of
Kubernetes) en bediend kunnen worden vanuit Home Assistant (of Node-RED), als een "apparaat" via
MQTT. Wat algemeen bruikbaar is, gaat als kleine PR's terug naar upstream.

Een proef op 2026-12-20 (upstream-image ongewijzigd, op Linux met Docker en `network_mode: host`)
liet zien dat de bestaande detectie op beide zenders grotendeels werkt. 3FM gebruikt dezelfde
STER-tunes als Radio 2 (kruiscorrelatie van de meegeleverde outro op beide opnames: 0,70–0,92). In de
blokken rond 11:00, 12:00, 13:00 en 14:00 (Nederlandse tijd) eindigde Radio 2 elk blok op de juiste
outro; om 14:00 werd outro 1 gemist en ving een reserve-route het op. Op 3FM gingen drie blokken goed
en één mis, door twee fouten in de toestandslogica (zie 4). Vier uur meten op één zondag: genoeg om
door te gaan, niet om te zeggen dat het altijd werkt.

## Doelen

1. **Headless draaien** in een container op Kubernetes, met de Sonos-modus als enige uitvoer die
   ertoe doet.
2. **Configuratie via env-variabelen** voor elke instelling, met de web-UI als overschrijving.
3. **Zenderprofielen** Radio 2 en 3FM: één instantie, één zender tegelijk, wisselbaar tijdens het
   draaien.
4. **Home Assistant-apparaat via MQTT** (discovery), optioneel; uit zonder broker-instellingen.
5. **Speaker met rust laten** zodra de gebruiker hem zelf pauzeert, uitzet of op iets anders zet.
6. **Betrouwbaarder terug naar de radio**: twee fouten uit de proef herstellen en een instelbaar
   tijdstip waarop de app hoe dan ook terug naar de radio gaat.
7. **Instelbare fades**: aparte duur voor zachter (naar reclame toe) en harder (na het wisselen).
8. **Productierijpe container**: rootless, read-only root filesystem, vastgezette versies,
   healthcheck, juiste tijdzone, begrensd detectielog.
9. **Image gebouwd door CI** (GitHub Actions in de fork) en gepubliceerd naar `ghcr.io`.

## Niet-doelen

- Geen nieuwe web-UI. De bestaande UI blijft zoals hij is; alleen wat nodig is om de zender te tonen
  en geen kapotte toestand te laten zien.
- Geen wijzigingen aan de Android-app, de Windows-`.exe`-route (`launcher.py`), Chromecast of DLNA,
  behalve waar een gedeelde functie verandert en die route dan moet blijven werken.
- Geen twee zenders tegelijk in één instantie. Wie dat wil, draait twee instanties.
- Geen nieuwe detectie-algoritmes of andere jingles; de meegeleverde intro/outro en de detector
  blijven. Wel aanpassingen aan de toestandslogica die op de scores reageert (zie 4).
- Geen login op de REST-API of de web-UI (zie Beveiliging).
- Deploy-manifesten voor een specifiek cluster horen niet in deze repo; deze spec legt alleen vast wat
  de app daarvoor moet bieden (zie Deploy).

## Anti-doelen (mislukt, ook als het technisch werkt)

- De speaker gaat vanzelf aan terwijl de gebruiker hem had uitgezet of op iets anders had gezet.
  (Gebeurde tijdens de proef: speaker uitgezet, bij het volgende blok ging de playlist aan.)
- Een pod-herstart laat midden in de nacht ongevraagd muziek spelen.
- MQTT of env-config verandert het gedrag voor upstream-gebruikers die niets instellen.
- Een UI-wijziging en een env-variabele spreken elkaar tegen zonder dat duidelijk is welke geldt.

## Randvoorwaarden

- Upstream gebruikt `pip` en `requirements.txt`, Python 3.12, FastAPI, SoCo, geen Python-tests.
  De fork blijft bij `pip`/`requirements.txt` (geen overstap naar `uv`), zodat PR's upstream
  passen. Nieuwe tests in `tests/` met `pytest`; dev-afhankelijkheden in `requirements-dev.txt`.
- Code en commentaar in het Engels zoals upstream; meldingen en UI-tekst in het Nederlands zoals
  upstream.
- De app houdt zijn bestaande REST-API en WebSocket; nieuwe functies zijn aanvullingen.
- Sonos-speakers moeten de app kunnen bereiken op `http://<app-LAN-IP>:<PORT>/api/radio-stream`
  (de vertraagde stream). In Kubernetes betekent dat een LAN-IP via multus (macvlan).
- MQTT-broker: elke MQTT 3.1.1/5-broker (bijvoorbeeld Mosquitto). Gebruikersnaam/wachtwoord worden
  ondersteund maar zijn optioneel.

## Gekozen aanpak

Drie manieren voor MQTT zijn overwogen:

1. **MQTT in de app zelf** — een optionele module die dezelfde kern (`RadioStreamManager`) gebruikt
   als de web-UI. Eén container, geen extra latentie, upstream kan het overnemen. Nadeel: grotere PR.
2. **Losse bridge-container** die de REST-API/WebSocket naar MQTT vertaalt. Raakt upstream-code niet,
   maar hangt aan API-details die upstream zonder waarschuwing kan veranderen; twee containers.
3. **Node-RED-flow als bridge.** Geen code, maar geen nette discovery, logica buiten de repo.

**Gekozen: 1** (2026-12-20).

Voor env-config tegenover de web-UI zijn twee voorrangsregels overwogen: (A) env is de standaard en
de UI overschrijft, of (B) env wint altijd. **Gekozen: A** (2026-12-20).

## Ontwerp

### 1. Configuratie: standaard, env, UI

Voorrang, van laag naar hoog: `DEFAULT_CONFIG` → env-variabele → wat via UI/REST/MQTT is gezet.

- Elke sleutel uit `DEFAULT_CONFIG` is te zetten met `NONSTOP_<SLEUTEL_IN_HOOFDLETTERS>`, bijvoorbeeld
  `NONSTOP_SONOS_SPEAKER_IP`, `NONSTOP_DELAY_SECONDS`, `NONSTOP_SKIP_NEWS_AND_TRAFFIC`.
- De waarde wordt omgezet naar het type van de standaardwaarde: `bool` (`1/true/yes/on` en
  `0/false/no/off`, hoofdletterongevoelig), `int`, `float`, `str`. Een waarde die niet om te zetten is,
  laat de app bij het starten stoppen met een melding die de variabele noemt (fail fast), in plaats van
  stil de standaard te gebruiken.
- Sleutels met een keuzelijst of grenzen (genoemd bij de sleutel) worden voor alle bronnen door één
  validatie gecontroleerd. Een env-waarde erbuiten laat de app bij het starten stoppen, zoals een
  typefout; via REST of MQTT wordt zo'n waarde geweigerd met een melding en niet half toegepast.
- Een env-variabele met het voorvoegsel `NONSTOP_` die bij geen sleutel hoort, geeft een waarschuwing
  in het log (typfout), geen stop.
- `config.json` bevat **alleen overschrijvingen**: een sleutel staat erin als zijn waarde via
  UI/REST/MQTT is gezet en afwijkt van standaard + env. Zet de gebruiker hem terug op die waarde, dan
  verdwijnt hij uit het bestand. Zo maskeert een eerder opgeslagen bestand geen latere env-wijziging van
  een sleutel die de gebruiker nooit (of niet blijvend) veranderde. Een bestaand volledig `config.json`
  van upstream-gebruikers blijft werken: het wordt als overschrijving gelezen, en sleutels die gelijk
  zijn aan standaard + env vallen er bij de eerstvolgende opslag uit. Overschrijft een sleutel uit
  `config.json` een gezette env-variabele, dan meldt de app dat bij het starten per variabele in het
  log, zodat zichtbaar is welke waarde geldt.
- **Gegevensmap**: `NONSTOP_DATA_DIR` (standaard het huidige `BASE_DIR`) bepaalt waar `config.json` en
  `logs/` staan. In de container een beschrijfbaar volume (`emptyDir` in Kubernetes); het root
  filesystem blijft read-only.
- In Kubernetes zonder blijvend volume valt een UI-wijziging bij een herstart terug naar de env-waarde.
  Dat is bedoeld: het manifest is de bron, de UI is om even iets te proberen.

### 2. Zenderprofielen

Nieuwe sleutel `station`: `radio2` (standaard, gedrag als upstream) of `3fm`. Een profiel levert:

| | `radio2` | `3fm` |
|---|---|---|
| Stream | `https://icecast.omroep.nl/radio2-bb-mp3` | `https://icecast.omroep.nl/3fm-bb-mp3` |
| Nu-op-de-radio | `https://www.nporadio2.nl/api/tracks` | `https://www.npo3fm.nl/api/tracks` |
| Naam in meldingen/UI | `NPO Radio 2` | `NPO 3FM` |

- Beide API's geven dezelfde velden (`artist`, `title`, `startdatetime`, `enddatetime`,
  `image_url_400x400`, …; gecontroleerd 2026-12-20).
- `stream_url` blijft een losse sleutel: leeg (nieuwe standaard) betekent "die van het profiel"; een
  ingevulde waarde wint. Een `stream_url` die gelijk is aan de stream van een van de profielen geldt
  als leeg (volg het profiel), zodat een upstream-`config.json` met de oude Radio 2-URL een
  zenderwissel niet stil blokkeert.
- Meldingen die nu vast "Radio 2" zeggen ("-> Radio 2", "Sonos speelt Radio 2") gebruiken de
  profielnaam. De web-UI toont de profielnaam waar nu "Radio 2" vast staat in de bron-schakelaar en
  de statusregel.
- Wisselen van zender tijdens het draaien (REST, MQTT of env bij het starten; niet via de web-UI): de stream herstart (`restart_stream`),
  de detector-toestand wordt gereset, een lopend reclameblok wordt afgebroken naar de radio-modus, en
  als de Sonos-modus actief is speelt de speaker de vertraagde stream van de nieuwe zender.
- Het reclamevenster (:54–:12) is gedeeld. Het nieuwsvenster verschilt per profiel (zie 4).

### 3. Tijdzone en poort (bugs uit de proef)

- De uur-afhankelijke logica (`_is_commercial_window`, `_is_top_of_hour_news_window`,
  `_effective_intro_threshold`) rekent in `Europe/Amsterdam`, ongeacht de tijdzone van de container.
  Nu gebruikt ze `datetime.now()`, en de container draait op UTC.
- De poort in de stream-URL voor de Sonos (`server_port`, nu vast `8000`) komt uit `PORT`.

### 4. Toestandslogica: nieuwsvenster, tweede intro, vaste terugkeer

Gemeten op 3FM in het blok van 14:00 (2026-12-20, Nederlandse tijd, uit het detectielog):

| Tijd | Herkend | Gedaan | Juist? |
|---|---|---|---|
| 13:57:21 | intro | naar Spotify | ja |
| 14:03:11 | outro 1 (66%) | terug naar radio ("outro buiten nieuwsvenster") | nee, het nieuws begon |
| 14:05:51 | intro 2, behandeld als nieuw blok | naar Spotify | toevallig goed |
| 14:09:57 | begin van de eindtune als "2e intro" (40%, kern) | blijft op Spotify | nee |
| 14:09:59 | de eindtune (77%) | genegeerd (10 s na een intro) | nee |
| 14:17:57 | noodrem na 8 min | terug naar radio | |

In de andere drie 3FM-uren viel outro 1 op :00:41, :00:54 en :58:57. Bij 13 van de 14 herkende
outro's die dag (beide zenders) scoorde de intro in de seconde ervoor al 31–51%: het begin van de
eindtune lijkt op de kern van de intro.

Upstream v1.5.4 (na de proef) zet een blok dat tussen :02 en :12 begint direct op "tweede blok" en
telt de schakelende intro als intro. Volgens de code was het blok van 14:00 daarmee bij 14:09:59
geëindigd, maar met het nieuws op de radio; afgespeeld is dat niet. B blijft nodig voor de
reserve-route: een blok dat vóór :02 begon zonder herkende outro 1 (zoals Radio 2 om 14:00) staat na
150 s open voor een "2e intro", en dan kan het begin van de eindtune de eindtune zelf blokkeren.

- **A. Nieuwsvenster per profiel.** Een outro telt als "outro 1, nieuws volgt" binnen het
  nieuwsvenster van het profiel: `radio2` :58–:02 (als upstream), `3fm` :58–:04. Instelbaar met
  `news_window_end_minute`: `-1` = die van het profiel (standaard), anders 0–12; begin blijft :58. Gevolg van een ruimer
  venster: valt er een blok zonder nieuws in, dan wacht de app op een tweede blok tot de bestaande
  nieuws-noodrem (5 min na outro 1) hem terugzet.
- **B. Tweede intro pas na 3 s bevestigen.** Een intro die de toestand naar "tweede blok" zou zetten,
  wordt eerst voorlopig. Komt er binnen 3 s een outro boven de drempel, dan vervalt de voorlopige intro
  en wordt die outro beoordeeld zoals elke outro in die toestand (binnen het nieuwsvenster en nog geen
  outro 1: "outro 1, nieuws volgt"; anders terug naar de radio); anders wordt de intro na 3 s bevestigd en gelden de
  bestaande regels (geen outro binnen 10 s na een intro) vanaf dat moment. Een intro die van radio naar
  Spotify schakelt, verandert niet.
- **C. Vaste terugkeer.** Nieuwe sleutel `force_radio_minute`: `-1` = uit (standaard, gedrag
  als upstream), anders een minuut 0–59. Staat de app in de automatische reclamemodus (ook tijdens
  overgeslagen nieuws) op het moment dat de klok (`Europe/Amsterdam`) xx:MM:00 passeert, dan schakelt
  hij terug naar de radio met een eigen melding ("vast terugkeertijdstip"). Een blok dat pas na xx:MM
  begint, merkt er niets van tot het volgende uur; dan geldt de noodrem. Handmatig Spotify
  (`manual_spotify`) blijft ongemoeid. De controle "met rust laten" (zie 5) geldt ook hier.
  Ter informatie, gemeten einde (outro 2) op 2026-12-20: Radio 2 :05:37–:07:07, 3FM :04:32–:09:59; een
  waarde van :08 had het 3FM-blok van 14:00 bijna 2 minuten te vroeg afgebroken.

### 5. Sonos headless: actief, slapend, herstart

Toestand "actief" (`sonos_active`) betekent: de app mag de speaker aansturen.

- **Met rust laten**: vóór elke automatische omschakeling (intro, outro, noodrem, vaste terugkeer) controleert de app
  de speaker (coördinator van zijn groep). Ook een periodieke controle (bijvoorbeeld elke 15 s, binnen
  de bestaande poll-lus) doet dat, zodat Home Assistant het ziet zonder op het volgende blok te
  wachten. Bij een **ingreep van de gebruiker** zet de app `sonos_active` op uit, schakelt niet, en
  meldt dat (event, MQTT-status). Een ingreep is:
  - de speaker is **gepauzeerd** (`PAUSED_PLAYBACK`), of
  - hij speelt **iets anders** dan de vertraagde stream van deze app of de wachtrij die de app uit de
    favoriet laadde, of
  - hij is **gestopt** (`STOPPED`) terwijl de app in de 20 s daarvoor zelf niets schakelde en de
    eigen stream-status `live` was. Een stop kort na een omschakeling (wachtrij laden, zenderwissel)
    of tijdens een haperende NPO-stream is geen ingreep.
  - `TRANSITIONING` is geen ingreep; de volgende controle beslist.
- **Speaker onbereikbaar** (geen antwoord, bijvoorbeeld zonder stroom): geen ingreep. De app blijft
  actief, logt het en probeert het bij de volgende controle of omschakeling opnieuw.
- Opnieuw actief worden gebeurt alleen door een expliciete start: UI-knop, `POST /api/sonos/start`, of
  MQTT-schakelaar "Actief" aan.
- **Na een herstart** (anti-doel: ongevraagd muziek) start de app altijd met `sonos_active` uit, en
  publiceert hij dat (retained) zodra MQTT verbonden is. Hij herstelt geen eerdere toestand: een nieuw
  proces kan niet zien of de speaker stil is omdat de pod wegviel of omdat de gebruiker hem uitzette,
  en weet niet hoe oud een bewaarde "aan" is. Er is geen autostart-instelling. Wie na een herstart
  automatisch wil hervatten, doet dat buiten de app, bijvoorbeeld met een Home Assistant-automatisering
  op beschikbaarheid `online`, met eigen voorwaarden (tijd, aanwezigheid, speaker vrij).
- Handmatig wisselen (UI-knop of MQTT-knop "Nu naar Spotify / Nu naar radio") blijft werken zoals
  upstream `POST /api/mode`.

### 6. Fades

- Nieuwe sleutels `fade_out_seconds` (zachter, naar de omschakeling toe) en `fade_in_seconds` (harder,
  na de omschakeling), grenzen 0–10 s. Standaard elk **1,0 s**: gelijk aan het huidige gedrag bij de
  standaard `crossfade_seconds` van 2 s (upstream: de helft, begrensd op 0,3–2,5 s). De waarde is altijd
  een gewoon getal, zodat UI en MQTT hem kunnen tonen.
- Een bestaand `config.json` met een eigen `crossfade_seconds` en zonder fade-sleutels: bij het laden
  worden beide fades eenmalig op de upstream-afleiding gezet (helft, begrensd op 0,3–2,5 s) en
  bewaard, zodat een upstream-gebruiker die de crossfade aanpaste hetzelfde hoort. Na deze migratie
  blijven beide fade-sleutels altijd in `config.json` staan, ook als ze gelijk zijn aan standaard + env
  (uitzondering op de regel in 1), zodat de migratie niet opnieuw afgaat.
- Het moment waarop het zachter zetten begint, rekent met `fade_out_seconds` in plaats van
  `crossfade_seconds`: het zachter zetten is klaar op het moment dat de tune de speaker bereikt
  (`delay_seconds − fade_out_seconds` na de detectie), zoals upstream dat nu met de crossfade bedoelt.
- Geldt voor Sonos; de browser- en Chromecast-routes houden `crossfade_seconds`.

### 7. MQTT en Home Assistant

Aan zodra `mqtt_host` gezet is (`NONSTOP_MQTT_HOST`). Sleutels: `mqtt_host`, `mqtt_port` (1883),
`mqtt_username`, `mqtt_password` (beide optioneel), `mqtt_base_topic` (standaard `top2000-nonstop`;
bevat nooit de zender, zodat het topic bij een zenderwissel gelijk blijft), `mqtt_discovery_prefix`
(`homeassistant`), `mqtt_instance_id` (standaard `top2000-nonstop`). Wie twee instanties draait, geeft
elk een eigen `mqtt_base_topic` en `mqtt_instance_id`.

- Home Assistant-discovery: één apparaat "Top 2000 Non-Stop" (met `instance_id` in de unieke ids),
  configuratie retained, beschikbaarheid via een last-will-bericht (`online`/`offline`).
- Entiteiten:

| Type | Naam | Toestand / commando |
|---|---|---|
| switch | Actief | `sonos_active`; aan = `POST /api/sonos/start`, uit = stop (pauzeert speaker) |
| sensor | Bron | `radio` / `commercial` / `news` (nieuws overgeslagen) / `manual_spotify` |
| sensor | Nu op de radio | "Artiest – Titel" van het zenderprofiel |
| sensor | Nu op Spotify | titel/artiest van de Sonos tijdens reclame, anders leeg |
| sensor | Blokken overgeslagen | teller (`blocks_skipped`) |
| sensor | Stream | `live` / `connecting` / `error` |
| button | Nu naar Spotify | als de UI-knop |
| button | Nu naar radio | als de UI-knop |
| select | Zender | `radio2` / `3fm` (labels "NPO Radio 2" / "NPO 3FM") |
| select | Speaker | spelers in hetzelfde Sonos-huishouden (via de ingestelde speaker) |
| select | Playlist | Sonos-favorieten |
| switch | Nieuws overslaan | `skip_news_and_traffic` |
| number | Uiterlijk terug om minuut | `force_radio_minute` (−1 = uit, 0–59) |
| number | Voorsprong | `delay_seconds` |
| number | Fade omlaag / Fade omhoog | `fade_out_seconds` / `fade_in_seconds` |

- Commando's via MQTT lopen door dezelfde functies als UI/REST en worden als UI-overschrijving
  bewaard (voorrangsregel A). Een wijziging via UI of REST verschijnt binnen een seconde als nieuwe
  MQTT-toestand, en andersom in de UI via de bestaande WebSocket.
- Een broker die wegvalt of niet bereikbaar is bij het starten, mag de detectie en de Sonos-sturing
  niet stoppen: de app logt het en probeert opnieuw met oplopende wachttijd.
- Toestanden worden alleen bij verandering gepubliceerd (niet elke seconde), behalve de
  beschikbaarheid.

### 8. Detectielog

Nu schrijft de app elke seconde een regel naar `logs/detection_log.jsonl` (gemeten: ±26 MB per dag per
instantie), zonder grens. Nieuwe sleutels:

- `diag_log`: `full` (standaard, gedrag als upstream), `events` (alleen gebeurtenissen en near-misses)
  of `off`.
- `diag_log_max_mb` (standaard 50): bij overschrijding wordt het bestand gedraaid, één oud bestand
  blijft bewaard.

### 9. Container

- Rootless (vaste uid/gid 10001), `chown` van de app-map vóór `USER`, read-only root filesystem
  mogelijk (alles wat schrijft gaat naar `NONSTOP_DATA_DIR`).
- Basisimage met vaste versie (geen zwevende tag); Python-afhankelijkheden vastgezet via een
  constraints-bestand bij `pip install`, zodat `requirements.txt` voor upstream ongewijzigd ruim blijft.
- `ffmpeg` blijft (nodig voor de jingles); geen bouwgereedschap in het eindimage.
- `GET /healthz`: 200 zolang het proces draait, zonder netwerk (liveness). Readiness gebruikt hetzelfde
  pad; de stream-status hoort daar niet in (een NPO-storing mag de pod niet laten herstarten).
- `TZ` speelt geen rol meer voor de logica (zie 3).
- `PUBLIC_WEB_MODE` blijft zoals upstream; in de cluster uit.
- `README.md` krijgt een Engelstalige of Nederlandstalige sectie (taal van upstream: Nederlands)
  "Docker / Kubernetes / Home Assistant" met alle env-variabelen; `.env.example` met alle
  `NONSTOP_*`-sleutels.

### 10. CI (GitHub Actions in de fork)

- Op elke push en PR: `ruff check`, `pytest`.
- Op `main` en op tags `v*-fork.*`: image bouwen (met laagcache) en pushen naar
  `ghcr.io/isenne/top2000-non-stop`, getagd met de korte commit-sha en bij een tag met de versie.
  Nooit `latest` als enige tag waarnaar gedeployed wordt.
- Geen geheimen nodig behalve het ingebouwde `GITHUB_TOKEN` voor ghcr.

### 11. Git-werkwijze

- `main` van de fork = upstream + onze wijzigingen; daar wordt het image van gebouwd. Spec en plan
  staan in `docs/fork/` op `main`.
- Elke wijziging komt op een eigen branch vanaf de fork-`main` (onderwerpen stapelen op elkaar) en gaat
  via een PR met groene CI naar `main`, met "rebase and merge" zodat de geschiedenis lineair blijft.
- Voor upstream wordt per onderwerp een aparte branch vanaf `upstream/main` gemaakt, met de commits van
  dat onderwerp ge-cherry-picked (zonder `docs/fork/` en zonder `.github/`). Een onderwerp dat op een
  eerder onderwerp bouwt, wordt pas aangeboden als dat eerdere upstream is opgenomen.
- De fork-`main` volgt upstream door te rebasen op `upstream/main` en daarna te force-pushen
  (`--force-with-lease`). Commit-sha's in de fork veranderen daarbij; deploys pinnen daarom op
  image-tags van versies, niet op sha's van `main`.
- Upstream-PR's klein en per onderwerp, in deze volgorde: (1) tijdzone + poort, (2) env-config +
  gegevensmap + alleen-overschrijvingen, (3) zenderprofielen, (4) nieuwsvenster per profiel +
  tweede intro bevestigen (4A en 4B), (5) vaste terugkeer (4C), (6) fades, (7) headless (met rust laten,
  altijd uit starten), (8) detectielog, (9) MQTT, (10) container + healthz. CI blijft
  fork-only tenzij upstream erom vraagt.
- Commits volgen de stijl van upstream: één Engelse onderwerpregel zonder body en zonder trailers,
  `<onderdeel>: <wat er verandert> (<details>)`, bijvoorbeeld
  `web: fix Spotify reconnect race on reopen (single-flight token refresh & SDK init)`. Onderdelen
  naar de map of laag: `web`, `sonos`, `config`, `mqtt`, `docker`, `ci`, `docs`. Een release is een
  commit `vX.Y.Z: <samenvatting>` met tag `vX.Y.Z`; versienummers en releases van upstream bepaalt de
  maker, niet de fork. Geen merge-commits.
- Releases van de fork zijn alleen een tag `v<upstream-versie>-fork.<n>` (bijvoorbeeld
  `v1.5.3-fork.1`), zonder versie-commit, zodat ze nooit botsen met tags van upstream. CI publiceert het
  image op die tags.

### 12. Deploy (buiten deze repo)

Wat de app biedt voor een deploy op Kubernetes; de manifesten zelf horen bij het cluster, niet hier:

- Eén replica (de app houdt toestand in het geheugen en stuurt één speaker of groep aan).
- Een LAN-IP dat de Sonos-speakers kunnen bereiken, bijvoorbeeld via multus/macvlan, zodat de
  vertraagde stream bereikbaar is en SSDP-discovery werkt. Zonder SSDP werkt een vast speaker-IP.
- Geen Ingress nodig; de web-UI is bereikbaar op het LAN-IP en `PORT`.
- Alle instellingen via env; geheimen (`NONSTOP_MQTT_PASSWORD`) uit een Secret.
- Uitgaand verkeer dat de app nodig heeft: HTTPS naar `icecast.omroep.nl`, `www.nporadio2.nl`,
  `www.npo3fm.nl` en `open.spotify.com`; de Sonos-speakers (TCP 1400, SSDP UDP 1900); de MQTT-broker.
  Inkomend: de speakers en browsers op `PORT`.

## Beveiliging

- De REST-API en de web-UI hebben geen login, ook upstream niet. Wie het LAN-IP bereikt, kan de
  Sonos bedienen. Bedoeld voor een eigen thuisnetwerk; niet publiek ontsluiten.
- MQTT-commando's worden gevalideerd tegen de bekende waarden (zender, speaker uit het huishouden,
  favoriet uit de lijst, getallen binnen grenzen). Een onbekende waarde wordt geweigerd en gelogd,
  niet half toegepast.
- Env-waarden die IP's of URL's zijn, komen alleen uit het manifest; de app haalt geen URL's op die
  van MQTT komen (de zender is een keuze uit profielen, geen vrije URL).
- Geen geheimen in logs: het MQTT-wachtwoord wordt nooit gelogd of in `GET /api/config` getoond.

## Tests (proportioneel)

- Config: voorrang standaard → env → overschrijving; typeomzetting inclusief foute waarde (stop met
  melding); onbekende `NONSTOP_`-variabele (waarschuwing); `config.json` bevat alleen afwijkingen van
  standaard + env, en een waarde terugzetten haalt hem eruit; oud volledig `config.json` blijft werken.
- Zenderprofiel: lege `stream_url` volgt het profiel, ingevulde wint; wisselen reset de toestand.
- Tijdvensters in `Europe/Amsterdam` met een container in UTC (randen :54, :12, :58, :02, 06:00).
- Toestandslogica, door de per-seconde scores uit het detectielog van 2026-12-20 opnieuw af te spelen
  (fixtures in `tests/`, zonder persoonsgegevens: alleen tijd, scores en modus): het 3FM-blok van 14:00
  eindigt met A en B op de outro van 14:09:59 en slaat het nieuws over; de andere zeven blokken geven
  dezelfde omschakelingen als in de proef. Het log heeft één waarde per seconde en de detector rekent
  per audiobrok: de test toont wat de logica doet, niet wat de detector hoort.
- Reserve-route: blok begonnen om :00:43 zonder outro 1, na 150 s een intro-score boven de drempel en
  2 s later een outro → terug naar de radio (zonder B blijft hij op Spotify tot de noodrem).
- B los: voorlopige intro + outro binnen 3 s buiten het nieuwsvenster → radio; binnen het
  nieuwsvenster zonder eerdere outro 1 → "outro 1, nieuws volgt"; voorlopige intro zonder outro → na
  3 s bevestigd.
- Validatie: `NONSTOP_STATION=radio3`, `NONSTOP_FADE_OUT_SECONDS=30`, `NONSTOP_FORCE_RADIO_MINUTE=75`
  → stop bij starten; dezelfde waarden via REST → geweigerd, config ongewijzigd.
- C: blok actief bij xx:MM:00 → radio; uit (`-1`) → geen effect; `manual_spotify` → geen effect; blok
  dat na xx:MM begint → geen effect dat uur.
- Met rust laten, met een nep-SoCo-coördinator: gepauzeerd en iets anders → uit; onze stream en onze
  wachtrij → schakelt; gestopt 5 s na een eigen omschakeling of bij stream-status niet `live` → blijft
  actief; gestopt zonder eigen omschakeling in 20 s en stream `live` → uit; onbereikbaar → blijft
  actief.
- Herstart: de app start uit en publiceert "uit", ook als er een retained "aan" op de broker staat.
- MQTT: discovery-payloads (unieke ids, beschikbaarheid), commando → zelfde functie als REST,
  ongeldige commando's geweigerd, wachtwoord niet in de config-API.
- Fades: startmoment van het zachter zetten bij gegeven `delay_seconds` en `fade_out_seconds`;
  standaard 1,0 s; oud `config.json` met `crossfade_seconds` 4 geeft fades van 2,0 s, en na terugzetten
  op 1,0 s blijven ze bij de volgende start 1,0 s.

## Wat aan de bouwer is

- MQTT-bibliotheek (een asyncio-vriendelijke, met vaste versie), indeling van modules en klassen
  (OOP zoals upstream), de precieze topic-namen onder `mqtt_base_topic`, het discovery-formaat
  (per entiteit of apparaat-discovery), de pollfrequentie binnen de genoemde grenzen, en hoe de UI de
  profielnaam krijgt (state-veld).

## Bekend en geaccepteerd

- Bij het wisselen naar Spotify is er een kort stil moment terwijl de Sonos de wachtrij laadt (gehoord
  in de proef). Kortere fades maken het korter; helemaal weg is buiten deze spec.
- De proef gaf vier uur meetgegevens per zender, op één zondag. Het 3FM-nieuwsvenster (:58–:04) rust op
  vier gemeten blokken.
