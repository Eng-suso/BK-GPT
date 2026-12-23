import { useTranslation } from "react-i18next";

export function useLang(): "it" | "en" {
  return useTranslation("process").i18n.language?.startsWith("it") ? "it" : "en";
}
