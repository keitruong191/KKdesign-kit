#!/usr/bin/env node
// Capture browser evidence for a local HTML/React prototype: a screenshot, an
// axe-core WCAG 2.2 AA scan and an accessibility-tree snapshot per breakpoint,
// plus a keyboard focus walk that axe cannot do. The output is evidence only:
// a clean scan is never a pass or an approval.
//
// Run from the project directory that already has `playwright` and
// `@axe-core/playwright` installed; this script installs nothing.
//   node prototype_a11y_check.mjs --url file:///.../index.html --out DIR \
//     [--widths 375,768,1280] [--height 900] [--tabs 40]
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const LOOPBACK = new Set(['127.0.0.1', 'localhost', '[::1]']);

function parseArgs(argv) {
  const args = { widths: '375,768,1280', height: '900', tabs: '40' };
  for (let i = 0; i < argv.length; i += 2) {
    const key = argv[i];
    if (!key.startsWith('--') || argv[i + 1] === undefined) throw new Error('Usage: --url URL --out DIR [--widths W,W] [--height H] [--tabs N]');
    args[key.slice(2)] = argv[i + 1];
  }
  if (!args.url || !args.out) throw new Error('--url and --out are required');
  const url = new URL(args.url);
  if (url.protocol !== 'file:' && !(['http:', 'https:'].includes(url.protocol) && LOOPBACK.has(url.hostname))) {
    throw new Error('Only file: URLs and loopback http(s) prototypes are allowed');
  }
  if (url.username || url.password) throw new Error('URL must not contain credentials');
  const widths = args.widths.split(',').map(Number);
  const height = Number(args.height);
  const tabs = Number(args.tabs);
  if (!widths.length || widths.some((w) => !Number.isInteger(w) || w < 200 || w > 4000)) throw new Error('--widths must be integers 200-4000');
  if (!Number.isInteger(height) || height < 200 || height > 4000) throw new Error('--height must be an integer 200-4000');
  if (!Number.isInteger(tabs) || tabs < 1 || tabs > 500) throw new Error('--tabs must be an integer 1-500');
  return { url: url.href, out: path.resolve(args.out), widths, height, tabs };
}

function loadFromProject(name) {
  const require = createRequire(path.join(process.cwd(), 'package.json'));
  try {
    return require(name);
  } catch {
    throw new Error(`${name} is not installed in this project; install it with the user's permission or record the scan as blocked`);
  }
}

async function focusWalk(page, maxTabs) {
  const steps = [];
  await page.evaluate(() => { document.activeElement?.blur?.(); window.scrollTo(0, 0); });
  for (let index = 1; index <= maxTabs; index += 1) {
    await page.keyboard.press('Tab');
    const step = await page.evaluate(() => {
      const el = document.activeElement;
      if (!el || el === document.body || el === document.documentElement) return { element: null };
      const rect = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;
      const inViewport = rect.bottom > 0 && rect.right > 0 && rect.top < innerHeight && rect.left < innerWidth;
      const top = inViewport ? document.elementFromPoint(cx, cy) : null;
      return {
        element: {
          tag: el.tagName.toLowerCase(),
          role: el.getAttribute('role'),
          id: el.id || null,
          label: (el.getAttribute('aria-label') || el.innerText || el.getAttribute('title') || '').trim().slice(0, 80),
        },
        rect: { x: Math.round(rect.x), y: Math.round(rect.y), width: Math.round(rect.width), height: Math.round(rect.height) },
        inViewport,
        centerCoveredByOther: Boolean(top && top !== el && !el.contains(top)),
        focusVisible: el.matches(':focus-visible'),
        indicator: { outlineStyle: style.outlineStyle, outlineWidth: style.outlineWidth, boxShadow: style.boxShadow },
      };
    });
    if (!step.element) {
      steps.push({ step: index, focus: 'document' });
      break;
    }
    const previous = steps.find((s) => s.element && JSON.stringify(s.element) === JSON.stringify(step.element) && JSON.stringify(s.rect) === JSON.stringify(step.rect));
    steps.push({ step: index, ...step });
    if (previous) break;
  }
  return steps;
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  if (fs.existsSync(options.out) && fs.readdirSync(options.out).length) throw new Error('Output directory exists and is not empty; choose a new run directory');
  fs.mkdirSync(options.out, { recursive: true });
  const { chromium } = loadFromProject('playwright');
  const { default: AxeBuilder } = loadFromProject('@axe-core/playwright');
  const browser = await chromium.launch();
  const browserVersion = browser.version();
  const runs = [];
  try {
    for (const width of options.widths) {
      const context = await browser.newContext({ viewport: { width, height: options.height } });
      const page = await context.newPage();
      await page.goto(options.url, { waitUntil: 'load' });
      const screenshot = `screenshot-${width}.png`;
      await page.screenshot({ path: path.join(options.out, screenshot), fullPage: true });
      const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
      const axeFile = `axe-${width}.json`;
      fs.writeFileSync(path.join(options.out, axeFile), JSON.stringify(axe, null, 2));
      const ariaFile = `aria-${width}.yml`;
      fs.writeFileSync(path.join(options.out, ariaFile), await page.locator('body').ariaSnapshot());
      const focus = await focusWalk(page, options.tabs);
      const byImpact = {};
      for (const violation of axe.violations) byImpact[violation.impact || 'unknown'] = (byImpact[violation.impact || 'unknown'] || 0) + violation.nodes.length;
      runs.push({
        viewport: { width, height: options.height },
        files: { screenshot, axe: axeFile, accessibilityTree: ariaFile },
        axe: {
          engine: axe.testEngine?.version ?? null,
          violations: axe.violations.map((v) => ({ id: v.id, impact: v.impact, tags: v.tags, nodes: v.nodes.length })),
          violationNodesByImpact: byImpact,
          incomplete: axe.incomplete.map((v) => ({ id: v.id, nodes: v.nodes.length })),
        },
        keyboard: {
          steps: focus,
          noVisibleIndicator: focus.filter((s) => s.element && s.indicator.outlineStyle === 'none' && s.indicator.boxShadow === 'none').length,
          offscreenOrCovered: focus.filter((s) => s.element && (!s.inViewport || s.centerCoveredByOther)).length,
          endedBy: focus.length >= options.tabs ? 'tab-limit' : (focus.at(-1)?.focus === 'document' ? 'returned-to-document' : 'cycle'),
        },
      });
      await context.close();
    }
  } finally {
    await browser.close();
  }
  const summary = {
    tool: 'kkdesign-kit prototype_a11y_check',
    target: options.url,
    capturedAt: new Date().toISOString(),
    browser: { name: 'chromium', version: browserVersion },
    standard: 'WCAG 2.2 AA (axe tags ' + AXE_TAGS.join(', ') + ')',
    runs,
    assessment: 'evidence-only',
    approval: 'not-assessed',
    limitations: [
      'Automated rules find only part of WCAG failures; no violations is not a pass.',
      'The keyboard walk records focus order and simple indicator/obscured heuristics; a person must judge order, visibility and announcements.',
      'Screen-reader output, zoom/reflow, motion and content quality were not exercised.',
    ],
  };
  fs.writeFileSync(path.join(options.out, 'summary.json'), JSON.stringify(summary, null, 2));
  process.stdout.write(JSON.stringify({ status: 'captured', out: options.out, runs: runs.length }) + '\n');
}

main().catch((error) => {
  process.stderr.write(JSON.stringify({ status: 'fail', error: error.message }) + '\n');
  process.exit(1);
});
