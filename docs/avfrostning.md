# Avfrostning – VVM S325 + F2050

Från `1.9.13-s325.3` finns kortet **Avfrostning · Utedel** på översikten
för luft/vatten. Funktionen läser information och påverkar inte pumpens
styrning eller när den avfrostar.

## Anslut sensorerna

1. Öppna Home Assistants **Nibe Heat Pump**-integration för VVM S325.
   Visa även inaktiverade entiteter och leta efter:

   | Funktion | Namn i Nibe-biblioteket | Register i HA |
   | --- | --- | --- |
   | Avfrostningsstatus | Defrosting (EB101) | 31806 |
   | Pumpens tid till avfrostning | Time to defrosting (EB101) | 30408 |

2. Aktivera sensorerna om de finns och har giltiga värden på din firmware.
3. I NibePilot, välj rätt modell och Modbus TCP under **System & Entiteter**.
   Kör automatisk sensorsökning och spara, eller välj dem manuellt i
   **Avfrostningsstatus utedel** och **Tid till avfrostning (min)**.

Sensorerna är valfria. Saknad status visas som **Okänd**, aldrig som ”Nej”.
Funktionen skapar inte Modbus-sensorer i Home Assistant; tillgängligheten
måste kontrolleras på anläggningen. Välj utedel EB101, inte ventilationstillbehöret
S135, en avfrostningsgivare BT76, avfrostningsindex eller ett skrivbart
reglage som begär avfrostning.

## Vad kortet visar

- **Avfrostar nu:** Av, aktiv eller passiv enligt statusgivaren. Både aktiv
  och passiv räknas som pågående avfrostning.
- **Senast avslutad (observerad):** när NibePilot såg övergången tillbaka
  till Av. Den senaste registreringen sparas i tilläggets `/data/defrost.db`
  och finns kvar efter omstart och uppdatering.
- **Senaste varaktighet:** ungefärlig tid från observerad start till
  observerat avslut. Den vanliga avläsningen sker ungefär en gång per minut,
  vilket begränsar noggrannheten. Äldre avfrostningar före installationen
  eller innan sensorn anslöts importeras inte.
- **Nästa, enligt pumpen:** återstående minuter från 30408 och motsvarande
  ungefärliga klockslag. Detta är pumpens aktuella tidsuppgift, inte ett
  garanterat schema. Ingen tid uppskattas från tidigare avfrostningar.

Om övervakningen börjar mitt i en avfrostning saknas starttiden och
varaktigheten visas som ofullständig. Saknade avläsningar eller ett uppehåll
på mer än tre minuter gör också varaktigheten okänd. Ingen falsk start,
avslutning eller nollminuterscykel skapas när en sensor blir unavailable.
Kortet visar historiken för den valda statusgivaren; byte av givare blandar
inte ihop två utedelar.

Register **32159, Last defrost, heat pump 1**, används inte som en tidstämpel
eller varaktighet: biblioteket anger inte någon sådan enhet eller entydig
tidsbetydelse för det registret.

## Registerkällor och verifiering

- [Nibe-bibliotekets VVM S320/S325-definition](https://github.com/yozik04/nibe/blob/fd68c04df12bfcfb030104d3ad71aa331edd7d36/nibe/data/vvms320_vvms325.json): 31806 har värdena Off/Active/Passive; 30408 anges i minuter.
- [NIBE M12676EN](https://assetstore.nibe.se/hcms/v2.3/entity/document/878103/storage/ODc4MTAzLzAvbWFzdGVy): Modbus-ID 1805 för avfrostningsstatus på beskrivna utedelar. Bibliotekets inputnummer är ID + 30001.

Koden är testad med simulerade HA-svar, inklusive aktiv/passiv avfrostning,
omstart, databortfall, olika givare, felaktiga värden och avvisade skrivningar.
Registertillgång och betydelsen av nedräkningen på just din F2050/firmware
behöver verifieras mot pumpens driftinfo.
