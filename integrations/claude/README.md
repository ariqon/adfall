# humAIn Arbetsrätt för Claude Code

Lokalt testpaket från Humain Academy AB. Manifestet har validerats med Claude Code 2.1.150. Personlig inloggning och sökning i Claude Code återstår att prova. Ingen katalogpublicering ingår.

## Prova från repots rot

Använd en aktuell [Claude Code med stöd för CIMD och `oauth.scopes`](https://code.claude.com/docs/en/mcp). Kontrollera först att [kontosidan](https://mcp.humainacademy.se/adfall) är i drift och att ditt kostnadsfria konto är verifierat.

```sh
claude plugin validate ./integrations/claude --strict
claude --plugin-dir ./integrations/claude
```

1. Öppna `/mcp`, välj `plugin:humain-arbetsratt:adfall` och logga in via portalen. Kontrollera att samtycket gäller enbart `adfall`. Avbryt om klienten saknar stöd för inloggningen eller begär andra behörigheter.
2. Kör `/humain-arbetsratt:sok AD 2025 nr 53`. Kontrollera att endast det begärda avgörandet återges med datum och källänk.
3. Prova `/humain-arbetsratt:sok AD 2025 nr 9999`. Svaret ska beskriva en utebliven träff utan att ersätta domen med en annan.
4. Återkalla anslutningen i portalen. Starta en ny konversation och kontrollera att en ny sökning kräver inloggning innan någon källa hämtas.

## Claude på webben

På claude.ai kan en behörig användare prova en [egen fjärranslutning](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) till `https://mcp.humainacademy.se/adfall/mcp`. Det lokala kommandot följer inte med. Testa webbanslutningen med egna konton före separat ansökan till Claudes katalog.
