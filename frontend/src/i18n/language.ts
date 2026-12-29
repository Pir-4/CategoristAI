import { en, type Messages } from "./en";
import { ru } from "./ru";

export type Language = "en" | "ru";

/**
 * Each language under its own name, so it can be found by whoever reads only
 * that one. `locale` is how it writes dates and money.
 */
export const LANGUAGES: Record<Language, { name: string; locale: string; messages: Messages }> = {
  en: { name: "English", locale: "en-GB", messages: en },
  ru: { name: "Русский", locale: "ru-RU", messages: ru },
};

export function isLanguage(value: unknown): value is Language {
  return typeof value === "string" && Object.hasOwn(LANGUAGES, value);
}

/** The first of the browser's languages (`ru-RU`, `en`) the app speaks, or English. */
export function detectLanguage(preferred: readonly string[]): Language {
  for (const tag of preferred) {
    const language = tag.toLowerCase().split("-")[0];
    if (isLanguage(language)) {
      return language;
    }
  }
  return "en";
}
