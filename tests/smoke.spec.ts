import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { once } from "node:events";
test.use({ launchOptions: { executablePath: process.env.CHROMIUM } });
test("offline first run, series, undo, backup, accessibility", async ({
  page,
}) => {
  const d = mkdtempSync(join(tmpdir(), "cineus-"));
  const child = spawn("python", ["run.py", "--sidecar"], {
    env: { ...process.env, CINEUS_HOME: d },
  });
  child.stderr.pipe(process.stderr);
  try {
    const [chunk] = await once(child.stdout, "data");
    await page.goto(chunk.toString().trim());
    const click = async (name: string) =>
      page.getByRole("button", { name, exact: true }).first().click();
    await click("Начать");
    await click("Добавить");
    await click("Вручную");
    await page.locator(".field input").first().fill("Орбита");
    await page.locator(".field select").selectOption("tv");
    await click("Добавить сезон · 0");
    await click("Сохранить");
    await click("Следующая серия · 1.1");
    await expect(page.getByText("Следующая серия · 1.2")).toBeVisible();
    await click("Отменить");
    await expect(page.getByText("Следующая серия · 1.1")).toBeVisible();
    const audit = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    expect(audit.violations.map((v) => v.id)).toEqual([]);
    await click("Настройки");
    const wait = page.waitForEvent("download");
    await click("ZIP ↓");
    const save = await wait;
    const archive = join(d, "test.zip");
    await save.saveAs(archive);
    await page.locator("input[type=file]").setInputFiles(archive);
    await expect(page.getByText(/Конфликты \(1\)/)).toBeVisible();
    await page.getByLabel("Заменить библиотеку").check();
    await click("Предпросмотр");
    await click("Применить");
    await expect(page.locator("p[role=status]")).toHaveText("Готово");
  } finally {
    child.stdin.end();
    if (child.exitCode === null) await once(child, "close");
    rmSync(d, { recursive: true, force: true });
  }
});
