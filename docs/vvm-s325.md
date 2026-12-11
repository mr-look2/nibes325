# VVM S325 med F2050 – lokal anpassning

Den här versionen bygger på fpow1/nibepilot 1.9.13, commit `dbd271b`.
Ändringarna är lokala och ingår inte automatiskt i originalets GitHub-arkiv.

Läs även [granskningen av styrning och kvarstående begränsningar](styrningsgranskning-s325.md)
innan Skarp drift. Rätt registeradresser innebär inte att alla styrfunktioner
är verifierade mot en fysisk pump.

## Varför sensorer kan ha värden utan att graferna får data

Originalets generella S-seriefilter innehåller flera register som ligger ett
steg fel jämfört med Home Assistants Nibe-bibliotek. Exempelvis godtas
`30005` som framledning, men VVM S325 använder `30006`; `30005` är i
stället framledning för ett extra klimatsystem. NibePilot kan därför
avvisa värden som finns i Home Assistant och spara tomma historikfält.

För modellvalet **Nibe F2050 + VVM S320/S325/S500** används nu en separat
Modbus-tabell i backend, automatisk upptäckt och sensorväljare. myUplink
och andra modellprofiler behåller sina tabeller. Register med samma nummer
inom olika funktioner måste fortfarande matcha rätt funktion och klimatsystem.

Aktuella gradminuter från verifierade holding-register räknas nu som
avlästa värden även när HA exponerar dem som `number`, så de sparas i
historiken. Tidigare märktes sådana värden som omätta och blev tomma
i grafen.

Historikgrafen visar dessutom en förklaring när färre än två mätpunkter
finns eller när valda serier saknar värden.

## Installera i Home Assistant OS/Supervised

1. Ta en Home Assistant-säkerhetskopia av befintligt NibePilot om det används.
   Sätt befintligt tillägg i **Simulering**, stoppa det och stäng av dess
   automatiska start innan den lokala versionen startas.
2. Kopiera mappen `nibepilot` från detta projekt till
   `/addons/nibepilot_s325` på Home Assistant-maskinen. `config.yaml`,
   `Dockerfile`, `backend` och `frontend` ska ligga direkt i den mappen.
   Använd till exempel Samba eller SSH med tillgång till `/addons`.
3. Öppna **Inställningar → Tillägg → Tilläggsbutik**, uppdatera listan via
   menyn och installera **NibePilot (VVM S325)** under **Lokala tillägg**.
   Kontrollera att versionen är `1.9.13-s325.3` och starta tillägget.
4. Välj **Nibe F2050 + VVM S320/S325/S500** och **Modbus TCP (S-serie)**
   i NibePilots startguide/System & Entiteter. Välj rätt antal klimatsystem.
5. Kör **Sök & fyll i Nibe-entiteter automatiskt** och spara.
   Låt **Simulering** vara på under kontrollen; avläsning och historik
   fungerar även där.
6. Kontrollera framledning, retur, varmvatten och gradminuter mot pumpens
   driftinfo. Vänta ett par minuter på minst två nya historikpunkter och
   öppna historikgrafen. Nyinstallationens historik börjar vid starten;
   den importerar inte Home Assistants äldre Recorder-data.

En lokal installation har separat tilläggsdata från GitHub-installationen.
Gamla inställningar och historik flyttas inte automatiskt. Att fortsätta
uppdatera originaltillägget via dess arkiv installerar inte denna ändring.

## Kontrollpunkter i Home Assistant

Anslutningen går via **VVM S325**, även om utedelen heter F2050.
Modbus TCP aktiveras i pumpens meny **7.5.9**, port **502**. Home
Assistants Nibe Heat Pump-integration ska använda rätt S325/VVM S325-modell.
Kontrollera under integrationens entiteter att önskade givare är aktiverade.
NibePilot kan bara läsa entiteter som Home Assistant tillhandahåller.

| Funktion | Register i HA:s Nibe-bibliotek |
| --- | --- |
| Utetemperatur BT1 | 30002 |
| Framledning BT2, klimatsystem 1 | 30006 |
| Retur BT3 | 30008 |
| Varmvatten topp BT7 | 30009 |
| Varmvatten laddning BT6 | 30010 |
| Beräknad framledning, system 1 | 31018 |
| Gradminuter | 40012 (32 bit) / 40019 (16 bit, om exponerat) |
| Kompressorfrekvens EB101 | 31804 |
| Värmebärarpump GP1, S325 | 31637 |
| Intern tillsatseffekt | 31028 |
| Värmekurva / förskjutning, system 1 | 40027 / 40031 |

Nibes dokument anger råa Modbus-ID:n. Bibliotekets femsiffriga nummer
är `30001 + ID` för input-register och `40001 + ID` för holding-register.
Exempel: BT2 har ID 5 och blir 30006. Värden från HA är redan skalade;
NibePilot ska inte dela temperaturerna med tio igen.

Alla register finns inte på alla firmwareversioner/tillbehör. S500 har
en annan GP1-adress (32243). Fokus för testerna här är S325 med F2050.
Ingen fysisk anläggning har varit ansluten under utvecklingen.

## Om grafen fortfarande är tom

Kontrollera först att NibePilots egen översikt visar numeriska värden.
Kontrollera sedan att rätt serier är valda ovanför historikgrafen. Historik
kräver nya mätpunkter; pris- och prognosgrafer kräver också sina respektive
datakällor. Saknade pris-/väderprognoser är ett separat problem från BT-givarna.

Skicka tilläggets loggutdrag och de exakta entitets-ID:na för framledning,
retur, beräknad framledning och gradminuter om felet kvarstår. Ange också
vilken graf som saknas och pumpens firmwareversion.

## Källor och verifiering

- [NIBE M12676EN, Modbus S-Series](https://assetstore.nibe.se/hcms/v2.3/entity/document/878103/storage/ODc4MTAzLzAvbWFzdGVy), avsnitten VVM S320/S325/S500 och Common registers.
- [Nibe-bibliotekets VVM S320/S325-tabell](https://github.com/yozik04/nibe/blob/fd68c04df12bfcfb030104d3ad71aa331edd7d36/nibe/data/vvms320_vvms325.json).
- `python3 -m unittest discover -s tests -v`: tester för upptäckt,
  korrekt skalad telemetri, sparad grafhistorik, konfigurationsladdning och
  avvisning av fel skrivregister/klimatsystem. Testvärdena simulerar HA-data.
