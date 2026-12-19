/**
 * Språkstöd för 5 kap. 7 och 8 §§ i det avgränsade urvalet.
 * Sakfrågan avgör om en källa är relevant. En personriktad men ospecificerad
 * händelse kan bara ge villkorad information, aldrig fullt stöd.
 */
type Typ = "uttryckligt" | "personriktat" | "oklart" | "spark" | "annat" | "saknas";
export type Valdsbild = { typ: Typ; fraga?: string };

const HOT = /(?<!\p{L})hot(?:a|ar|as|at|ats|ad|ade|ades|ande|et|en|full\p{L}*|bild\p{L}*|else\p{L}*)?(?!\p{L})/giu;
const VALD = /våld|dödshot|mordhot|slagsmål|(?:med|om|fått|fick) stryk|misshand|överfall(?!slarm)|överföll|(?<!\p{L})(?:rån(?:et|ad|ade|ats|ades|försök|risk)?(?!\p{L})|knuff|örfil|stryptag|strypa|döda|slagen|slagna|slogs|slagits|slåss|slag mot|spottade på|bet en|biten av|angripen|angripna|knivhugg)/iu;

// "Slå en signal" och "kasta en blick" är inte fysiska angrepp.
// Tolka verb med flera betydelser bara med en person som mål.
const PERSON = /(?:någon|varandra|mig|dig|oss|dem|honom|henne|hen)(?!\p{L})|(?:(?:en|ett|av|min|vår|våra|sin|sitt|den|annan|ny|egen)\s+){0,4}\p{L}*(?:personal|kolleg|medarbetar|chef|lärar|receptionist|kassör|chaufför|anställd|arbetstagare|vakt|elev|förare|sköterska|läkare|säljare|handläggare|person(?:en)?(?!\p{L}))/u.source;
const MOT_PERSONEN = new RegExp(
  /(?<!\p{L})(?:slå|slår|slog|slagit|slet tag i|ryckte tag i|grep tag i|angrep|attackerade|(?:kastade|slängde) (?!en blick)(?:\p{L}+ ){1,4}mot)(?: till)?\s+/u.source +
    "(?:" + PERSON + ")", "iu",
);
const SKADA_PERSON = new RegExp(
  /(?:hota\p{L}*|hot om)(?:\s+\p{L}+){0,4}\s+(?:skada|göra illa)\s+/u.source + "(?:" + PERSON + ")", "iu",
);
const SPARK = /(?<!\p{L})spark(?:a|ar|at|ats|ad|ade|ades|as|en|arna)?(?!\p{L})/iu;
const FYSISK_SPARK = /(?:spark\p{L}*\s+mot\s+(?!gång|jobbet)|(?:i|mot|på)\s+(?:huvud|mage|rygg|ben|bröst|ansikt|knä|smalben)|spark\p{L}*\s+(?:av\s+)?(?:en\s+)?(?:brukare|elev|patient|kund|boende|besökare)|(?:brukare|elev|patient|kund|boende|besökare)\p{L}*\s+spark)/iu;
const AVSKED = /(?:fick|får|fått|ge|gav|ger)\s+(?:\p{L}+\s+){0,3}sparken|(?:från|på grund av|pga)\s+(?:\p{L}+\s+){0,2}(?:jobb|tjänst|arbet|företag|frånvaro|misskötsel)|sparka\s+(?:någon|folk|personal|en anställd|en medarbetare)|(?:chef|arbetsgivare)\p{L}*\s+spark/iu;
// Ta bort bara den nekade händelsen. Behåll exempelvis ett uttalat
// våldshot i "inget våld men en kund hotade att slå oss".
const HANDLING = /(?:fysiskt\s+)?våld|hot\p{L}*(?:\s+(?:om|med)\s+(?:fysiskt\s+)?våld)?|slag(?:en|na)|misshandlad\p{L}*|knuffad\p{L}*/u.source;
const NEKAT_FORE = new RegExp(
  /(?<!\p{L})(?:varken|utan|inget|ingen|inga|inte|ej|aldrig)\s+/u.source +
  /(?:(?:fråga om|något|några|förekommit|blivit|utsatts? för|risk för|någon|varit|har|blev)\s+){0,4}/u.source +
  "(?:" + HANDLING + ")(?: (?:eller|och) (?:" + HANDLING + "))?", "giu",
);
const NEKAT_EFTER = new RegExp(
  "(?:" + HANDLING + ")(?: (?:eller|och) (?:" + HANDLING + "))?" +
  /\s+(?:(?:har |hade )?(?:inte|aldrig) (?:förekommit|skett|inträffat)|förekom (?:inte|aldrig))/u.source, "giu",
);
// Ett uttryckligt innehåll utan våld är inte en ospecificerad våldsrisk.
// Till exempel "hotade oss med ...", "hotar att ..." och "hot om ...".
const INNEHALL = /^\s+(?:\p{L}+\s+){0,3}(?<!för )(?:att|om|med|av)\s+(?!en\s+(?:kund|patient|brukare|besökare)\b|våld)(?!\s*$)/iu;
const MOT_PERSON = /(?:hot(?:ad|ats|ades|as)(?!\p{L})|hot(?:ar|ade|at|a)?\s+(?:mot\s+)?(?:oss|henne|honom|hen|mig|dem|personalen|(?:en|ett|vår|våra|min|sin)\s+\p{L}+)|hotbild|hotfull|hotelse|tillbud med hot)/iu;
const ANNAT_MAL = /(?:cyber|it-|data)attack|hot(?:et|en)?\s+mot\s+(?:\p{L}+\s+){0,2}(?:servrar|servern|system|verksamhet|ekonomi|budget|jobben|arbetsplatsens framtid)|(?:fack\p{L}*|juridisk\p{L}*|ekonomisk\p{L}*)\s+hot/iu;

export function valdsbild(text: string): Valdsbild {
  const normal = text.normalize("NFC");
  const t = normal.replace(NEKAT_EFTER, " ").replace(NEKAT_FORE, " ");
  if (VALD.test(t) || MOT_PERSONEN.test(t) || SKADA_PERSON.test(t)) return { typ: "uttryckligt" };
  if (SPARK.test(t)) {
    if (FYSISK_SPARK.test(t)) return { typ: "uttryckligt" };
    if (AVSKED.test(t)) return { typ: "annat" };
    return { typ: "spark", fraga: "Syftar du på en fysisk spark eller på att någon har förlorat jobbet?" };
  }
  let typ: Typ = t !== normal ? "annat" : "saknas";
  for (const m of t.matchAll(HOT)) {
    const efter = t.slice(m.index + m[0].length);
    if (INNEHALL.test(efter) || ANNAT_MAL.test(t)) {
      if (typ === "saknas") typ = "annat";
      continue;
    }
    if (MOT_PERSON.test(t)) return { typ: "personriktat", fraga: "Gällde hotet våld mot en person?" };
    typ = "oklart";
  }
  return typ === "oklart" ? { typ, fraga: "Gäller frågan hot om fysiskt våld eller något annat slags hot?" } : { typ };
}
