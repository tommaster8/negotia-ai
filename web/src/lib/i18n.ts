/**
 * Interface language. Hebrew is the source text in the code; `tr` returns it as is, or its
 * English version from `en.ts`. Only the interface is translated: the agent always writes to
 * suppliers in English, and the server is unchanged. Hebrew notes and errors that come from the
 * server are translated here too, on display.
 *
 * A key can end with "@context" when one Hebrew word needs two English ones ("סגור@action").
 */
import { EN, SERVER_PATTERNS } from "./en";

export type Lang = "he" | "en";
export const LANG_KEY = "negotia:lang";

const HEBREW = /[\u0590-\u05FF]/;
const CONTEXT = /@[a-z]+$/;
const listeners = new Set<() => void>();
let current: Lang = "he";

export const getLang = () => current;
export const getDir = () => (current === "he" ? "rtl" : "ltr");
/** The side panels open from, opposite the navigation. */
export const panelSide = () => (current === "he" ? "left" : "right");
export const locale = () => (current === "he" ? "he-IL" : "en-GB");

export function readLang(): Lang {
  try {
    return localStorage.getItem(LANG_KEY) === "en" ? "en" : "he";
  } catch {
    return "he";
  }
}

/** Called by LanguageProvider before its children render. */
export function applyLang(lang: Lang) {
  current = lang;
}

export function setLang(lang: Lang) {
  try {
    localStorage.setItem(LANG_KEY, lang);
  } catch {
    /* private mode: the choice lasts until reload */
  }
  listeners.forEach((l) => l());
}

export function subscribeLang(onChange: () => void) {
  listeners.add(onChange);
  window.addEventListener("storage", onChange);
  return () => {
    listeners.delete(onChange);
    window.removeEventListener("storage", onChange);
  };
}

function english(text: string): string {
  const known = EN[text];
  if (known !== undefined) return known;
  if (!HEBREW.test(text)) return text;
  for (const [pattern, build] of SERVER_PATTERNS) {
    const m = pattern.exec(text);
    if (m) return build(...m.slice(1).map((g) => english(g ?? "")));
  }
  // Several server notes joined together
  if (text.includes("; ")) return text.split("; ").map(english).join("; ");
  return text;
}

export function tr(text: string, vars?: Record<string, unknown>): string;
export function tr(text: string | null | undefined, vars?: Record<string, unknown>): string | null | undefined;
export function tr(text: string | null | undefined, vars?: Record<string, unknown>) {
  if (!text) return text;
  const out = current === "en" ? english(text) : text.replace(CONTEXT, "");
  return vars ? out.replace(/\{(\w+)\}/g, (all, k) => (k in vars ? String(vars[k]) : all)) : out;
}

/** Label tables defined once per module: every string read from them is in the current language. */
export function localized<T extends object>(table: T): T {
  return new Proxy(table, {
    get(target, key, receiver) {
      const v = Reflect.get(target, key, receiver);
      if (typeof v === "string") return HEBREW.test(v) ? tr(v) : v;
      return v && typeof v === "object" ? localized(v) : v;
    },
  });
}
