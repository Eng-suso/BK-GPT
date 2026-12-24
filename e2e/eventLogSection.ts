import { expect, type Page } from "@playwright/test";

/** Apre una sezione del registro: nelle viste strette sono in un menu, nelle altre un elenco di pulsanti. */
export async function chooseLogSection(page: Page, name: string) {
  const dock = page.locator(".sim-studio-dock");
  const section = dock.getByRole("combobox", { name: "Sezione del registro", exact: true });
  const button = dock.getByRole("navigation", { name: "Sezioni dell’event log" }).getByRole("button", { name, exact: true });
  await expect(section.or(button).filter({ visible: true })).toBeVisible();
  if (await section.isVisible()) await section.selectOption({ label: name });
  else await button.click();
}
