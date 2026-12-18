import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEMO_CARDS,
  DEMO_TRANSACTIONS,
  computeDemoScopeMetrics,
} from '../src/data/demoData.js';

test('Demo reconciliation: all-cards view reconciles category total, net purchases, EMIs, and finance charges exactly', () => {
  const m = computeDemoScopeMetrics('all', {});

  // Category total MUST equal net consumer purchases (gross purchases - merchant refunds)
  assert.equal(m.kpis.categoryTotal, m.kpis.netPurchases);
  const sumCats = Number(
    m.categoryChartData.reduce((acc, c) => acc + Number(c.value || 0), 0).toFixed(2)
  );
  assert.equal(sumCats, m.kpis.categoryTotal);

  // Total monthly spend MUST equal netPurchases + emiMonthly + financeTotal
  const expectedMonthly = Number(
    (m.kpis.netPurchases + m.kpis.emiMonthly + m.kpis.financeTotal).toFixed(2)
  );
  assert.equal(m.kpis.monthlySpend, expectedMonthly);
  assert.equal(m.kpis.emiMonthly, 1625);
  assert.equal(m.kpis.financeTotal, 551.28);

  // Prior card repayments are tracked separately and excluded from monthly spend
  assert.ok(m.kpis.repaymentsTotal > 0);
  const repayments = DEMO_TRANSACTIONS.filter((t) => t.kind === 'repayment');
  assert.equal(repayments.length, 3);

  // Dec trend bar MUST equal reconciled monthlySpend
  const decBar = m.monthlyComparisonData.find((t) => t.month === 'Dec');
  assert.ok(decBar);
  assert.equal(decBar.Spend, m.kpis.monthlySpend);

  // Every merchant refund reduces gross purchases transparently
  assert.equal(
    Number((m.kpis.grossPurchases - m.kpis.merchantRefunds).toFixed(2)),
    m.kpis.netPurchases
  );
  assert.ok(m.kpis.merchantRefunds > 0);

  // Sum of per-card monthlySpend equals all-cards monthlySpend
  const sumCardMonthly = Number(
    DEMO_CARDS.reduce(
      (acc, c) => acc + computeDemoScopeMetrics(c.id, {}).kpis.monthlySpend,
      0
    ).toFixed(2)
  );
  assert.equal(sumCardMonthly, m.kpis.monthlySpend);
});

test('Demo reconciliation: individual card filters & sample Mark Paid recalculate totals accurately', () => {
  for (const card of DEMO_CARDS) {
    const scope = computeDemoScopeMetrics(card.id, {});
    const cardTx = DEMO_TRANSACTIONS.filter((t) => t.cardId === card.id);
    assert.ok(cardTx.length > 0);
    assert.equal(scope.kpis.categoryTotal, scope.kpis.netPurchases);
    assert.equal(
      scope.kpis.monthlySpend,
      Number((scope.kpis.netPurchases + scope.kpis.emiMonthly + scope.kpis.financeTotal).toFixed(2))
    );
    const decBar = scope.monthlyComparisonData.find((t) => t.month === 'Dec');
    assert.equal(decBar.Spend, scope.kpis.monthlySpend);
  }

  // Marking demo-adcb paid reduces totalDue, totalOutstanding, and utilPct cleanly
  const before = computeDemoScopeMetrics('all', {});
  const after = computeDemoScopeMetrics('all', { 'demo-adcb': true });
  const adcb = DEMO_CARDS.find((c) => c.id === 'demo-adcb');
  assert.equal(
    Number((before.kpis.totalDue - after.kpis.totalDue).toFixed(2)),
    adcb.statement_total_due
  );
  assert.equal(
    Number((before.kpis.totalOutstanding - after.kpis.totalOutstanding).toFixed(2)),
    adcb.statement_total_due
  );
  assert.ok(after.kpis.utilPct < before.kpis.utilPct);
});
