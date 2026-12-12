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

**Version 0.2.0 är ett historiskt arkiv.** Den medföljande databasens senaste
avgörande är från 2025-12-30. Lagarna är ögonblicksbilder med kringmaterial.
Kontrollera alltid original och aktuell lydelse. Saknad träff utesluter inte praxis.

Kör följande i en ny kopia med uv, Python 3.12 och SQLite med FTS5.

```bash
git clone --depth 1 https://github.com/ariqon/adfall.git
cd adfall
uv sync --frozen --python 3.12
uv run --frozen python prepare_database.py
uv run --frozen python -m unittest -v
uv run --frozen python mcp_server.py
```

Förberedelsen packar upp den medföljande databasen, skapar sökindex, verifierar
innehållet och publicerar filen atomiskt. En befintlig fil lämnas orörd.
Ange ADFALL_DB_PATH för egen databas. Kör bara förberedelsen vid den sökvägen om
du vill installera arkivet där. För äldre databaser, säkerhetskopiera först och
kör `uv run --frozen python optimize_database.py` för positionsindex.
Testerna för datainnehåll använder den medföljande versionen som facit.

För stdio, byt ut /absolut/sökväg/adfall mot din faktiska katalog.

```json
{
  "mcpServers": {
    "adfall": {
      "command": "uv",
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
| `mcp_server.py` | Read-only MCP-server med tools, resources och prompt. |
| `arbetsdomstolen.db.xz` | Komprimerad SQLite-databas som används vid deploy. |
| `arbetsdomstolen.db` | Lokal okomprimerad databas, git-ignorerad. |
| `pdfs/` | Lokalt arbetsmaterial för import och textutvinning, git-ignorerat. |
| Importskript | Skript för att bygga, komplettera och kontrollera datan. |
| `Dockerfile`, `railway.toml` | Deploykonfiguration för Railway. |

## Datainnehåll

Nuvarande lokala databas innehåller:

| Tabell | Innehåll | Antal |
| --- | --- | ---: |
| `domar` | AD-domar med metadata, sammanfattning, lagrum, rättsfrågor, domslut och fulltext där den finns | 2 594 |
| `laws` | Utvalda lagtexter kopplade till dommaterialet | 7 |
| `forarbeten` | Förarbetsdokument från lagen.nu och riksdagen.se | 150 |
| `law_forarbeten` | Kopplingar mellan lagar och förarbeten | - |

Domdatabasen täcker år 1993-2025.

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
  Sök även i fritext eftersom många poster saknar lagrum.
- `text_status` anger fulltext, summary eller metadata. `date_warning` anger kända
  osäkra datum. Hämta exakta uppgifter och `answer_table` via `get_ad_case`.
  I 0.2.0 är listträffarnas titel och utdrag kortare. Listträffar har inte längre
  answer_table. Lokala filvägar visas inte längre i verktygssvaren.
- I den medföljande databasen har 553 poster fulltext. Av dem har 473 både
  domskäl och domslut som kan avgränsas automatiskt. För beslut och övriga
  oklara fall går fulltexten att läsa i sin helhet.

## Railway-deploy

Servern kan köras live med Streamable HTTP på `/mcp`.

```bash
railway init
railway up
railway domain
```

Railway använder `Dockerfile` och `railway.toml`. Railways kontroll sker via
`/ready` som verifierar schema och provsökning i tre index. HTTP 503 betyder att
tjänsten inte är redo. `/health` visar bara att processen lever. Båda är publika.
`database_stats` visar version, indexläge och faktiskt datumintervall. En grön
kontroll innebär inte att materialet är aktuellt.

Deployen behöver inte `pdfs/` eller den okomprimerade databasen. Docker-bygget
packar upp `arbetsdomstolen.db.xz` till `/app/arbetsdomstolen.db`.

Remote MCP-URL:

```text
https://DIN-RAILWAY-DOMAIN/mcp
```

Ange `ADFALL_ALLOWED_HOSTS` med nya värdnamn vid domänbyte och
`ADFALL_ALLOWED_ORIGINS` för betrodda ursprung om klienten skickar Origin.
Flera värden separeras med kommatecken. Behåll befintliga namn vid migrering.

Som standard startar servern även utan API-nyckel, vilket gör `/mcp` publik. För
privat endpoint, sätt `ADFALL_API_KEY` i Railway:

```bash
railway variable set ADFALL_API_KEY="$(openssl rand -hex 32)"
```

Skicka sedan nyckeln från klienten:

```text
Authorization: Bearer <ADFALL_API_KEY>
```

För lugnare Railway-loggar dämpas MCP-bibliotekets interna info-loggar till
`WARNING` som standard. Sätt `ADFALL_MCP_LOG_LEVEL=INFO` vid felsökning.

## Underhåll

Bygg om och komprimera databasen:

```bash
uv run --frozen python optimize_database.py
xz -kf -9 arbetsdomstolen.db
```

Importera äldre AD-domar från lagen.nu:

```bash
python3 import_lagennu_1993_2010.py
```

Kontrollera diff mot lagen.nu:

```bash
./check_lagennu_diff.py --start 1993 --end 2023
./check_lagennu_diff.py --show-lists
```

Importera lagar och förarbeten:

```bash
python3 import_laws_forarbeten.py
python3 backfill_forarbeten_from_riksdagen.py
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

Repo:t spårar källkod, konfiguration, låsfil, licens och den komprimerade
databasen `arbetsdomstolen.db.xz`.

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

- Ingen automatisk hämtning av nya domar. Uppgifter från 2026 saknas.
- Datum för 2011 till 2014 är schabloner. Även AD 2019 nr 43 har avvikande datum.
- Referatflaggor behöver stämmas av, exempelvis AD 2025 nr 55.
- Lagtexter och förarbeten är historiska urval. Förarbeten kan innehålla XML.

- `AD 2013 nr 1` är felmärkt som refererad i arkivet.
- `AD 2019 nr 53` har PDF men fulltext kunde inte extraheras automatiskt.

## Licens

Open source under [MIT License](LICENSE).
