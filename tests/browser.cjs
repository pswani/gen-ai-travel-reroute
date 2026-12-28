const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH,
    headless: true,
  });
  try {
    for (const width of [1360, 390]) {
      const page = await browser.newPage({
        viewport: { width, height: 980 },
        deviceScaleFactor: 1,
      });
      page.setDefaultTimeout(35000);
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      page.on("response", (r) => {
        if (r.status() >= 400) errors.push(r.status() + r.url());
      });
      const click = async (name) =>
        page.getByRole("button", { name, exact: true }).click();
      const wait = async (s) =>
        page.getByText(s, { exact: false }).first().waitFor();
      async function shot(tag) {
        await page.waitForTimeout(150);
        assert.equal(
          await page.evaluate(
            () => document.documentElement.scrollWidth > innerWidth,
          ),
          false,
          tag + " overflow",
        );
        if (process.env.SHOTS)
          await page.screenshot({
            path: process.env.SHOTS + "/" + tag + width + ".png",
            fullPage: true,
          });
      }
      await page.goto(process.env.BASE_URL || "http://127.0.0.1:8765/");
      await page.locator("#cap").fill("123");
      await click("Reset demo");
      await page.waitForFunction(
        () => document.querySelector("#cap")?.value === "600",
      );
      const demo = await page.evaluate(
        async () => (await (await fetch("/demo")).json()).day,
      );
      const next = new Date(demo + "T00:00Z");
      next.setUTCDate(next.getUTCDate() + 1);
      assert.equal(
        await page.locator("#due").inputValue(),
        next.toISOString().slice(0, 10) + "T09:00",
      );
      await shot("home");
      if (width === 390) await page.selectOption("#method", "adaptive");
      await click("Find alternatives →");
      await wait("Nonstop flight");
      const checks = page.locator(".checks");
      const train = checks
        .locator(".exclusion")
        .filter({ hasText: "Bundle C" });
      await train.waitFor({ state: "visible" });
      assert.deepEqual(
        await train.locator(".calculation b").allTextContents(),
        ["8:40 AM CT", "45 min", "9:25 AM CT"],
      );
      assert.match(await train.innerText(), /9:00 AM CT/);
      assert.match(await train.innerText(), /25 min late/);
      assert.match(await checks.innerText(), /\$40.00 over budget/);
      await checks.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await shot("checks");
      if (process.env.SHOTS && width === 1360)
        await checks.screenshot({ path: process.env.SHOTS + "/slide3.png" });

      await page
        .getByRole("button", { name: "Review & approve →" })
        .first()
        .click();
      await click("Approve simulated reservation for $420");
      await wait("Approval required again");
      await shot("changed");
      await click("My trips");
      await page
        .getByRole("button", { name: "Open", exact: true })
        .first()
        .click();
      await wait("Approval required again");
      await page
        .getByRole("button", { name: "Review & approve →" })
        .first()
        .click();
      await click("Approve simulated reservation for $515");
      await wait("Verified by ledger lookup");
      await shot("done");
      await click("Evaluation");
      await wait("Inspect a trial");
      await shot("lab");
      await click("Recovery");
      await page.selectOption("#method", "adaptive");
      await page.selectOption("#scenario", "19");
      await click("Find alternatives →");
      await click("Edit requirements");
      await click("Search again");
      await wait("Nonstop flight");
      await click("Compare connecting routes");
      await wait("Rail + connecting flight");
      await click("Decline and close trip");
      await wait("Trip closed");
      assert.deepEqual(errors, []);
      console.log("Browser flow passed", width);
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
