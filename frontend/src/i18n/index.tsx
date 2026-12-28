// The language the app speaks: chosen on this device, or else the browser's.

import { useLocalStorage } from "@mantine/hooks";
import { createContext, type ReactNode, useContext, useEffect } from "react";
import type { FieldError } from "../api";
import { en, type Messages } from "./en";
import { errorText } from "./errorText";
import { detectLanguage, isLanguage, LANGUAGES, type Language } from "./language";

const LanguageContext = createContext<{
  language: Language;
  setLanguage: (language: Language) => void;
  messages: Messages;
}>({ language: "en", setLanguage: () => {}, messages: en });

export function LanguageProvider({ children }: { children: ReactNode }) {
  const detected = detectLanguage(navigator.languages);
  // On the device, not on the User: Log in needs it before anyone signed in.
  const [language, setLanguage] = useLocalStorage<Language>({
    key: "language",
    defaultValue: detected,
    // Read at once, or the page would flash in the browser's language first.
    getInitialValueInEffect: false,
    serialize: (value) => value,
    deserialize: (value) => (isLanguage(value) ? value : detected),
  });

  // For screen readers, hyphenation and the browser's offer to translate.
  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  return (
    <LanguageContext value={{ language, setLanguage, messages: LANGUAGES[language].messages }}>
      {children}
    </LanguageContext>
  );
}

export function useLanguage() {
  return useContext(LanguageContext);
}

/** The texts of the current language. */
export function useMessages(): Messages {
  return useLanguage().messages;
}

/**
 * A text kept in state, such as a form's error: an element, so it follows the
 * language when that changes. A string would stay in the one it was made in.
 */
export function Message({ of }: { of: (messages: Messages) => string }) {
  return of(useMessages());
}

/** The same for a failure. */
export function ErrorText({ of }: { of: Error | FieldError }) {
  return errorText(of, useMessages());
}
