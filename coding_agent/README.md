# Jednorázové čtení limitů Codexu

Samostatný pomocník pro vývojové PC, nikoli vision pipeline, backend služba
nebo kompletní vzdálený agent. Pouze Python standardní knihovna. Nic se
neinstaluje. Existující přihlášený `codex` / `codex.exe` musí být v PATH nebo
jeho cesta v `CODEX_EXECUTABLE`. Nepoužívá shell, soubory projektu ani auth.json.

Konfigurace přes prostředí lokálního procesu:

- `CODING_API_URL`: kořen backendu, výchozí `http://127.0.0.1:8000`.
  Jiný než loopback host vyžaduje HTTPS. Přesměrování nejsou povolená.
- `CODING_API_AGENT_TOKEN`: odpovídající tajný token backendu, nejméně 32 znaků.
  Nedávat do příkazové řádky, Gitu ani frontendových `VITE_*` proměnných.
- `CODEX_EXECUTABLE`: volitelná cesta k binárce Codexu. Na Windows skutečné `.exe`,
  nikoli `.cmd` wrapper.

`python coding_agent/read_usage.py` se nyní **nespouští** podle zadání pracovat
bez spouštění. Po pozdějším povolení provede handshake `initialize`,
`initialized`, jediný `account/rateLimits/read` a autentizovaný POST
`/coding/usage`. Nevytváří thread/turn, nepouští model ani úkol, nečerpá reset.
Čtení má timeout; v `finally` zavře, případně ukončí a vyčká na vlastní
app-server proces. Nenechává trvalý watcher. HTTP komunikace proběhne až po
ukončení tohoto procesu.

Pro skutečný automatický provoz musí budoucí agent zavolat tuto kontrolu před
**každým** požadavkem na model a používat stejný účet jako pro požadavek.
Pak ověří backendové `allowed`; samotný úspěšný POST neznamená povolení
(může vrátit `allowed:false`). Během inference musí sledovat oficiální
`account/rateLimits/updated`, při překročení rezervy přerušit vlastní turn a
před další prací získat úplný nový read. Tento vykonávací agent zde ještě není.
Pouhé odeslání staré notifikace nesmí oživit cache. Neúspěšné čtení nic
nepovoluje; backendový údaj vyprší nejvýše za 60 sekund, nesmí sloužit jako
náhrada za kontrolu přímo před odesláním.

Hlavní požadavek po upřesnění je **nejvýše 20 % celkového denního přídělu pro
spotřebu projektu**, nikoli ponechání posledních 20 % na účtu. Čtení limitů
neposkytuje denní příděl ani samostatnou denní spotřebu projektu. Pomocník je
nevymýšlí a nedokáže splnění tohoto požadavku potvrdit. Backend proto vrací
`allowed:false` i při jinak zdravém účtu; samotný reset limitů to nezmění.

Ověřeno pouze čtením zdroje, ne spuštěním pomocníka, procesů ani HTTP.
