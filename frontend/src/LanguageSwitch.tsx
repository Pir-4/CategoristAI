import { SegmentedControl } from "@mantine/core";
import { useLanguage } from "./i18n";
import { LANGUAGES, type Language } from "./i18n/language";

const OPTIONS = (Object.keys(LANGUAGES) as Language[]).map((value) => ({
  value,
  label: LANGUAGES[value].name,
}));

export function LanguageSwitch() {
  const { language, setLanguage, messages } = useLanguage();
  return (
    <SegmentedControl
      aria-label={messages.language}
      size="xs"
      data={OPTIONS}
      value={language}
      onChange={setLanguage}
    />
  );
}
