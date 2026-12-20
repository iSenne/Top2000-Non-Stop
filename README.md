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
