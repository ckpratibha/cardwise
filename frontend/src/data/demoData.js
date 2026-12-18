/**
 * CardWise Interactive Demo — 100% Fictional UAE Financial Dataset.
 *
 * Completely isolated from production customer accounts and backend databases.
 * Every KPI, category chart slice, merchant row, subscription, EMI commitment,
 * finance charge, and 6-month bar in `/demo` is computed deterministically from
 * ONE canonical fictional transaction dataset (`DEMO_TRANSACTIONS`) using exact
 * integer-fils arithmetic so all numbers reconcile to the exact AED 0.01.
 */

function offsetIsoDate(daysFromToday) {
  const dt = new Date();
  dt.setDate(dt.getDate() + daysFromToday);
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, '0');
  const d = String(dt.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function toFils(val) {
  return Math.round((Number(val) || 0) * 100);
}

function fromFils(fils) {
  return Math.round(fils) / 100;
}

export const DEMO_CATEGORY_COLORS = {
  Groceries: '#10b981',
  'Food & Dining': '#f59e0b',
  'Bills & Utilities': '#3b82f6',
  'Fuel & Transport': '#06b6d4',
  'Travel & Flights': '#8b5cf6',
  Shopping: '#ec4899',
  'Health & Medical': '#14b8a6',
  Subscriptions: '#6366f1',
  'Finance & Fees': '#f43f5e',
};

export const DEMO_EMIS = [
  {
    id: 'emi-1',
    cardId: 'demo-adcb',
    bank: 'ADCB',
    cardLast4: '4821',
    title: '0% Smart Pay — MacBook Air M3',
    planType: 'Smart Pay',
    currentInstallment: 4,
    totalInstallments: 12,
    monthlyAmount: 450.0,
    remainingPrincipal: 3600.0,
    interestRate: '0% APR',
    endsLabel: 'Aug 2027',
  },
  {
    id: 'emi-2',
    cardId: 'demo-adcb',
    bank: 'ADCB',
    cardLast4: '4821',
    title: 'School Term Fee — 6-Month CIP',
    planType: 'CIP',
    currentInstallment: 2,
    totalInstallments: 6,
    monthlyAmount: 850.0,
    remainingPrincipal: 3400.0,
    interestRate: '0% APR',
    endsLabel: 'Apr 2027',
  },
  {
    id: 'emi-3',
    cardId: 'demo-enbd',
    bank: 'Emirates NBD',
    cardLast4: '7392',
    title: 'IKEA Dubai — Easy Payment Plan (EPP)',
    planType: 'EPP',
    currentInstallment: 7,
    totalInstallments: 12,
    monthlyAmount: 325.0,
    remainingPrincipal: 1625.0,
    interestRate: '0% APR',
    endsLabel: 'May 2027',
  },
];

export const DEMO_FINANCE_CHARGES = [
  {
    id: 'fc-1',
    cardId: 'demo-adcb',
    bank: 'ADCB (*4821)',
    label: 'Retail Finance / Interest Charge',
    chargeType: 'Interest',
    amount: 148.5,
    date: offsetIsoDate(-11),
  },
  {
    id: 'fc-2',
    cardId: 'demo-adcb',
    bank: 'ADCB (*4821)',
    label: 'Credit Shield Plus Protection',
    chargeType: 'Insurance Add-on',
    amount: 64.2,
    date: offsetIsoDate(-11),
  },
  {
    id: 'fc-3',
    cardId: 'demo-enbd',
    bank: 'Emirates NBD (*7392)',
    label: 'Late Payment Fee (Prior Cycle)',
    chargeType: 'Late Fee',
    amount: 230.0,
    date: offsetIsoDate(-14),
  },
  {
    id: 'fc-4',
    cardId: 'demo-hsbc',
    bank: 'HSBC UAE (*2156)',
    label: 'Foreign Currency / DCC Processing Fee',
    chargeType: 'FX Markup',
    amount: 89.4,
    date: offsetIsoDate(-7),
  },
  {
    id: 'fc-5',
    cardId: 'demo-adcb',
    bank: 'ADCB (*4821)',
    label: 'VAT (5%) on Bank Fees & Charges',
    chargeType: 'VAT',
    amount: 19.18,
    date: offsetIsoDate(-11),
  },
];

export const DEMO_SUBSCRIPTIONS = [
  {
    id: 'sub-1',
    cardId: 'demo-adcb',
    merchant: 'e& (Etisalat) Home Fiber',
    cadence: 'Monthly',
    amount: 389.0,
    nextBilling: offsetIsoDate(12),
    category: 'Subscriptions',
  },
  {
    id: 'sub-2',
    cardId: 'demo-enbd',
    merchant: 'Fitness First Dubai',
    cadence: 'Monthly',
    amount: 399.0,
    nextBilling: offsetIsoDate(6),
    category: 'Subscriptions',
  },
  {
    id: 'sub-3',
    cardId: 'demo-hsbc',
    merchant: 'Netflix UAE Standard',
    cadence: 'Monthly',
    amount: 56.0,
    nextBilling: offsetIsoDate(14),
    category: 'Subscriptions',
  },
  {
    id: 'sub-4',
    cardId: 'demo-hsbc',
    merchant: 'OSN+ Streaming',
    cadence: 'Monthly',
    amount: 39.0,
    nextBilling: offsetIsoDate(18),
    category: 'Subscriptions',
  },
  {
    id: 'sub-5',
    cardId: 'demo-adcb',
    merchant: 'Apple iCloud+ 2TB',
    cadence: 'Monthly',
    amount: 36.99,
    nextBilling: offsetIsoDate(5),
    category: 'Subscriptions',
  },
  {
    id: 'sub-6',
    cardId: 'demo-hsbc',
    merchant: 'Spotify Premium UAE',
    cadence: 'Monthly',
    amount: 21.99,
    nextBilling: offsetIsoDate(21),
    category: 'Subscriptions',
  },
  {
    id: 'sub-7',
    cardId: 'demo-hsbc',
    merchant: 'Amazon Prime UAE',
    cadence: 'Monthly',
    amount: 16.0,
    nextBilling: offsetIsoDate(19),
    category: 'Subscriptions',
  },
];

/**
 * SINGLE CANONICAL FICTIONAL TRANSACTION DATASET FOR CURRENT STATEMENT PERIOD.
 * Every merchant total, category total, refund adjustment, EMI total, finance charge,
 * card repayment, and monthly KPI is derived directly from this list.
 */
export const DEMO_TRANSACTIONS = [
  // --- Purchases (Consumer Spend, including all 7 active subscriptions!) ---
  { id: 'tx-1', cardId: 'demo-adcb', date: offsetIsoDate(-2), merchant: 'Carrefour Hypermarket UAE', category: 'Groceries', txCount: 6, amount: 1940.5, kind: 'purchase' },
  { id: 'tx-2', cardId: 'demo-adcb', date: offsetIsoDate(-5), merchant: 'DEWA — Dubai Electricity & Water', category: 'Bills & Utilities', txCount: 1, amount: 1120.0, kind: 'purchase' },
  { id: 'tx-3', cardId: 'demo-enbd', date: offsetIsoDate(-8), merchant: 'Emirates Airlines (DXB)', category: 'Travel & Flights', txCount: 1, amount: 1840.0, kind: 'purchase' },
  { id: 'tx-4', cardId: 'demo-hsbc', date: offsetIsoDate(-1), merchant: 'Talabat UAE Food Delivery', category: 'Food & Dining', txCount: 9, amount: 865.4, kind: 'purchase' },
  { id: 'tx-5', cardId: 'demo-hsbc', date: offsetIsoDate(-3), merchant: 'Spinneys Dubai Marina', category: 'Groceries', txCount: 4, amount: 712.85, kind: 'purchase' },
  { id: 'tx-6', cardId: 'demo-enbd', date: offsetIsoDate(-6), merchant: 'Noon.com Marketplace', category: 'Shopping', txCount: 3, amount: 685.0, kind: 'purchase' },
  { id: 'tx-7', cardId: 'demo-adcb', date: offsetIsoDate(-2), merchant: 'ENOC / EPPCO Petrol Station', category: 'Fuel & Transport', txCount: 5, amount: 645.0, kind: 'purchase' },
  { id: 'tx-8', cardId: 'demo-adcb', date: offsetIsoDate(-4), merchant: 'Amazon.ae', category: 'Shopping', txCount: 4, amount: 548.2, kind: 'purchase' },
  { id: 'tx-9', cardId: 'demo-adcb', date: offsetIsoDate(-7), merchant: 'e& (Etisalat) Home Fiber', category: 'Subscriptions', txCount: 1, amount: 389.0, kind: 'purchase' },
  { id: 'tx-10', cardId: 'demo-enbd', date: offsetIsoDate(-10), merchant: 'Fitness First Dubai', category: 'Subscriptions', txCount: 1, amount: 399.0, kind: 'purchase' },
  { id: 'tx-11', cardId: 'demo-enbd', date: offsetIsoDate(-6), merchant: 'Salik Toll Auto-Topup', category: 'Fuel & Transport', txCount: 2, amount: 200.0, kind: 'purchase' },
  { id: 'tx-12', cardId: 'demo-adcb', date: offsetIsoDate(-9), merchant: 'Aster Pharmacy Dubai', category: 'Health & Medical', txCount: 2, amount: 318.6, kind: 'purchase' },
  { id: 'tx-13', cardId: 'demo-enbd', date: offsetIsoDate(-3), merchant: 'Paul Bakery & Restaurant', category: 'Food & Dining', txCount: 3, amount: 362.4, kind: 'purchase' },
  { id: 'tx-14', cardId: 'demo-hsbc', date: offsetIsoDate(-2), merchant: 'Careem Rides & Hala Taxi', category: 'Fuel & Transport', txCount: 6, amount: 274.5, kind: 'purchase' },
  { id: 'tx-15', cardId: 'demo-hsbc', date: offsetIsoDate(-12), merchant: 'Netflix UAE Standard', category: 'Subscriptions', txCount: 1, amount: 56.0, kind: 'purchase' },
  { id: 'tx-16', cardId: 'demo-hsbc', date: offsetIsoDate(-14), merchant: 'OSN+ Streaming', category: 'Subscriptions', txCount: 1, amount: 39.0, kind: 'purchase' },
  { id: 'tx-17', cardId: 'demo-adcb', date: offsetIsoDate(-13), merchant: 'Apple iCloud+ 2TB', category: 'Subscriptions', txCount: 1, amount: 36.99, kind: 'purchase' },
  { id: 'tx-18', cardId: 'demo-hsbc', date: offsetIsoDate(-10), merchant: 'Spotify Premium UAE', category: 'Subscriptions', txCount: 1, amount: 21.99, kind: 'purchase' },
  { id: 'tx-19', cardId: 'demo-hsbc', date: offsetIsoDate(-11), merchant: 'Amazon Prime UAE', category: 'Subscriptions', txCount: 1, amount: 16.0, kind: 'purchase' },

  // --- Merchant Refund (reduces Shopping & Net Purchases cleanly!) ---
  { id: 'tx-ref-1', cardId: 'demo-adcb', date: offsetIsoDate(-3), merchant: 'Amazon.ae (Item Return Refund)', category: 'Shopping', txCount: 1, amount: 140.0, kind: 'refund' },

  // --- Billed Monthly EMI Principal (1:1 with DEMO_EMIS) ---
  ...DEMO_EMIS.map((emi) => ({
    id: `tx-${emi.id}`,
    cardId: emi.cardId,
    date: offsetIsoDate(-10),
    merchant: emi.title,
    category: 'Installments',
    txCount: 1,
    amount: emi.monthlyAmount,
    kind: 'emi',
  })),

  // --- Finance & Bank Charges (1:1 with DEMO_FINANCE_CHARGES) ---
  ...DEMO_FINANCE_CHARGES.map((fc) => ({
    id: `tx-${fc.id}`,
    cardId: fc.cardId,
    date: fc.date,
    merchant: fc.label,
    category: 'Finance & Fees',
    txCount: 1,
    amount: fc.amount,
    kind: 'charge',
  })),

  // --- Card Repayments (Excluded from spending — prior statement settlements) ---
  { id: 'tx-pay-1', cardId: 'demo-adcb', date: offsetIsoDate(-18), merchant: 'Online Payment Received — Thank You', category: 'Card Repayments', txCount: 1, amount: 5200.0, kind: 'repayment' },
  { id: 'tx-pay-2', cardId: 'demo-enbd', date: offsetIsoDate(-16), merchant: 'AutoPay Credit Card Settlement', category: 'Card Repayments', txCount: 1, amount: 3450.0, kind: 'repayment' },
  { id: 'tx-pay-3', cardId: 'demo-hsbc', date: offsetIsoDate(-15), merchant: 'Online Payment Received — Thank You', category: 'Card Repayments', txCount: 1, amount: 1950.0, kind: 'repayment' },
];

// Export merchant rows directly from purchase transactions so Merchants table === Purchases!
export const DEMO_MERCHANTS = DEMO_TRANSACTIONS.filter((t) => t.kind === 'purchase').map((t) => ({
  id: t.id,
  merchant: t.merchant,
  category: t.category,
  cardId: t.cardId,
  txCount: t.txCount,
  amount: t.amount,
  lastDate: t.date,
}));

function _sumCardPeriod(cardId) {
  const rows = DEMO_TRANSACTIONS.filter((t) => t.cardId === cardId);
  const grossP = rows.filter((t) => t.kind === 'purchase').reduce((s, t) => s + toFils(t.amount), 0);
  const refunds = rows.filter((t) => t.kind === 'refund').reduce((s, t) => s + toFils(t.amount), 0);
  const emis = rows.filter((t) => t.kind === 'emi').reduce((s, t) => s + toFils(t.amount), 0);
  const charges = rows.filter((t) => t.kind === 'charge').reduce((s, t) => s + toFils(t.amount), 0);
  const unbilledEmi = DEMO_EMIS.filter((e) => e.cardId === cardId).reduce((s, e) => s + toFils(e.remainingPrincipal), 0);
  const netPurchases = Math.max(0, grossP - refunds);
  const periodExpenditure = netPurchases + emis + charges;
  return {
    netPurchases: fromFils(netPurchases),
    periodExpenditure: fromFils(periodExpenditure),
    unbilledEmi: fromFils(unbilledEmi),
    outstanding: fromFils(periodExpenditure + unbilledEmi),
    minDue: fromFils(Math.round(periodExpenditure * 0.05)),
  };
}

const _adcbTot = _sumCardPeriod('demo-adcb');
const _enbdTot = _sumCardPeriod('demo-enbd');
const _hsbcTot = _sumCardPeriod('demo-hsbc');

export const DEMO_CARDS = [
  {
    id: 'demo-adcb',
    bank: 'ADCB',
    name: 'Touchpoints Infinite (Sample)',
    last4: '4821',
    card_type: 'Visa',
    gradient: 'from-blue-700 via-blue-800 to-indigo-950',
    credit_limit: 40000,
    statement_due_date: offsetIsoDate(4),
    days_until_due: 4,
    statement_total_due: _adcbTot.periodExpenditure,
    statement_min_due: _adcbTot.minDue,
    unbilled_emi_principal: _adcbTot.unbilledEmi,
    statement_current_balance: _adcbTot.outstanding, // statement_total_due + unbilled EMI principal
    monthly_spend: _adcbTot.periodExpenditure,
  },
  {
    id: 'demo-enbd',
    bank: 'Emirates NBD',
    name: 'Skywards Signature (Sample)',
    last4: '7392',
    card_type: 'Visa',
    gradient: 'from-indigo-700 via-slate-800 to-slate-950',
    credit_limit: 30000,
    statement_due_date: offsetIsoDate(9),
    days_until_due: 9,
    statement_total_due: _enbdTot.periodExpenditure,
    statement_min_due: _enbdTot.minDue,
    unbilled_emi_principal: _enbdTot.unbilledEmi,
    statement_current_balance: _enbdTot.outstanding,
    monthly_spend: _enbdTot.periodExpenditure,
  },
  {
    id: 'demo-hsbc',
    bank: 'HSBC UAE',
    name: 'Live+ Cashback (Sample)',
    last4: '2156',
    card_type: 'Mastercard',
    gradient: 'from-slate-700 via-slate-800 to-blue-950',
    credit_limit: 20000,
    statement_due_date: offsetIsoDate(16),
    days_until_due: 16,
    statement_total_due: _hsbcTot.periodExpenditure,
    statement_min_due: _hsbcTot.minDue,
    unbilled_emi_principal: _hsbcTot.unbilledEmi,
    statement_current_balance: _hsbcTot.outstanding,
    monthly_spend: _hsbcTot.periodExpenditure,
  },
];

// 6-Month trend where Dec reconciles EXACTLY to current cycle totalPeriodExpenditure per card!
export const DEMO_MONTHLY_COMPARISON = [
  { month: 'Jul', 'demo-adcb': 5420.0, 'demo-enbd': 3680.0, 'demo-hsbc': 1890.0 },
  { month: 'Aug', 'demo-adcb': 5980.0, 'demo-enbd': 4120.0, 'demo-hsbc': 2110.0 },
  { month: 'Sep', 'demo-adcb': 6350.0, 'demo-enbd': 3890.0, 'demo-hsbc': 2450.0 },
  { month: 'Oct', 'demo-adcb': 5790.0, 'demo-enbd': 4490.0, 'demo-hsbc': 1980.0 },
  { month: 'Nov', 'demo-adcb': 6120.0, 'demo-enbd': 4050.0, 'demo-hsbc': 2190.0 },
  {
    month: 'Dec',
    'demo-adcb': _adcbTot.periodExpenditure,
    'demo-enbd': _enbdTot.periodExpenditure,
    'demo-hsbc': _hsbcTot.periodExpenditure,
  },
];

export const DEMO_SAVINGS_OPPORTUNITIES = [
  {
    id: 'sav-1',
    cardIds: ['demo-adcb', 'demo-enbd'],
    title: 'Pay Total Payment Due before the due date',
    category: 'Avoidable Bank Charges',
    estimatedMonthlyAed: 378.5,
    description:
      'In this sample statement, paying the full Total Payment Due on time avoids both retail interest (AED 148.50) and the late fee (AED 230.00). Setting 7-day calendar alerts helps prevent accidental late payments.',
  },
  {
    id: 'sav-2',
    cardIds: ['demo-adcb'],
    title: 'Review optional Credit Shield insurance add-on',
    category: 'Card Add-on Fee',
    estimatedMonthlyAed: 64.2,
    description:
      'Many UAE cardholders are enrolled in Credit Shield by default (~0.99% of statement balance). Calling your bank to opt out if unneeded removes this recurring monthly fee.',
  },
  {
    id: 'sav-3',
    cardIds: ['demo-hsbc'],
    title: 'Reduce foreign currency & DCC processing fees',
    category: 'FX Markup',
    estimatedMonthlyAed: 89.4,
    description:
      'Declining Dynamic Currency Conversion (paying in local currency instead of AED abroad) or using a low-FX card avoids ~3% bank processing fees seen in this sample.',
  },
  {
    id: 'sav-4',
    cardIds: ['demo-hsbc', 'demo-enbd'],
    title: 'Audit overlapping streaming subscriptions',
    category: 'Recurring Spend',
    estimatedMonthlyAed: 60.99,
    description:
      'Sample data shows multiple active streaming subscriptions (Netflix, OSN+, Spotify). Cancelling unused services cuts recurring monthly charges automatically.',
  },
];

/**
 * Single deterministic reconciliation engine for `/demo` and homepage preview.
 * Guarantees:
 *   categoryTotal === netPurchases (exact to 0.01 AED)
 *   totalMonthlyExpenditure === netPurchases + emiMonthly + financeTotal (exact to 0.01 AED)
 *   card filters and "Mark Paid" toggles recalculate every relevant metric cleanly.
 */
export function computeDemoScopeMetrics(selectedCardId = 'all', paidCardIds = {}) {
  const cards = selectedCardId === 'all' ? DEMO_CARDS : DEMO_CARDS.filter((c) => c.id === selectedCardId);
  const txs = selectedCardId === 'all' ? DEMO_TRANSACTIONS : DEMO_TRANSACTIONS.filter((t) => t.cardId === selectedCardId);
  const emis = selectedCardId === 'all' ? DEMO_EMIS : DEMO_EMIS.filter((e) => e.cardId === selectedCardId);
  const charges = selectedCardId === 'all' ? DEMO_FINANCE_CHARGES : DEMO_FINANCE_CHARGES.filter((f) => f.cardId === selectedCardId);
  const subs = selectedCardId === 'all' ? DEMO_SUBSCRIPTIONS : DEMO_SUBSCRIPTIONS.filter((s) => s.cardId === selectedCardId);
  const savings =
    selectedCardId === 'all'
      ? DEMO_SAVINGS_OPPORTUNITIES
      : DEMO_SAVINGS_OPPORTUNITIES.filter((s) => s.cardIds.includes(selectedCardId));

  let grossPurchasesFils = 0;
  let refundsFils = 0;
  let emiFils = 0;
  let financeFils = 0;
  let repaymentsFils = 0;
  const catFils = {};

  for (const tx of txs) {
    const f = toFils(tx.amount);
    if (tx.kind === 'purchase') {
      grossPurchasesFils += f;
      catFils[tx.category] = (catFils[tx.category] || 0) + f;
    } else if (tx.kind === 'refund') {
      refundsFils += f;
      catFils[tx.category] = Math.max(0, (catFils[tx.category] || 0) - f);
    } else if (tx.kind === 'emi') {
      emiFils += f;
    } else if (tx.kind === 'charge') {
      financeFils += f;
    } else if (tx.kind === 'repayment') {
      repaymentsFils += f;
    }
  }

  const netPurchasesFils = Math.max(0, grossPurchasesFils - refundsFils);
  const totalPeriodExpenditureFils = netPurchasesFils + emiFils + financeFils;

  // Category chart represents Net Consumer Purchases (reconciling 100% to netPurchases!)
  const categoryEntries = Object.entries(catFils)
    .filter(([, f]) => f > 0)
    .map(([name, f]) => ({
      name,
      value: fromFils(f),
      fils: f,
      color: DEMO_CATEGORY_COLORS[name] || '#64748b',
    }))
    .sort((a, b) => b.fils - a.fils);

  const categoryTotalFils = categoryEntries.reduce((s, e) => s + e.fils, 0);
  const categoryChartData = categoryEntries.map((e) => ({
    name: e.name,
    value: e.value,
    color: e.color,
    pct: categoryTotalFils > 0 ? Math.round((e.fils / categoryTotalFils) * 1000) / 10 : 0,
  }));

  // Cards & Paid toggle recalculation
  let totalDueFils = 0;
  let totalOutstandingFils = 0;
  let totalLimitFils = 0;
  for (const c of cards) {
    const isPaid = Boolean(paidCardIds[c.id]);
    const dueF = toFils(c.statement_total_due);
    const outF = toFils(c.statement_current_balance);
    totalDueFils += isPaid ? 0 : dueF;
    totalOutstandingFils += isPaid ? Math.max(0, outF - dueF) : outF;
    totalLimitFils += toFils(c.credit_limit);
  }

  const utilPct = totalLimitFils > 0 ? Math.round((totalOutstandingFils / totalLimitFils) * 1000) / 10 : 0;

  const monthlyComparisonData = DEMO_MONTHLY_COMPARISON.map((row) => {
    const total =
      selectedCardId === 'all'
        ? fromFils(toFils(row['demo-adcb']) + toFils(row['demo-enbd']) + toFils(row['demo-hsbc']))
        : row[selectedCardId] || 0;
    return { month: row.month, Spend: total };
  });

  const lastMonth = monthlyComparisonData[monthlyComparisonData.length - 1]?.Spend || 0;
  const prevMonth = monthlyComparisonData[monthlyComparisonData.length - 2]?.Spend || 1;
  const momDeltaPct = Math.round(((lastMonth - prevMonth) / prevMonth) * 1000) / 10;

  const subMonthly = fromFils(subs.reduce((s, x) => s + toFils(x.amount), 0));
  const savingsMonthly = fromFils(savings.reduce((s, x) => s + toFils(x.estimatedMonthlyAed), 0));

  return {
    cards,
    emis,
    charges,
    subs,
    savings,
    categoryChartData,
    monthlyComparisonData,
    kpis: {
      grossPurchases: fromFils(grossPurchasesFils),
      merchantRefunds: fromFils(refundsFils),
      netPurchases: fromFils(netPurchasesFils),
      categoryTotal: fromFils(categoryTotalFils),
      emiMonthly: fromFils(emiFils),
      financeTotal: fromFils(financeFils),
      repaymentsTotal: fromFils(repaymentsFils),
      monthlySpend: fromFils(totalPeriodExpenditureFils),
      totalDue: fromFils(totalDueFils),
      totalOutstanding: fromFils(totalOutstandingFils),
      totalLimit: fromFils(totalLimitFils),
      utilPct,
      subMonthly,
      savingsMonthly,
      momDeltaPct,
    },
  };
}
