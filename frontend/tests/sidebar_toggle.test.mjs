import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const PAGE_PATH = path.resolve(import.meta.dirname, "../src/app/page.tsx");
const CSS_PATH = path.resolve(import.meta.dirname, "../src/app/globals.css");

test("1. Sidebar initial React state defaults strictly to false (closed on initial load & refresh)", () => {
  const src = fs.readFileSync(PAGE_PATH, "utf-8");
  assert.match(
    src,
    /const \[isSidebarOpen,\s*setIsSidebarOpen\]\s*=\s*useState<boolean>\(false\);/,
    "Expected isSidebarOpen to initialize to false"
  );
  // Ensure no auto-open call setIsSidebarOpen(true) exists on navigation/mount
  assert.equal(
    /setIsSidebarOpen\(true\)/.test(src),
    false,
    "Sidebar must never auto-open via setIsSidebarOpen(true)"
  );
});

test("2. Single three-dot (⋮) toggle button toggles sidebar state cleanly without duplicate toggle buttons", () => {
  const src = fs.readFileSync(PAGE_PATH, "utf-8");

  // Single menu-toggle-btn using three vertical dots
  const toggleBtnMatches = src.match(/className="menu-toggle-btn"/g) || [];
  assert.equal(toggleBtnMatches.length, 1, "Must avoid duplicate header sidebar toggle buttons");

  const sidebarMatches = src.match(/<aside className="sidebar"/g) || [];
  assert.equal(sidebarMatches.length, 1, "Must avoid duplicate sidebar components");

  assert.match(
    src,
    /onClick=\{\(\)\s*=>\s*setIsSidebarOpen\(\(prev\)\s*=>\s*!prev\)\}/,
    "Toggle button must invert current isSidebarOpen state"
  );
  // Check vertical three dots SVG circles (cx=12, cy=5 / 12 / 19)
  assert.match(src, /<circle cx="12" cy="5"/);
  assert.match(src, /<circle cx="12" cy="12"/);
  assert.match(src, /<circle cx="12" cy="19"/);
  assert.match(src, /aria-expanded=\{isSidebarOpen\}/);
  assert.match(src, /className=\{`app-wrapper \$\{!isSidebarOpen \? "sidebar-closed" : ""\}`\}/);
});

test("3. Existing sidebar navigation items and non-overlapping flex layout are preserved on desktop and mobile", () => {
  const src = fs.readFileSync(PAGE_PATH, "utf-8");
  for (const label of ["Lab Reports", "Scan Reports", "AI Companion", "Report History", "Health Trends", "Settings"]) {
    assert.ok(src.includes(`<span>${label}</span>`), `Missing nav item ${label}`);
  }

  const css = fs.readFileSync(CSS_PATH, "utf-8");
  // Desktop closed sidebar collapses to 0px; main-content shrinks dynamically (flex: 1 1 0%; min-width: 0)
  assert.match(css, /\.app-wrapper\.sidebar-closed \.sidebar\s*\{[\s\S]*width:\s*0px;/);
  assert.match(css, /\.main-content\s*\{[\s\S]*flex:\s*1 1 0%;[\s\S]*min-width:\s*0;/);
  // Mobile media query also uses in-flow relative sizing rather than overlapping position: absolute
  const mobileBlock = css.slice(css.indexOf("@media (max-width: 768px)"));
  assert.match(mobileBlock, /\.sidebar\s*\{[\s\S]*position:\s*relative;/);
  assert.match(mobileBlock, /\.app-wrapper\.sidebar-closed \.sidebar\s*\{[\s\S]*width:\s*0px;/);
});
