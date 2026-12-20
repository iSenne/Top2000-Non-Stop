<div align="center">
  <img src="app/static/logo.png" alt="Top 2000 Non-Stop Logo" width="120" />
  <h1>Top 2000 Non-Stop</h1>
  <p><strong>Luister live naar NPO Radio 2 — en vervang elk reclameblok automatisch door jouw eigen Spotify-muziek.</strong></p>
  <p>
    <img alt="Android" src="https://img.shields.io/badge/Android-Kotlin%20%2B%20Compose-1DB954?style=flat-square" />
    <img alt="PC Web" src="https://img.shields.io/badge/PC%20Web-FastAPI%20%2B%20HTML5-E30613?style=flat-square" />
    <img alt="Speakers" src="https://img.shields.io/badge/Output-Sonos%20%7C%20Chromecast%20%7C%20WiFi%20%7C%20Bluetooth-F9D976?style=flat-square" />
    <img alt="Built with Gemini Neon" src="https://img.shields.io/badge/Built%20with-Gemini%20Neon-4285F4?style=flat-square" />
  </p>
</div>

---

## Wat is Top 2000 Non-Stop?

Tijdens de Top 2000 op NPO Radio 2 wil je ongestoord genieten van muziek — niet van 10 minuten aan reclameblokken rond elk heel uur.

**Top 2000 Non-Stop** analyseert de NPO Radio 2 livestream in realtime met lokale audio-herkenning (geen cloud, geen externe AI-sleutels nodig). Zodra het reclameblok begint, schakelt de speler met een vloeiende crossfade over naar een zelfgekozen Spotify-afspeellijst (standaard *Verdwenen uit de Top 2000 (2026)* op shuffle). Zodra de reclame weer voorbij is, keert hij automatisch terug naar NPO Radio 2.

Beschikbaar als **volledig zelfstandige Android-app** én als **PC-webspeler / Windows `.exe`**.

---

## Hoe werkt het?

```mermaid
flowchart LR
    A["📻 NPO Radio 2<br/>Live stream"] --> B["⏱️ 4 sec vooruit-buffer<br/>& jingle-analyse"]
    B -->|"Intro-jingle herkend"| C["🎵 Vloeiende crossfade<br/>naar Spotify (shuffle)"]
    C -->|"Outro 1 rond heel uur<br/>(Nieuws skip AAN)"| D["📰 Nieuws & verkeer<br/>+ Blok 2 overslaan"]
    D -->|"Outro 2 herkend"| E["📻 Vloeiend terug<br/>naar NPO Radio 2"]
    C -->|"Outro herkend<br/>(Nieuws skip UIT)"| E
    C -.->|"Noodrem per blok<br/>(standaard 8 min)"| E
    D -.->|"Noodrem reset bij blok 2"| E
```

### 1. Vooruit-luisteren zonder een seconde reclame te horen
De app luistert live mee op de NPO Radio 2 stream en houdt een korte lokale buffer aan (standaard **4 seconden**). Doordat de detector de *intro-jingle* al herkent vóórdat het vertraagde geluid jouw speaker bereikt, wordt de reclame precies vóór het eerste reclamewoord weggeknipt.

### 2. Slim omgaan met nieuws & verkeer rond het hele uur
Rond het hele uur bestaat de reclame op Radio 2 meestal uit **twee blokken**:
1. **Blok 1** (~4 min vóór het hele uur): *intro → reclame → outro 1*
2. **Nieuws & verkeersinformatie** (~3 min rond het hele uur)
3. **Blok 2** (~3 min over het hele uur): *intro 2 → reclame → outro 2*

Met de schakelaar **Nieuws & verkeer overslaan** blijft je Spotify-muziek rond het hele uur gewoon doorspelen na *outro 1*, herkent de app blok 2 (via *intro 2* én micro-stilte spotpauzes), en schakelt pas terug naar Radio 2 bij *outro 2*.

### 3. Noodrem bij een gemiste outro
Mocht een *outro-jingle* door een uitzondering gemist worden (bijvoorbeeld doordat een dj eroverheen praat), dan schakelt de ingebouwde **noodrem** na een instelbare maximale tijd (standaard **8 minuten per reclameblok**) altijd vanzelf terug naar Radio 2. Staat *Nieuws & verkeer overslaan* aan, dan begint deze teller bij het 2e reclameblok automatisch opnieuw.

---

## Belangrijkste functies

- **Full-Bleed Ambient Speler:** de achtergrond kleurt dynamisch mee met de **HD-albumhoes** (`640×640`) van het nummer dat nu speelt.
- **Duidelijke bron-schakelaar:** wissel direct tussen **Radio 2** en **Spotify** met live equalizer en heldere statusregel.
- **Alle Top 2000-noteringen (1999–2026) offline ingebouwd:** bij elk nummer op Radio 2 én op Spotify zie je direct de **hoogste notering ooit**, het **piekjaar** en het **aantal noteringen** (of *laatst in* bij verdwenen nummers).
- **Complete Top 2000 van 2026 gids:** open met 1 tik naast Play (bij Radio 2) alle 2.000 nummers per uur — springt van 25 t/m 31 dec automatisch naar het **huidige uur**, inclusief stijgers (`▲`), dalers (`▼`), nieuwe binnenkomers (`★`), Top 10 en zoeken.
- **Flexibele audio-output (Spotify Connect-stijl speaker-kiezer):**
  - **Sonos (Wi-Fi):** stuurt Sonos-kamers rechtstreeks aan over je eigen netwerk (UPnP/SOAP) met vloeiende volume-fades en ondersteuning voor Sonos Favorieten.
  - **Chromecast (Google Cast):** speelt Radio 2 rechtstreeks over Wi-Fi op Google Nest Audio/Mini, Nest Hub, Chromecast en Google TV, en schakelt tijdens reclame via Spotify Connect over.
  - **WiFi-speaker (DLNA / Spotify Connect):** werkt met o.a. WiiM, HEOS, Bluesound en andere netwerkspeakers.
  - **Telefoon / Bluetooth / PC-browser:** werkt direct op oortjes, auto, Bluetooth-box of computer, inclusief 1-tik Spotify klaarzetten en slimme achtergrondcontrole.
- **Vorige & Volgende nummer + nummer hervatten:** tijdens Spotify kun je nummers skippen en bij het volgende reclameblok op precies dezelfde seconde verdergaan.

---

## Aan de slag

### 1. PC-versie starten

**Optie A — Direct starten op Windows (`.exe`, aanbevolen)**
1. Download `Top2000-Non-Stop.exe` via de [Releases-pagina](https://github.com/bovaha/Top2000-Non-Stop/releases/latest).
2. Dubbelklik op `Top2000-Non-Stop.exe` — Python installeren is niet nodig. De webinterface opent automatisch op `http://127.0.0.1:8000`.

**Optie B — Starten vanuit Python (Windows / macOS / Linux)**
```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
pip install -r requirements.txt
python launcher.py
```
De webinterface opent automatisch op `http://127.0.0.1:8000` (op Windows kun je daarna gewoon dubbelklikken op `Start_Radio2_Tool.bat`).

### 2. Android-app installeren
Download de nieuwste `.apk` (`Top2000-Non-Stop-v*.apk`) via de [Releases-pagina](https://github.com/bovaha/Top2000-Non-Stop/releases/latest) en installeer deze direct op je Android-telefoon.

### 3. Spotify koppelen (eigen gratis Client ID)
Voor de **PC-browser**, **Chromecast** of **WiFi-speaker (Spotify Connect)** maak je in ~1 minuut een eigen gratis app aan op [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard):
- Redirect URI voor PC-web: `http://127.0.0.1:8000/callback`
- Redirect URI voor Android: `top2000nonstop://callback`
- Plak je eigen **Client ID** in de app — er worden nooit sleutels gedeeld tussen gebruikers.
- *(Gebruik je **Sonos** of **Telefoon / Bluetooth** zonder Spotify Connect? Dan heb je géén Spotify Developer Client ID nodig!)*

---

## Docker / Kubernetes / Home Assistant

Op een thuisserver kan Top 2000 Non-Stop zonder geopende browser een Sonos-speaker aansturen. Je bedient hem via de webinterface of via Home Assistant (MQTT).

### Starten met Docker Compose

```bash
cp .env.example .env    # vul het IP-adres van je speaker en eventueel je MQTT-broker in
docker compose up -d --build
```

De webinterface staat daarna op `http://<ip-van-je-server>:8000`. Het image staat standaard in publieke webmodus (`PUBLIC_WEB_MODE=1`), die de Sonos- en Chromecast-bediening verbergt; `compose.yaml` zet daarom `PUBLIC_WEB_MODE=0`. Zet dat ook in je eigen manifest als je de Sonos wilt aansturen.

De container draait als gebruiker 10001 met een alleen-lezen root-bestandssysteem. `config.json` en `logs/` staan in het volume op `/data`. `GET /healthz` geeft `{"ok": true}` zolang het proces draait; de status van de radiostream telt daar niet in mee.

Voor de Sonos-route zet je je Spotify-playlist in de Sonos-app bij je Sonos-favorieten en kies je die favoriet (`NONSTOP_SONOS_FAVORITE_TITLE`, of in de webinterface).

### Sonos: de container moet op je thuisnetwerk

De Sonos haalt de vertraagde radiostream bij de app op, en het zoeken naar speakers (SSDP) werkt alleen op hetzelfde netwerk. De container heeft dus een adres op je LAN nodig:

- **Docker Compose**: `network_mode: host` (staat al in `compose.yaml`).
- **Kubernetes**: geef de pod een LAN-IP, bijvoorbeeld met multus en een macvlan-netwerk. Werkt het zoeken naar speakers daar niet, dan werkt een vast speaker-IP (`NONSTOP_SONOS_SPEAKER_IP`) wel.

### Kubernetes

- Eén replica: de app houdt zijn toestand in het geheugen en stuurt één speaker of groep aan.
- Zet **`enableServiceLinks: false`** op de pod. Anders zet Kubernetes voor elke Service in de namespace omgevingsvariabelen in de container, en die botsen met het voorvoegsel `NONSTOP_`. Een Service met de naam `nonstop` geeft bijvoorbeeld `NONSTOP_PORT=tcp://…` (een waarschuwing over een onbekende variabele); een Service `nonstop-mqtt` geeft `NONSTOP_MQTT_PORT=tcp://…`, een ongeldige waarde waarop de app bij het starten stopt.
- Liveness- en readiness-probe: `GET /healthz` op `PORT`.
- Een beschrijfbaar volume op `/data` (een `emptyDir` is genoeg). Zonder blijvend volume valt een wijziging in de webinterface bij een herstart terug naar de waarde uit het manifest.
- `NONSTOP_MQTT_PASSWORD` uit een Secret, niet als gewone waarde in het manifest.
- Een Ingress is niet nodig: de webinterface is bereikbaar op het LAN-IP van de pod.
- Geheugen: een limiet van 512 Mi laat ruim marge; een container die alleen detecteert, gebruikte in een meting na 7 uur ongeveer 115 MiB.
- Een NetworkPolicy geldt meestal niet voor de extra LAN-interface van multus/macvlan. Wie de app op dat adres kan bereiken, regel je dus op je LAN (firewall, VLAN), niet in de cluster. Zet op de cluster-interface wel een default-deny NetworkPolicy en sta alleen toe wat de app daar nodig heeft: inkomend de probes, uitgaand DNS en de MQTT-broker, en de NPO-stream als die via de cluster-interface loopt.

```yaml
# Fragment van de pod-spec
spec:
  enableServiceLinks: false
  automountServiceAccountToken: false   # de app praat niet met de Kubernetes-API
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
    runAsGroup: 10001
    fsGroup: 10001
    seccompProfile:
      type: RuntimeDefault
  containers:
    - name: top2000-nonstop
      env:
        - name: PUBLIC_WEB_MODE
          value: "0"
      resources:
        requests: { memory: 128Mi, cpu: 50m }
        limits: { memory: 512Mi }
      securityContext:
        readOnlyRootFilesystem: true
        allowPrivilegeEscalation: false
        capabilities:
          drop: ["ALL"]
      livenessProbe:
        httpGet: { path: /healthz, port: 8000 }
      readinessProbe:
        httpGet: { path: /healthz, port: 8000 }
      volumeMounts:
        - { name: data, mountPath: /data }
        - { name: tmp, mountPath: /tmp }
  volumes:
    - { name: data, emptyDir: {} }
    - { name: tmp, emptyDir: {} }
```

### Instellingen (omgevingsvariabelen)

Elke instelling is te zetten met een omgevingsvariabele. Voorrang, van laag naar hoog: de standaardwaarde, dan de omgevingsvariabele, dan wat je in de webinterface of via MQTT wijzigt (bewaard in `config.json`). Een lege waarde betekent: de standaard, behalve bij `NONSTOP_DATA_DIR` (zie de tabel). Een waarde die niet klopt (geen getal, buiten de grenzen) laat de app bij het starten stoppen met een melding die de variabele noemt; een onbekende `NONSTOP_`-variabele geeft alleen een waarschuwing in het log. De MQTT-instellingen zijn **alleen via een omgevingsvariabele** te zetten: de webinterface, de REST-API en MQTT kunnen ze niet wijzigen, en de app toont ze nergens (ook het wachtwoord niet). `.env.example` bevat alle variabelen.

| Variabele | Standaard | Betekenis |
|---|---|---|
| `NONSTOP_STATION` | `radio2` | Zender: radio2 of 3fm |
| `NONSTOP_STREAM_URL` | leeg | Eigen stream-URL; leeg volgt de zender |
| `NONSTOP_INTRO_THRESHOLD` | `0.45` | Drempel voor het herkennen van de intro-tune, 0-1 |
| `NONSTOP_OUTRO_THRESHOLD` | `0.44` | Drempel voor het herkennen van de outro-tune, 0-1 |
| `NONSTOP_DELAY_SECONDS` | `4.0` | Voorsprong in seconden: zoveel loopt de detectie voor op wat de speaker speelt, 0-20 |
| `NONSTOP_CROSSFADE_SECONDS` | `2.0` | Crossfade in seconden voor browser en Chromecast, 0-10 |
| `NONSTOP_FADE_OUT_SECONDS` | `1.0` | Sonos: seconden zachter zetten vóór de omschakeling, 0-10 |
| `NONSTOP_FADE_IN_SECONDS` | `1.0` | Sonos: seconden harder zetten na de omschakeling, 0-10 |
| `NONSTOP_SAFETY_TIMEOUT_MINUTES` | `8.0` | Noodrem: na zoveel minuten in een blok altijd terug naar de radio, 0-60 |
| `NONSTOP_FORCE_RADIO_MINUTE` | `-1` | Uiterlijk terug naar de radio om minuut xx:MM tijdens een blok; -1 = uit, 0-59 |
| `NONSTOP_COOLDOWN_SECONDS` | `12.0` | Seconden na een omschakeling waarin geen nieuwe intro telt, 0-120 |
| `NONSTOP_DIAG_LOG` | `full` | Detectielog in logs/: full, events (zonder metingen per seconde) of off |
| `NONSTOP_DIAG_LOG_MAX_MB` | `50` | Detectielog wordt boven zoveel MB geroteerd, 1-10000 |
| `NONSTOP_SKIP_NEWS_AND_TRAFFIC` | `true` | Nieuws en verkeer rond het hele uur overslaan: true of false |
| `NONSTOP_NEWS_WINDOW_END_MINUTE` | `-1` | Laatste minuut van het nieuwsvenster na het hele uur; -1 volgt de zender, max 12 |
| `NONSTOP_NEW_TRACK_EACH_BREAK` | `false` | Bij elk reclameblok een nieuw nummer in plaats van verder waar je was: true of false |
| `NONSTOP_SPOTIFY_CLIENT_ID` | leeg | Eigen Spotify Client ID, alleen voor browser, Chromecast en Spotify Connect |
| `NONSTOP_SPOTIFY_PLAYLIST_URI` | `spotify:playlist:3nHt0eHClQi5TXfNTMonAu` | Spotify-playlist voor browser en Chromecast |
| `NONSTOP_SPOTIFY_PLAYLIST_NAME` | `Verdwenen uit de Top 2000 (2026)` | Naam van die playlist in de webinterface |
| `NONSTOP_VOLUME_RADIO` | `0.85` | Volume van de radio, 0-1 |
| `NONSTOP_VOLUME_SPOTIFY` | `0.80` | Volume van Spotify, 0-1 |
| `NONSTOP_OUTPUT_MODE` | `browser` | Uitvoer: browser, sonos of chromecast |
| `NONSTOP_SONOS_SPEAKER_IP` | leeg | IP-adres van de Sonos-speaker |
| `NONSTOP_SONOS_SPEAKER_NAME` | leeg | Naam van de Sonos-speaker in de webinterface |
| `NONSTOP_SONOS_FAVORITE_TITLE` | `Verdwenen uit de Top 2000 (2026)` | Sonos-favoriet die tijdens reclame speelt |
| `NONSTOP_SONOS_USE_DELAYED_STREAM` | `true` | Sonos speelt de vertraagde stream van deze app (true); false speelt de stream direct, zonder voorsprong |
| `NONSTOP_CHROMECAST_IP` | leeg | IP-adres van de Chromecast |
| `NONSTOP_CHROMECAST_PORT` | `8009` | Poort van de Chromecast, 1-65535 |
| `NONSTOP_CHROMECAST_NAME` | leeg | Naam van de Chromecast in de webinterface |
| `NONSTOP_CHROMECAST_MODEL` | leeg | Model van de Chromecast, ingevuld door de webinterface |
| `NONSTOP_CHROMECAST_SPOTIFY_DEVICE_ID` | leeg | Spotify Connect-apparaat-id van de Chromecast |
| `NONSTOP_CHROMECAST_SPOTIFY_DEVICE_NAME` | leeg | Naam van dat Spotify Connect-apparaat |
| `NONSTOP_MQTT_HOST` | leeg | MQTT-broker voor Home Assistant; leeg = geen MQTT. **Alleen via env.** |
| `NONSTOP_MQTT_PORT` | `1883` | Poort van de broker. **Alleen via env.** |
| `NONSTOP_MQTT_USERNAME` | leeg | Gebruikersnaam voor de broker, optioneel. **Alleen via env.** |
| `NONSTOP_MQTT_PASSWORD` | leeg | Wachtwoord voor de broker, optioneel; uit `.env` of een Secret, nooit in git. **Alleen via env.** |
| `NONSTOP_MQTT_BASE_TOPIC` | `top2000-nonstop` | Basis-topic; geef een tweede instantie een eigen waarde. **Alleen via env.** |
| `NONSTOP_MQTT_DISCOVERY_PREFIX` | `homeassistant` | Discovery-prefix van Home Assistant. **Alleen via env.** |
| `NONSTOP_MQTT_INSTANCE_ID` | `top2000-nonstop` | Client-id bij de broker en id in de unieke ids van de entiteiten; per instantie uniek, letters, cijfers, `_` en `-` (geen `/`). Kies een eigen waarde, zie [Beveiliging](#beveiliging). **Alleen via env.** |
| `NONSTOP_DATA_DIR` | `/data` (in het image), anders de app-map | Map voor `config.json` en `logs/`; moet beschrijfbaar zijn. Leeg is niet de standaard van het image: dan schrijft de app in de app-map (`/app`), buiten het volume, en met een alleen-lezen root-bestandssysteem lukt dat niet. Laat hem in de container op `/data` staan. |
| `PORT` | `8000` | Poort van de webinterface en van de vertraagde stream voor de Sonos |
| `TZ` | `Europe/Amsterdam` (in het image) | Tijdzone van de tijden in de webinterface en van de app-logs. De nieuws- en reclamevensters rekenen altijd in Nederlandse tijd. |

### Home Assistant (MQTT)

Zet `NONSTOP_MQTT_HOST` en de app meldt zich via MQTT-discovery als één apparaat "Top 2000 Non-Stop", met beschikbaarheid `online`/`offline` op `<basis-topic>/availability`. Valt de broker weg, dan blijven detectie en Sonos-sturing gewoon werken; de app probeert opnieuw te verbinden. Draai je twee instanties, geef ze dan elk een eigen `NONSTOP_MQTT_BASE_TOPIC` en `NONSTOP_MQTT_INSTANCE_ID`.

Stap voor stap koppelen, een dashboardkaart, voorbeelden van automatiseringen en problemen oplossen: zie [docs/home-assistant.md](docs/home-assistant.md).

| Type | Naam | Toestand / commando |
|---|---|---|
| switch | Actief | de app mag de Sonos aansturen; aan = starten, uit = stoppen (pauzeert de speaker, alleen als de app actief was) |
| sensor | Bron | `radio` / `commercial` / `news` (nieuws overgeslagen) / `manual_spotify` |
| sensor | Nu op de radio | "Artiest – Titel" van de zender |
| sensor | Nu op Spotify | titel en artiest op de Sonos tijdens reclame, anders leeg |
| sensor | Blokken overgeslagen | teller |
| sensor | Stream | `live` / `connecting` / `error` (de stream viel weg; de app verbindt opnieuw) |
| button | Nu naar Spotify | als de knop in de webinterface |
| button | Nu naar radio | als de knop in de webinterface |
| select | Zender | NPO Radio 2 / NPO 3FM |
| select | Speaker | speakers in hetzelfde Sonos-huishouden |
| select | Playlist | je Sonos-favorieten |
| switch | Nieuws overslaan | nieuws en verkeer rond het hele uur overslaan |
| number | Uiterlijk terug om minuut | −1 = uit, 0–59 |
| number | Voorsprong | seconden |
| number | Fade omlaag / Fade omhoog | seconden |

Een wijziging via MQTT werkt net als in de webinterface en wordt ook zo bewaard.

### Gedrag van de Sonos-sturing

**Na een herstart altijd inactief.** De app begint na elke (her)start met "Actief" uit en speelt dus nooit ongevraagd muziek. Hij weet niet of de speaker stil is omdat de container herstartte of omdat jij hem uitzette. Wil je na een herstart automatisch verder, laat dan Home Assistant "Actief" aanzetten, met je eigen voorwaarden.

Het `online`-bericht is retained. De automatisering hieronder start dus niet alleen na een herstart van de app, maar ook na een herstart van Home Assistant (of het herladen van automatiseringen) en na elke herverbinding van de app met de broker. De voorwaarde "de speaker speelt niets" helpt daar niet tegen: die klopt juist ook als jij de muziek zelf hebt uitgezet. Daarom staat er een schakelaar in die alleen jij bedient: een helper `input_boolean` "Top 2000 automatisch starten". Zet die aan als je de Top 2000 wilt horen en uit als je klaar bent. Koppel hem niet aan "Actief", want dat staat na elke herstart uit.

```yaml
- alias: "Top 2000 Non-Stop: weer actief na een herstart"
  triggers:
    - trigger: mqtt
      topic: top2000-nonstop/availability   # <basis-topic>/availability
      payload: "online"
  conditions:
    - condition: state
      entity_id: input_boolean.top_2000_automatisch_starten   # jouw helper; uit = niet automatisch starten
      state: "on"
    - condition: time
      after: "08:00:00"
      before: "23:00:00"
    - condition: not   # neemt de speaker niet over als er iets anders speelt
      conditions:
        - condition: state
          entity_id: media_player.jouw_sonos
          state: "playing"
  actions:
    - action: switch.turn_on
      target:
        entity_id: switch.top_2000_non_stop_actief   # controleer de entity-id in Home Assistant
```

**Met rust laten.** Vóór elke automatische omschakeling en elke 15 seconden kijkt de app wat de speaker doet. Grijp je zelf in, dan zet de app "Actief" uit en schakelt hij niet meer, tot je hem weer aanzet (knop, `POST /api/sonos/start` of MQTT). Een ingreep is:

- de speaker staat op **pauze**;
- de speaker speelt **iets anders** dan de radiostream van de app of de wachtrij die de app uit je favoriet laadde;
- de speaker is **gestopt** terwijl de app in de 20 seconden daarvoor zelf niets schakelde en de radiostream `live` was. Een stop kort na een eigen omschakeling, of nadat de NPO-stream haperde, telt niet als ingreep.

Is de speaker **onbereikbaar** (bijvoorbeeld zonder stroom), dan blijft de app actief en probeert hij het bij de volgende controle opnieuw.

**Bekende beperkingen**

- Een Sonos-wachtrij die je zelf hebt vervangen, telt nog als de wachtrij van de app; dat ziet de app niet als ingreep.
- Twee routes zijn nog niet op een echte speaker getest: de terugvalroute voor een favoriet (`play_uri`, als het laden in de wachtrij mislukt) en de directe stream zonder voorsprong (`NONSTOP_SONOS_USE_DELAYED_STREAM=false`). Zie je de app daar zichzelf uitzetten, meld het dan als issue bij deze fork op GitHub.

### Beveiliging

De webinterface en de REST-API hebben geen login: iedereen die de app op het netwerk bereikt, kan je Sonos bedienen. Draai hem alleen op je eigen thuisnetwerk en stel hem nooit open voor internet. Een login-proxy (forward auth of een OIDC-proxy) beschermt alleen het adres waarop die proxy de app aanbiedt. De eigen poort van de app (`PORT`) blijft open op je LAN, met de hele webinterface en API zonder login: de Sonos (en een Chromecast) haalt de stream daar zelf op, via `http://<ip-van-de-app>:<PORT>/api/radio-stream`. Wie die poort kan bereiken, beperk je zelf, met netwerkscheiding of een firewall op de LAN-interface.

MQTT:

- De verbinding met de broker is niet versleuteld: de app ondersteunt nog geen TLS. Gebruikersnaam, wachtwoord en commando's gaan leesbaar over je netwerk.
- Geef de app een eigen broker-gebruiker, niet die van Home Assistant (die mag meestal alles). Sta in de ACL van die gebruiker alleen `<basis-topic>/#` en `<discovery-prefix>/+/<instance-id>/#` toe, bij Mosquitto bijvoorbeeld:

  ```
  user top2000-nonstop
  topic readwrite top2000-nonstop/#
  topic write homeassistant/+/mijn-top2000/#
  ```

- Kies een eigen `NONSTOP_MQTT_INSTANCE_ID` (hierboven `mijn-top2000`). De standaard staat in deze README, en een tweede client met hetzelfde id gooit de app van de broker.
- Zet het MQTT-wachtwoord in `.env` of een Secret, nooit in git.

---

## Projectstructuur

```text
├── app/                       # Python FastAPI backend + webinterface
│   ├── detector.py            # Lokale audio-herkenning (8 kHz spectrale correlatie + spotpauzes)
│   ├── stream_manager.py      # Icecast ingest, 4s ringbuffer, state machine & WebSockets
│   ├── sonos_controller.py    # Lokale Sonos UPnP/SoCo bediening
│   ├── chromecast_controller.py # Native Google Cast (CASTV2) controller
│   ├── top2000_history.py     # Offline 1999-2026 pieknoteringen & 2026 uurgids
│   └── static/                # Full-Bleed Ambient webspeler, Instellingen & Setup
├── android-app/               # Zelfstandige Android-app (Kotlin + Jetpack Compose + Media3)
│   └── app/src/main/kotlin/nl/top2000/radio2skipper/
│       ├── audio/             # Live MP3->PCM decoder, detector & lokale delay-server
│       ├── sonos/             # Native UPnP/SOAP Sonos-controller
│       ├── cast/              # Native Google Cast (CASTV2) Chromecast-controller
│       ├── dlna/              # Native DLNA / WiFi-speaker controller
│       ├── spotify/           # Spotify PKCE OAuth & Connect API controller
│       ├── data/              # Offline Top 2000 (1999-2026) databases & HD albumhoezen
│       └── ui/                # Ambient speler, Top 2000 2026 lijst, Instellingen & Setup
├── launcher.py                # Entrypoint voor standalone Windows executable
└── config.example.json        # Voorbeeld van config.json: alleen de instellingen die afwijken van de standaard
```

---

## Privacy & Disclaimer

- Dit is een onafhankelijk hobbyproject voor persoonlijk gebruik en is op geen enkele manier gelieerd aan of goedgekeurd door NPO Radio 2, STER, Spotify, Sonos of Google.
- Alle audio-analyse draait **100% lokaal** op je eigen telefoon of pc; er wordt niets doorgestuurd naar externe servers.
- Persoonlijke configuratie (`config.json`), logs en Android-signeersleutels staan standaard in `.gitignore`.

---

## Contributors

- **[@bovaha](https://github.com/bovaha)** — idee, ontwerp & regie
- **Gemini Neon** *(Google Antigravity)* — mede-ontwikkelaar (code, audio-detectie, Android- & webinterface)
