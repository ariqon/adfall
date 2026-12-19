export type AvPost = {
  typ: "krav" | "allmant_rad" | "bilaga" | "overgang" | "vagledning" | "dokument";
  titel: string;
  rubrik: string;
  text: string;
  url: string;
  afs?: string;
  kap?: number | null;
  paragraf?: string;
};

export type AvSvar = {
  status: "traff" | "underlag_saknas" | "kalla_blockerad";
  traffar: AvPost[];
  hamtad: string;
  tackning: "full" | "delvis" | "ingen";
  ansvar: string;
  fortydligande?: string;
  villkor?: { bestammelse: string; text: string }[];
};
