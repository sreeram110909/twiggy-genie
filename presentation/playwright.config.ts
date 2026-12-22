import { defineConfig } from "@playwright/test";
const baseURL = process.env.PUBLIC_ORIGIN || "http://127.0.0.1:8026";
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL))
  throw Error("Use the local disposable PostgreSQL stack only");
export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 90000,
  expect: { timeout: 16000 },
  use: { baseURL, channel: "chrome", viewport: { width: 1440, height: 900 } },
});
