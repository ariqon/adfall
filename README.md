# Kör humAIn Arbetsrätt och Arbetsmiljö på din egen dator

[Ladda ner båda servrarna som ZIP](https://github.com/ariqon/adfall/archive/refs/heads/humain-egendrift.zip) · [Se koden på GitHub](https://github.com/ariqon/adfall/tree/humain-egendrift)

Du får två fristående MCP-servrar för lokala sökningar. Webbportalen, användarkontona och administrationen ingår inte. Du behöver Docker med Compose v2 och en AI-klient som kan nå lokala MCP-servrar.

## Kom igång

Packa upp ZIP-filen. Öppna en terminal i mappen med `compose.yaml` och kör följande.

```sh
docker compose up --build -d
docker compose ps
```

Bygget kräver internet och kan ta flera minuter. Arbetsrätt bygger sin databas från det medföljande arkivet. Arbetsmiljö hämtar material från Arbetsmiljöverket och bygger ett lokalt sökindex.

Lägg till en eller båda adresserna i din AI-klient. Välj **Streamable HTTP** och skapa en anslutning per tjänst.

| Tjänst | MCP-adress | Kontrollera att servern svarar |
| --- | --- | --- |
| Arbetsrätt | `http://127.0.0.1:8000/mcp` | [Status för Arbetsrätt](http://127.0.0.1:8000/health) |
| Arbetsmiljö | `http://127.0.0.1:8100/mcp` | [Status för Arbetsmiljö](http://127.0.0.1:8100/health) |

**Endast för lokal användning.** Båda servrarna körs utan inloggning. Behåll portarna bundna till `127.0.0.1` och exponera dem inte på internet. En molnbaserad AI-tjänst kan normalt inte nå dessa adresser. Din AI-klient kan fortfarande skicka chattinnehåll till sin leverantör.

## Uppdatera eller stoppa

Innehållet uppdateras inte automatiskt. För nya AD-avgöranden behöver du en nyare arkivversion. För att hämta arbetsmiljökällorna på nytt kör du följande.

```sh
docker compose build --no-cache arbetsmiljo
docker compose up -d arbetsmiljo
```

Stoppa båda med `docker compose down`. Se [Arbetsmiljös egen guide](arbetsmiljo/README.md) för Node.js och stdio. Nedan följer dokumentationen för Arbetsrätt.

# adfall

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-server-111827.svg)](mcp_server.py)

Adfall är en read-only MCP-server och SQLite-databas för svenska
Arbetsdomstolen-domar, kompletterad med utvalda lagtexter och förarbeten från
`lagen.nu` och `riksdagen.se`.

Projektet är tänkt som en källdatabas för research, sökning och AI-assisterad
analys. Det är inte juridisk rådgivning och ersätter inte egen rättslig
bedömning.

## Snabbstart

**Version 0.3.1 innehåller AD-avgöranden till och med 4 december 2026.**
Av de 77 posterna från 2026 har 41 fulltext. De andra 36 har uppgifter och
källänk. Lagar och förarbeten är historiska ögonblicksbilder.

Kontrollera alltid original och aktuell lydelse. Saknad träff utesluter inte praxis.

Kör följande i en ny kopia med uv, Python 3.12 och SQLite med FTS5.

```bash
git clone --depth 1 https://github.com/ariqon/adfall.git
cd adfall
uv sync --frozen --python 3.12
export ADFALL_DB_PATH="$PWD/adfall-0.3.1.sqlite"
uv run --frozen python prepare_database.py
uv run --frozen python -S -B ci_offline.py
```

Förberedelsen packar upp basen, kontrollerar 2026-tillägget, bygger index och
verifierar innehållet innan den nya filen tas i bruk. En befintlig fil lämnas orörd.
En gammal, tom eller skadad fil ger ett tydligt fel. För att uppgradera från
0.3.0 behövs nya index. Behåll den gamla filen och välj ett nytt filnamn som
ovan. Använd samma absoluta sökväg i klienten. Enbart omindexering med
`optimize_database.py` tillför inga nya avgöranden.

### Testa utan att starta servern

`python -S -B ci_offline.py` bygger en tillfällig databas och kör kontroller av
sökningar, sidindelning, innehåll, import, samtidig belastning och avbrott.
Python 3.11 eller senare med SQLite FTS5 räcker. Kontrollerna kräver varken
serverpaket, nätverksanslutning eller API-nycklar. GitHub Actions kör samma
kommando vid push och pull request. Ett separat jobb bygger den avsedda
Docker-imagen och testar den lokalt via ASGI, HTTP och stdio. Inga
produktionsuppgifter behövs för de testerna.

### Integration och lokal start

Kör bara nästa steg när servern ska laddas. Integrationstesterna i
`test_server.py` använder en lokal ASGI-klient och en ny app per livscykel.
Det sista kommandot startar servern via stdio.

~~~bash
uv run --frozen python -m unittest -v test_server
uv run --frozen python mcp_server.py
~~~

För ett eget arkiv med andra antal och datum krävs ett medvetet val av
`ADFALL_ALLOW_CUSTOM_DB=1`. Schema, sökindex, laghänvisningar och
dokumentindex kontrolleras även då. `database_stats` anger faktisk täckning.

För stdio, byt ut /absolut/sökväg/adfall mot din faktiska katalog.

```json
{
  "mcpServers": {
    "adfall": {
      "command": "uv",
      "env": {"ADFALL_DB_PATH": "/absolut/sökväg/adfall/adfall-0.3.1.sqlite"},
      "args": ["--directory", "/absolut/sökväg/adfall", "run", "--frozen", "python", "mcp_server.py"]
    }
  }
}
```

För lokal Streamable HTTP, kör följande och anslut till http://127.0.0.1:8000/mcp.

```bash
HOST=127.0.0.1 ADFALL_TRANSPORT=streamable-http uv run --frozen python mcp_server.py
```

## Vad ingår?

| Del | Beskrivning |
| --- | --- |
| `mcp_server.py` | Transport, registrering av läsverktyg, resurser och svarsinstruktion. |
| `adfall_queries.py`, `document_pages.py`, `response_limits.py` | Sökningar, textläsning och sidindelning. |
| `db_validation.py`, `runtime_support.py` | Arkivkontroller, belastningsgränser och loggning. |
| `arbetsdomstolen.db.xz` | Komprimerad bas från 1993 till 2025. |
| `ad_2026.json.xz` | Komprimerade kompletteringar för 2026. `snapshot_2026.py` verifierar kontrollsumma och källor innan import. |
| `arbetsdomstolen.db` | Lokal okomprimerad databas, git-ignorerad. |
| `pdfs/` | Lokalt arbetsmaterial för import och textutvinning, git-ignorerat. |
| Importskript | Skript för att bygga, komplettera och kontrollera datan. |
| `Dockerfile`, `railway.toml` | Deploykonfiguration för Railway. |

## Datainnehåll

Den färdigbyggda databasen har följande innehåll.

| Tabell | Innehåll | Antal |
| --- | --- | ---: |
| `domar` | AD-domar med metadata, sammanfattning, lagrum, rättsfrågor, domslut och fulltext där den finns | 2 671 |
| `laws` | Utvalda lagtexter kopplade till dommaterialet | 7 |
| `forarbeten` | Förarbetsdokument från lagen.nu och riksdagen.se | 150 |
| `law_forarbeten` | Kopplingar mellan lagar och förarbeten | - |

Arkivet börjar 1993. Underlaget för 2026 är [Arbetsdomstolens publicerade
avgöranden](https://arbetsdomstolen.se/sv/meddelade-domar/) hämtade den
13 december 2026. De 41 PDF-filerna innehöll 36 domar och 5 beslut på totalt
1 098 sidor. PDF-filerna ligger kvar hos domstolen. Fältet `source_ref`
leder till PDF när den finns och annars till källsidan. `source_pdf_sha256`
avser originalfilen. `docket` visar målnumret i enhetligt format.

Fyra externa e-postadresser i nr 7, 33 och 61 är maskerade i den publika
texten före indexering. `text_note` markerar ändringen. Texterna kan i övrigt
innehålla personuppgifter. Kontrollera citat och sidnummer i originalet.

## MCP-yta

### Tools

- `database_stats`
- `search_ad_cases`
- `get_ad_case`
- `find_cases_by_law`
- `search_law_text`
- `get_law`
- `get_forarbeten_for_law`
- `search_forarbeten`
- `get_forarbete`

### Resources

- `adfall://answer-guidance`
- `adfall://case/{malnummer}`
- `adfall://law/{sfs}`
- `adfall://forarbete/{doc_id}`

### Prompts

- `adfall_answer_guidance`

Servern skickar med svarsinstruktioner för juridiska svar som bygger på
AD-domar. När domar används som stöd ska svaret koppla domen till användarens
faktiska omständigheter och avslutas med:

```markdown
## Domar som bär slutsatsen

| Dom | Relevans i caset | Princip |
```

### Sökning och textåtkomst

- `search_ad_cases(query="AD 2025 nr 53")`, `AD 2025:53` och `AD 53/25` ger bara
  den exakta posten om den ryms inom frågans filter. Okänt nummer ger tom lista.
- `get_ad_case(malnummer="AD 2024:103", section="domslut")` hämtar domslutet.
  Välj `domskäl` för bedömningen. Verktyget avstår om det inte säkert kan
  skilja avsnitten från exempelvis en tingsrättsbilaga. Använd då hela texten.
- `get_ad_case(malnummer="AD 2024:103", include_fulltext=True, offset=0)` läser
  första sidan. Fortsätt med samma parametrar och `offset=next_offset` så länge
  `has_more` är sant. `fulltext_chars` är normalt 6 000 och högst 50 000 per anrop.
  Texten innehåller inga tillagda avklippningsmarkörer. Kontrollera alltid
  `error` innan du använder en sida. Nollbaserade positioner räknas i Unicode-
  tecken inom valt avsnitt. `section_start` anger dess första tecken i originaltexten.
  `total_chars` avser det valda avsnittet. `get_law` stöder också `offset`.
- `find_cases_by_law(law_reference="LAS", limit=50, offset=0)` söker i registrerade
  lagrum. Offset räknar här poster. LAS och 1982:80 ger samma träffar.
  Indexet tar hänsyn till mellanrum i SFS-nummer och utskrivna lagnamn,
  inklusive diskrimineringslagen (DiskL) och föräldraledighetslagen (FLL).
  En laghänvisning innebär inte att lagtexten ingår i arkivet. Sök även i fritext
  eftersom många poster saknar lagrum.
- `text_status` anger fulltext, summary eller metadata. `date_warning` anger kända
  osäkra datum. Hämta exakta uppgifter och `answer_table` via `get_ad_case`.
- 594 poster har fulltext. I 514 av dem kan båda avsnitten avgränsas.
  För de fem besluten från 2026 hämtar `domskäl` och `domslut` motsvarande
  avsnitt med originalrubriker. Kontrollera `document_type` och `original_heading`.
- Fritextsökning i avgöranden och förarbeten rangordnar filtrerade träffar
  med BM25 innan den tar fram utdrag för den valda sidan. Sökindex för samtliga
  tre samlingar lagrar ordpositioner. Indexen byggs under installationen.

### Stora svar och samtidig användning

Listor visar högst 50 poster. Finns `next_result_offset` på sista posten,
ange dess värde som `offset` med i övrigt samma fråga. En sida kan bli
kortare än valt antal även om fler träffar finns. Fritextfrågor får innehålla
högst 512 tecken och 32 sökord.

`get_forarbeten_for_law("1974:371", include_fulltext=True)` ger början av
varje text på resultatsidan. Använd `get_forarbete(doc_id, offset=next_offset)`
för att fortsätta i ett enskilt dokument. För resursläsning finns ett färdigkodat
`resource_uri` på varje träff, till exempel
`adfall://forarbete/prop%2F1986%2F87%3A100`. Förarbeten och lagar har
ett index över bytepositioner var 8 192:a tecken. En sida nära slutet kan
därför läsas utan att hela texten hämtas till Python.

Beräknad storleksgräns för verktygsresultat är 128 KiB inklusive både
text och strukturerade data i den låsta SDK-versionen. Transportens egna
huvuden och inramning tillkommer. Läs alltid fortsättningsfälten. Ett
verktyg kan ge en kortare textsida än `fulltext_chars` anger.

Upp till fyra sökningar eller resursläsningar körs samtidigt per process.
Kötiden är högst två sekunder och varje arbete har en tidsbudget på tio
sekunder. SQLite kontrollerar avbrott löpande. En pågående intern SQLite-
operation kan behöva avslutas innan arbetstråden är ledig igen.

## Railway-deploy

Servern kan köras live med Streamable HTTP på `/mcp`.

Användare ansluter via `https://mcp.humainacademy.se/adfall/mcp` med ett eget konto.
Portalen skickar sökvillkoren till arkivet i Amsterdam (EU). Railway lagrar
tekniska loggar i USA.

Lokalt kan `python3 check_deployment.py http://127.0.0.1:8000` kontrollera
alla nio verktyg, sidindelning och samtidiga anrop mot det medföljande arkivet.
För produktionsarkivet kontrollerar samma skript att rätt version är redo
och att anrop utan nyckel nekas med HTTP 401. GitHub Actions kör detta prov vid push
till `main` endast om det senaste commitmeddelandet innehåller `[verify-live]`.
Jobbet väntar upp till fem minuter på versionen i `pyproject.toml`.
Det ändrar inga inställningar och startar ingen driftsättning.

```bash
railway init
railway up
railway domain
```

Railway använder `Dockerfile` och `railway.toml`. Railways kontroll sker via
`/ready` som verifierar schema, datatäckning, tre sökindex, SFS-kopplingar
och indexet för sidindelning. HTTP 503 betyder att
tjänsten inte är redo. `/health` visar bara att processen lever. Båda är publika.
`database_stats` visar version, indexläge och faktiskt datumintervall. En grön
kontroll innebär inte att materialet är aktuellt.

Docker bygger databasen separat och kopierar den verifierade filen till
`/app/arbetsdomstolen.db`. Vid start används den redan installerade Python-miljön.
Bygget kontrollerar både äldre och nya avgöranden innan leverans.

Remote MCP-URL:

```text
https://DIN-RAILWAY-DOMAIN/mcp
```

Ange `ADFALL_ALLOWED_HOSTS` med nya värdnamn vid domänbyte och
`ADFALL_ALLOWED_ORIGINS` för betrodda ursprung om klienten skickar Origin.
Flera värden separeras med kommatecken. Behåll befintliga namn vid migrering.

På Railway måste portalen och arkivet ha samma hemliga `ADFALL_API_KEY`.
Portalen skickar nyckeln i `X-API-Key`. Lämna aldrig ut den till slutanvändare
eller AI-klienter. Om nyckeln saknas eller är tom vägrar HTTP-servern starta
på Railway. Lokalt fungerar stdio och isolerade HTTP-tester utan nyckel.

HTTP-svar får `X-Request-ID`. Följ samma ID i `http_start`, `tool_start`,
`tool_run`, `tool_done` eller `tool_stop` och `http_end`. Diagnostiken
visar kötid, körtid, storlek, felklass och om servern skickade sista delen.
Den bekräftar inte att klienten läste svaret. Frågor, dokumenttexter och
nycklar ingår inte i dessa loggar. För extern ASGI-värd används
`uvicorn mcp_server:create_app --factory --no-access-log`.

För lugnare Railway-loggar dämpas MCP-bibliotekets interna info-loggar till
`WARNING` som standard. Sätt `ADFALL_MCP_LOG_LEVEL=INFO` vid felsökning.

## Underhåll

Bygg om sökindex för en befintlig databas efter säkerhetskopiering.
Behåll basarkivet för 1993 till 2025 separat. Att skriva över det med en färdig
0.3.1-databas skulle ge en dubbelimport av 2026.

```bash
uv run --frozen python optimize_database.py
```

Alla äldre skrivande importskript kräver `--output` med ett nytt filnamn.
Källan väljs med `--source` eller `ADFALL_DB_PATH` och öppnas skrivskyddat.
Skripten gör en separat arbetskopia, bevarar tidigare fulltexter och bygger
om index vid ändringar i en indexerad databas. Granska resultatet innan
kopian används. Återanvänd aldrig en arbetskopia som baskällan i repot.

Webbimport och PDF-extraktion kräver extra paket som hålls utanför servern.

```bash
uv pip install -r requirements-maintenance.txt
```

Importera äldre AD-domar från lagen.nu.

```bash
.venv/bin/python import_lagennu_1993_2010.py --output aldre.sqlite
```

Kontrollera diff mot lagen.nu:

```bash
.venv/bin/python check_lagennu_diff.py --start 1993 --end 2023
.venv/bin/python check_lagennu_diff.py --show-lists
```

Importera lagar och förarbeten:

```bash
.venv/bin/python import_laws_forarbeten.py --output lagar.sqlite
.venv/bin/python backfill_forarbeten_from_riksdagen.py --source lagar.sqlite --output kompletterad.sqlite
```

Övriga import- och kompletteringsskript:

- `add_2011_2019.py`
- `add_2020_2024.py`
- `populate_db.py`
- `fetch_all_details.py`
- `extract_pdf_text.py`
- `fix_old_urls.py`
- `update_summaries.py`

## GitHub och artefakter

Repot spårar källkod, konfiguration, låsfil, licens, basarkiv och 2026-tillägg.

Följande är lokala eller genererade artefakter och ska inte commitas:

- `arbetsdomstolen.db`
- `pdfs/`
- Python-cache och virtuella miljöer
- miljöfiler och hemligheter

## Datakällor

- [Arbetsdomstolen](https://arbetsdomstolen.se/)
- [lagen.nu](https://lagen.nu/)
- [riksdagen.se](https://www.riksdagen.se/sv/dokument-och-lagar)

## Kända avvikelser

- Ingen automatisk hämtning av nya avgöranden.
- AD 2026 nr 19 har datumet 2026-03-11 i PDF-filen. Webbdatumet 2025-03-11
  finns kvar i `source_date`. Tjänsten visar en varning och använder PDF-datumet.
- Datum för 2011 till 2014 är schabloner. Även AD 2019 nr 43 har avvikande datum.
- Referatflaggor behöver stämmas av, exempelvis AD 2025 nr 55.
- Lagtexter och förarbeten är historiska urval. Förarbeten kan innehålla XML.

- `AD 2013 nr 1` är felmärkt som refererad i arkivet.
- `AD 2019 nr 53` har PDF men fulltext kunde inte extraheras automatiskt.

## Licens

Open source under [MIT License](LICENSE).
