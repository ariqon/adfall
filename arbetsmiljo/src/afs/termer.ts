/**
 * Transparent svensk normalisering för sökningen. Inga testfrågor finns här,
 * bara allmänt ordförråd för arbetsmiljö som användare kan tänkas skriva.
 *
 * Ord delas i tre klasser:
 *  - stoppord: ignoreras helt
 *  - generiska ord: personer, roller, tid, antal och allmänna verb. De kan förstärka en träff
 *    men räcker aldrig ensamma som ämnesmässigt stöd
 *  - ämnesord: allt annat. Minst ett ämnesord måste matcha kravtext eller rubrik
 */

/** Ord som inte säger något om vilken bestämmelse som avses. */
export const STOPPORD = new Set(
  (
    "och i att det som en på är av för med till den har de inte om ett men var jag så vad kan man när " +
    "eller ska skall måste får behöver vi ni hon han hen hur många mycket varje vid efter från under än också " +
    "vår vårt våra er ert era min mitt mina din ditt dina sin sitt sina dem deras oss mig dig sig " +
    "nu redan snart bara då där här finns gäller enligt samma ens alla allt någon något några " +
    "afs kap kapitel paragraf paragrafen föreskrift föreskrifter regel regler lag lagen krav kravet kraven " +
    "rätt ha göra gör gjort blir bli vara är var varit hjälp fråga frågor vilka vilken vilket varför " +
    "ger ge gav gett få fått kommer komma kom sker ske skedde skulle kunde kunna borde bör " +
    "ut upp in över mellan utan inom genom mot hos åt även dock alltså sedan sen inga ingen inget " +
    "denna detta dessa den det de vilken sådan sådana just helt väldigt lite ganska så pass också " +
    "ja nej hej tack snälla gärna typ liksom egentligen verkligen kring angående gällande beträffande rörande"
  ).split(/\s+/),
);

/** Personer, roller och arbetsplatsord. Ord som slutar på dessa (t.ex. "butiksanställd") räknas också hit. */
export const GENERISKA_HUVUDORD = [
  "anställd", "anställda", "personal", "personalen", "medarbetare", "medarbetaren", "medarbetarna",
  "arbetsgivare", "arbetsgivaren", "arbetstagare", "arbetstagaren", "arbetstagarna", "chef", "chefen", "chefer",
  "kollega", "kollegor", "kund", "kunder", "kunden", "elev", "patient", "brukare", "besökare",
  "arbetsplats", "arbetsplatsen",
];

/** Allmänna ord som bara räknas som generiska i exakt form (inte som efterled i sammansättningar). */
export const GENERISKA_EXAKT = new Set(
  "arbete arbetet jobb jobbet arbetsmiljö arbetsmiljön verksamhet verksamheten företag företaget organisation organisationen arbetsuppgift arbetsuppgiften".split(" "),
);

/** Tid, antal och frekvens. */
export const TIDSORD = new Set(
  (
    "år året åren årlig årliga årligen årsvis varje gång gånger månad månader månaden vecka veckor veckan " +
    "dag dagar dagen dygn timme timmar natt nätter nattetid kväll kvällar kvällen morgon morgnar helg helger " +
    "tid tiden tider ofta sällan länge lång långt kort alltid aldrig senast snart igår idag imorgon nästa förra " +
    "rad period perioden"
  ).split(/\s+/),
);

export const RAKNEORD = new Set(
  "noll en ett två tre fyra fem sex sju åtta nio tio elva tolv tretton fjorton femton sexton sjutton arton nitton tjugo trettio fyrtio femtio sextio sjuttio åttio nittio hundra tusen första andra tredje fler flera färre".split(
    " ",
  ),
);

/** Allmänna verb och adjektiv som inte pekar ut ett ämne. */
export const ALLMANNA_ORD = new Set(
  (
    "bestämma bestämmer säga säger sa gälla innebär innebära betyda betyder behöva vilja vill veta vet ta tar " +
    "gå går jobba jobbar arbeta arbetar hända händer hände hålla håller hålls hållas ändras ändra ändrar ansvara ansvarar ansvar " +
    "tillåtet tillåten tillåts förbjudet okej rimligt kräva kräver krävs berätta berättar berättade läsa läser visa visar " +
    "själv själva sig egen eget egna ny nya gammal gamla stor stora liten små bra dålig viktig viktigt " +
    "skyldighet skyldigheter skyldig ansvarig omfattar omfatta gäller räknas räkna " +
    "hantera hanterar hanteras hanterade sköta sköter göras gjorts åka åker resa reser stänga stänger " +
    // Ord som förekommer i nästan all arbetsmiljöreglering och därför inte pekar ut en bestämmelse.
    "risk risker riskerna åtgärd åtgärder åtgärda"
  ).split(/\s+/),
);

/**
 * Synonymer och omskrivningar per begrepp. Nyckeln och värdena är ord eller fraser som de
 * kan stå i källtexten eller i en fråga. Hålls kort och läsbar så att rangordningen går att förklara.
 */
export const BEGREPP: Record<string, string[]> = {
  arbetsbelastning: [
    "arbetsmängd", "belastning", "överbelastning", "överbelastad", "arbetsbörda", "stress", "stressad", "stressig",
    "hög belastning", "för mycket att göra", "hinner inte", "hinna med", "överarbetad", "arbetstryck", "arbetstakt",
  ],
  ohälsosam: ["ohälsa", "utbränd", "utbrändhet", "utmattning", "utmattad", "slutkörd", "sliten", "orkar inte"],
  resurser: ["bemanning", "underbemanning", "underbemannad", "resurs"],
  uppföljning: ["följa upp", "följ upp", "följas upp", "följer upp", "uppföljande", "utvärdering", "utvärdera", "revision"],
  omorganisation: ["omorganisering", "organisationsförändring", "förändring i organisationen"],
  systematiska: ["sam", "systematiskt arbetsmiljöarbete"],
  arbetsanpassning: [
    // Verbet "anpassa" ensamt står inte här: i källan används det också om resurser (2 kap. 6 §).
    "anpassning", "rehabilitering", "återgång", "nedsatt arbetsförmåga", "anpassade arbetsuppgifter", "anpassat arbete",
    "anpassad tjänst", "anpassa arbetet", "anpassa arbetsuppgifterna",
  ],
  rutiner: ["rutin", "process", "instruktion", "arbetssätt för"],
  skriftliga: ["skriftlig", "skriftligt", "nedskrivna", "på papper"],
  information: ["informera", "berätta om behov", "meddela", "säga till"],
  ensamarbete: ["ensam", "ensamt", "utan kollega", "på egen hand", "ensamjobb", "jobba ensam", "arbeta ensam"],
  våld: ["misshandel", "misshandlad", "aggressiv", "slagen", "slog", "knuff", "knuffad", "knuffade", "angrepp", "angripen", "överfall"],
  hot: ["hot om våld", "hotad", "hotade", "hotat", "hotats", "hotfull", "hotelse", "hotelser", "hota"],
  tillbud: ["händelse", "incident", "nästan olycka", "avvikelse", "olycka"],
  utreda: ["utredning", "undersöka", "undersökning", "analysera", "analys"],
  dokumentera: ["dokumentation", "skriva ned", "skriva ner", "anteckna", "registrera", "rapportera"],
  påtaglig: ["tydlig risk", "verklig risk", "konkret risk", "påtagligt"],
};

const VOKALER = "aeiouyäåö";
const STEG1 = [
  "heterna", "hetens", "anden", "andes", "andet", "arens", "arnas", "ernas", "ornas", "heten", "heter",
  "ades", "ande", "arna", "arne", "aren", "aste", "erna", "erns", "orna", "ad", "ade", "are", "ast", "ens", "ern", "het",
  "en", "ar", "er", "or", "as", "es", "at", "a", "e",
].sort((x, y) => y.length - x.length);

function r1(ord: string): number {
  for (let i = 1; i < ord.length; i++) {
    if (!VOKALER.includes(ord[i]) && VOKALER.includes(ord[i - 1])) return Math.max(i + 1, 3);
  }
  return ord.length;
}

/** Svensk stamning enligt Snowball-algoritmen. Deterministisk och förklarbar. */
export function stam(ord: string): string {
  if (ord.length <= 3 || /^\d+$/.test(ord)) return ord;
  let w = ord;
  const start = r1(w);
  // Steg 1
  const s1 = STEG1.find((s) => w.endsWith(s) && w.length - s.length >= start);
  if (s1) w = w.slice(0, -s1.length);
  else if (w.endsWith("s") && w.length - 1 >= start && "bcdfghjklmnoprtvy".includes(w[w.length - 2])) w = w.slice(0, -1);
  // Steg 2
  if (["dd", "gd", "nn", "dt", "gt", "kt", "tt"].some((s) => w.endsWith(s) && w.length - 2 >= start)) w = w.slice(0, -1);
  // Steg 3
  for (const s of ["lig", "ig", "els"]) {
    if (w.endsWith(s) && w.length - s.length >= start) {
      w = w.slice(0, -s.length);
      break;
    }
  }
  if (w.endsWith("löst") && w.length - 4 >= start) w = w.slice(0, -1);
  if (w.endsWith("fullt") && w.length - 5 >= start) w = w.slice(0, -1);
  return w;
}

export function normalisera(s: string): string {
  return s
    .normalize("NFC")
    .toLowerCase()
    .replace(/[–—-]/g, " ")
    .replace(/[^\p{L}\p{N}§: ]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function ordlista(s: string): string[] {
  return normalisera(s)
    .replace(/:/g, " ")
    .split(" ")
    .filter((o) => o && o !== "§" && !STOPPORD.has(o));
}

const GENERISKA_STAMMAR = GENERISKA_HUVUDORD.map(stam);

export type Ordklass = "amne" | "generisk";

/** Klassar ett ord. Siffror, tid, antal, personer och allmänna verb är generiska. */
export function ordklass(ord: string): Ordklass {
  if (/^\d/.test(ord) || TIDSORD.has(ord) || RAKNEORD.has(ord) || ALLMANNA_ORD.has(ord) || GENERISKA_EXAKT.has(ord)) return "generisk";
  const s = stam(ord);
  if (GENERISKA_STAMMAR.some((g) => s === g || (g.length >= 4 && s.endsWith(g)))) return "generisk";
  return "amne";
}
