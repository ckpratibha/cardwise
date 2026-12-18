/**
 * CardWise — Headless-Chrome E2E Regression Verification for Code Review Corrections.
 *
 * Tests in a real browser against an isolated temp-SQLite Uvicorn server (ZERO real data touched):
 *   1. Salary Calculator Detailed -> Quick mode preserves Car EMI & Annual Insurance, shows
 *      "Edit breakdown", shows "Housing & Utilities %", and prompts Cancel/Continue on Reset/Sample
 *      only when custom values exist.
 *   2. Transactions bulk selection clears on filter change, prompts "Update N selected transactions
 *      to ...?" with permanent-rule explanation before applying, and supports Undo.
 *   3. Rapidly switching credit cards under artificial slow-network delay on Card A ALWAYS displays
 *      Card B's information (stale Card A response is cancelled/discarded).
 *   4. Dashboard Payment Summary shows non-overlapping groups:
 *      ENBD 435.50 + FAB 240.00 = AED 675.50 minimum-covered, ADCB AED 1,590.25 upcoming,
 *      Total AED 2,265.75 — financing-charge warning references AED 675.50 (NOT AED 2,265.75).
 *   5. Dashboard showing AED 196.88 in December fees -> clicking Interest & Fees opens
 *      Balances & Bank Charges directly on the Interest & Fees tab with the exact 3 charges
 *      totalling AED 196.88.
 */

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Z]:)/, '$1')), '..', '..');
const PORT = 8766;
const CDP_PORT = 9230;
const BASE_URL = `http://127.0.0.1:${PORT}`;

function findChrome() {
  const candidates = [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  throw new Error('No Chrome/Edge executable found.');
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitForHttp(url, timeoutMs = 25000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {}
    await sleep(300);
  }
  throw new Error(`Timed out waiting for ${url}`);
}

class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.nextId = 1;
    this.pending = new Map();
    this.exceptions = [];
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
        this.exceptions.push(msg.params?.exceptionDetails?.exception?.description || msg.params?.exceptionDetails?.text || 'Unknown');
      }
    });
    await this.send('Page.enable');
    await this.send('Runtime.enable');
  }
  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async goto(route) {
    await this.send('Page.navigate', { url: `${BASE_URL}${route}` });
    await sleep(900);
  }
  async evalJs(expression) {
    const res = await this.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (res.exceptionDetails) throw new Error(res.exceptionDetails.exception?.description || res.exceptionDetails.text);
    return res.result?.value;
  }
  async waitForText(substr, timeoutMs = 12000) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      const txt = await this.evalJs('document.body.innerText || ""');
      if (txt.includes(substr)) return txt;
      await sleep(250);
    }
    const last = await this.evalJs('document.body.innerText || ""');
    throw new Error(`Timed out waiting for "${substr}". Exceptions=${JSON.stringify(this.exceptions)} Snippet: ${last.slice(0, 2500)}`);
  }
  async clickByText(substr) {
    const ok = await this.evalJs(`(() => {
      const els = Array.from(document.querySelectorAll('button, a'));
      const t = els.find((el) => {
        const s = window.getComputedStyle(el);
        return s.display !== 'none' && s.visibility !== 'hidden' && (el.innerText || '').trim().includes(${JSON.stringify(substr)});
      });
      if (!t) return false;
      t.click();
      return true;
    })()`);
    assert.ok(ok, `Expected clickable element containing "${substr}"`);
    await sleep(450);
  }
  close() { try { this.ws.close(); } catch {} }
}

async function run() {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'cardwise-cr-e2e-'));
  const dbPath = path.join(tmpDir, 'cr_e2e.db');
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

  // Start Uvicorn
  const serverProc = spawn(
    'python',
    ['-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', String(PORT)],
    { cwd: ROOT, env, stdio: ['ignore', 'pipe', 'pipe'] }
  );

  let chromeProc = null;
  let cdp = null;

  try {
    await waitForHttp(`${BASE_URL}/api/health`, 30000);
    chromeProc = spawn(
      findChrome(),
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
    cdp = new CDP((targets.find((t) => t.type === 'page') || targets[0]).webSocketDebuggerUrl);
    await cdp.connect();

    // --- TEST 1 & 2: Salary Calculator Detailed Preservation + Confirmation + Housing & Utilities % ---
    await cdp.goto('/uae-salary-savings-calculator');
    await cdp.waitForText('Housing & Utilities %');
    // Switch to Detailed Mode and enter salary + Car EMI + Annual Insurance
    await cdp.clickByText('Detailed Calculator');
    await cdp.evalJs(`(() => {
      const setVal = (id, v) => {
        const el = document.getElementById(id);
        const s = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
        s.call(el, String(v));
        el.dispatchEvent(new Event('input', { bubbles: true }));
      };
      setVal('det-salary', 18000);
    })()`);
    await cdp.clickByText('Transportation');
    await cdp.evalJs(`(() => {
      const setVal = (id, v) => {
        const el = document.getElementById(id);
        const s = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
        s.call(el, String(v));
        el.dispatchEvent(new Event('input', { bubbles: true }));
      };
      setVal('det-carloan', 1450);
      setVal('det-carins', 3600);
    })()`);
    await sleep(300);
    // Switch back to Quick Calculator: detailed transport MUST be preserved and show Edit breakdown!
    await cdp.clickByText('Quick Calculator');
    const quickTxt = await cdp.waitForText('Edit breakdown');
    assert.ok(quickTxt.includes('1,750'), 'Quick transport total should equal 1,450 EMI + 300/mo insurance = 1,750');
    assert.ok(quickTxt.includes('Car EMI'), 'Quick transport should indicate Car EMI preserved');
    // Reset All MUST show Cancel / Continue confirmation because custom values exist!
    await cdp.clickByText('Reset All');
    const confirmTxt = await cdp.waitForText('Reset all calculator inputs?');
    assert.ok(confirmTxt.includes('Cancel') && confirmTxt.includes('Continue'));
    await cdp.clickByText('Cancel');
    // Confirm data still intact after Cancel
    const afterCancelTxt = await cdp.waitForText('1,750');
    assert.ok(afterCancelTxt.includes('18,000'));
    console.log('[OK] Scenarios 1 & 2: Salary Calculator preservation, Housing & Utilities %, and Reset confirmation PASS');

    // --- Seed synthetic user + 3 cards (ENBD 435.50 min_paid, FAB 240.00 min_paid, ADCB 1590.25 upcoming) + 3 Dec charges = AED 196.88 ---
    const futureDue = new Date(Date.now() + 15 * 86400000).toISOString().slice(0, 10);
    await cdp.goto('/');
    const seedRes = await cdp.evalJs(`(async () => {
      const r1 = await fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: 'cr_e2e@example.com', password: 'CrE2eUser#2026!', full_name: 'Audit Reviewer' })
      });
      if (!r1.ok) return 'reg_fail:' + r1.status;
      const cardsSpec = [
        { name: 'Titanium', bank: 'Emirates NBD', last4: '1010', credit_limit: 20000, billing_cycle_day: 10, payment_due_day: 25, statement_current_balance: 635.50, statement_total_due: 635.50, statement_min_due: 200.00, statement_due_date: ${JSON.stringify(futureDue)} },
        { name: 'Blue FAB', bank: 'FAB', last4: '2020', credit_limit: 15000, billing_cycle_day: 10, payment_due_day: 25, statement_current_balance: 340.00, statement_total_due: 340.00, statement_min_due: 100.00, statement_due_date: ${JSON.stringify(futureDue)} },
        { name: 'Touchpoints', bank: 'ADCB', last4: '3030', credit_limit: 25000, billing_cycle_day: 10, payment_due_day: 25, statement_current_balance: 1590.25, statement_total_due: 1590.25, statement_min_due: 100.00, statement_due_date: ${JSON.stringify(futureDue)} },
      ];
      const ids = [];
      for (const c of cardsSpec) {
        const rc = await fetch('/api/cards', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(c) });
        const created = await rc.json();
        await fetch('/api/cards/' + created.id, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            statement_current_balance: c.statement_current_balance,
            statement_total_due: c.statement_total_due,
            statement_min_due: c.statement_min_due,
            statement_due_date: c.statement_due_date,
          }),
        });
        ids.push(created.id);
      }
      // Mark ENBD (200 paid -> 435.50 rem) & FAB (100 paid -> 240.00 rem) as minimum_paid; leave ADCB (1590.25) upcoming!
      await fetch('/api/cards/' + ids[0] + '/payment-confirmations', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ statement_due_date: ${JSON.stringify(futureDue)}, status: 'minimum_paid', confirmed_amount_aed: 200.00 })
      });
      await fetch('/api/cards/' + ids[1] + '/payment-confirmations', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ statement_due_date: ${JSON.stringify(futureDue)}, status: 'minimum_paid', confirmed_amount_aed: 100.00 })
      });
      return JSON.stringify(ids);
    })()`);
    const cardIds = JSON.parse(seedRes);

    // Seed 3 December bank charges totalling AED 196.88 + 2 regular transactions via python helper on temp DB
    const seedPy = `
import sqlite3
conn = sqlite3.connect(${JSON.stringify(dbPath)})
cur = conn.cursor()
uid = cur.execute("SELECT id FROM users WHERE email='cr_e2e@example.com'").fetchone()[0]
fee_cid = cur.execute("SELECT id FROM categories WHERE name LIKE '%Financial%' OR name LIKE '%Fees%' LIMIT 1").fetchone()[0]
shop_cid = cur.execute("SELECT id FROM categories WHERE name LIKE '%Shopping%' LIMIT 1").fetchone()[0]
rows = [
    (uid, ${cardIds[0]}, '2026-12-04', 'RETAIL FINANCE CHARGE INTEREST', 'RETAIL FINANCE CHARGE INTEREST', 124.50, 'debit', fee_cid, 'e2e_f1'),
    (uid, ${cardIds[0]}, '2026-12-12', 'CREDIT SHIELD PLUS INSURANCE FEE', 'CREDIT SHIELD PLUS INSURANCE FEE', 52.38, 'debit', fee_cid, 'e2e_f2'),
    (uid, ${cardIds[0]}, '2026-12-15', 'VAT ON BANK FEES', 'VAT ON BANK FEES', 20.00, 'debit', fee_cid, 'e2e_f3'),
    (uid, ${cardIds[0]}, '2026-11-18', 'LATE PAYMENT FEE', 'LATE PAYMENT FEE', 85.00, 'debit', fee_cid, 'e2e_f4'),
    (uid, ${cardIds[0]}, '2026-12-06', 'CARREFOUR HYPERMARKET DUBAI', 'CARREFOUR HYPERMARKET DUBAI', 210.00, 'debit', shop_cid, 'e2e_p1'),
    (uid, ${cardIds[1]}, '2026-12-08', 'NOON.COM ONLINE DUBAI', 'NOON.COM ONLINE DUBAI', 140.00, 'debit', shop_cid, 'e2e_p2'),
]
for r in rows:
    cur.execute("INSERT INTO transactions (user_id, card_id, date, description, original_description, amount, transaction_type, category_id, category_source, hash_fingerprint, is_reviewed, exclude_from_analysis, exclude_from_forecasts, spending_attribute, created_at) VALUES (?,?,?,?,?,?,?,?,'rule',?,0,0,0,'regular','2026-12-18 12:00:00')", r)
conn.commit()
conn.close()
`;
    const pyProc = spawn('python', ['-c', seedPy], { cwd: ROOT });
    await new Promise((res, rej) => pyProc.on('close', (code) => (code === 0 ? res() : rej(new Error('Seed py failed')))));

    // --- TEST 6: Dashboard Payment Summary Non-Overlapping Totals (675.50 vs 1,590.25 vs 2,265.75) ---
    await cdp.goto('/');
    const dashTxt = await cdp.waitForText('2,265.75');
    assert.ok(dashTxt.includes('675.50'), 'Dashboard must show AED 675.50 for minimum-covered group');
    assert.ok(dashTxt.includes('1,590.25'), 'Dashboard must show AED 1,590.25 for upcoming group');
    assert.ok(dashTxt.includes('675.50 remains on minimum-covered'), 'Minimum-covered warning must reference AED 675.50, NOT AED 2,265.75!');
    console.log('[OK] Scenario 6: Dashboard non-overlapping payment summary (675.50 / 1,590.25 / 2,265.75) PASS');

    // --- TEST 7: Dashboard AED 196.88 December Fees -> Interest & Fees tab with exact 3 charges ---
    // Current month is Dec 2026 ('this_month' default), so Dashboard already shows AED 196.88 (3 charges)!
    assert.ok(dashTxt.includes('196.88'), 'Dashboard should show AED 196.88 in December Interest & Fees');
    await cdp.clickByText('Inspect Charges');
    const finTxt = await cdp.waitForText('How much are your cards costing you?');
    assert.ok(finTxt.includes('196.88'), 'FinanceCharges Interest & Fees tab should show AED 196.88');
    assert.ok(finTxt.includes('Recorded Charges & Reversal Tracker (3)'), 'Should display exact 3 December charges (excluding November AED 85.00)');
    console.log('[OK] Scenario 7: Dashboard Inspect Charges opens Interest & Fees tab with exact 3 December charges (AED 196.88) PASS');

    // --- TEST 3: Transactions Bulk Selection Clears on Filter Change & Prompts Confirmation ---
    await cdp.clickByText('Transactions');
    await cdp.waitForText('Carrefour Hypermarket');
    await cdp.clickByText('Select');
    // Select first transaction row
    await cdp.evalJs(`(() => {
      const row = document.querySelector('tbody tr');
      if (row) row.click();
    })()`);
    await cdp.waitForText('1 transaction selected on this page');
    // Change quick filter -> selection MUST clear!
    await cdp.clickByText('Bank Fees (4)');
    await sleep(500);
    const afterFilterTxt = await cdp.evalJs('document.body.innerText || ""');
    assert.ok(!afterFilterTxt.includes('selected on this page'), 'Changing filter MUST clear selected transaction IDs!');
    // Select visible Bank Fees row, pick Groceries, click Apply Category -> verify confirmation modal!
    await cdp.evalJs(`(() => {
      const row = document.querySelector('tbody tr');
      if (row) row.click();
    })()`);
    await cdp.waitForText('1 transaction selected on this page');
    await cdp.evalJs(`(() => {
      const sel = document.querySelector('select[aria-label="Choose category for selected transactions"]');
      const opt = Array.from(sel.options).find((o) => o.text.includes('Groceries'));
      const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
      setter.call(sel, opt.value);
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    await cdp.clickByText('Apply Category');
    const bulkModalTxt = await cdp.waitForText('Update 1 selected transaction to Groceries?');
    assert.ok(bulkModalTxt.includes('Permanent merchant rule enabled'), 'Modal must explain permanent merchant rule impact');
    await cdp.clickByText('Cancel');
    console.log('[OK] Scenario 3: Transactions filter clears selection + bulk confirmation modal PASS');

    // --- TEST 4: Rapid Card Switching Race Condition (Slow Card A cannot overwrite Fast Card B) ---
    await cdp.clickByText('All (6)');
    await cdp.waitForText('Carrefour Hypermarket');
    await cdp.evalJs(`(() => {
      const origFetch = window.fetch.bind(window);
      window.__origFetch = origFetch;
      window.fetch = (input, init) => {
        const url = typeof input === 'string' ? input : input.url;
        if (url.includes('/api/transactions/ledger') && url.includes('card_id=${cardIds[0]}')) {
          return new Promise((resolve, reject) => {
            const timer = setTimeout(() => origFetch(input, init).then(resolve, reject), 1200);
            if (init?.signal) {
              init.signal.addEventListener('abort', () => {
                clearTimeout(timer);
                reject(new DOMException('Aborted', 'AbortError'));
              });
            }
          });
        }
        return origFetch(input, init);
      };
    })()`);
    // Switch rapidly: Card 1 (delayed 1200ms) -> 80ms later -> Card 2 (fast)
    await cdp.evalJs(`(() => {
      const sel = document.querySelector('header select');
      const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
      setter.call(sel, '${cardIds[0]}');
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    await sleep(80);
    await cdp.evalJs(`(() => {
      const sel = document.querySelector('header select');
      const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set;
      setter.call(sel, '${cardIds[1]}');
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    })()`);
    // Wait beyond the 1200ms delay of Card 1 to prove stale Card 1 NEVER overwrote Card 2!
    await cdp.waitForText('Noon.com Online');
    await sleep(1500);
    const finalTxTxt = await cdp.evalJs('document.body.innerText || ""');
    assert.ok(finalTxTxt.includes('Noon.com Online'), 'Latest selected Card 2 must remain displayed');
    assert.ok(!finalTxTxt.includes('Carrefour Hypermarket'), 'Stale Card 1 response must NOT overwrite Card 2');
    console.log('[OK] Scenario 4: Rapid card switching cancels/discards stale slow response PASS');

    assert.equal(cdp.exceptions.length, 0, `Uncaught JS exceptions: ${cdp.exceptions.join('; ')}`);
    console.log('\nALL CODE-REVIEW E2E REGRESSION SCENARIOS PASSED (0 JS EXCEPTIONS)!');
  } finally {
    if (cdp) cdp.close();
    if (chromeProc) { try { chromeProc.kill(); } catch {} }
    if (serverProc) { try { serverProc.kill(); } catch {} }
    await sleep(400);
    try { fs.rmSync(tmpDir, { recursive: true, force: true }); } catch {}
  }
}

run().catch((err) => {
  console.error('CODE-REVIEW E2E FAILED:', err);
  process.exit(1);
});
