import { test, expect, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
async function account(page: Page, useDefaults = false) {
  await page.goto("/signup");
  const password = randomUUID().slice(0, 8);
  await page.getByLabel("Username").fill("sample_" + randomUUID().slice(0, 10));
  await page.locator("[name=password]").fill(password);
  await page.locator("[name=confirm]").fill(password);
  await page.getByText("Continue", { exact: true }).click();
  await expect(page.locator("[name=city]")).toHaveValue("");
  await expect(page.locator("[name=budget],[name=diet],[name=allergens]")).toHaveCount(0);
  await expect(page.locator("input:checked")).toHaveCount(0);
  await page.locator("[name=city]").selectOption("Bengaluru");
  await page.getByText("Save and open Genie").click();
  await expect(page.locator(".greeting")).toBeVisible();
  await expect(page.getByText("Preferences", { exact: true })).toHaveCount(0);
  if (useDefaults) return;
  await page.goto("/profile");
  await expect(page.locator("[name=budget]")).toHaveValue("500");
  await expect(page.locator("[name=diet]:checked")).toHaveValue("nonveg");
  await expect(page.locator("[name=allergens]:checked")).toHaveCount(0);
  await page.getByText("Vegetarian", { exact: true }).click();
  await page.locator("[name=budget]").fill("3000");
  await page.getByText("Save changes", { exact: true }).click();
  await expect(page.getByText(/Saved. Review/)).toBeVisible();
  await page.goto("/genie");
  await expect(page.locator(".greeting")).toBeVisible();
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
  await expect(basket.getByText("Your cart is empty")).toBeVisible();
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
  await page.locator("nav").getByText("Explore").click();
  await page.locator(".tile button").first().click();
  await expect(page).toHaveURL(/explore$/);
  await expect(page.locator(".approval")).toHaveCount(0);
  await page.locator(".dock .mobile").click();
  await expect(page.locator("dialog[open] .basket-line")).toHaveCount(1);
  await expect(page.locator("dialog[open] .basket")).not.toContainText(
    "Your preferences",
  );
  await page.keyboard.press("Escape");
  await page.locator(".dock .mobile").click();
  await page.locator(".sheet .checkout").click();
  await expect(page.locator(".approval")).toBeVisible();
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

test("saved diet, filters, and mixed cart work without live AI", async ({
  page,
}) => {
  await account(page);
  const profile = page.getByRole("link", { name: "Profile", exact: true });
  await profile.click();
  await page.getByText("Veg + non-veg", { exact: true }).click();
  await page.getByText("Peanut", { exact: true }).click();
  await page.locator("[name=budget]").fill("700.05");
  await page.getByText("Save changes", { exact: true }).click();
  await expect(page.getByText(/Saved. Review/)).toBeVisible();
  await page.reload();
  await expect(page.locator("[name=diet][value=nonveg]")).toBeChecked();
  await expect(page.locator("[value=peanut]")).toBeChecked();
  await expect(page.locator("[name=budget]")).toHaveValue("700.05");
  for (const label of ["Likes", "Dislikes", "Preferred spice"]) {
    await expect(page.getByLabel(label, { exact: true })).toHaveCount(0);
  }
  await page.locator("nav").getByText("Explore").click();
  const search = page.getByLabel("Search", { exact: true });
  const cart = page.locator("aside .basket");
  for (const [id, name] of [
    ["D0002", "Chettinad Chicken"],
    ["D0001", "Mysore Masala Dosa"],
  ]) {
    await search.fill(id);
    await page
      .getByRole("button", { name: "Add " + name, exact: true })
      .click();
    await expect(cart).toContainText(name);
  }
  await expect(cart.locator(".total")).toContainText("₹629");
  await cart.getByText("Review order").click();
  await expect(page.locator(".approval .orange")).toContainText("₹629");
  await page.keyboard.press("Escape");
  await expect(page.locator(".message").last()).toContainText(
    "Confirmation declined.",
  );
  await expect(cart.locator(".total")).toContainText("₹629");
  await page.locator(".trace summary").last().click();
  await expect(page.locator(".trace[open]")).toContainText("preview_order");
});

test("registered dessert search, explicit selection and checkout without AI", async ({ page }) => {
  await account(page);
  const consent = page.getByRole("checkbox", { name: /Enable AI chat/ });
  if (await consent.count()) {
    await expect(consent).not.toBeChecked();
    await consent.check();
    await page.reload();
    await expect(consent).not.toBeChecked();
  }
  const messages: Record<string, unknown>[] = [];
  page.on("request", (req) => {
    if (req.url().endsWith("/api/chat") && req.method() === "POST")
      messages.push(req.postDataJSON());
  });
  await send(page, "i need something sweet");
  const dish = page.locator(".option").first();
  await expect(dish.locator("h3")).toContainText(/Custard|Jamun|Brownie|Rasmalai|Chikki/i);
  await dish.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator(".approval")).toBeVisible();
  await expect(page.locator(".tracking")).toHaveCount(0);
  await page.locator(".approval .orange").click();
  await expect(page.locator(".tracking")).toBeVisible();
  expect(messages.map((m) => m.action ?? m.message)).toEqual([
    "i need something sweet", "select", "approve",
  ]);
  expect(messages.some((m) => m.ai_consent)).toBe(false);
});

test("a complete multi-dish request opens one review without placing the order", async ({ page }) => {
  await account(page);
  await send(page, "Could you order two masala dosas and one idli sambar under 1500, go to checkout");
  const review = page.locator(".approval");
  await expect(review.locator(".review-item")).toHaveCount(2);
  await expect(review).toContainText(/2 × .*Masala Dosa/i);
  await expect(review).toContainText(/1 × Idli Sambar/i);
  await expect(page.locator(".tracking")).toHaveCount(0);
  await review.getByLabel("Decline and close").click();
  await expect(page.locator(".message").last()).toContainText("Confirmation declined.");
  await expect(page.locator(".tracking")).toHaveCount(0);
});

test("unavailable bundle leaves the cart empty and offers selectable individual items", async ({ page }) => {
  await account(page);
  await send(page, "Order medu vada and chocolate brownie below 750");
  const choices = page.locator(".option");
  await expect(choices.first()).toBeVisible();
  await expect(page.locator(".message").last()).toContainText("separate one-portion alternatives");
  await expect(page.locator(".basket:visible")).toContainText("Your cart is empty");
  await page.reload();
  await choices.first().getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator(".approval .review-item")).toHaveCount(1);
  await page.getByLabel("Decline and close").click();
  await expect(page.locator(".tracking")).toHaveCount(0);
});

test("profile saves stay visible after scrolling and persist after reload", async ({ page }) => {
  await account(page);
  await page.goto("/profile");
  const saved = page.getByText(/Saved. Review/);
  const budget = page.locator("[name=budget]");
  const save = page.getByRole("button", { name: "Save changes" });
  for (const width of [1470, 390]) {
    await page.setViewportSize({ width, height: 835 });
    const mixed = width === 390;
    const value = mixed ? "5000" : "600.25";
    await page.getByText(mixed ? "Veg + non-veg" : "Jain", { exact: true }).click();
    await page.getByText("Peanut", { exact: true }).click();
    await budget.fill(value);
    await save.evaluate((button) => button.scrollIntoView({ block: "center" }));
    await save.click();
    await expect(saved).toBeInViewport({ ratio: 0.99 });
    await budget.fill("1000");
    await expect(saved).toHaveCount(0);
    await page.reload();
    await expect(budget).toHaveValue(value);
    await expect(page.locator("[name=diet]:checked")).toHaveValue(mixed ? "nonveg" : "jain");
    await expect(page.locator("[value=peanut]")).toBeChecked({ checked: !mixed });
  }
  await page.route("**/api/profile", (route) =>
    route.request().method() === "PATCH" ? route.abort() : route.continue(),
  );
  await budget.fill("800");
  await save.click();
  await expect(page.getByRole("alert")).toBeInViewport({ ratio: 0.99 });
  await expect(saved).toHaveCount(0);
  await expect(budget).toHaveValue("800");
});

test("new bundle uses explicit limits, labels alternatives and retires stale offers", async ({ page }) => {
  await account(page);
  await send(page, "show something spicy under 800 within 35 minutes");
  const basket = page.locator("aside .basket");
  await expect(page.locator(".choice-summary")).toContainText("₹800");
  await expect(basket).not.toContainText("Active limit");
  await expect(page.locator(".choice-summary")).toContainText("35 min");
  await expect(basket).not.toContainText("Profile budget");
  await expect(basket).not.toContainText("Your request");
  await page.goto("/profile");
  const budget = page.locator("[name=budget]");
  await budget.fill("5000");
  await page.getByText("Veg + non-veg", { exact: true }).click();
  await page.getByText("Save changes", { exact: true }).click();
  await expect(page.getByText(/Saved. Review/)).toBeVisible();
  await page.goto("/genie");
  await expect(page.locator("#composer")).toBeVisible();
  await expect(page.locator(".option")).toHaveCount(0);
  await send(page, "Get me two different dishes from the same restaurant, one spicy and one sweet, within ₹5000 and delivered in 40 minutes.");
  const summary = page.locator(".choice-summary");
  await expect(summary).toContainText("No exact match");
  await expect(summary.locator(".message")).toBeInViewport();
  await expect(summary).toContainText("separate one-portion alternatives");
  await expect(summary).toContainText("₹5,000");
  await expect(summary).toContainText("40 min");
  await expect(basket).not.toContainText("35 min");
  await expect(basket).not.toContainText("₹800");
  await expect(basket).not.toContainText("At least 4/5");
  await expect(basket).toContainText("Your cart is empty");
  await expect(page.locator(".approval")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 830 });
  await page.reload();
  await expect(summary.locator(".message")).toBeInViewport();
  await expect(summary).toContainText("Nothing added");
  await page.goto("/profile");
  await expect(budget).toHaveValue("5000");
  await budget.fill("");
  await page.getByText("Save changes", { exact: true }).click();
  await expect(page.getByText(/Saved. Review/)).toBeVisible();
  await page.reload();
  await expect(budget).toHaveValue("500");
  await page.goto("/genie");
  await send(page, "Order something light within 40 minutes");
  await expect(page.locator(".approval .review-item")).toHaveCount(1);
  await page.getByLabel("Decline and close").click();
  await expect(page.locator(".tracking")).toHaveCount(0);
});

test("ranked course search uses the saved budget after profile changes", async ({ page }) => {
  await account(page);
  await send(page, "something spicy below 800");
  await expect(page.locator(".choice-summary")).toContainText("₹800");
  await page.goto("/profile");
  await page.locator("[name=budget]").fill("5000");
  await page.getByText("Veg + non-veg", { exact: true }).click();
  await page.getByText("Save changes", { exact: true }).click();
  await expect(page.getByText(/Saved. Review/)).toBeVisible();
  await page.goto("/genie");
  await send(page, "Get me a main course and dessert from the highest-rated restaurant that can deliver within 35 minutes.");
  const basket = page.locator("aside .basket");
  const summary = page.locator(".choice-summary");
  await expect(summary).toContainText("a main course and a dessert");
  await expect(summary).toContainText("₹5,000");
  await expect(summary).toContainText("35 min");
  await expect(basket).not.toContainText("Active limit");
  await expect(basket).not.toContainText("₹800");
  await expect(basket).not.toContainText("Your request");
  await expect(page.locator(".option")).toHaveCount(2);
  await expect(page.locator(".option").first()).toContainText("Rated");
  await expect(basket).toContainText("Your cart is empty");
});

test("explicit restrictions apply to Genie and Explore without changing Profile", async ({ page }) => {
  await account(page, true);
  await send(page, "Get me chicken biryani with icecream");
  await expect(page.locator(".message").last()).toContainText("either item in Bengaluru");
  await expect(page.locator("aside .basket")).toContainText("Your cart is empty");
  await send(page, "Show rice with peanuts");
  await expect(page.locator(".option").first()).toContainText("Peanut");
  await send(page, "I’m allergic to peanuts");
  await expect(page.locator(".message").last()).toContainText("exclude peanut");
  await expect(page.locator(".option")).toHaveCount(0);
  await page.goto("/restaurants/R001");
  await expect(page.locator(".tile").first()).toBeVisible();
  await expect(page.locator(".tile").filter({ hasText: "Lemon Rice" })).toHaveCount(0);
  await page.goto("/profile");
  await expect(page.locator("[name=allergens]:checked")).toHaveCount(0);
  await expect(page.locator("[name=budget]")).toHaveValue("500");
  await expect(page.locator("[name=diet]:checked")).toHaveValue("nonveg");
  await page.goto("/genie");
  await send(page, "Order a vegetarian dish with a non-vegetarian dish without soy");
  await expect(page.locator(".approval .review-item")).toHaveCount(2);
  await page.getByLabel("Decline and close").click();
  await expect(page.locator(".message").last()).toContainText("Confirmation declined.");
});

test("review accepts Escape on first display after a slow refresh", async ({ page }) => {
  await account(page, true);
  await page.locator("#composer").fill("add D0001");
  await page.route("**/api/profile", async route => {
    await new Promise(resolve => setTimeout(resolve, 1200));
    await route.continue();
  });
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await page.locator("dialog.review[open]").waitFor();
  const decline = page.waitForResponse(r => r.url().endsWith("/api/chat")
    && r.request().method() === "POST" && r.request().postDataJSON().action === "decline");
  await page.keyboard.press("Escape");
  const response = await decline;
  expect(response.status()).toBe(200);
  await response.finished();
  expect((await (await page.request.get("/api/chat")).json()).conversation.preview).toBeFalsy();
  await expect(page.locator(".message").last()).toContainText("Confirmation declined.");
});

test("budget and delivery refinements survive refresh without action labels", async ({ page }) => {
  await account(page, true);
  const requests = ["Show me dishes under ₹300", "show me someting under 45 mins delivery and someting sweet"];
  for (const text of requests) {
    const response = page.waitForResponse(r => r.url().endsWith("/api/chat") && r.request().method() === "POST");
    await send(page, text);
    await (await response).finished();
    await expect(page.locator(".bubble").last()).toHaveText(text);
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeVisible();
  }
  await page.reload();
  await expect(page.locator(".bubble")).toHaveText(requests);
  await expect(page.locator(".choice-summary")).toContainText("Within 44 min");
  await page.getByRole("link", { name: "Profile", exact: true }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.locator(".welcome")).toBeVisible();
  await account(page, true);
  await expect(page.locator(".bubble")).toHaveCount(0);
});
