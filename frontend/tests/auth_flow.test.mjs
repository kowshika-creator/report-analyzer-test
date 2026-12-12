import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const WEB_PAGE_PATH = path.resolve(import.meta.dirname, "../src/app/page.tsx");
const MOBILE_APP_PATH = path.resolve(import.meta.dirname, "../../mobile_app/App.js");

test("1. Web app startup always requires authentication and never auto-restores session tokens or guest bypass", () => {
  const src = fs.readFileSync(WEB_PAGE_PATH, "utf-8");

  // Token starts null in memory
  assert.match(src, /const \[token,\s*setToken\]\s*=\s*useState<string \| null>\(null\);/);

  // No session auto-restore from localStorage axon_auth_token
  assert.equal(
    /localStorage\.getItem\(["']axon_auth_token["']\)/.test(src),
    false,
    "Web app must never auto-restore auth token from localStorage"
  );

  // Startup cleanup explicitly clears legacy tokens
  assert.match(src, /localStorage\.removeItem\(["']axon_auth_token["']\);/);
  assert.match(src, /localStorage\.removeItem\(["']axon_auth_email["']\);/);

  // No unauthenticated guest / demonstration mode bypass on login
  assert.equal(/isGuest/.test(src), false, "Guest bypass must be removed");
  assert.equal(/Continue in Demonstration Mode/.test(src), false, "Demonstration mode bypass must be removed");
});

test("2. Web app does not display remembered accounts and resets state safely on Sign Out", () => {
  const src = fs.readFileSync(WEB_PAGE_PATH, "utf-8");

  assert.equal(/Remembered Accounts/.test(src), false, "Web Login UI must not display Remembered Accounts");
  assert.equal(/Use another email/.test(src), false, "Web Login UI must not display Use another email");

  // Sign Out resets all tokens, sensitive state, report history, trends, and chat history
  const logoutMatch = src.match(/const handleLogout = [\s\S]*?\n  \};/);
  assert.ok(logoutMatch, "Expected handleLogout handler");
  const logoutBody = logoutMatch[0];
  assert.match(logoutBody, /setToken\(null\);/);
  assert.match(logoutBody, /setAuthPassword\(["']["']\);/);
  assert.match(logoutBody, /setReportHistory\(\[\]\);/);
  assert.match(logoutBody, /setPatients\(\[\]\);/);
  assert.match(logoutBody, /setPatientTrendsData\(null\);/);
  assert.match(logoutBody, /setChatHistory\(\[\]\);/);

  // Header sign out button accessible directly on dashboard
  assert.match(src, /id="header-signout-btn"/);
  assert.match(src, /onClick=\{\(\)\s*=>\s*handleLogout\(\)\}/);

  // Export PDF also sends Authorization header
  assert.match(src, /export-pdf[\s\S]*?Authorization:\s*`Bearer \$\{token\}`/);
});

test("3. Mobile app enforces Login / Sign Up gate on startup, hides remembered accounts UI, Sign Out, and Bearer auth headers", () => {
  const src = fs.readFileSync(MOBILE_APP_PATH, "utf-8");

  // Token starts null in memory (never auto-restores previous session)
  assert.match(src, /const \[token,\s*setToken\]\s*=\s*useState\(null\);/);
  assert.match(src, /if \(!token\)\s*\{/);

  // Remembered accounts are NOT displayed on screen
  assert.equal(/REMEMBERED ACCOUNTS/.test(src), false, "Mobile Login UI must not display REMEMBERED ACCOUNTS");
  assert.equal(/Use another email/.test(src), false, "Mobile Login UI must not display Use another email");

  // Sign Out clears clinical/chat state & tokens
  const mobileLogout = src.match(/const handleLogout = [\s\S]*?\n  \};/);
  assert.ok(mobileLogout, "Expected mobile handleLogout handler");
  assert.match(mobileLogout[0], /setToken\(null\);/);
  assert.match(mobileLogout[0], /setAuthPassword\(['"]['"]\);/);
  assert.match(mobileLogout[0], /setReportData\(null\);/);
  assert.match(mobileLogout[0], /setChatMessages\(\[\]\);/);

  // Private endpoints send Bearer token
  assert.match(src, /analyze-report[\s\S]*?Authorization:\s*`Bearer \$\{token\}`/);
  assert.match(src, /export-pdf[\s\S]*?Authorization:\s*`Bearer \$\{token\}`/);
  assert.match(src, /api\/chat[\s\S]*?Authorization:\s*`Bearer \$\{token\}`/);
});
