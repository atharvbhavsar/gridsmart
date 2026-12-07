import { expect, test, type Page } from "@playwright/test";

test.describe("GridSmart Real-Backend Browser E2E", () => {
  test("executes complete Final 200-Flat GreenView Residency 5-page workflow (Zero Cost UI)", async ({
    page,
    isMobile,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    const unexpectedHttpErrors: string[] = [];

    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("response", (res) => {
      if (res.status() >= 400) unexpectedHttpErrors.push(`${res.status()} ${res.url()}`);
    });

    const clickNavTab = async (fullName: RegExp) => {
      if (isMobile) {
        await page.getByRole("button", { name: /Toggle navigation sidebar/i }).click();
      }
      await page.locator("aside nav").getByRole("button", { name: fullName }).click();
    };

    const assertNoCostText = async () => {
      const bodyText = await page.locator("main").innerText();
      expect(bodyText).not.toMatch(/\b(INR|Rupees|Rs\.|Bill|Tariff)\b/i);
    };

    // 1. Login Page -> Branded Loader -> Building Overview (default 20 floors x 10 flats)
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Sign in to GridSmart/i })).toBeVisible();
    await page.getByRole("button", { name: /Sign In/i }).click();
    await expect(
      page.getByRole("heading", { name: /GreenView Residency — Building Overview/i })
    ).toBeVisible({ timeout: 20000 });
    await expect(page.getByTestId("flat-cell-2010")).toBeVisible();
    await expect(page.getByTestId("flat-cell-101")).toBeVisible();
    await expect(page.getByText(/Opted-In Flats/i)).toHaveCount(0);
    await assertNoCostText();

    // Click Flat 305 on grid -> opens complete Individual Flat Profile modal
    const cell305 = page.getByTestId("flat-cell-305");
    await cell305.scrollIntoViewIfNeeded();
    await cell305.click({ force: true });
    await expect(page.getByText(/Individual Flat Profile — Flat 305/i)).toBeVisible({
      timeout: 25000,
    });
    await expect(page.getByText(/Simulated Appliance-Wise Consumption Breakdown/i)).toBeVisible();
    await page.getByRole("button", { name: /Close flat profile/i }).click();

    // 2. Flat Management
    await clickNavTab(/Flat Management/i);
    await expect(
      page.getByRole("heading", { name: /^Flat Management$/i })
    ).toBeVisible();
    await expect(page.getByLabel(/Schedule Change Required/i)).toBeVisible();
    await assertNoCostText();

    // 3. Demand Forecasting (Actual vs Predicted + Individual Flat selector)
    await clickNavTab(/Demand Forecasting/i);
    await expect(
      page.getByRole("heading", { name: /^Demand Forecasting$/i })
    ).toBeVisible();
    await expect(page.getByRole("link", { name: /Download Demand Forecast Report/i })).toBeVisible();
    await assertNoCostText();

    // 4. Model Performance (Per-flat selector + DE collapsible summary)
    await clickNavTab(/Model Performance/i);
    await expect(
      page.getByRole("heading", { name: /Model Performance — Building & All-200-Flat Evaluation/i })
    ).toBeVisible();
    await assertNoCostText();

    // 5. Peak Optimization (MILP Minimize P_max + Animated Grid + 24h Simulator + Approved Email)
    await clickNavTab(/Peak Optimization/i);
    await expect(
      page.getByRole("heading", { name: /Peak Demand Optimization — Coordinated 200-Flat MILP/i })
    ).toBeVisible();
    await expect(page.getByText(/Watch How Flat-Level Optimization Works/i)).toBeVisible({
      timeout: 20000,
    });
    await page.getByRole("button", { name: /Step Forward/i }).click();
    await expect(page.getByText(/24-Hour Animated Device Shifting Timeline/i)).toBeVisible();
    await expect(page.getByText(/Complete 24-Hour Synchronized Operation Simulator/i)).toBeVisible();
    await expect(
      page.getByRole("button", { name: /Send Notification to All/i })
    ).toBeVisible();
    await expect(page.getByRole("link", { name: /Download Flexible Device Report/i })).toBeVisible();
    await assertNoCostText();

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
    expect(unexpectedHttpErrors).toEqual([]);
  });

  test("preserves UCI historical + extended 4-tab regression flow", async ({ page, isMobile }) => {
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });

    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Sign in to GridSmart/i })).toBeVisible();
    await page.getByRole("button", { name: /Sign In/i }).click();
    await page.getByLabel("Dataset Environment").selectOption("uci");

    await expect(
      page.getByRole("heading", { name: /^Electricity Demand Forecasting$/i })
    ).toBeVisible();
    if (isMobile) {
      await page.getByRole("button", { name: /Toggle navigation sidebar/i }).click();
    }
    await page.locator("aside nav").getByRole("button", { name: /Results & Reports/i }).click();
    await expect(page.getByRole("heading", { name: /Results & Project Evaluation/i })).toBeVisible();
    expect(consoleErrors).toEqual([]);
  });
});
