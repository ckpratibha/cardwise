/**
 * CardWise — Repeatable Headless-Chrome E2E & Responsive Viewport Audit (Section 12).
 *
 * Uses Node.js 24 built-in WebSocket + fetch against Chrome DevTools Protocol (CDP)
 * and a completely isolated temporary SQLite database (NEVER touches backend/creditcard.db).
 *
 * Run: node frontend/tests/e2e_responsive_audit.mjs
 */

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Z]:)/, '$1')), '..', '..');
const PORT = 8765;
const CDP_PORT = 9229;
const BASE_URL = `http://127.0.0.1:${PORT}`;
const WIDTHS = [320, 360, 375, 390, 430, 768, 1024, 1366, 1440];

function findChrome() {
  const candidates = [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  throw new Error('No Chromium/Chrome/Edge executable found for headless E2E verification.');
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitForHttp(url, timeoutMs = 25000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // keep waiting
    }
    await sleep(300);
  }
  throw new Error(`Timed out waiting for ${url}`);
}

class CDPClient {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.nextId = 1;
    this.pending = new Map();
    this.exceptions = [];
    this.consoleErrors = [];
  }

  async connect() {
    await new Promise((resolve, reject) => {
      this.ws.addEventListener('open', resolve, { once: true });
      this.ws.addEventListener('error', reject, { once: true });
    });
    this.ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(String(ev.data));
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
        else resolve(msg.result);
      } else if (msg.method === 'Runtime.exceptionThrown') {
        const desc = msg.params?.exceptionDetails?.exception?.description || msg.params?.exceptionDetails?.text || 'Unknown exception';
        this.exceptions.push(desc);
      } else if (msg.method === 'Console.messageAdded' && msg.params?.message?.level === 'error') {
        this.consoleErrors.push(msg.params.message.text || '');
      }
    });
    await this.send('Page.enable');
    await this.send('Runtime.enable');
    await this.send('DOM.enable');
    await this.send('Network.enable');
  }

  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  async setViewport(width, height = 900) {
    await this.send('Emulation.setDeviceMetricsOverride', {
      width,
      height,
      deviceScaleFactor: 1,
      mobile: width < 768,
    });
    await sleep(120);
  }

  async goto(routePath) {
    await this.send('Page.navigate', { url: `${BASE_URL}${routePath}` });
    await sleep(900);
  }

  async evalJs(expression) {
    const res = await this.send('Runtime.evaluate', {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (res.exceptionDetails) {
      throw new Error(`JS Eval error: ${res.exceptionDetails.exception?.description || res.exceptionDetails.text}`);
    }
    return res.result?.value;
  }

  async waitForText(substr, timeoutMs = 10000) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      const txt = await this.evalJs('document.body.innerText || ""');
      if (txt.includes(substr)) return txt;
      await sleep(250);
    }
    const last = await this.evalJs('document.body.innerText || ""');
    throw new Error(`Timed out waiting for text "${substr}". Exceptions=${JSON.stringify(this.exceptions)} Page snippet: ${last.slice(0, 400)}`);
  }

  async clickButtonByText(textMatch) {
    const clicked = await this.evalJs(`(() => {
      const btns = Array.from(document.querySelectorAll('button, a'));
      const target = btns.find((el) => {
        const s = window.getComputedStyle(el);
        return s.display !== 'none' && s.visibility !== 'hidden' && (el.innerText || '').trim().includes(${JSON.stringify(textMatch)});
      });
      if (!target) return false;
      target.click();
      return true;
    })()`);
    assert.ok(clicked, `Expected clickable element containing "${textMatch}"`);
    await sleep(500);
  }

  async checkNoHorizontalOverflow(label, width) {
    const metrics = await this.evalJs(`(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      bodyScroll: document.body ? document.body.scrollWidth : 0
    }))()`);
    const maxW = Math.max(metrics.scrollWidth, metrics.bodyScroll);
    if (maxW > metrics.innerWidth + 3) {
      // Find offending elements for diagnostics
      const offenders = await this.evalJs(`(() => {
        const out = [];
        for (const el of document.querySelectorAll('*')) {
          const r = el.getBoundingClientRect();
          if (r.width > 0 && r.right > window.innerWidth + 3) {
            out.push(el.tagName + '.' + String(el.className || '').slice(0, 60) + ' right=' + Math.round(r.right));
            if (out.length >= 4) break;
          }
        }
        return out;
      })()`);
      return { ok: false, label, width, maxW, innerWidth: metrics.innerWidth, offenders };
    }
    return { ok: true, label, width, maxW, innerWidth: metrics.innerWidth };
  }

  close() {
    try { this.ws.close(); } catch {}
  }
}

async function run() {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'cardwise-e2e-'));
  const dbPath = path.join(tmpDir, 'e2e_synthetic.db');
  const chromeProfile = path.join(tmpDir, 'chrome');
  fs.mkdirSync(chromeProfile, { recursive: true });

  const env = {
    ...process.env,
    DATABASE_URL: `sqlite:///${dbPath.replace(/\\/g, '/')}`,
    CARDWISE_SECRET_KEY_PATH: path.join(tmpDir, 'secret.key'),
    CARDWISE_JWT_KEY_PATH: path.join(tmpDir, 'jwt.key'),
    APP_ENV: 'development',
    BILLING_ENFORCE_LIMITS: 'true',
  };

  console.log('1) Starting isolated synthetic CardWise server on port', PORT);
  const serverProc = spawn(
    'python',
    ['-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', String(PORT)],
    { cwd: ROOT, env, stdio: ['ignore', 'pipe', 'pipe'] }
  );

  let chromeProc = null;
  let cdp = null;
  const overflowFailures = [];
  const results = [];

  try {
    await waitForHttp(`${BASE_URL}/api/health`, 30000);

    console.log('2) Launching headless Chrome CDP...');
    const chromeExe = findChrome();
    chromeProc = spawn(
      chromeExe,
      [
        '--headless=new',
        `--remote-debugging-port=${CDP_PORT}`,
        `--user-data-dir=${chromeProfile}`,
        '--no-first-run',
        '--no-default-browser-check',
        '--disable-gpu',
        '--window-size=1440,900',
        'about:blank',
      ],
      { stdio: ['ignore', 'pipe', 'pipe'] }
    );

    await waitForHttp(`http://127.0.0.1:${CDP_PORT}/json/version`, 15000);
    const targets = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`)).json();
    const pageTarget = targets.find((t) => t.type === 'page') || targets[0];
    cdp = new CDPClient(pageTarget.webSocketDebuggerUrl);
    await cdp.connect();
    await cdp.setViewport(1440, 900);

    // --- PUBLIC HOMEPAGE & CUSTOMER JOURNEY (Issue #5) ---
    console.log('3) Testing Public Homepage & Guest Customer Journey...');
    await cdp.goto('/');
    const homeTxt = await cdp.waitForText('PDF Bank Statement to Excel');
    assert.ok(homeTxt.includes('Free Bank Statement Analyser'), 'Homepage missing Analyser card');
    assert.ok(homeTxt.includes('UAE Salary & Savings Calculator'), 'Homepage missing Salary Calc card');
    assert.ok(homeTxt.includes('Create Free Account'), 'Homepage missing Create Free Account CTA');

    // Primary "Analyse My Statement Free" MUST open /bank-statement-analyser (NOT registration!)
    await cdp.clickButtonByText('Analyse My Statement Free');
    const pathAfterAnalyse = await cdp.evalJs('window.location.pathname');
    assert.equal(pathAfterAnalyse, '/bank-statement-analyser', 'Analyse My Statement Free should open /bank-statement-analyser');
    results.push('Homepage -> Analyse My Statement Free opens /bank-statement-analyser: PASS');

    // Separate Create Free Account opens registration
    await cdp.goto('/');
    await cdp.waitForText('Create Free Account');
    await cdp.clickButtonByText('Create Free Account');
    await cdp.waitForText('Create CardWise Account');
    results.push('Homepage -> Create Free Account opens registration: PASS');

    // --- FREE TOOLS HUB ---
    console.log('4) Testing Free Tools Hub...');
    await cdp.goto('/free-tools');
    const hubTxt = await cdp.waitForText('UAE Salary & Savings Calculator');
    assert.ok(hubTxt.includes('PDF Bank Statement to Excel'));
    assert.ok(hubTxt.includes('Bank Statement Expense Analyser'));
    results.push('Free Tools Hub lists all 3 active tools: PASS');

    // --- FREE CONVERTER SAMPLE ---
    console.log('5) Testing PDF Converter Sample...');
    await cdp.goto('/bank-statement-to-excel');
    await cdp.waitForText('Emirates NBD Bank Account');
    await cdp.clickButtonByText('Emirates NBD Bank Account');
    const convTxt = await cdp.waitForText('Clear My Data');
    assert.ok(convTxt.includes('13'), 'Converter should display 13 transactions');
    assert.ok(convTxt.includes('Download Excel'), 'Converter should show Download Excel button');
    results.push('PDF Converter ENBD sample flow: PASS');

    // --- FREE ANALYSER SAMPLE + HOW WE CALCULATE + CLEAR MY DATA (Issue #4) ---
    console.log('6) Testing Bank Statement Analyser Sample & How We Calculate...');
    await cdp.goto('/bank-statement-analyser');
    await cdp.waitForText('UAE Bank Account');
    await cdp.clickButtonByText('UAE Bank Account');
    await cdp.waitForText('8,132.55');
    await cdp.clickButtonByText('How We Calculate These Totals');
    const calcTxt = await cdp.waitForText('8,395.70');
    assert.ok(calcTxt.includes('86.85') && calcTxt.includes('350.00'), 'How We Calculate should reconcile 8,395.70 + 86.85 - 350.00 = 8,132.55');
    await cdp.clickButtonByText('Clear My Data');
    await cdp.waitForText('UAE Bank Account');
    results.push('Bank Statement Analyser ENBD sample + How We Calculate + Clear My Data: PASS');

    // --- SALARY CALCULATOR POSITIVE & NEGATIVE SHORTFALL (Issue #8) ---
    console.log('7) Testing Salary Calculator Positive & Negative Shortfall...');
    await cdp.goto('/uae-salary-savings-calculator');
    await cdp.waitForText('Try Sample Budget');
    await cdp.clickButtonByText('Try Sample Budget');
    const posTxt = await cdp.waitForText('30,000');
    assert.ok(posTxt.includes('150,000') && posTxt.includes('2,500'), 'Positive sample benchmark failed');

    // Change salary input to 10000 via React input value setter
    await cdp.evalJs(`(() => {
      const el = document.getElementById('quick-salary');
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      setter.call(el, '10000');
      el.dispatchEvent(new Event('input', { bubbles: true }));
    })()`);
    await sleep(300);
    const negTxt = await cdp.waitForText('Projected Annual Shortfall');
    assert.ok(negTxt.includes('Projected Five-Year Shortfall'), 'Missing Projected Five-Year Shortfall');
    assert.ok(negTxt.includes('25%'), 'Missing 25% excess explanation');
    assert.ok(negTxt.includes('30,000') && negTxt.includes('150,000'), 'Missing shortfall amounts');
    results.push('Salary Calculator positive (15k/12.5k) & negative shortfall (10k/12.5k -> 25%): PASS');

    // --- INTERACTIVE DEMO RECONCILIATION (Issue #3) ---
    console.log('8) Testing Interactive Demo Reconciliation...');
    await cdp.goto('/demo');
    const demoTxt = await cdp.waitForText('Interactive Demo');
    assert.ok(demoTxt.includes('Reconciled Monthly Spend') || demoTxt.includes('1,625'), 'Demo reconciliation note missing');
    results.push('Interactive Demo loads reconciled figures: PASS');

    // --- RESPONSIVE VIEWPORT SWEEP (ALL 9 WIDTHS ON PUBLIC PAGES) ---
    console.log('9) Running Responsive Overflow Sweep across all 9 widths (Public Pages)...');
    const publicRoutes = [
      '/',
      '/free-tools',
      '/bank-statement-to-excel',
      '/bank-statement-analyser',
      '/uae-salary-savings-calculator',
      '/demo',
    ];
    for (const route of publicRoutes) {
      await cdp.goto(route);
      for (const w of WIDTHS) {
        await cdp.setViewport(w, 900);
        const chk = await cdp.checkNoHorizontalOverflow(`public:${route}`, w);
        if (!chk.ok) overflowFailures.push(chk);
      }
    }
    await cdp.setViewport(1440, 900);

    // --- AUTHENTICATED SYNTHETIC ACCOUNT FLOWS (Issues #6, #9, #12) ---
    console.log('10) Testing Authenticated Synthetic Account Flows...');
    // Seed synthetic user + 3 cards via API inside the browser session so cookie is set natively
    const futureDue = new Date(Date.now() + 14 * 86400000).toISOString().slice(0, 10);
    const seedOk = await cdp.evalJs(`(async () => {
      const r1 = await fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: 'e2e_synth@example.com', password: 'SynthUser#2026!', full_name: 'Synthetic Tester' })
      });
      if (!r1.ok) return 'reg_fail:' + r1.status;
      const cards = [
        { name: 'Touchpoints Platinum', bank: 'ADCB', last4: '1111', credit_limit: 25000, billing_cycle_day: 15, payment_due_day: 25, statement_current_balance: 4500, statement_total_due: 2265.75, statement_min_due: 200, statement_due_date: ${JSON.stringify(futureDue)} },
        { name: 'Live+ Cashback', bank: 'HSBC', last4: '2222', credit_limit: 15000, billing_cycle_day: 10, payment_due_day: 22, statement_current_balance: 1200, statement_total_due: 1200, statement_min_due: 100, statement_due_date: ${JSON.stringify(futureDue)} },
        { name: 'SimplyCash', bank: 'Standard Chartered', last4: '3333', credit_limit: 20000, billing_cycle_day: 5, payment_due_day: 18, statement_current_balance: 0, statement_total_due: 0, statement_min_due: 0, statement_due_date: ${JSON.stringify(futureDue)} }
      ];
      let firstId = null;
      for (const c of cards) {
        const rc = await fetch('/api/cards', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(c) });
        const jd = await rc.json();
        if (!firstId) firstId = jd.id;
      }
      // Mark Card 1 minimum paid so remaining statement balance stays > 0!
      await fetch('/api/cards/' + firstId + '/payment-confirmations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ statement_due_date: ${JSON.stringify(futureDue)}, status: 'minimum_paid', confirmed_amount_aed: 200 })
      });
      return 'ok';
    })()`);
    assert.equal(seedOk, 'ok', `Seed failed: ${seedOk}`);

    await cdp.goto('/');
    const dashTxt = await cdp.waitForText('Welcome back, Synthetic');
    assert.ok(dashTxt.includes('No confirmed overdue payments.'), 'Dashboard should display "No confirmed overdue payments."');
    assert.ok(!dashTxt.includes('All card payments are up to date'), 'Dashboard must NOT display "All card payments are up to date" when balance remains due!');
    assert.ok(dashTxt.includes('additional financing charges'), 'Dashboard should show minimum-payment financing charge notice');
    results.push('Authenticated Dashboard payment wording + financing charge notice: PASS');

    // Check responsive sweep on Dashboard across all 9 widths
    for (const w of WIDTHS) {
      await cdp.setViewport(w, 900);
      const chk = await cdp.checkNoHorizontalOverflow('auth:dashboard', w);
      if (!chk.ok) overflowFailures.push(chk);
    }
    await cdp.setViewport(1440, 900);

    // Click through every authenticated tab
    const authTabs = [
      ['My Cards', 'My Cards (3)'],
      ['Import Statement', 'Import'],
      ['Transactions', 'Transactions'],
      ['Balances & Bank Charges', 'Balances & Payments'],
      ['Savings & Insights', 'Savings'],
      ['Analytics & Trends', 'Analytics'],
      ['Budgets & Reminders', 'Budgets'],
    ];
    for (const [btnLabel, expectedText] of authTabs) {
      await cdp.clickButtonByText(btnLabel);
      await cdp.waitForText(expectedText);
      for (const w of [320, 375, 768, 1440]) {
        await cdp.setViewport(w, 900);
        const chk = await cdp.checkNoHorizontalOverflow(`auth:${btnLabel}`, w);
        if (!chk.ok) overflowFailures.push(chk);
      }
      await cdp.setViewport(1440, 900);
    }
    // Account settings modal
    await cdp.clickButtonByText('Account');
    await cdp.waitForText('Account & Privacy');
    results.push('All 8 authenticated views + Account settings verified: PASS');

    // Report results
    console.log('\n=== E2E & RESPONSIVE AUDIT SUMMARY ===');
    for (const r of results) console.log('  [OK]', r);
    console.log('  Uncaught JS exceptions:', cdp.exceptions.length);
    if (cdp.exceptions.length > 0) console.log('   Exceptions:', cdp.exceptions);
    console.log('  Responsive overflow failures:', overflowFailures.length);
    if (overflowFailures.length > 0) {
      for (const f of overflowFailures) {
        console.log(`   [OVERFLOW] ${f.label} @ ${f.width}px: scrollW=${f.maxW} > innerW=${f.innerWidth}`, f.offenders);
      }
    }

    assert.equal(cdp.exceptions.length, 0, `Uncaught JS exceptions detected: ${cdp.exceptions.join('; ')}`);
    assert.equal(overflowFailures.length, 0, `${overflowFailures.length} responsive overflow(s) detected`);
    console.log('ALL E2E & 9-WIDTH RESPONSIVE CHECKS PASSED!');
  } finally {
    if (cdp) cdp.close();
    if (chromeProc) {
      try { chromeProc.kill(); } catch {}
    }
    if (serverProc) {
      try { serverProc.kill(); } catch {}
    }
    await sleep(400);
    try { fs.rmSync(tmpDir, { recursive: true, force: true }); } catch {}
  }
}

run().catch((err) => {
  console.error('E2E AUDIT FAILED:', err);
  process.exit(1);
});
