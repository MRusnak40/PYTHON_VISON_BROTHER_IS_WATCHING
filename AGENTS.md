# Pravidla

Tato pravidla platí pro jakoukoli AI pracující na tomto projektu,
bez ohledu na použitý nástroj nebo model.

## Kontext a komunikace
- Komunikuj s uživatelem česky.
- Jde o školní a portfolio projekt. Cílem je také pochopení systému.
- Před prací si přečti docs/PROJECT_STATE.md a prohlédni relevantní kód.
- Architektonický kontext a seznam budoucích funkcí nejsou zadáním k implementaci.
- Aktuální stav, omezení a rozhodnutí patří do docs/PROJECT_STATE.md.
- Při změně stavu aktualizuj tento dokument podle skutečně provedené práce.

## Způsob práce
- Implementuj postupně a pouze v rozsahu konkrétního zadání.
- Zachovávej fungující kód; preferuj malé, čitelné změny.
- Nevytvářej celý cílový systém najednou.
- Před implementací vysvětli nejmenší potřebnou změnu. Budoucí analytika
  nesmí zdržovat funkční jádro; nepřidávej struktury jen pro hypotetické funkce.
- Vysvětluj důležitá rozhodnutí a nové závislosti.
- Nepřidávej zbytečné abstrakce, služby ani infrastrukturu.
- Ověřuj změny přiměřeně jejich dopadu. Uváděj, co nebylo ověřeno.
- Netvrď výkon nebo funkčnost bez odpovídajícího ověření.
- Všechny procesy, které pro tento projekt spustíš, ukonči hned, jak už nejsou
  potřeba, včetně jejich pomocných a potomkovských procesů. Nenechávej po práci
  dlouhodobě běžet aplikace, servery ani kontroly na pozadí, pokud uživatel
  výslovně nepožádá o jejich ponechání v běhu. Před ukončením ověř, že jde
  o procesy spuštěné tebou, a po ukončení ověř, že už neběží.
# Pravidla pro práci na projektu

## 1. Komunikace se mnou
- Komunikuj vždy česky.
- Odpovídej jasně, stručně a věcně.
- Používej krátké body místo dlouhých odstavců.
- Nevysvětluj samozřejmosti ani věci, na které jsem se neptal.
- Po změně stručně napiš, co jsi upravil a případně co je důležité vědět. 
- Nepopisuj každý technický krok, pokud o to nepožádám.
- Pokud je potřeba moje rozhodnutí, vysvětli možnosti stručně a srozumitelně.
- Neopakuj informace, které už znám.

## 2. Rozsah změn
- Upravuj pouze to, co jsem výslovně požadoval.
- Neměň jiné funkce, komponenty, design ani chování aplikace.
- Nedělej preventivní refaktoring nesouvisejícího kódu.
- Zachovej zpětnou kompatibilitu, pokud nepožaduji její změnu.
- Před úpravou zjisti, které části kódu změna skutečně ovlivní.
- Preferuj nejmenší bezpečnou změnu, která vyřeší celý požadavek.
- Pokud by změna vyžadovala zásah mimo požadovanou oblast, stručně vysvětli proč.
- Nepřidávej funkce, které jsem nezadal.

## 3. Efektivita a šetření tokenů
- Minimalizuj počet nástrojových volání.
- Neprocházej celý projekt, pokud to není nutné.
- Nejprve zjisti strukturu relevantních složek a názvy souborů.
- Čti pouze soubory související s aktuálním úkolem.
- U velkých souborů nejprve vyhledej relevantní funkce, komponenty nebo úseky.
- Nečti opakovaně obsah, který už máš k dispozici.
- Neotvírej konfigurace, dokumentaci ani závislosti bez konkrétního důvodu.
- Nepoužívej další nástroje, pokud úkol zvládneš bez nich.
- Vyhýbej se zbytečným výpisům, opakovaným příkazům a rozsáhlým analýzám jednoduchých problémů.

## 4. Analýza a deep research
- U složitých úkolů proveď důkladnou technickou analýzu před implementací.
- Zaměř se na příčinu problému, nikoliv pouze na odstranění příznaků.
- Zvaž bezpečnost, výkon, udržovatelnost a dopad změny.
- Vycházej přednostně ze skutečného kódu projektu.
- Externí rešerši používej pouze tehdy, když je potřebná nebo ji výslovně požaduji.
- U jednoduchých úkolů neprováděj zbytečně rozsáhlý výzkum.
- Závěry analýzy nemusíš podrobně vypisovat, pokud o to nepožádám.

## 5. Kvalita a optimalizace kódu
- Piš čistý, efektivní a profesionálně udržovatelný kód.
- Preferuj jednoduchá, čitelná a standardní řešení.
- Optimalizuj výkon tam, kde to má skutečný přínos.
- Nevytvářej zbytečné abstrakce, třídy, funkce nebo pomocné vrstvy.
- Rozděluj kód do funkcí a metod podle jejich skutečné odpovědnosti.
- Každá funkce by měla mít jasný a srozumitelný účel.
- Používej výstižné názvy funkcí, proměnných a komponent.
- Omez duplicity a nepoužívaný kód.
- Respektuj existující styl a konvence projektu.
- Kód musí být přehledný také pro jiného zkušeného programátora.

## 6. Struktura projektu
- Udržuj logickou a přehlednou strukturu složek.
- Související soubory umisťuj na odpovídající místa.
- Odděluj komponenty, aplikační logiku, služby a pomocné funkce tam, kde to dává smysl.
- Velké komponenty rozděluj pouze tehdy, pokud tím skutečně zlepšíš čitelnost a údržbu.
- Nevytvářej nové složky a soubory bez důvodu.
- Nevytvářej alternativní implementace stejné funkcionality.
- Nenechávej po vlastních úpravách nepoužívané importy, proměnné, funkce ani soubory.
- Před odstraněním existujícího souboru ověř, že není potřebný jinde v projektu.
- Nemaž nesouvisející soubory jen kvůli úklidu.

## 7. Testování a ověřování
- Nevytvářej nové testovací soubory ani rozsáhlé testy, pokud to výslovně nepožaduji.
- U běžných změn používej pouze nezbytné cílené ověření.
- Pokud změna může způsobit chybu, proveď odpovídající jednoduchou kontrolu.
- Nespouštěj opakovaně build, lint a testy bez konkrétního důvodu.
- Nikdy netvrď, že něco funguje, pokud jsi to neověřil.
- Pokud kontrolu nelze provést, stručně to uveď.
- Nenechávej v projektu dočasné testovací ani ladicí soubory vytvořené při práci.

## 8. Frontend a webové aplikace
- Zachovávej konzistentní design a responzivitu.
- Změna jedné komponenty nesmí nechtěně ovlivnit jiné části stránky.
- Dodržuj správnou HTML sémantiku a přístupnost.
- Minimalizuj zbytečné renderování a nadměrný JavaScript.
- Upřednostňuj znovupoužitelné komponenty tam, kde dávají smysl.
- Udržuj CSS přehledné a předcházej konfliktům stylů.
- Nepřidávej knihovny, pokud stejného výsledku rozumně dosáhneš stávajícími prostředky.
- Dbej na výkon, rychlost načítání a správné fungování na mobilu.

## 9. Pracovní postup
Při každém úkolu postupuj takto:

1. Pochop přesně můj požadavek.
2. Najdi pouze relevantní části projektu.
3. Zhodnoť minimální potřebný zásah a jeho dopad.
4. Proveď změnu čistě a efektivně.
5. Odstraň pouze nepotřebný kód vzniklý v souvislosti s úpravou.
6. Přiměřeně ověř výsledek.
7. Stručně mi sděl výsledek.

## 10. Formát závěrečné odpovědi

Odpovídej ideálně takto:

**Hotovo:**
- Co se změnilo.
- Případně důležitá technická informace.
- Co nebylo možné ověřit, pokud něco takového existuje.

Maximálně několik krátkých bodů. Nevypisuj dlouhé souhrny ani výčet nepodstatných kroků.

---

**Důležité:** Tato pravidla platí pro další práci na projektu. Nemají tě omezovat v důkladném řešení složitých problémů, ale mají zabránit zbytečné práci, nepřehlednému kódu, nadměrné spotřebě tokenů a nevyžádaným změnám.

## Hranice aplikací
- frontend, backend a edge jsou samostatné aplikace.
- Nesdílejí aplikační kód přímými importy; komunikují přes API.
- Frontend poskytuje centrální webové rozhraní.
- Backend spravuje centrální data, identity, konfiguraci a komunikaci s edge.
- Výpočetně náročné zpracování videa probíhá primárně na edge.
- PostgreSQL je centrální zdroj pravdy; lokální edge úložiště slouží
  pro cache, lokální stav a neodeslané události.
- Stejná edge aplikace má podporovat více zařízení s vlastní identitou.
- Jedno EDGE může obsluhovat více kamer. Identita osoby je globální,
  nikoli trvale vázaná na konkrétní EDGE.
- EDGE běží nativně s vlastními Python závislostmi; backend, frontend
  a centrální databáze používají Docker. Docker pro EDGE přidávej jen
  na výslovné zadání.
- EDGE vytváří pozorování a provádí lokální matching; backend sjednocuje
  pozorování a provádí globální analytiku. Cíle jsou spravované centrálně.

## Principy vision a synchronizace
- MP4, USB a RTSP mají používat společnou vision pipeline.
- Odděluj zdroj snímků od jejich zpracování.
- Tracking má bránit vytváření návštěvy pro každý jednotlivý snímek.
- Uchovávej vybrané užitečné vzorky, nikoli každý snímek.
- Rozlišuj časový offset videa a skutečný čas; historický čas vyžaduje
  známý začátek záznamu.
- Podobnost embeddingů neoznačuj jako pravděpodobnost.
- Synchronizaci navrhuj inkrementálně a počítej s výpadky připojení.
- Nepřenášej trvale plné kamerové streamy přes VPS bez konkrétní potřeby.
- Vzdálené příkazy musí být předem definované operace, nikoli libovolný shell.

## Význam pozorování a metadat
- U pozorování zachovej možnost určit kameru, zdrojové zařízení a časový
  interval; konkrétní schéma rozšiřuj jen podle aktuálního zadání.
- Název a lokace kamery musí být upravitelné. AI návrh není ověřený fakt;
  nesmí bez souhlasu přepisovat uživatelem potvrzené údaje.
- Délka pozorování není jistá délka pobytu v místnosti. Ztráta tracku
  neprokazuje odchod a sled kamer neprokazuje úplnou fyzickou trasu.
- Skóre společného výskytu musí mít popsaný význam a výpočet;
  není pravděpodobností skutečného vztahu mezi lidmi.
- Oblečení a vzhled těla jsou podpůrné údaje, nikoli definitivní identita;
  nesmí automaticky přebít spolehlivou identifikaci obličeje.
- Viditelný výraz nepopisuj jako vnitřní psychický stav. Fyzické odhady
  neprezentuj jako měření bez odpovídající kalibrace a ověření.

## Data a soukromí
- Testuj s oprávněnými účastníky.
- Tajemství, biometrické snímky, embeddingy a testovací záznamy
  neukládej do veřejného Gitu.
- Z tváře nevyvozuj psychické vlastnosti, úmysly ani kriminalitu.
- Společný výskyt osob není důkaz osobního vztahu.

## Komerční použití a licence
- Projekt má zachovat možnost bezplatného komerčního použití komponent a prodeje
  výsledného softwaru. Toto je závazné kritérium při dalších změnách.
- Před převzetím cizího kódu, závislosti či předtrénovaného modelu prověř konkrétní
  verzi a její licenci. U modelů posuzuj samostatně knihovnu, konkrétní váhy,
  jejich původ a relevantní zveřejněné podmínky trénovacích dat.
- MIT licence obalové knihovny sama nepotvrzuje oprávnění ke všem jejím modelům.
  Nepřidávej materiál s omezením non-commercial/research-only ani placenou
  komerční licencí jako schválenou bezplatnou součást tohoto projektu.
- Preferuj permisivní licence. Silný copyleft (GPL/AGPL) nepřipojuj k vlastnímu
  aplikačnímu kódu bez konkrétního zadání zohledňujícího podmínky distribuce.
  GPL sama prodej nezakazuje; LGPL/MPL také nejsou automatickým zákazem komerce.
- U dodávaných komponent zachovej licence, copyrighty a požadovaná oznámení;
  prověř podmínky konkrétních binárních balíčků, nejen jejich hlavní knihovny.
  Do distribučního balíku nekopíruj celé vývojové .venv ani TRASH.
- Nejasné oprávnění výslovně označ a nevydávej ho za potvrzenou komerční licenci.
  Aktuální zjištění a otevřené položky patří do docs/COMMERCIAL_USE.md a stav změn
  do docs/PROJECT_STATE.md. Rešerše či odkaz na projekt není převzetí jeho kódu.
- Neměň licenci vlastního projektu ani jej neposkytuj pod open-source licencí
  bez výslovného zadání autora.

## Srozumitelnost infrastruktury
- Při změnách Dockeru vysvětli nové soubory, služby, volumes,
  síť, proměnné prostředí a rozdíl mezi image a kontejnerem.
- Nepřidávej Redis, message broker, Kubernetes, Traefik ani monitoring,
  pokud je nevyžaduje konkrétní zadání.
