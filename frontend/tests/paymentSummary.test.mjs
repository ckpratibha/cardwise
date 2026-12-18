import test from 'node:test';
import assert from 'node:assert/strict';
import { summarizePaymentObligations } from '../src/utils/paymentSummary.js';

test('Scenario 6: Minimum-covered payment totals exclude upcoming cards (ENBD 435.50 + FAB 240.00 = 675.50, ADCB 1,590.25, Total 2,265.75)', () => {
  const obligations = [
    {
      card_id: 1,
      bank: 'Emirates NBD',
      status: 'minimum_paid',
      original_statement_due_aed: 635.5,
      remaining_statement_due_aed: 435.5,
    },
    {
      card_id: 2,
      bank: 'FAB',
      status: 'minimum_paid',
      original_statement_due_aed: 340.0,
      remaining_statement_due_aed: 240.0,
    },
    {
      card_id: 3,
      bank: 'ADCB',
      status: 'upcoming',
      original_statement_due_aed: 1590.25,
      remaining_statement_due_aed: 1590.25,
    },
  ];

  const s = summarizePaymentObligations(obligations);

  assert.equal(s.totalCardsCount, 3);
  assert.equal(s.minimumCovered.count, 2);
  assert.equal(s.minimumCovered.remainingAed, 675.5);
  assert.equal(s.upcoming.count, 1);
  assert.equal(s.upcoming.remainingAed, 1590.25);
  assert.equal(s.totalRemainingAed, 2265.75);
  assert.equal(s.minAndPartialRemainingAed, 675.5);
  assert.equal(s.fullyPaid.count, 0);
  assert.equal(s.partiallyPaid.count, 0);
  assert.equal(s.overdue.count, 0);
  assert.equal(s.unconfirmed.count, 0);
});

test('All 6 payment groups are mutually exclusive and sum to total remaining with zero overlap', () => {
  const obligations = [
    { card_id: 1, status: 'fully_paid', original_statement_due_aed: 500, remaining_statement_due_aed: 0 },
    { card_id: 2, status: 'no_balance_due', original_statement_due_aed: 0, remaining_statement_due_aed: 0 },
    { card_id: 3, status: 'minimum_paid', original_statement_due_aed: 1000, remaining_statement_due_aed: 850.25 },
    { card_id: 4, status: 'partially_paid', original_statement_due_aed: 1200, remaining_statement_due_aed: 600.5 },
    { card_id: 5, status: 'due_within_7_days', original_statement_due_aed: 900, remaining_statement_due_aed: 900.0 },
    { card_id: 6, status: 'confirmed_overdue', original_statement_due_aed: 400, remaining_statement_due_aed: 400.0 },
    { card_id: 7, status: 'past_due_unconfirmed', original_statement_due_aed: 350, remaining_statement_due_aed: 350.0 },
  ];

  const s = summarizePaymentObligations(obligations);
  const totalCount =
    s.fullyPaid.count +
    s.minimumCovered.count +
    s.partiallyPaid.count +
    s.upcoming.count +
    s.overdue.count +
    s.unconfirmed.count;
  assert.equal(totalCount, 7);

  const sumGroups = Number(
    (
      s.fullyPaid.remainingAed +
      s.minimumCovered.remainingAed +
      s.partiallyPaid.remainingAed +
      s.upcoming.remainingAed +
      s.overdue.remainingAed +
      s.unconfirmed.remainingAed
    ).toFixed(2)
  );
  assert.equal(sumGroups, s.totalRemainingAed);
  assert.equal(s.totalRemainingAed, 3100.75);
  assert.equal(s.minAndPartialRemainingAed, 1450.75);
  assert.equal(s.pastDueCount, 2);
  assert.equal(s.dueSoonCount, 1);
});
