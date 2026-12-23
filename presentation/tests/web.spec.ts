import { test, expect, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
async function account(page: Page) {
  await page.goto("/signup");
  const password = randomUUID();
  await page.getByLabel("Username").fill("sample_" + randomUUID().slice(0, 10));
  await page.locator("[name=password]").fill(password);
  await page.locator("[name=confirm]").fill(password);
  await page.getByText("Continue", { exact: true }).click();
  await page.locator("[name=budget]").fill("3000");
  await page.getByText("Save and open Genie").click();
  await expect(page.locator(".tile").first()).toBeVisible();
}
async function send(page: Page, text: string) {
  await page.locator("#composer").fill(text);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}
test("fresh account, exact staged approval, push, cancel, history and logout", async ({
  page,
}) => {
  await account(page);
  const basket = page.locator(".basket:visible");
  await expect(basket.getByText("Your basket is empty")).toBeVisible();
  await expect(
    basket.getByRole("heading", { name: "Your preferences" }),
  ).toHaveCount(0);
  await send(page, "add 6 D0001");
  const approve = page.locator(".approval .orange");
  await expect(approve).toContainText("2,058");
  await expect(basket.getByText("Delivery", { exact: true })).toBeVisible();
  await expect(basket.getByText("Your preferences")).toHaveCount(0);
  await page.reload();
  await approve.click();
  await expect(approve).toContainText("Confirm amount");
  await expect(page.locator(".tracking")).toHaveCount(0);
  await approve.click();
  await expect(page.getByText("Live updates")).toBeVisible();
  await expect(page.locator("li[aria-current=step]")).toHaveText("Accepted", {
    timeout: 35000,
  });
  await page.getByRole("button", { name: "Cancel order", exact: true }).click();
  await page.getByText("Yes, cancel order").click();
  await expect(page.locator(".tracking [role=status]")).toContainText(
    "Cancelled",
  );
  await page.getByRole("link", { name: "Orders", exact: true }).click();
  await expect(page.locator(".listing")).toHaveCount(1);
  await page.getByRole("link", { name: "Profile", exact: true }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.locator(".welcome")).toBeVisible();
  await page.goBack();
  await expect(page.locator(".tracking")).toHaveCount(0);
});
test("mobile manual action, sheet, decline and stale-session isolation", async ({
  page,
  context,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await account(page);
  await page.locator(".tile button").first().click();
  await expect(page.locator(".approval")).toBeVisible();
  await page.locator(".dock .mobile").click();
  await expect(page.locator("dialog[open] .basket-line")).toHaveCount(1);
  await expect(page.locator("dialog[open] .basket")).not.toContainText(
    "Your preferences",
  );
  await page.keyboard.press("Escape");
  await page.getByText("No, go back").click();
  await expect(
    page.locator(".message").filter({ hasText: "Confirmation declined." }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.body.scrollWidth <= innerWidth),
  ).toBe(true);
  await context.clearCookies();
  await page.reload();
  await expect(page.locator(".welcome")).toBeVisible();
});

test("status falls back to reads after an interrupted stream without replay", async ({
  page,
}) => {
  await account(page);
  let writes = 0;
  page.on("request", (req) => {
    if (req.url().endsWith("/api/chat") && req.method() === "POST") writes++;
  });
  await page.route("**/orders/*/events", (route) => route.abort());
  await send(page, "add D2114");
  await page.locator(".approval .orange").click();
  await expect(page.getByText("Periodic updates")).toBeVisible();
  await expect(page.locator("li[aria-current=step]")).toHaveText("Accepted", {
    timeout: 35000,
  });
  await page.reload();
  await expect(page.getByText("View receipt")).toBeVisible();
  expect(writes).toBe(2);
});
