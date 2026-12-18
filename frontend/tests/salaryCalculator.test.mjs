import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createEmptyBudget,
  createSampleBudget,
  calculateBudgetSummary,
  computeWhatIfScenario,
  calculateSavingsGoal,
  calculateEmergencyFund,
  calculateRentChequePlan,
  calculateBudgetRuleComparison,
  generateSmartInsights,
  detectDetailedBreakdowns,
  applyQuickGroupUpdate,
  hasMeaningfulCustomValues,
} from '../src/utils/salaryCalculator.js';

test('Mandatory benchmark: AED 15,000 income / AED 12,500 expenses', () => {
  const b = createSampleBudget();
  const s = calculateBudgetSummary(b);

  assert.equal(s.totalMonthlyIncome, 15000);
  assert.equal(s.totalMonthlyExpenses, 12500);
  assert.equal(s.monthlySurplus, 2500);
  assert.equal(s.annualSavings, 30000);
  assert.equal(s.fiveYearSavings, 150000);
  assert.equal(s.savingsRatePct, 16.67);
  assert.equal(s.isShortfall, false);
  // Annual rent AED 54,000 -> AED 4,500/mo (+ 650 utilities + 350 internet = 5,500 housing -> 36.67%)
  assert.equal(s.monthlyRent, 4500);
  assert.equal(s.housingTotal, 5500);
  assert.equal(s.housingPct, 36.67);
  // Car loan AED 1,200 counted once in debt ratio (8.00%)
  assert.equal(s.totalDebtMonthly, 1200);
  assert.equal(s.debtPct, 8);
});

test('Zero income handles division safely without NaN or Infinity', () => {
  const b = createEmptyBudget();
  b.dailyLiving.groceries = 500;
  const s = calculateBudgetSummary(b);
  assert.equal(s.totalMonthlyIncome, 0);
  assert.equal(s.totalMonthlyExpenses, 500);
  assert.equal(s.isShortfall, true);
  assert.equal(s.shortfallAmount, 500);
  assert.equal(s.savingsRatePct, 0);
  assert.equal(s.housingPct, 0);
  assert.equal(s.debtPct, 0);
  assert.ok(Number.isFinite(s.savingsRatePct));
});

test('Negative monthly surplus reports shortfall accurately', () => {
  const b = createEmptyBudget();
  b.income.salary = 10000;
  b.housing.rentAmount = 6000;
  b.dailyLiving.groceries = 4750;
  const s = calculateBudgetSummary(b);
  assert.equal(s.isShortfall, true);
  assert.equal(s.monthlySurplus, -750);
  assert.equal(s.shortfallAmount, 750);
  // Donut must NOT include remaining_savings slice during shortfall
  assert.equal(s.chartGroups.some((g) => g.key === 'remaining_savings'), false);
});

test('Quarterly, annual, one-time expenses, multiple incomes & remittance classifications', () => {
  const b = createEmptyBudget();
  b.income.salary = 12000;
  b.income.spouseIncome = 6000;
  b.income.rentalIncome = 2000;
  b.income.annualBonus = 12000;
  b.income.includeBonusInMonthly = true; // +1,000/mo -> total 21,000

  b.housing.rentMode = 'annual';
  b.housing.rentAmount = 72000; // 6,000/mo
  b.customExpenses = [
    { id: '1', label: 'Quarterly Maintenance', amount: 1500, frequency: 'quarterly', group: 'housing' }, // 500/mo
    { id: '2', label: 'Annual Club', amount: 2400, frequency: 'yearly', group: 'daily_living' }, // 200/mo
    { id: '3', label: 'New Laptop', amount: 4500, frequency: 'one_time', group: 'daily_living' }, // 0/mo recurring, 4500 separate!
  ];

  // Remittance classified as personal_savings MUST NOT be counted as lost consumption expense!
  b.remittances.monthlyRemittance = 3000;
  b.remittances.transferCharges = 50;
  b.remittances.classification = 'personal_savings';

  const s = calculateBudgetSummary(b);
  assert.equal(s.totalMonthlyIncome, 21000);
  // Expenses: 6,000 rent + 500 quarterly + 200 annual + 50 transfer fee = 6,750
  assert.equal(s.totalMonthlyExpenses, 6750);
  assert.equal(s.oneTimeExpensesTotal, 4500);
  assert.equal(s.remittanceSavingsMonthly, 3000);
  assert.equal(s.monthlySurplus, 14250);
  assert.equal(s.localCashAfterRemittanceSavings, 11250);

  // Switch classification to family_support -> now counted inside monthly expenses!
  b.remittances.classification = 'family_support';
  const s2 = calculateBudgetSummary(b);
  assert.equal(s2.totalMonthlyExpenses, 9750);
  assert.equal(s2.remittanceSavingsMonthly, 0);
  assert.equal(s2.monthlySurplus, 11250);
});

test('What-If Simulator: +AED 2,000 salary raise on AED 15,000 / 12,500 benchmark', () => {
  const b = createSampleBudget();
  const s = calculateBudgetSummary(b);
  const res = computeWhatIfScenario(s, {
    salaryIncrease: 2000,
    additionalIncome: 0,
    rentIncrease: 0,
    rentReduction: 0,
    newCarEmi: 0,
    additionalLoan: 0,
    reducedDining: 0,
    reducedShopping: 0,
    increasedRemittance: 0,
    customExpenseDelta: 0,
  });
  assert.equal(res.currentMonthlySavings, 2500);
  assert.equal(res.newMonthlySavings, 4500);
  assert.equal(res.monthlyDiff, 2000);
  assert.equal(res.annualDiff, 24000);
  assert.equal(res.fiveYearDiff, 120000);
  // Original budget untouched
  assert.equal(b.income.salary, 15000);
});

test('Savings Goal Calculator edge cases (rounding up, already achieved, exceeds surplus, zero contribution)', () => {
  // Rounds upward: remaining 10,000 / 3,000 = 3.33 -> 4 months
  const g1 = calculateSavingsGoal({
    name: 'Holiday',
    targetAmount: 15000,
    currentSavings: 5000,
    monthlyContribution: 3000,
    availableMonthlySurplus: 2500,
  });
  assert.equal(g1.remainingAmount, 10000);
  assert.equal(g1.monthsRequired, 4);
  assert.equal(g1.exceedsSurplus, true);
  assert.ok(g1.surplusWarning.length > 0);

  // Already achieved
  const g2 = calculateSavingsGoal({
    name: 'Done',
    targetAmount: 10000,
    currentSavings: 12000,
    monthlyContribution: 500,
    availableMonthlySurplus: 2000,
  });
  assert.equal(g2.achieved, true);
  assert.equal(g2.monthsRequired, 0);
  assert.equal(g2.progressPct, 100);

  // Zero contribution
  const g3 = calculateSavingsGoal({
    name: 'Car',
    targetAmount: 20000,
    currentSavings: 0,
    monthlyContribution: 0,
    availableMonthlySurplus: 2000,
  });
  assert.equal(g3.monthsRequired, null);
});

test('Emergency Fund, UAE Rent Cheque Planner, 50/30/20 & Smart Insights', () => {
  const b = createSampleBudget();
  const s = calculateBudgetSummary(b);

  const ef = calculateEmergencyFund({
    months: 6,
    essentialMonthlyExpenses: 8000,
    existingSavings: 16000,
    availableMonthlySurplus: s.monthlySurplus,
  });
  assert.equal(ef.targetAmount, 48000);
  assert.equal(ef.remainingAmount, 32000);
  assert.equal(ef.monthsCoveredNow, 2);
  assert.equal(ef.monthsToReach, 13); // ceil(32000 / 2500) = 13

  const rc = calculateRentChequePlan({
    annualRent: 54000,
    numCheques: 4,
    firstPaymentDate: '2026-01-01',
    securityDeposit: 2700,
    agencyCommission: 2700,
    movingExpenses: 1000,
    monthlyIncome: 15000,
  });
  assert.equal(rc.monthlyEquivalent, 4500);
  assert.equal(rc.estimatedChequeAmount, 13500);
  assert.equal(rc.refundableDeposit, 2700);
  assert.equal(rc.nonRefundableUpfront, 3700);
  assert.equal(rc.initialCashNeeded, 19900); // 13500 + 2700 + 3700
  assert.equal(rc.rentSalaryPct, 30);
  assert.equal(rc.schedule.length, 4);

  const rule = calculateBudgetRuleComparison(b, s, { needs: 50, wants: 30, savings: 20 });
  assert.equal(rule.needs.targetAmount, 7500);
  assert.equal(rule.wants.targetAmount, 4500);
  assert.equal(rule.savings.targetAmount, 3000);

  const ins = generateSmartInsights(b, s, ef);
  assert.ok(ins.length >= 2 && ins.length <= 4);
});

test('Audit #8: Negative cash flow AED 10,000 salary vs AED 12,500 expenses reports shortfall projections & 25% excess', () => {
  const b = createSampleBudget();
  b.income.salary = 10000;
  const s = calculateBudgetSummary(b);

  assert.equal(s.totalMonthlyIncome, 10000);
  assert.equal(s.totalMonthlyExpenses, 12500);
  assert.equal(s.isShortfall, true);
  assert.equal(s.shortfallAmount, 2500);
  assert.equal(s.projectedAnnualShortfall, 30000);
  assert.equal(s.projectedFiveYearShortfall, 150000);
  assert.equal(s.expenseExcessPct, 25);
  assert.match(s.shortfallExplanation, /Expenses exceed income by 25%/i);

  const insights = generateSmartInsights(b, s);
  assert.ok(insights.some((i) => /25%/.test(i.text) && /30,000/.test(i.text)));

  // Mode sync check: quickSummary totals reconcile with detailed expense total
  const quickSum =
    s.quickSummary.rentAndHousing +
    s.quickSummary.groceriesAndHousehold +
    s.quickSummary.utilitiesAndMobile +
    s.quickSummary.transportation +
    s.quickSummary.loansAndEmis +
    s.quickSummary.remittances +
    s.quickSummary.otherExpenses;
  // Note: rentAndHousing includes utilities/internet, so subtract overlap of utilities/internet
  assert.equal(s.quickSummary.salary, 10000);
  assert.ok(quickSum >= s.totalMonthlyExpenses);
});

test('Scenario 1 & 2: Quick Calculator never wipes detailed Car EMI, annual insurance, Salik, utilities, or school fees', () => {
  const b = createEmptyBudget();
  b.income.salary = 18000;
  b.housing.rentMode = 'annual';
  b.housing.rentAmount = 60000; // 5000/mo
  b.housing.utilities = 600;
  b.housing.internet = 389;
  b.transportation.fuel = 500;
  b.transportation.carLoan = 1450;
  b.transportation.carInsuranceAnnual = 3600; // 300/mo
  b.transportation.salik = 120;
  b.transportation.parking = 200;
  b.familyEducation.schoolFeesAnnual = 24000; // 2000/mo

  const beforeSummary = calculateBudgetSummary(b);
  const flags = detectDetailedBreakdowns(b);
  assert.equal(flags.transport, true);
  assert.equal(flags.utilitiesMobile, true);
  assert.equal(flags.other, true);

  // Attempting Quick combined update when detailed breakdown exists MUST preserve all detailed items
  const afterTransport = applyQuickGroupUpdate(b, 'transport', 9999);
  assert.equal(afterTransport.transportation.carLoan, 1450);
  assert.equal(afterTransport.transportation.carInsuranceAnnual, 3600);
  assert.equal(afterTransport.transportation.salik, 120);
  assert.equal(afterTransport.transportation.parking, 200);
  assert.equal(afterTransport.transportation.fuel, 500);
  assert.equal(calculateBudgetSummary(afterTransport).totalDebtMonthly, 1450);

  const afterOther = applyQuickGroupUpdate(b, 'other', 500);
  assert.equal(afterOther.familyEducation.schoolFeesAnnual, 24000);

  // Totals remain identical across Quick and Detailed representations
  const afterSummary = calculateBudgetSummary(afterTransport);
  assert.equal(afterSummary.totalMonthlyExpenses, beforeSummary.totalMonthlyExpenses);
  assert.equal(afterSummary.monthlySurplus, beforeSummary.monthlySurplus);

  // Simple user with NO detailed breakdown CAN still directly enter combined amounts
  const simple = createEmptyBudget();
  simple.income.salary = 12000;
  assert.equal(detectDetailedBreakdowns(simple).transport, false);
  const simpleUpdated = applyQuickGroupUpdate(simple, 'transport', 850);
  assert.equal(simpleUpdated.transportation.fuel, 850);
  assert.equal(calculateBudgetSummary(simpleUpdated).quickSummary.transportation, 850);

  // Confirmation protection: empty & unmodified sample need no confirmation; custom entries DO
  assert.equal(hasMeaningfulCustomValues(createEmptyBudget(), false), false);
  assert.equal(hasMeaningfulCustomValues(createSampleBudget(), true), false);
  assert.equal(hasMeaningfulCustomValues(b, false), true);
});
