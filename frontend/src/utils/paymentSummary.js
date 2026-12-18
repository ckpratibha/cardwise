/**
 * CardWise — Non-Overlapping Payment Obligations Summary Helper.
 *
 * Partitions every card statement obligation into exactly ONE mutually exclusive
 * status group using integer-fils arithmetic so group totals NEVER overlap or
 * double-count upcoming cards inside minimum-covered warnings.
 *
 * Groups:
 *  - fullyPaid:       fully_paid | no_balance_due
 *  - minimumCovered:  minimum_paid
 *  - partiallyPaid:   partially_paid
 *  - upcoming:        upcoming | due_today | due_within_7_days
 *  - overdue:         confirmed_overdue
 *  - unconfirmed:     past_due_unconfirmed
 */

function toFils(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return 0;
  return Math.round(n * 100);
}

function fromFils(fils) {
  return Math.round(fils) / 100;
}

function emptyGroup() {
  return { count: 0, remainingFils: 0, originalFils: 0, cards: [] };
}

export function summarizePaymentObligations(obligations = []) {
  const list = Array.isArray(obligations) ? obligations : [];

  const groups = {
    fullyPaid: emptyGroup(),
    minimumCovered: emptyGroup(),
    partiallyPaid: emptyGroup(),
    upcoming: emptyGroup(),
    overdue: emptyGroup(),
    unconfirmed: emptyGroup(),
  };

  let dueSoonCount = 0;

  for (const ob of list) {
    if (!ob) continue;
    const st = String(ob.status || 'upcoming');
    const remFils = Math.max(0, toFils(ob.remaining_statement_due_aed));
    const origFils = Math.max(0, toFils(ob.original_statement_due_aed));

    let bucketKey = 'upcoming';
    if (st === 'fully_paid' || st === 'no_balance_due') {
      bucketKey = 'fullyPaid';
    } else if (st === 'minimum_paid') {
      bucketKey = 'minimumCovered';
    } else if (st === 'partially_paid') {
      bucketKey = 'partiallyPaid';
    } else if (st === 'confirmed_overdue') {
      bucketKey = 'overdue';
    } else if (st === 'past_due_unconfirmed') {
      bucketKey = 'unconfirmed';
    } else {
      bucketKey = 'upcoming';
      if (st === 'due_today' || st === 'due_within_7_days') {
        dueSoonCount += 1;
      }
    }

    const g = groups[bucketKey];
    g.count += 1;
    g.remainingFils += bucketKey === 'fullyPaid' ? 0 : remFils;
    g.originalFils += origFils;
    g.cards.push(ob);
  }

  const finalize = (g) => ({
    count: g.count,
    remainingAed: fromFils(g.remainingFils),
    originalAed: fromFils(g.originalFils),
    cards: g.cards,
  });

  const fullyPaid = finalize(groups.fullyPaid);
  const minimumCovered = finalize(groups.minimumCovered);
  const partiallyPaid = finalize(groups.partiallyPaid);
  const upcoming = { ...finalize(groups.upcoming), dueSoonCount };
  const overdue = finalize(groups.overdue);
  const unconfirmed = finalize(groups.unconfirmed);

  const totalRemainingFils =
    groups.minimumCovered.remainingFils +
    groups.partiallyPaid.remainingFils +
    groups.upcoming.remainingFils +
    groups.overdue.remainingFils +
    groups.unconfirmed.remainingFils;

  const totalOriginalFils =
    groups.fullyPaid.originalFils +
    groups.minimumCovered.originalFils +
    groups.partiallyPaid.originalFils +
    groups.upcoming.originalFils +
    groups.overdue.originalFils +
    groups.unconfirmed.originalFils;

  const minAndPartialRemainingFils =
    groups.minimumCovered.remainingFils + groups.partiallyPaid.remainingFils;

  return {
    totalCardsCount: list.length,
    totalRemainingAed: fromFils(totalRemainingFils),
    totalOriginalAed: fromFils(totalOriginalFils),
    fullyPaid,
    minimumCovered,
    partiallyPaid,
    upcoming,
    overdue,
    unconfirmed,
    pastDueCount: overdue.count + unconfirmed.count,
    dueSoonCount,
    minAndPartialCount: minimumCovered.count + partiallyPaid.count,
    minAndPartialRemainingAed: fromFils(minAndPartialRemainingFils),
  };
}
