/**
 * Tillämpningsvillkor för de fem bestämmelserna.
 *
 * Fritextsökningen avgör först vad frågan gäller: ämne, situation och åtgärd. En bestämmelse
 * räknas som stöd bara när dess villkor är uppfyllda. Villkoren bygger på bestämmelsernas
 * sakinnehåll, inte på några testfrågor:
 *
 *  A  AFS 2023:1 14 §     uppföljning (följa upp, utvärdera, gå igenom) av just det systematiska
 *                         arbetsmiljöarbetet, eller den årliga uppföljningen.
 *  B  AFS 2023:2 2 kap. 6 §  arbetsbelastning: arbetsmängd, belastning, krav i förhållande till resurser.
 *  C  AFS 2023:2 3 kap. 5 §  arbetsanpassning, men bara rutiner för att ta emot information om behov.
 *                         Inte hur en anpassning utreds eller genomförs (samma sats).
 *  D  AFS 2023:2 5 kap. 7 §  ensamarbete och våld eller hot om våld, eller påtaglig risk för våld.
 *                         Ensamarbete med en annan uttalad risk (olycksfall, fall) ger inget stöd.
 *  E  AFS 2023:2 5 kap. 8 §  våld eller hot om våld och utredning eller dokumentation, eller en redan
 *                         inträffad händelse och en fråga om vad arbetsgivaren ska göra.
 *
 * Tvetydiga uppgifter får en följdfråga. Val av källa och täckning
 * prövas separat även när ett närliggande ämne finns i urvalet.
 */
import { valdsbild } from "./vald";
import { ordlista, ordklass, RAKNEORD } from "./termer";

export type Kod = "A" | "B" | "C" | "D" | "E";

export const BESTAMMELSE: Record<Kod, { afs: string; kap: number | null; paragraf: number }> = {
  A: { afs: "AFS 2023:1", kap: null, paragraf: 14 },
  B: { afs: "AFS 2023:2", kap: 2, paragraf: 6 },
  C: { afs: "AFS 2023:2", kap: 3, paragraf: 5 },
  D: { afs: "AFS 2023:2", kap: 5, paragraf: 7 },
  E: { afs: "AFS 2023:2", kap: 5, paragraf: 8 },
};

/** Ordbörjan: mönstret måste börja ett ord men får fortsätta (böjning, sammansättning). */
const b = (m: string) => `(?<!\\p{L})(?:${m})`;
/** Var som helst i ett ord, för sammansättningar som "våldshändelse" och "årsuppföljning". */
const inne = (m: string) => `(?:${m})`;
/** Helt ord. */
const ord = (m: string) => `(?<!\\p{L})(?:${m})(?!\\p{L})`;
const re = (...delar: string[]) => new RegExp(delar.join("|"), "iu");

export const BEGREPP = {
  uppfoljning: re(inne("uppföljning|uppfölj"), b("följ\\p{L}*(?:\\s+\\p{L}+){0,3}\\s+upp(?!\\p{L})"), b("utvärder|(?:års)?genomgång|kontrollera|kontroll av|se efter om"), b("g(?:å|år|ick|ått)(?:\\s+\\p{L}+){0,3}\\s+igenom(?!\\p{L})"), b("stäm\\p{L}*(?:\\s+\\p{L}+){0,1}\\s+av(?!\\p{L})"), b("se\\s+över|ser\\s+över")),
  arbetsmiljoarbete: re(inne("arbetsmiljöarbet"), ord("sam"), b("systematiska arbetsmiljö")),
  arligUppfoljning: re(b("årlig\\p{L}*\\s+uppföljning"), inne("årsuppföljning")),
  belastning: re(
    inne("arbetsbelastning|arbetsmängd|arbetsbörda|arbetstryck|arbetstakt|underbemann"),
    ord("belastning(?:en)?|stress(?:en|ad|ade|igt|ad\\p{L}*)?"), b("överbelast|slutkör|utbrän|gå(?:r|tt)? in i väggen|utmattad"),
    b("hinn\\p{L}*\\s+(?:inte|aldrig|knappt)\\s+(?:med|klart|utföra|göra|jobba|slutföra)"),
    b("(?:ärende|uppgift|beställning|order|jobb)\\p{L}* (?:hopar sig|växer på hög|läggs på hög)"),
    b("för (?:lite folk|få) (?:för att )?hinna|för mycket på bordet (?:på jobbet|i arbetet)"),
    b("för (?:mycket|många (?:uppgifter|ärenden)) att (?:göra|hinna)|för mycket (?:jobb|arbete)"),
    b("g(?:å|år|ått|ick) på knäna|krav\\p{L}*\\s+och\\s+resurs"),
  ),
  kravOchResurser: re(b("resurs")),
  krav: re(b("krav")),
  arbetsanpassning: re(inne("arbetsanpassning"), b("anpassade?\\s+arbetsuppgift"), b("anpassat\\s+(?:arbete|jobb)"), b("anpassa\\p{L}*\\s+(?:arbetet|jobbet|arbetsuppgifterna|tjänsten)"), b("(?:jobb(?:et)?|arbete(?:t)?|tjänsten|arbetsuppgifter(?:na)?|arbetssituationen)\\s+(?:(?:behöver|måste|ska)\\s+)?anpassa")),
  mottagning: re(inne("rutin"), b("ta\\s+emot|tas\\s+emot|tar\\s+emot|mottag|anmäla|anmäler|meddela|kontakta|berättar?|informera|rapportera|vända|vänder|säga till|besked|skriftlig")),
  genomforande: re(b("genomför|rehabilitering|utred|hur fort|hur snabbt|utform|medverka|delaktig|beslut|avslag|avslå|godkän|bevilj|nek[as]|bekosta|betal|köp|kostnad|distansarbet|hemarbet|hemifrån|hjälpmedel|tidsfrist|omplacering|anpassa arbetstiden|välja|rätt till|erbjud|skaffa|ändra schem")),
  ensam: re(
    b("ensamarbet|ensamjobb|ensam (?:montör|tekniker|arbetstagare|medarbetare|anställd|väktare|förare)|dubbelbemann|utan (?:en )?kollega|ensam(?:t|ma)? (?:hembesök|pass|arbete)|arbete på egen hand"),
    b("(?:jobba|arbeta|utför|göra den|sköta|sköter|stäng|öppna|bemanna|gå|åka|åker|köra|sitta|sitter|var|är|pass|arbetspass|nattpass)\\p{L}*(?:\\s+\\p{L}+){0,4}\\s+(?:ensam(?:ma|t)?|på egen hand|själv)(?!\\p{L})(?!\\s+(?:avgör|fatta|bestäm|beslut|ansvar|välj|firmateckn|om att))"),
    b("ensam(?:ma|t)?\\s+(?:på (?:jobb|arbet|pass|natt|kväll|kontor)|i (?:butik|reception|kassa|lokal)|under (?:ett )?pass|nattetid|hemma hos|hos en|arbeta|jobba|stänga|bemanna)"),
  ),
  pataglig: re(b("påtaglig|konkret risk|verklig risk")),
  annanRisk: re(b("olycksfall|olycka|olyckor|falla|faller|fallit|ramla|stege|kroppsskad|klämsk|maskin|kemikal|elchock|drunkn|brännskad")),
  dokumentation: re(b("dokument|anteckn|registrer"), inne("rapport"), b("skriv\\p{L}*\\s+(?:ned|ner)(?!\\p{L})")),
  utredning: re(b("utred")),
  handelse: re(inne("tillbud|händelse"), b("incident|blev sparkad|dödshot|mordhot|inträffa|hände|skett|igår|i går|hotades|hotade|hotats|hotat|slog|knuffade|misshandlade"), b("(?:blev|har blivit|hade blivit|blivit)\\s+(?:hotad|slagen|utsatt|knuffad|misshandlad|attackerad)")),
  plikt: re(b("vad\\s+(?:måste|ska|bör|behöver)\\s+(?:\\p{L}+\\s+){0,2}göra"), b("vad\\s+krävs"), b("vilka\\s+skyldigheter"), b("vad\\s+gäller"), b("vad\\s+ska\\s+hända"), b("hur\\s+(?:ska|bör|måste)\\s+vi\\s+(?:hantera|agera|göra)"), b("vad\\s+gör\\s+(?:vi|man|jag)"), b("hur\\s+(?:hanterar|gör)\\s+(?:vi|man|jag)"), b("vad\\s+är\\s+vi\\s+skyldiga")),
} as const;

/**
 * Rättsområden utanför de fem bestämmelserna. En sats som handlar om något av dem ger aldrig stöd,
 * även om den också innehåller ett ord ur urvalet ("övertid vid hög arbetsbelastning").
 */
export const FRAMMANDE = re(
  b("övertid|arbetstid|dygnsvila|veckovila|rast(?:en|er|erna)?(?!\\p{L})|lön|ersättning|semester|kollektivavtal|sjuklön|sjukskriv|läkarintyg"),
  b("uppsägning|uppsägningstid|avsked|säga\\s+upp|anställningsavtal|provanställ|föräldraledig|friskvård|bisyssl|pension|försäkring"),
  b("få (?:en )?kopia av|ta del av (?:polisens|utredningen|dokumentationen)|förundersökning|sekretess|utlämnande"),
  b("åldersgräns|minimiålder|hur (?:gammal|gamla)|krisstöd|(?:vilken|vilka|hur mycket) utbildning|utbildningskrav|(?:medarbetar|personal|stress)?enkät"),
  b("olycksfallsförsäkring|personuppgift|gdpr|visselblås|diskriminer|kränkande\\s+särbehandling|rehabiliteringsplan"),
);

/** Ämnen där en träff i samma mening ändå inte besvarar hela frågan. */
const UTANFOR = re(
  b("företagshälsovård|skyddsrond|skyddssko|skyddsutrustning|överfallslarm|personlarm|arbetsmiljöpolicy|brandövning|belysning|temperatur|hur varmt|hur kallt"),
  b("(?:hur många|\\d+|tio|tjugo|trettio) (?:ärenden|uppgifter|patienter|kunder|brukare) per|hur länge|lagringstid|gallr|arkiver|spara(?!t)|polisanmäl|tidsfrist|sanktionsavgift|böter|skadestånd"),
  b("anmäla\\p{L}*(?:\\s+\\p{L}+){0,4}\\s+(?:arbetsmiljöverket|försäkringskassan|polisen)"),
  b("(?:\\d+|hur många)\\s+timmar|skyddsombud\\p{L}*\\s+(?:behöv|krävs)|larm(?:knapp|utrustning)"),
);
const ANNAT_OBJEKT = re(b("budget|försälj|lönerevision|leverantör|sjukfrånvaro|medarbetarsamtal|verksamhetsmål|utvecklingssamtal"));
const ANNAN_RISK = re(b("kyla|värme|olyck|fallrisk|fallskydd|fallolyck|kylrum|inlåst|baklås|personlarm|på tak|på höjd|elarbete|brandrisk|brandfarlig|farlig maskin|trafik|truck|tunga lyft|säkerhetslarm|fallskada|första hjälpen"));
const ANNAN_FRAGA = re(b("arbetsmiljöpolicy|handlingsplan|skyddsrond|riskbedömning|budget|försälj|lönerevision|semester|lönesamtal|sjukfrånvaro"));

export type Bedomning = {
  kod: Kod;
  /** Villkor som användaren behöver känna till. Påstår aldrig att villkoret är uppfyllt. */
  villkor: string;
  /** Begrepp som gav stödet, för förklaring. */
  grund: string[];
  /** En villkorad träff behöver ett uttryckligt förtydligande. */
  fraga?: string;
};

const VILLKOR: Record<Kod, string> = {
  A: "Gäller den årliga uppföljningen av det systematiska arbetsmiljöarbetet.",
  B: "Gäller fördelningen av arbetsuppgifter och resurser så att arbetsbelastningen inte blir ohälsosam.",
  C: "Gäller rutiner för att ta emot information om behov av arbetsanpassning, inte hur en anpassning utreds eller genomförs.",
  D: "Gäller bara när arbetsuppgiften innebär en påtaglig risk för våld eller hot om våld. Arbetsgivaren bedömer det i varje enskilt fall. Urvalet innehåller inte de övriga reglerna om ensamarbete.",
  E: "Gäller tillbud och händelser där våld eller hot om våld har förekommit.",
};

/** Satser: frågan delad vid punkt, frågetecken, semikolon och "och"/"samt" mellan satser. */
export function satser(fraga: string): string[] {
  return fraga
    .normalize("NFC")
    .replace(/\s+/gu, " ")
    .replace(/\bkap\.(?=\s*\d)/giu, "kap")
    .split(/[.?!;]+|,\s+(?=(?:hur|vad|vem|när|måste|ska|bör|kan|får|behöver|vilka|vilken)\b)|,?\s+(?:och|samt|men)\s+(?=(?:\p{L}+\s+){0,1}(?:hur|vad|vem|vilka|vilken|när|var|måste|ska|kan|får|behöver|finns|gäller|är)\b)/iu)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** Pröva signaler i samma sats. En kort följdfråga kan syfta på föregående
 * händelse, men exempelvis dokumentation av SAM tillhör inte ett tidigare hot. */
function avserHandelse(s: string): boolean {
  if (/^(?:behöver|måste|ska|bör|får) (?:vi|man|arbetsgivaren) (?:utreda|dokumentera)(?: och (?:utreda|dokumentera))? (?:det|detta|tillbudet|händelsen)(?!\p{L})/iu.test(s)) return true;
  return ![BEGREPP.arbetsmiljoarbete, BEGREPP.arligUppfoljning, BEGREPP.arbetsanpassning,
    BEGREPP.belastning, ANNAN_FRAGA, FRAMMANDE].some(m => m.test(s));
}

// En fråga om hur länge ett protokoll ska bevaras blir inte en fråga
// om uppföljning bara för att ordet förekommer i protokollets titel.
const BEVARANDE = /(?:hur länge|hur många (?:år|månader|dagar)|när) .{0,35}(?:gallr|arkiver|sparas?)/iu;
function gallerSam(s: string): boolean {
  if (BEVARANDE.test(s)) return false;
  if (!BEGREPP.uppfoljning.test(s) || ANNAT_OBJEKT.test(s)) return false;
  if (BEGREPP.arbetsmiljoarbete.test(s)) return true;
  return BEGREPP.arligUppfoljning.test(s) && !/uppföljning\p{L}*\s+av\s+/iu.test(s);
}

// Ordet belastning används också om konstruktioner, maskiner och el.
const BARFORMAGA = /(?:belastning\p{L}* (?:tål|klarar|bär)|bärförmåga|lastkapacitet|maxlast|pallställ|hyll(?:a|or)|lastpall|bjälklag|eluttag|kilogram|(?<!\p{L})(?:kg|kilo|ton|golv|vägg|tak)(?!\p{L}))/iu;
function arbetsbelastning(s: string): boolean {
  if (BARFORMAGA.test(s) && !/arbetsbelastning|arbetsmängd/iu.test(s)) return false;
  if (/(?:belastningsergonom|belastningsregister|belastningsskad|stresstest|servern|nätverket|elnät|ryggbesvär|tunga lyft|stress hemma|privatliv|privat\p{L}*\s+|belastning\p{L}* (?:på|i) (?:ax|rygg|nack|muskl|handle|knä|ben|arm)|ergonomi)/iu.test(s)
    && !/arbetsbelastning|arbetsmängd/iu.test(s)) return false;
  const arbetspress = /(?:högt tryck|trycket (?:är|blir) (?:så |för )?högt)/iu.test(s)
    && /personal|arbetsuppgift|medarbetar|bemanning|arbetet|på jobbet/iu.test(s);
  return arbetspress || BEGREPP.belastning.test(s) || (BEGREPP.kravOchResurser.test(s) && BEGREPP.krav.test(s));
}

const FRAGA_HOT = "Avser risken våld eller hot om våld mot någon som arbetar ensam?";
const FRAGA_ANPASSNING = "Gäller frågan hur ni tar emot information om behov av arbetsanpassning eller hur själva anpassningen ska genomföras?";

/** En rutin för själva beslutet är inte en rutin för att ta emot behov. */
function avserMottagning(s: string): boolean {
  if (!BEGREPP.mottagning.test(s)) return false;
  return !BEGREPP.genomforande.test(s) || /(?:ta|tar|tas) emot|mottag|utform\p{L}* (?:vår |jag |vi )?rutin/iu.test(s);
}

function gallerUppfoljning(s: string, fore: string): boolean {
  if (gallerSam(s)) return true;
  return BEGREPP.arbetsmiljoarbete.test(fore) && BEGREPP.uppfoljning.test(s)
    && /(?:upp|utvärdera|igenom|över) (?:det|detta|arbetet)(?!\p{L})|(?:det|detta) följas upp/iu.test(s)
    && !ANNAT_OBJEKT.test(s);
}

function riskUtanHandelse(s: string): boolean {
  return /(?:inget|ingenting) (?:har )?(?:hänt|inträffat)|ingen (?:incident|händelse) (?:har )?(?:skett|inträffat)/iu.test(s)
    || (/(?:risk(?:en)? för våld|våldsrisk)/iu.test(s) && !BEGREPP.handelse.test(s));
}

export function bedom(fraga: string): Bedomning[] {
  const delar = satser(fraga).filter((s) => !FRAMMANDE.test(s));
  const ut: Bedomning[] = [];
  function lagg(kod: Kod, grund: string[], fraga?: string) {
    ut.push({ kod, villkor: VILLKOR[kod], grund, fraga });
  }
  if (delar.some((s, i) => gallerUppfoljning(s, delar[i - 1] ?? ""))) lagg("A", ["uppföljning", "systematiskt arbetsmiljöarbete"]);
  const svarighet = delar.some(s => /(?:uppgifter|ärenden|arbete).{0,35}(?:svårare|svårighetsgrad|mer komplex)/iu.test(s))
    && delar.some(s => /fördel\p{L}* (?:\p{L}+ ){0,3}(?:jobb|arbet|uppgift|ärende)|krav|resurs/iu.test(s));
  if (delar.some(arbetsbelastning) || svarighet) lagg("B", ["arbetsbelastning"]);
  const anpassning = delar.filter(s => BEGREPP.arbetsanpassning.test(s));
  if (anpassning.length) {
    const mottagning = delar.some((s, i) => avserMottagning(s) && (
      BEGREPP.arbetsanpassning.test(s) || (BEGREPP.arbetsanpassning.test(delar[i - 1] ?? "")
        && /(?:information|besked|uppgift|behov|önskemål|detta|vem (?:ska|tar|kontakt))/iu.test(s) && avserHandelse(s))
    ));
    // En konkret önskad åtgärd faller utanför paragrafen. Behåll
    // ämnesöversikter som villkorade träffar, aldrig som färdiga beslut.
    const allman = anpassning.some(s => /^(?:arbetsanpassning|(?:vad gäller|vilka (?:regler|skyldigheter|krav)|vad säger)[^?.!]*arbetsanpassning(?:en)?)$/iu.test(s));
    if (mottagning || (allman && !delar.some(s => BEGREPP.genomforande.test(s)))) {
      lagg("C", ["arbetsanpassning"], mottagning ? undefined : FRAGA_ANPASSNING);
    }
  }

  const bilder = delar.map(valdsbild);
  const angivet = bilder.some(v => v.typ === "uttryckligt");
  const person = bilder.some(v => v.typ === "personriktat");
  const risk = angivet || person || bilder.some(v => v.typ === "oklart");
  const ensam = delar.some(s => BEGREPP.ensam.test(s));
  // En fråga om det krävs ett direkt uttalat hot berör själva
  // riskbedömningen. Den fastslår inte att någon redan har hotats.
  const kravPaDirektHot = delar.some((s, i) => bilder[i].typ !== "annat"
    && /(?:måste|behöv|krävs|nödvändigt)/iu.test(s)
    && /(?:direkt|uttalat) hot|hot\p{L}* (?:rakt ut|uttryckligen|direkt)(?! att)/iu.test(s));
  const annanRisk = delar.some(s => BEGREPP.annanRisk.test(s) || ANNAN_RISK.test(s));
  if ((ensam && (risk || (!annanRisk && !bilder.some(v => v.typ === "annat")))) ||
      (risk && delar.some(s => BEGREPP.pataglig.test(s)))) {
    const precisering = angivet || kravPaDirektHot ? undefined : FRAGA_HOT;
    lagg("D", ["ensamarbete", precisering ? "risk ej preciserad" : "risk för våld eller hot om våld"], precisering);
  }

  // Ett hot med uttryckligt, icke våldsrelaterat innehåll ska aldrig räcka.
  // Bedöm händelsens egen sats och närliggande frågor, inte alla verb i texten.
  const handelser = bilder.flatMap((bild, i) => {
    if (bild.typ !== "uttryckligt" && bild.typ !== "personriktat") return [];
    if (riskUtanHandelse(delar[i])) return [];
    const sammanhang = [delar[i]];
    const fore = delar[i - 1];
    if (fore && bilder[i - 1].typ === "saknas" && avserHandelse(fore)
        && /(?:vad som hän|händelsen|tillbudet|incidenten|detta)/iu.test(fore)) sammanhang.unshift(fore);
    for (let j = i + 1; j < Math.min(i + 4, delar.length); j++) {
      const sammaHot = bilder[j].typ === "oklart" && /(?<!\p{L})hotet(?!\p{L})/iu.test(delar[j]);
      if (!avserHandelse(delar[j]) || (bilder[j].typ !== "saknas" && !sammaHot)) break;
      sammanhang.push(delar[j]);
    }
    const t = sammanhang.join(". ");
    const externAnmalan = /(?:till|hos) (?:polisen|arbetsmiljöverket|försäkringskassan)|polisanmäl/iu.test(t);
    const atgard = BEGREPP.utredning.test(t) || (BEGREPP.dokumentation.test(t) &&
      (!externAnmalan || /dokument|anteckn|skriv/iu.test(t)));
    const inträffat = BEGREPP.handelse.test(t) && BEGREPP.plikt.test(t);
    return atgard || inträffat ? [bild] : [];
  });
  if (handelser.length) {
    const fraga = ut.some(b => b.kod === "D" && b.fraga) ? undefined : handelser.find(v => v.fraga)?.fraga;
    lagg("E", ["händelse", "utredning eller dokumentation"], fraga);
  }
  return ut;
}

/** När en bestämmelse saknas kan en precisering hjälpa. En tydligt avvikande
 * betydelse behöver däremot ingen följdfråga om våld. */
export function foljdfraga(fraga: string): string | undefined {
  const delar = satser(fraga).filter(s => !FRAMMANDE.test(s));
  const bilder = delar.map(valdsbild);
  const precisera = bilder.find(v => v.fraga);
  if (precisera) return precisera.fraga;
  if (bilder.some(v => v.typ === "annat") || delar.some(s => ANNAT_OBJEKT.test(s))) return;
  if (delar.some(s => BEGREPP.arbetsanpassning.test(s) && !BEGREPP.genomforande.test(s))) return FRAGA_ANPASSNING;
  if (delar.some(s => /lämna\p{L}* (?:\p{L}+ ){0,4}(?:ensam|själv)/iu.test(s))) {
    return "Gäller det en arbetsuppgift som utförs ensam, och vilken risk finns i så fall?";
  }
  if (bilder.some(v => v.typ === "uttryckligt")) {
    return "Gäller frågan ensamarbete vid risk för våld eller utredning och dokumentation av en inträffad händelse?";
  }
  if (delar.some(s => BEGREPP.dokumentation.test(s) || BEGREPP.utredning.test(s))) {
    return "Vad är det ni behöver dokumentera eller utreda?";
  }
  if (delar.some(s => BEGREPP.uppfoljning.test(s) && !BEVARANDE.test(s))) return "Vad ska följas upp?";
}

/** Förklara vad som saknas utan att påstå något om regler utanför urvalet. */
export function avgransning(s: string): string | undefined {
  if (BEGREPP.arbetsanpassning.test(s) && BEGREPP.genomforande.test(s)) return "Urvalet beskriver hur behov av arbetsanpassning tas emot. Det besvarar inte vilken anpassning som ska godkännas eller genomföras.";
  if (BEVARANDE.test(s)) return "Urvalet anger inte hur länge handlingar ska sparas.";
  if (/skyddsrond/iu.test(s)) return "Urvalet anger inte hur ofta skyddsronder ska göras.";
  if (/åldersgräns|minimiålder|hur (?:gammal|gamla)/iu.test(s)) return "Urvalet anger ingen åldersgräns för arbetsuppgiften.";
  if (BARFORMAGA.test(s) && /belastning/iu.test(s)) return "Regeln om arbetsbelastning handlar om människors arbete. Den anger ingen bärförmåga.";
}

/** Ord som bara uttrycker att man vill ha källor eller regler. De ger aldrig stöd och är inga delfrågor. */
const BEGARAN = new Set(
  ("källa källan källor källorna regel regler reglerna bestämmelse bestämmelser bestämmelserna lag lagen " +
    "föreskrift föreskrifter föreskriften afs paragraf paragrafen avsnitt avsnitten länk länka länkar citera " +
    "hänvisning hänvisa ange visa berätta förklara säger står gäller tillåtet ok okej lagligt rätt fel " +
    "jämför jämföra innebär betyder").split(" "),
);

/** Ord som hör till något av de fem villkoren. Används för att se om en sats har täckning. */
function hörTillUrvalet(sats: string): boolean {
  if (FRAMMANDE.test(sats)) return false;
  return (Object.keys(BEGREPP) as (keyof typeof BEGREPP)[]).some((k) => !["plikt", "krav"].includes(k) && BEGREPP[k].test(sats)) || valdsbild(sats).typ !== "saknas";
}

/** Åtgärder som respektive bestämmelse handlar om. En sats som syftar tillbaka ("den", "det") och bara frågar om en sådan åtgärd hör till bestämmelsen. */
const ATGARD: Record<Kod, RegExp> = {
  A: re(b("åtgärd|förbättr|dokument|följ|notera|brist|protokoll|hoppa över")),
  B: re(b("förebygg|åtgärd|minska|motverka|hantera|fördela|prioriter|anpassa|lägga på")),
  C: re(b("ta\\s+emot|tar\\s+emot|rutin|skriftlig|informera|känd|känner till|på papper|nedskriv")),
  D: re(b("bedöm|undvik|tillåt|får\\s+(?:man|vi|de|hon|han)")),
  E: re(b("utred|dokument|skriv")),
};
const ANAFOR = /(?<!\p{L})(?:den|det|dem|dessa|detta|denna)(?!\p{L})/iu;

/** En ren uppgift om arbetsstyrkans storlek är bakgrund. Begränsa detta till hela
 * påståenden så att exempelvis en egen fråga om kontoret inte försvinner. */
function angerStorlek(sats: string): boolean {
  const match = /^(?:vi (?:är|har(?: precis| just)? blivit|har|blir|blev)|nu är vi) (?:exakt |precis |snart |endast |bara )?(?:(?:en arbetsplats|ett (?:bolag|företag)) med )?(\d+|\p{L}+)(?: personer| pers| anställda| arbetstagare| medarbetare)?(?: totalt)?(?: (?:på|i) (?:firman|kontoret|bolaget|arbetsplatsen|företaget|byrån|avdelningen|enheten|lagret|verkstan|verkstaden|butiken))?$/iu.exec(sats.replace(/\s+/gu, " "));
  return !!match && (/^\d+$/.test(match[1]) || RAKNEORD.has(match[1].toLowerCase()));
}

// En redan utförd åtgärd eller en beskrivning av arbetstrycket är
// bakgrund till nästa fråga. Ett separat önskemål får aldrig försvinna.
const FRAGEORD = /(?<!\p{L})(?:hur|vad|vem|varför|vilk\p{L}*|när|måste|ska|får|krävs|bör|kan|behöver|räcker|begär|vill veta|förklara|visa)(?!\p{L})/iu;
function bakgrund(s: string, koder: Kod[]): boolean {
  if (FRAGEORD.test(s.replace(/^vi får in /iu, ""))) return false;
  if (koder.includes("B") && /(?:svårare|svårighetsgrad|mer komplex)/iu.test(s)) return true;
  if (koder.includes("A") && /(?:gör|genomför|gjorde|har gjort) (?:vi )?skyddsrond/iu.test(s)) return true;
  return koder.includes("B")
    && /bemanning|personalstyrka|resurser|(?:än|sällan|knappt) .{0,35}hinner|hinner (?:knappt|inte|sällan) mellan|hinner .{0,30}(?:varva ne[rd]|återhämta|i kapp)/iu.test(s);
}

/**
 * Delfrågor som inget av villkoren täcker: satser med eget sakinnehåll där inget ord hör till
 * urvalet ("när måste vi anmäla det till Arbetsmiljöverket"). Allmänna ord, frågeord och
 * önskemål om källor räknas inte. En sats som syftar tillbaka och bara frågar om en åtgärd som
 * den matchade bestämmelsen handlar om räknas som täckt.
 */
export function obesvaradeDelar(fraga: string, koder: Kod[] = []): string[] {
  const delar = satser(fraga);
  return delar.filter((s, i) => {
    if (angerStorlek(s) || /^(ange|länka|visa|citera) (?:till )?(?:båda )?(?:avsnitt|källa|källor|original|paragraf)\p{L}*$/iu.test(s)) return false;
    if (i < delar.length - 1 && bakgrund(s, koder)) return false;
    if (saknarStod(s, koder)) return true;
    if (koder.includes("B") && /(?:bemanning|personalstyrka|resurser|prioriter|fördel\p{L}* (?:jobb|arbet|uppgift|ärende))/iu.test(s) && !/hur många|måste|krävs/iu.test(s)) return false;
    if (koder.includes("A") && /brist\p{L}* (?:i|till) (?:protokoll|anteckning)/iu.test(s)) return false;
    if (arbetsbelastning(s) || hörTillUrvalet(s)) return false;
    if (BEGREPP.plikt.test(s) && /^(?:vad (?:ska|måste|behöver) (?:ledningen|chefen|arbetsgivaren) göra)(?: nu)?$/iu.test(s)) return false;
    if (!FRAMMANDE.test(s) && ANAFOR.test(s) && koder.some((k) => ATGARD[k].test(s))) return false;
    const sak = ordlista(s).filter((o) => ordklass(o) === "amne" && !BEGARAN.has(o) && !/^\d/.test(o));
    return sak.length > 0;
  });
}

/** Även ett exakt uppslag kan vara åtföljt av en fråga som källan inte besvarar. */
export function saknarStod(s: string, koder: Kod[]): boolean {
  if (FRAMMANDE.test(s) || UTANFOR.test(s) || ANNAT_OBJEKT.test(s) || (BARFORMAGA.test(s) && /belastning/iu.test(s))) return true;
  if (koder.includes("C") && BEGREPP.genomforande.test(s) && !/utform\p{L}* (?:vår |jag |vi )?rutin/iu.test(s) &&
      !koder.includes("E")) return true;
  if (BEGREPP.arbetsanpassning.test(s) && !koder.includes("C")) return true;
  if (gallerSam(s) && !koder.includes("A")) return true;
  if (arbetsbelastning(s) && !koder.includes("B")) return true;
  const typ = valdsbild(s).typ;
  if (typ === "annat" || (typ !== "saknas" && !koder.includes("D") && !koder.includes("E"))) return true;
  if (koder.includes("E") && !koder.includes("D") && BEGREPP.ensam.test(s)) return true;
  if (koder.includes("D") && !koder.includes("E") && (BEGREPP.utredning.test(s) || BEGREPP.dokumentation.test(s))
      && !gallerSam(s) && !avserMottagning(s)) return true;
  return false;
}

export function visaKod(k: Kod): string {
  const x = BESTAMMELSE[k];
  return `${x.afs}${x.kap ? ` ${x.kap} kap.` : ""} ${x.paragraf} §`;
}

