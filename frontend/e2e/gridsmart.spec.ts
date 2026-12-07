import { expect, test, type Page } from "@playwright/test";

async function formatMwInPage(page: Page, valueKw: number): Promise<string> {
  return page.evaluate(
    (v) =>
      `${(v / 1000).toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })} MW`,
    valueKw
  );
}

test.describe("GridSmart Real-Backend Browser E2E", () => {
  test("executes complete end-to-end user journey across all 4 tabs with real FastAPI & HiGHS", async ({
    page,
    isMobile,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    const unexpectedHttpErrors: string[] = [];

    page.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrors.push(msg.text());
      }
    });
    page.on("pageerror", (err) => {
      pageErrors.push(err.message);
    });
    page.on("response", (res) => {
      if (res.status() >= 400) {
        unexpectedHttpErrors.push(`${res.status()} ${res.url()}`);
      }
    });

    const clickNavTab = async (fullName: RegExp) => {
      if (isMobile) {
        await page.getByRole("button", { name: /Toggle navigation sidebar/i }).click();
      }
      const target = page.locator("aside nav").getByRole("button", { name: fullName });
      await target.click();
      if (!isMobile) {
        await expect(target).toHaveAttribute("aria-current", "page");
      }
    };

    const assertNoHorizontalOverflow = async () => {
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth
      );
      expect(overflow).toBeLessThanOrEqual(2);
    };

    // 1. Default Landing Page: Demand Forecasting
    const fcAutoPromise = page.waitForResponse(
      (res) =>
        res.url().endsWith("/api/v1/forecasts") &&
        res.request().method() === "POST" &&
        (res.status() === 200 || res.status() === 201)
    );
    await page.goto("/");
    const fcRes = await fcAutoPromise;
    const fcJson = (await fcRes.json()) as {
      run_id: string;
      summary_peak_kw: number;
      predictions: Array<{ predicted_kw: number }>;
    };
    expect(fcJson.predictions).toHaveLength(24);
    await expect(
      page.getByRole("heading", { name: /Electricity Demand Forecasting/i })
    ).toBeVisible();

    const expectedFcPeak = await formatMwInPage(page, fcJson.summary_peak_kw);
    await expect(page.getByText(expectedFcPeak).first()).toBeVisible();
    await assertNoHorizontalOverflow();

    // Verify Recharts SVG rendered non-zero dimensions
    await expect(page.locator("svg.recharts-surface").first()).toBeVisible();
    const chartBox = await page.locator("svg.recharts-surface").first().boundingBox();
    expect(chartBox?.width ?? 0).toBeGreaterThan(200);
    expect(chartBox?.height ?? 0).toBeGreaterThan(100);

    // Keyboard accessibility skip-link check
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: /Skip to main content/i })).toBeFocused();

    // 2. Model Performance tab: verify split, test predictions, training curve & 5-model table
    const testPredPromise = page.waitForResponse(
      (res) => res.url().includes("/api/v1/metrics/test-predictions") && res.status() === 200
    );
    await clickNavTab(/Model Performance/i);
    await testPredPromise;
    await expect(
      page.getByRole("heading", { name: /Model Performance & Validation/i })
    ).toBeVisible();
    await expect(page.getByText(/400 boosting rounds/i)).toBeVisible();
    await expect(page.getByText(/0\.9827/).first()).toBeVisible();
    await assertNoHorizontalOverflow();

    // 3. Peak Optimization tab: verify 4 simplified sections, animated simulation & 24h playback
    await clickNavTab(/Peak Optimization/i);
    await expect(page.getByRole("heading", { name: /Peak Load Optimization/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /Medium/i })).toHaveAttribute(
      "aria-pressed",
      "true"
    );

    const optPromise = page.waitForResponse(
      (res) =>
        res.url().endsWith("/api/v1/optimization-runs") &&
        res.request().method() === "POST" &&
        (res.status() === 200 || res.status() === 201)
    );
    await page.getByRole("button", { name: /Optimize Peak Demand/i }).click();
    const optRes = await optPromise;
    const optJson = (await optRes.json()) as {
      status: string;
      is_valid_schedule: boolean;
      peak_reduction_pct: number;
    };
    expect(optJson.status).toBe("optimal");
    expect(optJson.is_valid_schedule).toBe(true);
    expect(optJson.peak_reduction_pct).toBeGreaterThan(3);

    await expect(page.getByRole("heading", { name: /2\. Optimization Results/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /Watch How Optimization Works/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /Simulate a Complete Day/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /3\. Before vs After Demand Graph/i })).toBeVisible();
    await expect(
      page.getByRole("heading", { name: /4\. Optimized Device Recommendations/i })
    ).toBeVisible();
    await expect(page.getByText("0 Violations")).toBeVisible();
    await expect(page.getByText(`${optJson.peak_reduction_pct.toFixed(2)}%`).first()).toBeVisible();

    await page.getByRole("button", { name: /Step Forward/i }).click();
    await page.getByRole("button", { name: /2x/i }).click();
    await page.getByRole("button", { name: /Restart/i }).click();

    await page.getByText(/View Detailed Device Schedule/i).click();
    await expect(page.getByRole("button", { name: /Download Schedule CSV/i })).toBeVisible();
    await assertNoHorizontalOverflow();

    // 4. Results & Reports tab
    await clickNavTab(/Results & Reports/i);
    await expect(
      page.getByRole("heading", { name: /Results & Project Evaluation/i })
    ).toBeVisible();
    await expect(page.getByText(/xgb_lr05_d4_n400_sub85_l1/i).first()).toBeVisible();
    await assertNoHorizontalOverflow();

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
    expect(unexpectedHttpErrors).toEqual([]);
  });
});
