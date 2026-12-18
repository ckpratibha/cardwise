/**
 * CardWise — Decimal-Safe UAE Salary & Savings Calculator Engine (100% Client-Side).
 *
 * All calculations execute locally in the browser using exact integer-fils arithmetic
 * (`Math.round(val * 100)`) to avoid IEEE-754 rounding drift.
 *
 * Guarantees:
 *   - Single unified budget model shared between Quick & Detailed modes (zero double-counting)
 *   - Zero division errors when income is 0
 *   - Distinguishes remittances sent for family support vs personal savings / investment
 *   - Keeps one-time expenses strictly separate from recurring monthly expenses
 *   - Never counts car loan, rent, utilities, or repayments in multiple groups
 */

export function toFils(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return 0;
  return Math.round(n * 100);
}

export function fromFils(fils) {
  return Math.round(fils) / 100;
}

export function round2(val) {
  const n = Number(val);
  if (!Number.isFinite(n)) return 0;
  return Math.round((n + Number.EPSILON) * 100) / 100;
}

export function safePos(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || n < 0) return 0;
  return n;
}

export function formatAed(val) {
  const n = round2(Number(val) || 0);
  return `AED ${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatCurrency(val, code = 'AED', rate = 1) {
  const converted = round2((Number(val) || 0) * (Number(rate) || 1));
  return `${code} ${converted.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function createEmptyBudget() {
  return {
    income: {
      salary: 0,
      spouseIncome: 0,
      additionalIncome: 0,
      rentalIncome: 0,
      freelanceIncome: 0,
      annualBonus: 0,
      includeBonusInMonthly: false,
    },
    housing: {
      rentMode: 'monthly', // 'monthly' | 'annual'
      rentAmount: 0,
      mortgage: 0,
      maintenance: 0,
      utilities: 0, // DEWA / SEWA / ADDC
      districtCooling: 0,
      internet: 0,
      gas: 0,
      otherHousing: 0,
    },
    dailyLiving: {
      groceries: 0,
      dining: 0,
      householdShopping: 0,
      mobile: 0,
      personalCare: 0,
      clothing: 0,
      entertainment: 0,
      subscriptions: 0,
      otherLifestyle: 0,
    },
    transportation: {
      fuel: 0,
      carLoan: 0,
      carInsuranceAnnual: 0,
      vehicleRegAnnual: 0,
      carMaintAnnual: 0,
      salik: 0,
      parking: 0,
      metroBus: 0,
      taxiRideHailing: 0,
    },
    familyEducation: {
      schoolFeesAnnual: 0,
      nursery: 0,
      schoolTransport: 0,
      booksUniformsAnnual: 0,
      childcare: 0,
      domesticHelp: 0,
      healthcare: 0,
      familySupport: 0,
    },
    financialCommitments: {
      personalLoanEmi: 0,
      creditCardDebtRepayment: 0,
      bnplInstalments: 0,
      otherCommitments: 0,
    },
    remittances: {
      monthlyRemittance: 0,
      transferCharges: 0,
      otherFamilyCommitments: 0,
      classification: 'family_support', // 'family_support' | 'personal_savings' | 'investment' | 'other_transfer'
    },
    annualIrregular: {
      flights: 0,
      visaRenewal: 0,
      holidays: 0,
      insuranceRenewals: 0,
      annualCardFees: 0,
      emergencyMisc: 0,
      otherAnnual: 0,
    },
    customExpenses: [], // [{ id, label, amount, frequency: 'monthly'|'quarterly'|'yearly'|'one_time', group }]
  };
}

/**
 * 100% fictional UAE example budget matching the classic AED 15,000 income / AED 12,500 expenses
 * benchmark (Monthly Surplus AED 2,500 | Annual AED 30,000 | 5-Year AED 150,000 | Savings Rate 16.67%).
 */
export function createSampleBudget() {
  const b = createEmptyBudget();
  b.income.salary = 15000;
  b.housing.rentMode = 'annual';
  b.housing.rentAmount = 54000; // AED 4,500 / month
  b.housing.utilities = 650;
  b.housing.internet = 350;
  b.dailyLiving.groceries = 1600;
  b.dailyLiving.dining = 900;
  b.dailyLiving.mobile = 200;
  b.dailyLiving.subscriptions = 150;
  b.dailyLiving.otherLifestyle = 450;
  b.transportation.fuel = 550;
  b.transportation.salik = 150;
  b.transportation.carLoan = 1200;
  b.remittances.monthlyRemittance = 1500;
  b.remittances.classification = 'family_support';
  b.annualIrregular.flights = 3600; // AED 300 / month
  // Sum: 4500 + 650 + 350 + 1600 + 900 + 200 + 150 + 450 + 550 + 150 + 1200 + 1500 + 300 = 12,500 EXACTLY!
  return b;
}

export function getMonthlyRent(housing) {
  const raw = safePos(housing?.rentAmount);
  if (housing?.rentMode === 'annual') {
    return round2(raw / 12);
  }
  return round2(raw);
}

export function convertFrequencyToMonthly(amount, frequency) {
  const amt = safePos(amount);
  const f = (frequency || 'monthly').toLowerCase();
  if (f === 'yearly' || f === 'annual') return round2(amt / 12);
  if (f === 'quarterly') return round2(amt / 3);
  if (f === 'one_time' || f === 'one-time') return 0;
  return round2(amt);
}

/**
 * Core calculation engine: computes exact monthly income, recurring monthly expenses,
 * category group totals, ratios, projections, remittance separation, and one-time totals.
 */
export function calculateBudgetSummary(budget) {
  const inc = budget?.income || {};
  const h = budget?.housing || {};
  const dl = budget?.dailyLiving || {};
  const tr = budget?.transportation || {};
  const fe = budget?.familyEducation || {};
  const fc = budget?.financialCommitments || {};
  const rem = budget?.remittances || {};
  const ann = budget?.annualIrregular || {};
  const customs = Array.isArray(budget?.customExpenses) ? budget.customExpenses : [];

  // 1. Recurring Monthly Income
  const bonusMonthly = inc.includeBonusInMonthly ? round2(safePos(inc.annualBonus) / 12) : 0;
  const incomeItems = [
    { key: 'salary', label: 'Monthly Take-Home Salary', amount: round2(safePos(inc.salary)) },
    { key: 'spouseIncome', label: 'Spouse Income', amount: round2(safePos(inc.spouseIncome)) },
    { key: 'additionalIncome', label: 'Additional Monthly Income', amount: round2(safePos(inc.additionalIncome)) },
    { key: 'rentalIncome', label: 'Rental Income', amount: round2(safePos(inc.rentalIncome)) },
    { key: 'freelanceIncome', label: 'Freelance Income', amount: round2(safePos(inc.freelanceIncome)) },
    ...(bonusMonthly > 0 ? [{ key: 'annualBonus', label: 'Annual Bonus (Monthly Equivalent)', amount: bonusMonthly }] : []),
  ].filter((x) => x.amount > 0);

  const totalIncomeFils = incomeItems.reduce((acc, x) => acc + toFils(x.amount), 0);
  const totalMonthlyIncome = fromFils(totalIncomeFils);

  // 2. Recurring Expense Line Items by Group (zero double-counting!)
  const monthlyRent = getMonthlyRent(h);
  const expenseItems = [];
  const pushExp = (groupKey, groupLabel, label, rawAmount, frequency = 'Monthly') => {
    const raw = round2(safePos(rawAmount));
    if (raw <= 0) return;
    const monthly = convertFrequencyToMonthly(raw, frequency);
    expenseItems.push({ groupKey, group: groupLabel, label, amount: raw, frequency, monthly });
  };

  // Housing
  pushExp('housing', 'Housing', h.rentMode === 'annual' ? 'Annual Rent' : 'Monthly Rent', h.rentAmount, h.rentMode === 'annual' ? 'Annual' : 'Monthly');
  pushExp('housing', 'Housing', 'Monthly Mortgage', h.mortgage, 'Monthly');
  pushExp('housing', 'Housing', 'Maintenance Charges', h.maintenance, 'Monthly');
  pushExp('housing', 'Housing', 'DEWA / SEWA / ADDC Utilities', h.utilities, 'Monthly');
  pushExp('housing', 'Housing', 'District Cooling', h.districtCooling, 'Monthly');
  pushExp('housing', 'Housing', 'Home Internet', h.internet, 'Monthly');
  pushExp('housing', 'Housing', 'Gas', h.gas, 'Monthly');
  pushExp('housing', 'Housing', 'Other Housing Expenses', h.otherHousing, 'Monthly');

  // Daily Living
  pushExp('daily_living', 'Daily Living', 'Groceries', dl.groceries, 'Monthly');
  pushExp('daily_living', 'Daily Living', 'Dining & Food Delivery', dl.dining, 'Monthly');
  pushExp('daily_living', 'Daily Living', 'Household Shopping', dl.householdShopping, 'Monthly');
  pushExp('daily_living', 'Daily Living', 'Mobile Phone', dl.mobile, 'Monthly');
  pushExp('daily_living', 'Daily Living', 'Personal Care', dl.personalCare, 'Monthly');
  pushExp('daily_living', 'Daily Living', 'Clothing', dl.clothing, 'Monthly');
  pushExp('daily_living', 'Daily Living', 'Entertainment', dl.entertainment, 'Monthly');
  pushExp('daily_living', 'Daily Living', 'Online Subscriptions', dl.subscriptions, 'Monthly');
  pushExp('daily_living', 'Daily Living', 'Other Lifestyle Expenses', dl.otherLifestyle, 'Monthly');

  // Transportation
  pushExp('transportation', 'Transportation', 'Fuel', tr.fuel, 'Monthly');
  pushExp('transportation', 'Transportation', 'Car Loan EMI', tr.carLoan, 'Monthly');
  pushExp('transportation', 'Transportation', 'Car Insurance', tr.carInsuranceAnnual, 'Annual');
  pushExp('transportation', 'Transportation', 'Vehicle Registration', tr.vehicleRegAnnual, 'Annual');
  pushExp('transportation', 'Transportation', 'Vehicle Maintenance', tr.carMaintAnnual, 'Annual');
  pushExp('transportation', 'Transportation', 'Salik', tr.salik, 'Monthly');
  pushExp('transportation', 'Transportation', 'Parking', tr.parking, 'Monthly');
  pushExp('transportation', 'Transportation', 'Metro & Bus', tr.metroBus, 'Monthly');
  pushExp('transportation', 'Transportation', 'Taxi & Ride-Hailing', tr.taxiRideHailing, 'Monthly');

  // Family & Education
  pushExp('family_education', 'Family & Education', 'School Fees', fe.schoolFeesAnnual, 'Annual');
  pushExp('family_education', 'Family & Education', 'Nursery', fe.nursery, 'Monthly');
  pushExp('family_education', 'Family & Education', 'School Transport', fe.schoolTransport, 'Monthly');
  pushExp('family_education', 'Family & Education', 'Books & Uniforms', fe.booksUniformsAnnual, 'Annual');
  pushExp('family_education', 'Family & Education', 'Childcare', fe.childcare, 'Monthly');
  pushExp('family_education', 'Family & Education', 'Domestic Help', fe.domesticHelp, 'Monthly');
  pushExp('family_education', 'Family & Education', 'Healthcare & Insurance', fe.healthcare, 'Monthly');
  pushExp('family_education', 'Family & Education', 'Family Support', fe.familySupport, 'Monthly');

  // Financial Commitments (note: carLoan is in Transportation and mortgage is in Housing — NEVER duplicated here!)
  pushExp('financial_commitments', 'Financial Commitments', 'Personal Loan EMI', fc.personalLoanEmi, 'Monthly');
  pushExp('financial_commitments', 'Financial Commitments', 'Credit Card Debt Repayments', fc.creditCardDebtRepayment, 'Monthly');
  pushExp('financial_commitments', 'Financial Commitments', 'Buy Now Pay Later Instalments', fc.bnplInstalments, 'Monthly');
  pushExp('financial_commitments', 'Financial Commitments', 'Other Financial Commitments', fc.otherCommitments, 'Monthly');

  // Remittances — distinguish family expense vs personal savings / investment transfer!
  const remClass = rem.classification || 'family_support';
  const isRemittancePersonalSavings = remClass === 'personal_savings' || remClass === 'investment';
  const remittanceSavingsMonthly = isRemittancePersonalSavings ? round2(safePos(rem.monthlyRemittance)) : 0;

  if (!isRemittancePersonalSavings) {
    pushExp('remittances', 'Remittances', 'Monthly Money Sent Home', rem.monthlyRemittance, 'Monthly');
  }
  pushExp('remittances', 'Remittances', 'Remittance Transfer Charges', rem.transferCharges, 'Monthly');
  pushExp('remittances', 'Remittances', 'Other Family Commitments', rem.otherFamilyCommitments, 'Monthly');

  // Annual & Irregular Provisions (converted /12 into monthly provisions)
  pushExp('annual_provisions', 'Annual Provisions', 'Annual Flight Tickets', ann.flights, 'Annual');
  pushExp('annual_provisions', 'Annual Provisions', 'Visa Renewal', ann.visaRenewal, 'Annual');
  pushExp('annual_provisions', 'Annual Provisions', 'Annual Holidays', ann.holidays, 'Annual');
  pushExp('annual_provisions', 'Annual Provisions', 'Insurance Renewals', ann.insuranceRenewals, 'Annual');
  pushExp('annual_provisions', 'Annual Provisions', 'Annual Credit Card Fees', ann.annualCardFees, 'Annual');
  pushExp('annual_provisions', 'Annual Provisions', 'Emergency Provisions', ann.emergencyMisc, 'Annual');
  pushExp('annual_provisions', 'Annual Provisions', 'Other Annual Expenses', ann.otherAnnual, 'Annual');

  // Custom expense rows (Monthly, Quarterly /3, Yearly /12, One-Time kept separate!)
  let oneTimeFils = 0;
  const groupLabelMap = {
    housing: 'Housing',
    daily_living: 'Daily Living',
    transportation: 'Transportation',
    family_education: 'Family & Education',
    financial_commitments: 'Financial Commitments',
    remittances: 'Remittances',
    annual_provisions: 'Annual Provisions',
  };
  customs.forEach((c) => {
    const amt = round2(safePos(c.amount));
    if (amt <= 0) return;
    const freq = (c.frequency || 'monthly').toLowerCase();
    const gKey = groupLabelMap[c.group] ? c.group : 'daily_living';
    const gLbl = groupLabelMap[gKey];
    if (freq === 'one_time' || freq === 'one-time') {
      oneTimeFils += toFils(amt);
      expenseItems.push({
        groupKey: gKey,
        group: gLbl,
        label: c.label || 'One-Time Expense',
        amount: amt,
        frequency: 'One-Time',
        monthly: 0,
      });
    } else {
      const fTitle = freq === 'yearly' || freq === 'annual' ? 'Annual' : freq === 'quarterly' ? 'Quarterly' : 'Monthly';
      pushExp(gKey, gLbl, c.label || 'Custom Expense', amt, fTitle);
    }
  });

  // Aggregate by 7 expense groups using exact integer fils
  const groupFils = {
    housing: 0,
    daily_living: 0,
    transportation: 0,
    family_education: 0,
    financial_commitments: 0,
    remittances: 0,
    annual_provisions: 0,
  };
  expenseItems.forEach((it) => {
    if (it.monthly > 0 && groupFils[it.groupKey] !== undefined) {
      groupFils[it.groupKey] += toFils(it.monthly);
    }
  });

  const totalExpensesFils = Object.values(groupFils).reduce((a, b) => a + b, 0);
  const totalMonthlyExpenses = fromFils(totalExpensesFils);

  // Surplus / Shortfall
  const monthlySurplusFils = totalIncomeFils - totalExpensesFils;
  const monthlySurplus = fromFils(monthlySurplusFils);
  const isShortfall = monthlySurplusFils < 0;

  // Separate local retained cash vs savings transferred abroad when remittance is personal_savings/investment
  const localCashAfterRemittanceSavings = fromFils(monthlySurplusFils - toFils(remittanceSavingsMonthly));

  // Ratios (zero-income safe!)
  const pctOfIncome = (val) =>
    totalMonthlyIncome > 0 ? round2((val / totalMonthlyIncome) * 100) : 0;

  const savingsRatePct = pctOfIncome(monthlySurplus);
  const annualSavings = round2(monthlySurplus * 12);
  const fiveYearSavings = round2(monthlySurplus * 60);
  const shortfallAmount = isShortfall ? round2(Math.abs(monthlySurplus)) : 0;
  const projectedAnnualShortfall = isShortfall ? round2(shortfallAmount * 12) : 0;
  const projectedFiveYearShortfall = isShortfall ? round2(shortfallAmount * 60) : 0;
  const expenseExcessPct =
    isShortfall && totalMonthlyIncome > 0
      ? round2(((totalMonthlyExpenses - totalMonthlyIncome) / totalMonthlyIncome) * 100)
      : null;
  const formattedExcessPct =
    expenseExcessPct !== null
      ? Number.isInteger(expenseExcessPct)
        ? String(expenseExcessPct)
        : expenseExcessPct.toFixed(1).replace(/\.0$/, '')
      : null;
  const shortfallExplanation = isShortfall
    ? totalMonthlyIncome > 0
      ? `Expenses exceed income by ${formattedExcessPct}% (${formatAed(shortfallAmount)}/month).`
      : `No monthly income entered; recorded monthly expenses total ${formatAed(totalMonthlyExpenses)}.`
    : '';

  const housingTotal = fromFils(groupFils.housing);
  const housingPct = pctOfIncome(housingTotal);

  // Total Debt Payments = Mortgage + Car Loan + Financial Commitments (no double counting!)
  const totalDebtMonthly = fromFils(
    toFils(safePos(h.mortgage)) +
      toFils(safePos(tr.carLoan)) +
      groupFils.financial_commitments
  );
  const debtPct = pctOfIncome(totalDebtMonthly);

  // Groups for visual distribution chart (reconciling 100% of income when surplus >= 0)
  const GROUP_COLORS = {
    housing: '#3b82f6', // Blue
    daily_living: '#6366f1',
    transportation: '#0ea5e9',
    family_education: '#a855f7',
    financial_commitments: '#f59e0b', // Amber attention
    remittances: '#ec4899',
    annual_provisions: '#64748b',
    remaining_savings: '#14b8a6', // Teal savings
  };

  const expenseGroups = [
    { key: 'housing', sectionId: 'housing', label: 'Housing', amount: fromFils(groupFils.housing), color: GROUP_COLORS.housing },
    { key: 'daily_living', sectionId: 'dailyLiving', label: 'Daily Living', amount: fromFils(groupFils.daily_living), color: GROUP_COLORS.daily_living },
    { key: 'transportation', sectionId: 'transportation', label: 'Transportation', amount: fromFils(groupFils.transportation), color: GROUP_COLORS.transportation },
    { key: 'family_education', sectionId: 'familyEducation', label: 'Family & Education', amount: fromFils(groupFils.family_education), color: GROUP_COLORS.family_education },
    { key: 'financial_commitments', sectionId: 'financialCommitments', label: 'Financial Commitments', amount: fromFils(groupFils.financial_commitments), color: GROUP_COLORS.financial_commitments },
    { key: 'remittances', sectionId: 'remittances', label: 'Remittances', amount: fromFils(groupFils.remittances), color: GROUP_COLORS.remittances },
    { key: 'annual_provisions', sectionId: 'annualIrregular', label: 'Annual Expense Provisions', amount: fromFils(groupFils.annual_provisions), color: GROUP_COLORS.annual_provisions },
  ].map((g) => ({ ...g, pctOfIncome: pctOfIncome(g.amount) }));

  const chartGroups = [
    ...expenseGroups,
    ...(!isShortfall && monthlySurplus > 0
      ? [
          {
            key: 'remaining_savings',
            sectionId: null,
            label: 'Remaining Potential Savings',
            amount: monthlySurplus,
            color: GROUP_COLORS.remaining_savings,
            pctOfIncome: savingsRatePct,
          },
        ]
      : []),
  ];

  // Quick-view synchronized totals (so Quick mode displays exact group totals when coming from Detailed mode)
  const quickSummary = {
    salary: round2(safePos(inc.salary)),
    additionalIncome: fromFils(
      toFils(safePos(inc.spouseIncome)) +
        toFils(safePos(inc.additionalIncome)) +
        toFils(safePos(inc.rentalIncome)) +
        toFils(safePos(inc.freelanceIncome)) +
        toFils(bonusMonthly)
    ),
    rentAndHousing: housingTotal,
    groceriesAndHousehold: fromFils(toFils(safePos(dl.groceries)) + toFils(safePos(dl.householdShopping))),
    utilitiesAndMobile: fromFils(
      toFils(safePos(h.utilities)) +
        toFils(safePos(h.districtCooling)) +
        toFils(safePos(h.internet)) +
        toFils(safePos(h.gas)) +
        toFils(safePos(dl.mobile))
    ),
    transportation: fromFils(groupFils.transportation),
    loansAndEmis: fromFils(groupFils.financial_commitments),
    remittances: round2(safePos(rem.monthlyRemittance)),
    otherExpenses: fromFils(
      toFils(safePos(dl.dining)) +
        toFils(safePos(dl.personalCare)) +
        toFils(safePos(dl.clothing)) +
        toFils(safePos(dl.entertainment)) +
        toFils(safePos(dl.subscriptions)) +
        toFils(safePos(dl.otherLifestyle)) +
        groupFils.family_education +
        groupFils.annual_provisions
    ),
  };

  return {
    totalMonthlyIncome,
    totalMonthlyExpenses,
    monthlySurplus,
    isShortfall,
    shortfallAmount,
    projectedAnnualShortfall,
    projectedFiveYearShortfall,
    expenseExcessPct,
    shortfallExplanation,
    savingsRatePct,
    annualSavings,
    fiveYearSavings,
    housingTotal,
    housingPct,
    monthlyRent,
    totalDebtMonthly,
    debtPct,
    remittanceSavingsMonthly,
    remittanceClassification: remClass,
    localCashAfterRemittanceSavings,
    oneTimeExpensesTotal: fromFils(oneTimeFils),
    incomeItems,
    expenseItems,
    expenseGroups,
    chartGroups,
    quickSummary,
  };
}

/**
 * Interactive What-If Simulator (never mutates original budget automatically).
 */
export function computeWhatIfScenario(summary, sim) {
  const incDelta = round2(
    safePos(sim.salaryIncrease) + safePos(sim.additionalIncome)
  );
  const expDelta = round2(
    safePos(sim.rentIncrease) -
      safePos(sim.rentReduction) +
      safePos(sim.newCarEmi) +
      safePos(sim.additionalLoan) -
      safePos(sim.reducedDining) -
      safePos(sim.reducedShopping) +
      safePos(sim.increasedRemittance) +
      Number(sim.customExpenseDelta || 0)
  );

  const newIncome = round2(Math.max(0, summary.totalMonthlyIncome + incDelta));
  const newExpenses = round2(Math.max(0, summary.totalMonthlyExpenses + expDelta));
  const newMonthlySavings = round2(newIncome - newExpenses);
  const monthlyDiff = round2(newMonthlySavings - summary.monthlySurplus);
  const annualDiff = round2(monthlyDiff * 12);
  const fiveYearDiff = round2(monthlyDiff * 60);
  const newSavingsRatePct = newIncome > 0 ? round2((newMonthlySavings / newIncome) * 100) : 0;

  return {
    incomeDelta: incDelta,
    expenseDelta: expDelta,
    newIncome,
    newExpenses,
    currentMonthlySavings: summary.monthlySurplus,
    newMonthlySavings,
    monthlyDiff,
    annualDiff,
    fiveYearDiff,
    newSavingsRatePct,
  };
}

/**
 * Savings Goal Calculator ("When can I achieve my goal?").
 * Zero investment return assumed by default; rounds months upward via Math.ceil.
 */
export function calculateSavingsGoal({
  name = 'Emergency Fund',
  targetAmount = 0,
  currentSavings = 0,
  monthlyContribution = 0,
  targetDate = '',
  availableMonthlySurplus = 0,
  today = new Date(),
}) {
  const target = round2(safePos(targetAmount));
  const current = round2(safePos(currentSavings));
  const contrib = round2(safePos(monthlyContribution));
  const remaining = round2(Math.max(0, target - current));
  const progressPct = target > 0 ? round2(Math.min(100, (current / target) * 100)) : current > 0 ? 100 : 0;
  const achieved = target > 0 && remaining === 0;

  let monthsRequired = null;
  let estimatedCompletionDate = null;
  let timelineLabel = 'Enter a monthly contribution';

  if (achieved) {
    monthsRequired = 0;
    timelineLabel = 'Goal already achieved';
  } else if (target <= 0) {
    timelineLabel = 'Enter a target amount';
  } else if (contrib > 0) {
    monthsRequired = Math.ceil(toFils(remaining) / toFils(contrib));
    const d = new Date(today.getFullYear(), today.getMonth() + monthsRequired, 1);
    estimatedCompletionDate = d.toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });
    const yrs = Math.floor(monthsRequired / 12);
    const remMo = monthsRequired % 12;
    timelineLabel =
      yrs > 0
        ? `${yrs} yr${yrs > 1 ? 's' : ''}${remMo > 0 ? ` ${remMo} mo` : ''} (${estimatedCompletionDate})`
        : `${monthsRequired} month${monthsRequired === 1 ? '' : 's'} (${estimatedCompletionDate})`;
  }

  let requiredMonthlyForTargetDate = null;
  let monthsUntilTargetDate = null;
  if (targetDate && remaining > 0) {
    const td = new Date(`${targetDate}T00:00:00`);
    if (!Number.isNaN(td.getTime())) {
      const mDiff = (td.getFullYear() - today.getFullYear()) * 12 + (td.getMonth() - today.getMonth());
      monthsUntilTargetDate = Math.max(1, mDiff);
      requiredMonthlyForTargetDate = round2(remaining / monthsUntilTargetDate);
    }
  }

  const exceedsSurplus = contrib > 0 && (availableMonthlySurplus <= 0 || contrib > availableMonthlySurplus);
  const surplusWarning =
    availableMonthlySurplus < 0
      ? 'Your expenses currently exceed your monthly income. Reduce expenses or increase income before committing to this contribution.'
      : exceedsSurplus
      ? `Your planned contribution (${formatAed(contrib)}) exceeds your available monthly surplus (${formatAed(Math.max(0, availableMonthlySurplus))}).`
      : '';

  return {
    name,
    targetAmount: target,
    currentSavings: current,
    monthlyContribution: contrib,
    remainingAmount: remaining,
    progressPct,
    achieved,
    monthsRequired,
    estimatedCompletionDate,
    timelineLabel,
    monthsUntilTargetDate,
    requiredMonthlyForTargetDate,
    exceedsSurplus,
    surplusWarning,
  };
}

/**
 * Emergency Fund Calculator (3 / 6 / 9 / 12 / Custom months of customer-selected essential expenses).
 */
export function calculateEmergencyFund({
  months = 6,
  essentialMonthlyExpenses = 0,
  existingSavings = 0,
  availableMonthlySurplus = 0,
}) {
  const m = Math.max(1, Math.min(36, Number(months) || 6));
  const ess = round2(safePos(essentialMonthlyExpenses));
  const cur = round2(safePos(existingSavings));
  const target = round2(ess * m);
  const remaining = round2(Math.max(0, target - cur));
  const monthsCoveredNow = ess > 0 ? round2(cur / ess) : 0;
  const monthsToReach =
    remaining === 0
      ? 0
      : availableMonthlySurplus > 0
      ? Math.ceil(toFils(remaining) / toFils(availableMonthlySurplus))
      : null;

  return {
    months: m,
    essentialMonthlyExpenses: ess,
    targetAmount: target,
    existingSavings: cur,
    remainingAmount: remaining,
    monthsCoveredNow,
    monthsToReach,
  };
}

/**
 * UAE Rent Cheque Planner (1, 2, 4, 6, 12, or custom cheques).
 * Separates refundable security deposit from upfront consumption moving costs.
 */
export function calculateRentChequePlan({
  annualRent = 0,
  numCheques = 4,
  firstPaymentDate = '',
  securityDeposit = 0,
  agencyCommission = 0,
  movingExpenses = 0,
  monthlyIncome = 0,
  customCheques = null, // optional [{ date, amount }]
}) {
  const rent = round2(safePos(annualRent));
  const count = Math.max(1, Math.min(12, parseInt(numCheques, 10) || 4));
  const deposit = round2(safePos(securityDeposit));
  const commission = round2(safePos(agencyCommission));
  const moving = round2(safePos(movingExpenses));

  const monthlyEquivalent = round2(rent / 12);
  const baseChequeAmt = rent > 0 ? round2(rent / count) : 0;
  const intervalMonths = Math.max(1, Math.round(12 / count));

  const startD = firstPaymentDate ? new Date(`${firstPaymentDate}T00:00:00`) : new Date();
  const validStart = Number.isNaN(startD.getTime()) ? new Date() : startD;

  let schedule = [];
  if (Array.isArray(customCheques) && customCheques.length === count) {
    schedule = customCheques.map((c, idx) => ({
      index: idx + 1,
      date: c.date || new Date(validStart.getFullYear(), validStart.getMonth() + idx * intervalMonths, validStart.getDate()).toISOString().slice(0, 10),
      amount: round2(safePos(c.amount)),
    }));
  } else {
    let runningFils = 0;
    const totalFils = toFils(rent);
    for (let i = 0; i < count; i++) {
      const dt = new Date(validStart.getFullYear(), validStart.getMonth() + i * intervalMonths, validStart.getDate());
      const amtFils = i === count - 1 ? Math.max(0, totalFils - runningFils) : toFils(baseChequeAmt);
      runningFils += amtFils;
      schedule.push({
        index: i + 1,
        date: dt.toISOString().slice(0, 10),
        amount: fromFils(amtFils),
      });
    }
  }

  const firstCheque = schedule[0]?.amount || 0;
  const nonRefundableUpfront = round2(commission + moving);
  const initialCashNeeded = round2(firstCheque + deposit + nonRefundableUpfront);
  const rentSalaryPct = monthlyIncome > 0 ? round2((monthlyEquivalent / monthlyIncome) * 100) : 0;

  return {
    annualRent: rent,
    numCheques: count,
    monthlyEquivalent,
    estimatedChequeAmount: baseChequeAmt,
    refundableDeposit: deposit,
    nonRefundableUpfront,
    initialCashNeeded,
    monthlyReserveRequired: monthlyEquivalent,
    rentSalaryPct,
    schedule,
  };
}

/**
 * Optional 50/30/20 Budgeting Method Comparison.
 * Never classifies family support, medical expenses, or contractual commitments as unnecessary wants!
 */
export function calculateBudgetRuleComparison(budget, summary, split = { needs: 50, wants: 30, savings: 20 }) {
  const inc = summary.totalMonthlyIncome;
  const dl = budget.dailyLiving || {};

  // Essential / Contractual Needs (includes housing, utilities, groceries, transport essentials, family/medical/education, debt, family remittances)
  const wantsMonthly = fromFils(
    toFils(safePos(dl.dining)) +
      toFils(safePos(dl.entertainment)) +
      toFils(safePos(dl.subscriptions)) +
      toFils(safePos(dl.clothing)) +
      toFils(safePos(dl.personalCare)) +
      toFils(safePos(dl.otherLifestyle)) +
      toFils(round2(safePos(budget.annualIrregular?.holidays) / 12))
  );
  const needsMonthly = round2(Math.max(0, summary.totalMonthlyExpenses - wantsMonthly));
  const savingsMonthly = round2(Math.max(0, summary.monthlySurplus));

  const pct = (v) => (inc > 0 ? round2((v / inc) * 100) : 0);

  return {
    needs: {
      targetPct: split.needs,
      targetAmount: round2((inc * split.needs) / 100),
      actualAmount: needsMonthly,
      actualPct: pct(needsMonthly),
    },
    wants: {
      targetPct: split.wants,
      targetAmount: round2((inc * split.wants) / 100),
      actualAmount: wantsMonthly,
      actualPct: pct(wantsMonthly),
    },
    savings: {
      targetPct: split.savings,
      targetAmount: round2((inc * split.savings) / 100),
      actualAmount: savingsMonthly,
      actualPct: pct(savingsMonthly),
    },
  };
}

/**
 * Generate up to 4 factual, neutral Smart Financial Insights strictly from customer inputs.
 */
export function generateSmartInsights(budget, summary, emergencyFund = null) {
  const out = [];
  if (summary.totalMonthlyIncome <= 0 && summary.totalMonthlyExpenses <= 0) {
    return out;
  }

  // 1. Shortfall OR Annual savings projection
  if (summary.isShortfall) {
    const excessPart =
      summary.expenseExcessPct !== null
        ? `by ${Number.isInteger(summary.expenseExcessPct) ? summary.expenseExcessPct : summary.expenseExcessPct.toFixed(1)}% (${formatAed(summary.shortfallAmount)}/month)`
        : `by ${formatAed(summary.shortfallAmount)}/month`;
    out.push({
      id: 'shortfall',
      tone: 'red',
      text: `Your expenses exceed income ${excessPart}, resulting in a projected annual shortfall of ${formatAed(summary.projectedAnnualShortfall)}.`,
      actionLabel: 'Adjust Expenses',
      actionTarget: 'expenses',
    });
  } else if (summary.monthlySurplus > 0) {
    out.push({
      id: 'annual_savings',
      tone: 'teal',
      text: `You could potentially save ${formatAed(summary.annualSavings)} annually (${summary.savingsRatePct.toFixed(1)}% of income) if your income and expenses remain unchanged.`,
      actionLabel: 'Set Savings Goal',
      actionTarget: 'goal',
    });
  }

  // 2. Housing share
  if (summary.housingTotal > 0 && summary.totalMonthlyIncome > 0) {
    out.push({
      id: 'housing_share',
      tone: summary.housingPct > 35 ? 'amber' : 'blue',
      text: `Your housing & utilities expenses represent ${summary.housingPct.toFixed(1)}% of your monthly income (${formatAed(summary.housingTotal)}/month).`,
      actionLabel: 'Review Housing',
      actionTarget: 'housing',
    });
  }

  // 3. Dining / Lifestyle 15% illustrative check
  const dining = safePos(budget?.dailyLiving?.dining);
  if (dining >= 200) {
    const freed = round2(dining * 0.15);
    out.push({
      id: 'dining_check',
      tone: 'blue',
      text: `Reducing dining and food delivery expenses by 15% would free up ${formatAed(freed)} per month (${formatAed(freed * 12)}/year).`,
      actionLabel: 'Explore Savings',
      actionTarget: 'whatif',
    });
  }

  // 4. Emergency fund coverage OR Debt ratio
  if (emergencyFund && emergencyFund.existingSavings > 0 && emergencyFund.essentialMonthlyExpenses > 0 && out.length < 4) {
    out.push({
      id: 'emergency_coverage',
      tone: emergencyFund.monthsCoveredNow >= 3 ? 'teal' : 'amber',
      text: `Your current emergency savings could cover ${emergencyFund.monthsCoveredNow.toFixed(1)} months of your selected essential expenses.`,
      actionLabel: 'Explore Savings',
      actionTarget: 'emergency',
    });
  } else if (summary.debtPct > 0 && out.length < 4) {
    out.push({
      id: 'debt_ratio',
      tone: summary.debtPct > 30 ? 'amber' : 'blue',
      text: `Your monthly loan and EMI commitments represent ${summary.debtPct.toFixed(1)}% of your monthly income (${formatAed(summary.totalDebtMonthly)}/month).`,
      actionLabel: 'Adjust Expenses',
      actionTarget: 'financialCommitments',
    });
  }

  return out.slice(0, 4);
}

/**
 * Inspect whether any combined Quick Calculator field already has detailed sub-items
 * populated so Quick edits NEVER silently wipe detailed expenses (car EMI, insurance,
 * utilities, school fees, annual provisions, etc.).
 */
export function detectDetailedBreakdowns(budget) {
  const inc = budget?.income || {};
  const h = budget?.housing || {};
  const dl = budget?.dailyLiving || {};
  const tr = budget?.transportation || {};
  const fe = budget?.familyEducation || {};
  const fc = budget?.financialCommitments || {};
  const ann = budget?.annualIrregular || {};
  const customs = Array.isArray(budget?.customExpenses) ? budget.customExpenses : [];

  const bonusMo = inc.includeBonusInMonthly ? round2(safePos(inc.annualBonus) / 12) : 0;

  const additionalIncomeHasDetailed =
    safePos(inc.spouseIncome) > 0 ||
    safePos(inc.rentalIncome) > 0 ||
    safePos(inc.freelanceIncome) > 0 ||
    bonusMo > 0;

  const housingHasExtra =
    safePos(h.mortgage) > 0 ||
    safePos(h.maintenance) > 0 ||
    safePos(h.otherHousing) > 0;

  const groceriesHasDetailed = safePos(dl.householdShopping) > 0;

  const utilitiesMobileHasDetailed =
    safePos(h.districtCooling) > 0 ||
    safePos(h.internet) > 0 ||
    safePos(h.gas) > 0 ||
    safePos(dl.mobile) > 0;

  const transportHasDetailed =
    safePos(tr.carLoan) > 0 ||
    safePos(tr.carInsuranceAnnual) > 0 ||
    safePos(tr.vehicleRegAnnual) > 0 ||
    safePos(tr.carMaintAnnual) > 0 ||
    safePos(tr.salik) > 0 ||
    safePos(tr.parking) > 0 ||
    safePos(tr.metroBus) > 0 ||
    safePos(tr.taxiRideHailing) > 0;

  const loansHasDetailed =
    safePos(fc.creditCardDebtRepayment) > 0 ||
    safePos(fc.bnplInstalments) > 0 ||
    safePos(fc.otherCommitments) > 0;

  const otherHasDetailed =
    safePos(dl.dining) > 0 ||
    safePos(dl.personalCare) > 0 ||
    safePos(dl.clothing) > 0 ||
    safePos(dl.entertainment) > 0 ||
    safePos(dl.subscriptions) > 0 ||
    safePos(fe.schoolFeesAnnual) > 0 ||
    safePos(fe.nursery) > 0 ||
    safePos(fe.schoolTransport) > 0 ||
    safePos(fe.booksUniformsAnnual) > 0 ||
    safePos(fe.childcare) > 0 ||
    safePos(fe.domesticHelp) > 0 ||
    safePos(fe.healthcare) > 0 ||
    safePos(fe.familySupport) > 0 ||
    safePos(ann.flights) > 0 ||
    safePos(ann.visaRenewal) > 0 ||
    safePos(ann.holidays) > 0 ||
    safePos(ann.insuranceRenewals) > 0 ||
    safePos(ann.annualCardFees) > 0 ||
    safePos(ann.emergencyMisc) > 0 ||
    safePos(ann.otherAnnual) > 0 ||
    customs.length > 0;

  return {
    additionalIncome: additionalIncomeHasDetailed,
    housingExtra: housingHasExtra,
    groceries: groceriesHasDetailed,
    utilitiesMobile: utilitiesMobileHasDetailed,
    transport: transportHasDetailed,
    loans: loansHasDetailed,
    other: otherHasDetailed,
  };
}

/**
 * Safe non-destructive Quick Calculator updater.
 * - For simple users with NO detailed breakdown in the targeted group, sets the single
 *   primary field directly without resetting any other fields.
 * - When a detailed breakdown already exists, returns `budget` untouched so detailed
 *   entries (car EMI, insurance, registration, Salik, utilities, school fees, annual
 *   provisions, etc.) can NEVER be silently zeroed out.
 */
export function applyQuickGroupUpdate(budget, groupKey, rawValue) {
  const val = round2(safePos(rawValue));
  const flags = detectDetailedBreakdowns(budget);
  if (flags[groupKey]) {
    return budget;
  }

  switch (groupKey) {
    case 'additionalIncome':
      return {
        ...budget,
        income: { ...budget.income, additionalIncome: val },
      };
    case 'groceries':
      return {
        ...budget,
        dailyLiving: { ...budget.dailyLiving, groceries: val },
      };
    case 'utilitiesMobile':
      return {
        ...budget,
        housing: { ...budget.housing, utilities: val },
      };
    case 'transport':
      return {
        ...budget,
        transportation: { ...budget.transportation, fuel: val },
      };
    case 'loans':
      return {
        ...budget,
        financialCommitments: { ...budget.financialCommitments, personalLoanEmi: val },
      };
    case 'other':
      return {
        ...budget,
        dailyLiving: { ...budget.dailyLiving, otherLifestyle: val },
      };
    default:
      return budget;
  }
}

/**
 * Determine whether the user has entered meaningful custom inputs that warrant
 * a confirmation before replacing with sample data or resetting the calculator.
 */
export function hasMeaningfulCustomValues(budget, isSampleActive = false) {
  if (isSampleActive) return false;
  const s = calculateBudgetSummary(budget);
  return (
    s.totalMonthlyIncome > 0 ||
    s.totalMonthlyExpenses > 0 ||
    s.oneTimeExpensesTotal > 0 ||
    s.remittanceSavingsMonthly > 0 ||
    safePos(budget?.income?.annualBonus) > 0 ||
    (Array.isArray(budget?.customExpenses) && budget.customExpenses.length > 0)
  );
}
