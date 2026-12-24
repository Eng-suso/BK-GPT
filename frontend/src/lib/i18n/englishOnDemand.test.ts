import { afterEach, describe, expect, it, vi } from "vitest";

describe("inglese a richiesta", () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.resetModules();
  });

  it("chi lavora in italiano non scarica l'inglese, finche' non lo sceglie", async () => {
    vi.resetModules();
    const { i18n, translationsReady } = await import("@/lib/i18n");
    await translationsReady;
    expect(i18n.hasResourceBundle("en", "common")).toBe(false);

    await i18n.changeLanguage("en");
    for (const namespace of ["common", "projects", "clients", "chat"]) {
      expect(i18n.hasResourceBundle("en", namespace)).toBe(true);
    }
  });

  it("chi ha scelto l'inglese ha le parole inglesi prima del primo disegno", async () => {
    window.localStorage.setItem("delir-language", "en");
    vi.resetModules();
    const { i18n, translationsReady } = await import("@/lib/i18n");
    await translationsReady;
    const { default: english } = await import("@/locales/en/projects.json");
    expect(i18n.t("architecture.macro.create", { ns: "projects" })).toBe(english.architecture.macro.create);
  });
});
