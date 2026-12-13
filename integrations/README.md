# humAIn Arbetsrätt

Humain Academy AB erbjuder skrivskyddad sökning i Adfalls historiska arkiv via ett personligt humAIn-konto. Använd [kontosidan](https://mcp.humainacademy.se/adfall) och [supporten](https://mcp.humainacademy.se/adfall/support). Kontrollera att portalen är i drift innan du ansluter en klient.

## Personlig åtkomst

Den gemensamma MCP-adressen är `https://mcp.humainacademy.se/adfall/mcp`. Använd OAuth med PKCE S256 och CIMD. Begär `adfall` för sökning. `offline_access` behövs för förnyelse. Ett AFS-samtycke eller en organisationsnyckel ger ingen tillgång till Arbetsrätt. Två tjänster kan ha samma klient. När användaren återkallar den klienten upphör båda anslutningarna.

Portalen kontrollerar verifierad mejl, klient, behörighet, resurs och aktivt samtycke före anropet. Arkivet får avgränsade verktygsparametrar och en separat servernyckel. Använd allmänna ämnen och källhänvisningar. Skicka inte personalärenden, namn eller andra personuppgifter.

## Distribution

| Kanal | Material | Kontroll före publicering |
|---|---|---|
| ChatGPT | [Plugin](chatgpt/humain-arbetsratt) med engelsk grundtext, svensk översättning, ikoner och åtta granskningsfall | Bekräfta utgivare och domän. Anslut i ChatGPT, kör granskningsfallen, spela in en riktig demonstration och verifiera separat teståtkomst. Följ [OpenAI:s publiceringsguide](https://developers.openai.com/plugins/deploy/submission). |
| Claude.ai | [Anslut via portalen](https://mcp.humainacademy.se/adfall) med personlig inloggning | Kör samtliga verktyg i Claude eller MCP Inspector. Skicka in en MCP-anslutning i [Anthropics katalog](https://claude.ai/directory/manage). |
| Claude Code | [Plugin med sökkommando](claude) | Validera manifestet och prova den personliga inloggningen i klienten. |
| Microsoft 365 Copilot | [Pilot i Copilot Studio](copilot) | Egen klient per organisation med exakt returadress, PKCE och användarens inloggning. |

## Prov och övergång

1. Kör `python3 integrations/check_portal.py` lokalt och sedan med `--online` för publik metadata, kontosida och nekade anrop. Inga mejl skickas. Inga konton skapas.
2. Kör portalens `scripts/adfall-check.ts` i isolerad testmiljö med lokal databas, syntetisk mejl, lokal Adfall-server och verkligt arkiv. Det provar bland annat separat AFS-samtycke, läsverktygen och återkallelse.
3. Prova personlig anslutning i en riktig klient mot produktionsadressen. Hämta arkivets täckning och domslutet i AD 2026 nr 77. Prova återkallelse i Mitt konto och anslut sedan igen.
4. Efter verifierad produktionsinloggning ska den äldre direktadressen låsas med samma servernyckel som portalen använder. Bekräfta HTTP 401 för anonym POST på direktadressen och upprepa den inloggade sökningen. Behåll /ready och /health för driftkontroll. Nyckeln ska aldrig in i klientpaket eller versionshantering.

## Granskningsdemo

Använd ett separat testkonto och undvik att visa mejladress, engångslänk eller privat historik. Visa anslutningen och be om domslutet i AD 2024 nr 103 med en länk. Följ upp med en ämnessökning på omplacering och visa skillnaden mellan referens och tillgänglig fulltext. Avsluta med ett försök att beställa handlingar från domstolen. Appen ska förklara begränsningen utan verktygsanrop. Kontrollera alla övriga positiva och negativa fall i plugin.json mot den sparade versionen. Ange inspelningens åtkomliga URL i granskningsunderlaget när inspelningen finns.

En kontroll av paketen eller en lyckad byggkörning innebär inget kataloggodkännande.
