# Granskning av styrningen för VVM S325 + F2050

Granskad lokal version: `1.9.13-s325.1`, 2026-12-11.

## Vad som har ändrats

Beräkningarna för väderstyrning, prisstyrning, inomhusreglering, VV-AI och
säkerhetsmotorn är oförändrade jämfört med originalets commit `dbd271b`.
Ingen fil under `backend/engine/` eller `backend/main.py` har ändrats.

Anpassningen ändrar däremot vilka HA-entiteter som kan användas, både
för läsning och för skrivning. Bland de ändrade skrivregistren finns
kurvförskjutning 40031, värmekurva 40027, aktuella gradminuter
40012/40019, varmvattenläge 40057 samt temperaturgränser. Korrektare
indata kan också ge andra reglerbeslut utan att algoritmen har ändrats.

## Kontrollerat med simulerade HA-svar

De nya modellspecifika testerna använder den riktiga skrivkoden och
ersätter bara HA-anropen med en lokal anropslogg. De kontrollerar att:

- aktiv styrning skriver kurvförskjutning och gradminuter till rätt entiteter;
- begärt varmvattenläge `luxury` blir HA-alternativet `Large`;
- samma målvärden inte skrivs en gång till när inget har ändrats;
- simulering, paus och markerad annan aktiv styrning blockerar vanliga styrskrivningar;
- säkerhetsmotorn blockerar automatisk styrning vid aktivt/okänt larm,
  föråldrad utegivare, oläsbar aktuell offset och för kort skrivintervall;
- maximal ändring av kurvförskjutningen per skrivning begränsar förslaget;
- backup läser ursprunglig offset, kurva, varmvattenläge och värmestopp,
  och återställningen skriver tillbaka dessa värden;
- återställning blockeras vid aktivt larm;
- felaktiga skrivregister och fel klimatsystem avvisas.

Detta visar vilka serviceanrop programmet skickar till HA. Det visar inte
att just din pump/firmware accepterar anropen eller får önskad fysisk effekt.

## Begränsningar som redan finns i styrningen

**Varmvattenblockering:** S-profilen saknar F-seriens `hotwater_period`.
Begärd blockering faller därför tillbaka till lägsta varmvattenläget
(`Small`/Liten). Det är ingen fullständig spärr av varmvattenladdningen.
Detta befintliga beteende har nu ett S325-test.

**Extra varmvatten:** originalkoden skriver värdet `4` till ett numeriskt
boostreglage när boost begärs. Betydelse och varaktighet för 40698 är
inte verifierade på VVM S325 i den här granskningen. Att registeradressen
är rätt bevisar inte att det betyder en engångshöjning. Kontrollera detta
innan automatisk eller manuell boost används.

**Sommarläge och extra klimatsystem:** fullständig modellverifiering
saknas för värmetillåtelse och system 2–4. De nya skriv-/återställningstesterna
täcker system 1. Ingen utfästelse görs om dessa extra funktioner.

**F2050:** ingen direkt kompressor- eller avfrostningsstyrning har lagts till.
NibePilot använder befintliga reglage via VVM-enheten och HA.

## Vad som återstår på anläggningen

Kontrollera exakta entiteter, enheter och aktuella värden i Simulering.
Spara pumpens ursprungsvärden innan första provet i Skarp drift och börja
med en funktion i taget. Kontrollera i pumpens display att ändringen
slår igenom, och att återställning verkligen går tillbaka till ursprunget.
Varmvattenboost och sommarläge behöver särskild kontroll av den aktuella
modellens/firmwarens alternativ innan de används automatiskt.

Testfil: `tests/test_vvm_s325.py`. Kör hela sviten med
`python3 -m unittest discover -s tests -v`.
