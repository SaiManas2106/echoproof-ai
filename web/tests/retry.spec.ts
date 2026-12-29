import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import replay from "../src/samples/replay.json" with { type: "json" };

const chromium = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
if (chromium) test.use({ launchOptions: { executablePath: chromium } });

// Use the checked-in pages with no network, server, or model dependencies.
async function open(page: Page, path: string, live = false) {
  const origin = "http://127.0.0.1:8037";
  const posts: string[] = [];
  await page.route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) return route.abort();
    if (url.pathname === "/api/health")
      return route.fulfill({ json: { live: true, trace: "local" } });
    if (request.method() !== "POST")
      return route.fulfill({ path: join("dist", url.pathname) });
    if (live && url.pathname === "/api/run") {
      const { case_id, policy } = request.postDataJSON();
      const run = replay.runs.find(
        (r) => r.case_id === case_id && r.policy === policy,
      );
      return route.fulfill({ json: run });
    }
    posts.push(url.pathname);
    const hint = ["3", "5"][posts.length - 1];
    return route.fulfill({
      status: posts.length === 1 ? 409 : 503,
      headers: hint ? { "Retry-After": hint } : {},
      json: { detail: "No result" },
    });
  });
  await page.clock.install({ time: new Date(2026, 0, 1) });
  await page.goto(origin + "/" + path);
  await page.clock.pauseAt(new Date(2026, 0, 1, 0, 1));
  return posts;
}

for (const [path, selector] of [
  ["index.html", "#live"],
  ["measure.html", "#submit"],
  ["sources.html", "#run"],
  ["decision.html", "#run"],
  ["check/index.html", "#review"],
  ["lab.html", ".live-btn"],
]) {
  test(path + " backs off without replaying the POST", async ({ page }) => {
    const posts = await open(page, path);
    const button = page.locator(selector);
    const timer = page.getByRole("timer");
    await button.click();
    await expect(
      page
        .getByRole("status")
        .filter({ hasText: "Another local review is in progress." }),
    ).toBeVisible();
    await expect(button).toBeDisabled();
    await expect(timer).toHaveText("Try again in 3 seconds.");
    await page.clock.fastForward(2000);
    await expect(timer).toHaveText("Try again in 1 second.");
    await page.clock.fastForward(1000);
    await expect(button).toBeEnabled();
    expect(posts).toHaveLength(1);

    await button.click();
    await expect(
      page.getByRole("status").filter({ hasText: /still cleaning up/ }),
    ).toBeVisible();
    await expect(button).toBeDisabled();
    await expect(timer).toHaveText("Try again in 5 seconds.");
    await page.clock.fastForward(5000);
    await expect(button).toBeEnabled();
    expect(posts).toHaveLength(2);
    await button.click();
    await expect(
      page.getByText(/unavailable|Check that the local API/).first(),
    ).toBeVisible();
    await expect(timer).toHaveCount(0);
    await expect(button).toBeEnabled();
    expect(posts).toHaveLength(3);
  });
}

test("a delayed conflict cannot change a newly selected claim", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const posts = await open(page, "index.html");
  let release!: () => void;
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/api/investigate", async (route) => {
    await held;
    await route.fallback();
  });
  const button = page.locator("#live");
  const pending = page.waitForRequest("**/api/investigate");
  await button.click();
  await pending;
  await page.locator('[data-claim="1"]').click();
  release();
  await expect(button).toBeEnabled();
  await expect(page.getByRole("timer")).toHaveCount(0);
  expect(posts).toEqual(["/api/investigate"]);
  await button.click();
  await expect(page.getByRole("timer")).toHaveText("Try again in 5 seconds.");
  await expect(page.getByRole("timer")).toBeVisible();
});

test("the packet form guards keyboard submission and shares its delay with Run live", async ({
  page,
}) => {
  const posts = await open(page, "lab.html");
  await page.getByRole("button", { name: "Import packet" }).click();
  await page.getByRole("button", { name: "Use example" }).click();
  const submit = page.getByRole("button", { name: "Investigate locally" });
  await submit.click();
  await expect(page.getByRole("dialog").getByRole("timer")).toHaveText(
    "Try again in 3 seconds.",
  );
  await expect(submit).toBeDisabled();
  await page.locator("#packet-json").press("Control+Enter");
  await page.getByRole("button", { name: "Close dialog" }).click();
  await expect(page.locator(".live-btn")).toBeDisabled();
  await page.clock.fastForward(3000);
  await expect(page.locator(".live-btn")).toBeEnabled();
  expect(posts).toEqual(["/api/investigate"]);
});

test("comparison and wording checks share one delay", async ({ page }) => {
  const posts = await open(page, "lab.html", true);
  await page.locator(".live-btn").click();
  const compare = page.getByRole("button", { name: "Compare measurements" });
  const wording = page.getByRole("button", { name: "Check source wording" });
  await compare.click();
  await expect(wording).toBeDisabled();
  await page.clock.fastForward(3000);
  await wording.click();
  await expect(compare).toBeDisabled();
  await page.clock.fastForward(5000);
  await expect(compare).toBeEnabled();
  expect(posts).toEqual(["/api/compare", "/api/review"]);
});
