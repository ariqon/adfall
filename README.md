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

**Version 0.3.0 innehåller AD-avgöranden till och med 4 december 2026.**
Av de 77 posterna från 2026 har 41 fulltext. De andra 36 har uppgifter och
källänk. Lagar och förarbeten är historiska ögonblicksbilder.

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

Förberedelsen packar upp basen, kontrollerar 2026-tillägget, bygger index och
verifierar innehållet innan den nya filen tas i bruk. En befintlig fil lämnas orörd.
Använd en ny sökväg för att uppgradera en tidigare installation. Kör i samma
terminal eller ange samma miljövariabel för din MCP-klient.

~~~bash
export ADFALL_DB_PATH="$PWD/adfall-0.3.0.sqlite"
uv run --frozen python prepare_database.py
uv run --frozen python -m unittest -v
uv run --frozen python mcp_server.py
~~~

Enbart omindexering med `optimize_database.py` tillför inga nya avgöranden.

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
  Indexet tar hänsyn till mellanrum i SFS-nummer och sju uttryckliga lagnamn,
  däribland anställningsskyddslagen och medbestämmandelagen. Sök även i fritext
  eftersom många poster saknar lagrum.
- `text_status` anger fulltext, summary eller metadata. `date_warning` anger kända
  osäkra datum. Hämta exakta uppgifter och `answer_table` via `get_ad_case`.
- 594 poster har fulltext. I 514 av dem kan båda avsnitten avgränsas.
  För de fem besluten från 2026 hämtar `domskäl` och `domslut` motsvarande
  avsnitt med originalrubriker. Kontrollera `document_type` och `original_heading`.
- Fritextsökning i avgöranden och förarbeten rangordnar filtrerade träffar
  med BM25 innan den tar fram utdrag för den valda sidan. Sökindex för samtliga
  tre samlingar lagrar ordpositioner. Indexen byggs under installationen.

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

Bygg om sökindex för en befintlig databas efter säkerhetskopiering.
Behåll basarkivet för 1993 till 2025 separat. Att skriva över det med en färdig
0.3.0-databas skulle ge en dubbelimport av 2026.

```bash
uv run --frozen python optimize_database.py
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
