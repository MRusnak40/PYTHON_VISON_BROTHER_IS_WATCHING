# Kontrakt úkolů pro budoucího Codex agenta

Stav 2026-11-18: implementovaný zdrojový základ ve FastAPI, v tomto kroku
nespouštěný. Vykonávací agent ani odesílání AI požadavků nejsou připojené;
samostatně je připravený čtenář spotřeby a frontendový panel limitů. API nemá shell,
nečte vývojový projekt a neaplikuje diff. `approved` znamená pouze zaznamenaný
souhlas s konkrétním výsledkem, nikoli provedení nebo ověření změn.

## Hranice aplikací a úložiště

Frontend později zadá prompt a zobrazí návrh; backend drží úkol a rozhodnutí;
samostatný agent na vývojovém PC bude komunikovat s oficiálním Codexem.
Tento agent není součást EDGE a není importovaný vision pipeline.

Zatím jde o nejvýše 100 úkolů v paměti jednoho backend procesu, chráněných
zámkem. Restart i vývojový reload stav zahodí. Více serverových workerů nebo
replik by mělo různé fronty a není podporované. Trvalé ukládání do centrálního
PostgreSQL vyžaduje další schválený krok; nevzniká alternativní SQLite databáze.
Při naplnění kapacity vrací vytvoření dalšího úkolu 429.

## Konfigurace a oprávnění

`backend/.env.example` obsahuje pouze názvy a prázdné tokeny. Pro budoucí
lokální provoz patří dva různé náhodné tokeny alespoň 32 znaků do ignorovaného
`backend/.env`, nikdy do veřejného Gitu ani frontendových `VITE_*` proměnných.

| Proměnná | Význam |
| --- | --- |
| `CODING_API_OWNER_TOKEN` | Vlastník: vytvoření úkolu, čtení, schválení/odmítnutí |
| `CODING_API_AGENT_TOKEN` | Jeden důvěryhodný lokální agent: čtení, převzetí a výsledek |
| `CODING_API_PROJECTS` | JSON seznam povolených ID, např. `["python-vision-detector"]` |

Používá se `Authorization: Bearer <token>`. Chybějící/krátké/shodné tokeny,
neplatný seznam nebo prázdný seznam projektů znamenají 503, bez anonymního
režimu. Neplatný token vrací 401, nesprávná role 403. Jde o jednoho vlastníka
a jednoho agenta, nikoli implementovanou autentizaci více webových uživatelů.
Frontendový panel pro lokální vývoj přijímá token vlastníka ručně a drží ho
pouze v paměti stránky (bez localStorage/sessionStorage). Jde o dočasný lokální
přístup, nikoli hotové přihlašování. Před veřejným nasazením je nutné HTTPS
a skutečné uživatelské relace.

Ve stávající Compose službě přibylo pouze předání těchto tří proměnných.
Výchozí prázdné hodnoty API vypnou; `/health` a původní úvodní endpoint zůstávají.
Port zůstává publikovaný jen na `127.0.0.1:8000`. Image, kontejnery, sítě ani
volumes se touto změnou nemění a Docker nebyl spuštěný ani sestavovaný.

## Operace

| Metoda a cesta | Role | Vstup / výsledek |
| --- | --- | --- |
| `POST /coding/tasks` | vlastník | `project_id`, `prompt` → 201, vytvořený úkol |
| `GET /coding/tasks?status=queued` | vlastník/agent | Souhrny úkolů; filtr stavu je volitelný |
| `GET /coding/tasks/{id}` | vlastník/agent | Detail, stav, prompt, výsledek a hash |
| `POST /coding/tasks/{id}/claim` | agent | Prázdné tělo → atomické převzetí a nové `run_id` |
| `POST /coding/tasks/{id}/result` | agent | Výsledek konkrétního `run_id` |
| `POST /coding/tasks/{id}/decision` | vlastník | `decision` a `result_sha256` |

ID úkolu a `run_id` jsou UUID. ID projektu není cesta: smí obsahovat jen malá
písmena, číslice, `_` a `-`, nejvýše 64 znaků. Zrušení projektu v allowlistu
znepřístupní i jeho dosavadní úkoly. Neexistující nebo nově zakázaný úkol vrací 404.

Stavy: `queued` → `in_progress` → `awaiting_review` → `approved` nebo `rejected`.
Chyba agenta může ukončit `in_progress` jako `failed`; takový výsledek se
neschvaluje. Převzetí mimo `queued` a neplatné přechody vrací 409. Automatické
opětovné spuštění, spouštění citlivých operací a rušení běžícího Codexu zde nejsou.

### Předání výsledku

```json
{
  "run_id": "UUID vracene pri claim",
  "outcome": "completed",
  "summary": "Popis navrhu a neoverenych bodu",
  "diff": "unified diff jako text",
  "changed_files": ["edge/vision/pipeline.py"],
  "base_revision": "40 nebo 64 malych hexadecimalnich znaku Git revize"
}
```

Jde o popis polí s placeholdery, ne spustitelnou ukázku s platnými UUID/SHA.
`outcome` může být i `failed`. Prompt má limit 12 000 znaků, souhrn 8 000,
diff 120 000 a seznam 128 relativních souborů. Celé POST tělo je před JSON
dekódováním omezené na 1 MiB. Cesty odmítají absolutní zápis, `..`, zpětná
lomítka, disky a interní `.git`/`.codex`/`.aws` kořeny. Neznámá pole se odmítají.
Prázdný diff a seznam jsou přípustné pro čistě analytický výsledek. Neprázdný
diff vyžaduje seznam souborů a výchozí Git revizi.

Server vytvoří SHA-256 z kanonického JSON výsledku (`sort_keys=True`, UTF-8,
bez mezer mezi položkami). Hash zahrnuje i `run_id`, revizi, souhrn a cesty;
klient ho přebírá ze serveru. Jednou přijatý výsledek se nepřepisuje. Opakované
doručení totožného výsledku je idempotentní, jiný výsledek ve finálním stavu je 409.

### Rozhodnutí vlastníka

```json
{
  "decision": "approve",
  "result_sha256": "hash vraceny serverem pro prohlizeny vysledek"
}
```

`reject` návrh odmítne. Zastaralý nebo jiný hash znamená 409. Opakované stejné
rozhodnutí je idempotentní; opačné finální rozhodnutí není povolené. API zde
nemá endpoint „apply“, práci se soubory ani univerzální systémový příkaz.

## Budoucí napojení – zatím pouze návrh

Pro vlastní klient s historií, streamem a schvalováním doporučuje OpenAI
[app-server](https://learn.chatgpt.com/docs/app-server). Navrhuji jeho lokální
`stdio` transport na vývojovém PC; nepřístupný veřejný Codex socket.
Alternativou je [TypeScript SDK](https://learn.chatgpt.com/docs/codex-sdk),
které vyžaduje Node.js 18+. Nic z toho se nyní neinstaluje.

Budoucí agent musí před vytvořením návrhu:

- Převést povolené ID na pevně nakonfigurovaný kanonický kořen projektu.
- Připravit izolovaný pracovní prostor, načíst jeho `AGENTS.md` a respektovat
  platná oprávnění. Uživatelský prompt není oprávnění přepsat sandbox.
- Zachytit Git revizi, vyhotovit diff a odstranit tajemství z odesílaných dat.
- Prohlížet diff jako nedůvěryhodná data, nikoli HTML nebo pokyny pro backend.

Před pozdější aplikací změn musí ověřit serverové schválení/hash, aktuální
výchozí revizi, čistý či přesně zachycený pracovní stav, všechny skutečné cesty
v diffu včetně symlinků a jejich shodu s povoleným projektem. Samotný seznam
`changed_files` není bezpečným parserem diffu. Příkazy, síť a jiné citlivé operace
vyžadují samostatný souhlas přes oficiální schvalování app-serveru; schválení
výsledného diffu jim nedává blanketní povolení. Při restartu backendu nebo
chybě komunikace není dovoleno předpokládat souhlas. Po práci agent ukončí
vlastní nepotřebné procesy podle `AGENTS.md`.

## Denní rozpočet projektu 20 % a ukazatel spotřeby

Oprava významu podle upřesnění uživatele: automatická volání projektu mají
smět **spotřebovat maximálně 20 % celkového denního přídělu účtu**. Základ výpočtu
je celý denní příděl, nikoli právě zbývající tokeny, počet dosud použitých tokenů
ani 5hodinové/týdenní okno. Například při skutečném přídělu 100 000 tokenů/den
by projekt mohl použít nejvýše 20 000 tokenů/den. Čísla jsou pouze příklad,
ne konfigurace nebo zjištěný limit tohoto účtu.

`/coding/usage` vrací `daily_budget_percent:20`, `daily_budget_status:"unavailable"`
a `daily_budget_remaining_percent:null`. Chybí potvrzená celková denní kapacita,
trvalý denní součet tokenů spotřebovaných jen tímto projektem a rezervace
maximální ceny každého požadavku včetně vstupu/obrazu, výstupu a reasoning.
Proto backend **nepovolí automatické požadavky ani při dostatku prostředků účtu**
(`daily_budget_unavailable`, HTTP 503). Změna procent účtu není účetnictvím
projektu, protože účet používají i jiné relace. Ani skutečné denní procentní
okno samo nenahrazuje účtování projektu. Restart nesmí v budoucnu nulovat jeho
spotřebu; bez obnovení důvěryhodného stavu se nesmí pokračovat. Kalendářní den,
pásmo a reset musí odpovídat skutečně potvrzenému přídělu poskytovatele.

Toto je opravená politika a blokování při nedostupných podkladech, **nikoli
dokončené měření nebo vynucování denní spotřeby 20 %**. Žádný smyšlený příděl,
vlastní tokenový denní limit nebo přepočet týdenního limitu na sedminu se nezavádí.
Předchozí 20% rezerva je zachovaná jen jako další ochrana při malém zůstatku,
kterou uživatel také požadoval; nenahrazuje tento hlavní rozpočet.

Zdrojový základ z 2026-11-18, bez spuštění:

- `GET /coding/usage`: vlastník nebo agent, normalizovaný stav pro UI.
- `POST /coding/usage`: pouze agent, úplná zpráva z oficiálního app-serveru:
  `{"observed_at":"cas s pasmem","limits":{...vysledek account/rateLimits/read...}}`.
  Datum musí být nejvýše 30 sekund staré, nejvýše 5 sekund v budoucnosti a novější
  než přijatá zpráva. Nepřijímá vypočtená procenta od frontendového uživatele.
- `GET /coding/camera-analysis-contract`: pouze agent, také za kontrolou rezervy;
  vrací krátký prompt a výstupní JSON schema. Neodesílá fotografii ani AI dotaz.

Backend preferuje `rateLimitsByLimitId`, jinak čte starší `rateLimits`.
Pro každé dostupné okno vypočte `100 - usedPercent`, zahrne i případný
`individualLimit.remainingPercent` a rozhoduje podle **nejnižšího** zůstatku.
Při zůstatku **≤ 20 %** vrací nové vytvoření/převzetí úkolu a získání kamerového
kontraktu 429. Při neznámých/neúplných údajích, chybějícím výslovném
`ordinaryUsageAllowed:true`, starých datech nebo neověřeném překročení času
resetu vrací 503. Poskytovatelem hlášený zákaz také blokuje (429).
Čtení stavu, doručení rozpracovaného výsledku a rozhodnutí vlastníka zůstávají
dostupné, aby omezení neztratilo práci ani nezabránilo kontrole.

Cache je jen v paměti jednoho procesu a platí nejvýše **60 sekund**, také podle
času původního pozorování. Restart znamená neznámý stav a blokování. Žádný časovač
sám nezvýší procenta ani neodblokuje požadavky. Potřeba je nový úplný read
s dostatečnou rezervou a povolením poskytovatele a navíc skutečně dostupné
účtování denního rozpočtu projektu. Pomocník ani backend nečerpají
reset kredity, nekupují kredity a nepřecházejí na placený fallback.

Samostatný [čtenář na vývojovém PC](../coding_agent/README.md) používá pouze
`initialize`, `initialized`, `account/rateLimits/read` přes privátní stdio;
nemá programovací operace. Vytvořený proces zavře a vyčká na jeho ukončení.
Potom předá očištěný stav backendu. Není automaticky spuštěný ani zapojený
do plánovače. Kompletní vykonávací Codex agent zůstává budoucí práce.

Frontend má místní panel s procenty a barevnými ukazateli pro vrácená okna.
Každých 15 sekund čte **backendovou cache**, nespotřebovává AI tokeny a sám
neobnovuje údaje z Codexu. Při zastarání schová číselné procento a zobrazí
„neověřeno“. Token drží pouze v paměti a při odpojení ho zahodí.

Oficiální [app-server](https://learn.chatgpt.com/docs/app-server) rozlišuje
limity a spotřebu. `account/usage/read` poskytuje denní počty použitých tokenů,
nikoli automaticky denní kapacitu nebo zbývající denní procento. Živá kontrola
tohoto účtu v tomto kroku ukázala 5hodinové a týdenní okno, bez denního okna.
Backend vrací `daily_remaining_percent:null`, pokud poskytovatel skutečné
1440minutové limitní okno nevrátí; nevydává 5 hodin za den. Kreditní zůstatek
bez známého celkového přídělu také nepřevádí na procenta. Běžné
[OpenAI API rate-limit hlavičky](https://developers.openai.com/api/docs/guides/rate-limits)
nejsou náhradou za Codex předplatné ani obecný denní tokenový účet.

**Mez ochrany:** automatická volání jsou blokovaná, dokud není možné ověřit
denní rozpočet. Dodatečná kontrola zůstatku není limit nastavený uvnitř OpenAI účtu.
Zůstatek sdílí další relace;
nová inference může překročit rezervu ještě před aktualizací. App-server
`turn/start` aktuálně nenabízí `max_output_tokens`; krátký JSON a strop délky
odpovědi nejsou tvrdým stropem všech tokenů (obraz i reasoning se také účtují).
Budoucí vykonávací agent musí číst limity před každým AI dotazem, serializovat
vlastní požadavky, sledovat aktualizace a při nízkém zůstatku přerušit vlastní
turn. Ani to nezaručí přesných 20 % zbývajících na celém sdíleném účtu.
Rozpracované turny tento základ zatím neřídí a žádné AI dotazy sám neposílá.

## Ověření tohoto kroku

Pouze statické čtení zdrojů a kontrola diffu. API, autentizace za běhu, HTTP
limity, souběh, OpenAPI schéma ani Docker nebyly spuštěné či otestované podle
aktuálního zadání pracovat bez spouštění. Před použitím vyžadují cílené ověření.
