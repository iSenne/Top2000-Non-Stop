# Top 2000 Non-Stop in Home Assistant

Deze handleiding koppelt de app aan Home Assistant via MQTT. Daarna bedien je hem vanuit een dashboard of een automatisering, net als in de webinterface. De naslag (alle entiteiten, het gedrag van de Sonos-sturing en de beveiliging) staat in de [README](../README.md#home-assistant-mqtt). Hier staan de stappen en voorbeelden.

## Wat je nodig hebt

- Een MQTT-broker die Home Assistant al gebruikt, bijvoorbeeld de Mosquitto-add-on.
- De MQTT-integratie in Home Assistant, met discovery aan. Dat is de standaard, met prefix `homeassistant`.
- De app in een container op je thuisnetwerk, zodat de Sonos hem kan bereiken. Zie [Docker / Kubernetes / Home Assistant](../README.md#docker--kubernetes--home-assistant).

## 1. De app met de broker verbinden

Maak een eigen broker-gebruiker voor de app (zie [Beveiliging](../README.md#beveiliging)) en zet in `.env` of je manifest:

```sh
NONSTOP_MQTT_HOST=<ip-of-naam-van-je-broker>
NONSTOP_MQTT_PORT=1883
NONSTOP_MQTT_USERNAME=top2000-nonstop
NONSTOP_MQTT_PASSWORD=<wachtwoord>
NONSTOP_MQTT_INSTANCE_ID=mijn-top2000
```

Herstart de container. In de log staat dan `MQTT verbonden met <broker>`. Staat er een fout, controleer dan host, poort, gebruiker en de ACL van die gebruiker.

## 2. Het apparaat vinden

Ga in Home Assistant naar **Instellingen → Apparaten en diensten → MQTT → Apparaten**. Daar staat **Top 2000 Non-Stop** met zestien entiteiten. Home Assistant maakt de entity-id's uit de apparaatnaam en de naam van de entiteit, bijvoorbeeld `switch.top_2000_non_stop_actief` en `sensor.top_2000_non_stop_bron`. Controleer ze op de apparaatpagina, want een eerdere installatie of een hernoemd apparaat geeft andere id's. De voorbeelden hieronder gebruiken deze vorm.

## 3. Dagelijks gebruik

- **Actief** zet je aan om de Top 2000 te luisteren. De app speelt de radio op de gekozen speaker en schakelt bij reclame (en, als **Nieuws overslaan** aan staat, bij nieuws en verkeer) naar je playlist.
- Zet je **Actief** uit, dan pauzeert de app de speaker.
- Na een herstart van de app staat **Actief** altijd uit. Zie [Gedrag van de Sonos-sturing](../README.md#gedrag-van-de-sonos-sturing) voor een automatisering die hem weer aanzet.
- Pauzeer je de speaker zelf, of zet je er iets anders op, dan zet de app **Actief** uit en laat hij de speaker met rust. Zet hem weer aan als je verder wilt.
- **Zender**, **Speaker** en **Playlist** wijzig je met de keuzelijsten. De app leest de lijsten met speakers en playlists van je Sonos als hij met de broker verbindt en als je een andere speaker kiest.

## 4. Een dashboardkaart

Een eenvoudige kaart met alles wat je tijdens het luisteren nodig hebt:

```yaml
type: entities
title: Top 2000 Non-Stop
entities:
  - entity: switch.top_2000_non_stop_actief
  - entity: sensor.top_2000_non_stop_bron
  - entity: sensor.top_2000_non_stop_nu_op_de_radio
  - entity: sensor.top_2000_non_stop_nu_op_spotify
  - entity: select.top_2000_non_stop_zender
  - entity: select.top_2000_non_stop_speaker
  - entity: select.top_2000_non_stop_playlist
  - entity: switch.top_2000_non_stop_nieuws_overslaan
  - entity: button.top_2000_non_stop_nu_naar_spotify
  - entity: button.top_2000_non_stop_nu_naar_radio
  - entity: sensor.top_2000_non_stop_blokken_overgeslagen
```

Voorsprong, fades en **Uiterlijk terug om minuut** zet je meestal één keer. Die kun je op een aparte kaart of de apparaatpagina laten staan.

## 5. Voorbeelden van automatiseringen

### Elke ochtend starten op een vaste speaker

```yaml
- alias: "Top 2000 Non-Stop: 's ochtends starten"
  triggers:
    - trigger: time
      at: "08:00:00"
  conditions:
    - condition: not   # neemt de speaker niet over als er iets anders speelt
      conditions:
        - condition: state
          entity_id: media_player.jouw_sonos
          state: "playing"
  actions:
    - action: select.select_option
      target:
        entity_id: select.top_2000_non_stop_speaker
      data:
        option: "Woonkamer"   # naam van de speaker zoals Sonos hem noemt
    - action: switch.turn_on
      target:
        entity_id: switch.top_2000_non_stop_actief
```

Kies je een speaker, dan zet de app de uitvoer ook op Sonos.

### Een melding als de stream wegvalt

Staat de stream langer dan twee minuten op `error`, dan krijg je een melding. De app verbindt zelf opnieuw. De melding is er alleen zodat je weet waarom je even niets hoort.

```yaml
- alias: "Top 2000 Non-Stop: stream weg"
  triggers:
    - trigger: state
      entity_id: sensor.top_2000_non_stop_stream
      to: "error"
      for: "00:02:00"
  actions:
    - action: notify.notify   # of je eigen notify-dienst, bijvoorbeeld notify.mobile_app_<telefoon>
      data:
        message: "De NPO-stream van Top 2000 Non-Stop is al twee minuten weg."
```

## Problemen oplossen

| Wat je ziet | Wat je kunt doen |
|---|---|
| Het apparaat verschijnt niet | Kijk in de log van de app of MQTT verbonden is. Controleer dat de ACL schrijven op `homeassistant/+/<instance-id>/#` toestaat, en dat `NONSTOP_MQTT_DISCOVERY_PREFIX` gelijk is aan de prefix in de MQTT-integratie. |
| Alle entiteiten zijn "niet beschikbaar" | De app draait niet of is de verbinding met de broker kwijt. Zodra hij weer verbindt, staan ze vanzelf op `online`. |
| De app valt steeds van de broker | Een tweede client gebruikt dezelfde `NONSTOP_MQTT_INSTANCE_ID`. Geef elke instantie een eigen id en een eigen `NONSTOP_MQTT_BASE_TOPIC`. |
| **Actief** gaat vanzelf uit | De app zag een eigen ingreep op de speaker: pauze, iets anders, of een stop. Dat is [met rust laten](../README.md#gedrag-van-de-sonos-sturing). Zet hem weer aan als je verder wilt. |
| Een speaker of playlist ontbreekt in de keuzelijst | De app leest de lijsten alleen als hij met de broker verbindt en als je een andere speaker kiest. Een nieuwe Sonos-favoriet of speaker verschijnt dus pas na een herstart van de app. |

### Het apparaat weer verwijderen

Stop eerst de app, anders meldt hij zich meteen opnieuw. Haal daarna de bewaarde discovery-berichten van de broker. Dit voorbeeld gebruikt `mosquitto_pub` en de standaardprefix. Vul je eigen instance-id en basis-topic in:

```sh
broker=<ip-of-naam-van-je-broker>
id=mijn-top2000
base=top2000-nonstop
for entity in switch/active switch/skip_news \
    sensor/source sensor/radio_now_playing sensor/spotify_now_playing sensor/blocks_skipped sensor/stream \
    button/to_spotify button/to_radio \
    select/station select/speaker select/playlist \
    number/delay_seconds number/fade_out_seconds number/fade_in_seconds number/force_radio_minute; do
  mosquitto_pub -h "$broker" -u top2000-nonstop -P '<wachtwoord>' -r -n -t "homeassistant/${entity%%/*}/$id/${entity#*/}/config"
  mosquitto_pub -h "$broker" -u top2000-nonstop -P '<wachtwoord>' -r -n -t "$base/${entity#*/}/state"
done
mosquitto_pub -h "$broker" -u top2000-nonstop -P '<wachtwoord>' -r -n -t "$base/availability"
```

Home Assistant haalt het apparaat weg zodra de lege discovery-berichten binnenkomen.
