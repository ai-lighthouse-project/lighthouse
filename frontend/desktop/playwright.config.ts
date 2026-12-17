import { defineConfig } from "@playwright/test";

// The app end to end (e2e/): Playwright starts the built app (dist/) with Electron. Needs LIGHTHOUSE_PYTHON, a Python with
// ag's platform packages, to run real platforms from this checkout.
export default defineConfig({
  testDir: "e2e",
  timeout: 150_000,
  workers: 1,
  reporter: "list",
});
