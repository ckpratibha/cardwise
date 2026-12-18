import React, { useState, useEffect, useMemo, useRef } from 'react';
import {
  Calculator,
  CheckCircle2,
  Sparkles,
  RotateCcw,
  ChevronDown,
  ChevronUp,
  Plus,
  Trash2,
  Download,
  FileSpreadsheet,
  Share2,
  ShieldCheck,
  AlertTriangle,
  ArrowRight,
  Sliders,
  Target,
  Shield,
  Home,
  Globe2,
  PieChart as PieChartIcon,
  BarChart3,
  Wallet,
  Car,
  Users,
  CreditCard,
  Send,
  CalendarDays,
  ShoppingCart,
  HelpCircle,
  BookmarkCheck,
  Info,
} from 'lucide-react';
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
  BarChart,
  Bar,
  XAxis,
  YAxis,
} from 'recharts';
import FreeToolsLayout from '../components/FreeToolsLayout';
import ShareBudgetSummaryModal from '../components/ShareBudgetSummaryModal';
import { trackConversionEvent } from '../utils/analytics';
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
  formatAed,
  formatCurrency,
  round2,
  safePos,
} from '../utils/salaryCalculator';

const LOCAL_SAVE_KEY = 'cardwise_uae_salary_calc_v1';

const CURRENCY_OPTIONS = [
  { code: 'AED', name: 'UAE Dirham' },
  { code: 'INR', name: 'Indian Rupee' },
  { code: 'PKR', name: 'Pakistani Rupee' },
  { code: 'PHP', name: 'Philippine Peso' },
  { code: 'BDT', name: 'Bangladeshi Taka' },
  { code: 'NPR', name: 'Nepalese Rupee' },
  { code: 'LKR', name: 'Sri Lankan Rupee' },
  { code: 'EGP', name: 'Egyptian Pound' },
  { code: 'USD', name: 'US Dollar' },
  { code: 'EUR', name: 'Euro' },
  { code: 'GBP', name: 'British Pound' },
  { code: 'SAR', name: 'Saudi Riyal' },
];

const GOAL_PRESETS = [
  'Emergency Fund',
  'New Car',
  'House Down Payment',
  'Wedding',
  'Holiday',
  "Children's Education",
  'Retirement',
  'Custom Goal',
];

const SALARY_FAQS = [
  {
    q: 'How much can I save with an AED 5,000 salary in the UAE?',
    a: 'Savings depend heavily on whether accommodation, transport, or utilities are shared or employer-provided. For example, in an illustrative scenario with AED 5,000 monthly take-home pay and AED 3,900 in combined shared rent, groceries, mobile, transport, and remittance expenses, remaining potential savings would be AED 1,100/month (22% savings rate, or AED 13,200/year). Enter your actual numbers above to test your own situation.',
  },
  {
    q: 'How much can I save with an AED 10,000 salary in the UAE?',
    a: 'In a hypothetical single-resident scenario earning AED 10,000/month with AED 3,200 monthly rent equivalent, AED 2,400 daily living & utilities, AED 900 transport, and AED 1,500 family support (AED 8,000 total expenses), potential savings would be AED 2,000/month (20%, or AED 24,000/year). Actual results vary significantly by emirate, housing choice, and family commitments.',
  },
  {
    q: 'How much can I save with an AED 15,000 salary in the UAE?',
    a: 'Using our fictional sample budget (AED 15,000 monthly income and AED 12,500 monthly expenses including AED 54,000/year rent, groceries, car EMI, utilities, remittance, and annual flight provision), potential savings equal AED 2,500/month (16.67% savings rate, AED 30,000/year, or AED 150,000 over 5 years assuming constant income and expenses).',
  },
  {
    q: 'How do I calculate annual UAE rent as a monthly expense?',
    a: 'Divide your total annual rent contract (Ejari / Tawtheeq) by 12. Even if you pay in 1, 2, or 4 post-dated cheques, setting aside 1/12th of your annual rent every month prevents cheque-month cash-flow shocks. Toggle "Annual" next to Rent & Housing above to convert automatically.',
  },
  {
    q: 'How do I plan my emergency fund in the UAE?',
    a: 'Start by adding up only your essential monthly commitments (rent, utilities, groceries, transport, school fees, healthcare, and loan EMIs), then multiply by 3 to 6 months — or 9 to 12 months if you support dependents or have variable income. Use the Emergency Fund Planner below to test different scenarios.',
  },
  {
    q: 'Is the UAE Salary & Savings Calculator really free?',
    a: 'Yes. All planning features, live charts, what-if simulations, PDF Budget Reports, Excel Budget Planners, and privacy-safe summary images are completely free with no registration required.',
  },
  {
    q: 'Is my salary or expense information stored anywhere?',
    a: 'No. Every calculation runs locally inside your browser and nothing is saved unless you click "Save Locally" (which stores data strictly in your own browser storage until you click Clear My Data) or explicitly save budgets into a signed-in CardWise account. Your salary, expenses, and remittance amounts are never sent to analytics, URLs, or third-party servers. If you download a PDF or Excel report, it is generated transiently in server memory over HTTPS (Cache-Control: no-store) and never saved.',
  },
];

function MoneyInput({
  id,
  label,
  value,
  onChange,
  hint = '',
  sliderMax = 0,
  step = 50,
  rightAddon = null,
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="text-xs font-semibold text-slate-200">
          {label}
        </label>
        {rightAddon}
      </div>
      <div className="relative flex items-center">
        <span className="absolute left-3 text-xs font-bold text-slate-400 pointer-events-none select-none">
          AED
        </span>
        <input
          id={id}
          type="number"
          min="0"
          step="any"
          inputMode="decimal"
          value={value === 0 ? '' : value}
          placeholder="0"
          onChange={(e) => {
            const raw = e.target.value;
            onChange(raw === '' ? 0 : Math.max(0, Number(raw) || 0));
          }}
          className="w-full min-h-[44px] bg-slate-950/90 border border-slate-700/90 focus:border-blue-500 rounded-xl pl-12 pr-3.5 text-sm font-mono font-semibold text-white placeholder-slate-600 focus:outline-none focus:ring-2 focus:ring-blue-500/25 transition"
        />
      </div>
      {sliderMax > 0 && (
        <input
          type="range"
          min="0"
          max={sliderMax}
          step={step}
          aria-label={`${label} slider`}
          value={Math.min(sliderMax, safePos(value))}
          onChange={(e) => onChange(Number(e.target.value) || 0)}
          className="w-full accent-blue-500 h-1.5 bg-slate-800 rounded-lg cursor-pointer"
        />
      )}
      {hint && <p className="text-[11px] text-slate-400 leading-snug">{hint}</p>}
    </div>
  );
}

export default function UaeSalarySavingsCalculator({
  user = null,
  onNavigateHome,
  onOpenTool,
  onExploreDemo,
  onSignIn,
  onGetStarted,
  onBackToDashboard,
}) {
  const resultsRef = useRef(null);
  const detailedRef = useRef(null);
  const whatIfRef = useRef(null);
  const goalRef = useRef(null);
  const emergencyRef = useRef(null);

  const [mode, setMode] = useState('quick'); // 'quick' | 'detailed'
  const [budget, setBudget] = useState(() => createEmptyBudget());
  const [isSampleActive, setIsSampleActive] = useState(false);
  const [openDetailedSection, setOpenDetailedSection] = useState('income');
  const [expandedQuickGroup, setExpandedQuickGroup] = useState(''); // inline breakdown expansion inside Quick Mode
  const [pendingConfirmAction, setPendingConfirmAction] = useState(null); // null | { type: 'sample' | 'reset' | 'clear_local', title, body }
  const [showSliders, setShowSliders] = useState(true);
  const [mobileSummaryExpanded, setMobileSummaryExpanded] = useState(false);

  // Custom expense row draft
  const [customDraft, setCustomDraft] = useState({
    label: '',
    amount: '',
    frequency: 'monthly',
    group: 'daily_living',
  });

  // Home country currency display (live cached FX + manual override)
  const [displayCurrency, setDisplayCurrency] = useState('AED');
  const [fxState, setFxState] = useState({ available: false, rates: { AED: 1 }, last_updated: null, source: null, disclaimer: '' });
  const [manualRate, setManualRate] = useState('');

  // Collapsible advanced tools (ALL collapsed by default to keep UI clean!)
  const [openAdvanced, setOpenAdvanced] = useState({
    whatif: false,
    goal: false,
    emergency: false,
    rentCheque: false,
    rule503020: false,
  });

  // What-If Simulator state
  const [whatIf, setWhatIf] = useState({
    salaryIncrease: 0,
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
  const [savedScenarios, setSavedScenarios] = useState([]);

  // Savings Goal state
  const [goalInput, setGoalInput] = useState({
    name: 'Emergency Fund',
    targetAmount: 30000,
    currentSavings: 5000,
    monthlyContribution: 2000,
    targetDate: '',
  });

  // Emergency Fund state
  const [efMonths, setEfMonths] = useState(6);
  const [efExisting, setEfExisting] = useState(0);
  const [efEssentialGroups, setEfEssentialGroups] = useState({
    housing: true,
    daily_living: true,
    transportation: true,
    family_education: true,
    financial_commitments: true,
    remittances: false,
    annual_provisions: false,
  });

  // UAE Rent Cheque Planner state
  const [rentPlanInput, setRentPlanInput] = useState({
    numCheques: 4,
    firstPaymentDate: new Date().toISOString().slice(0, 10),
    securityDeposit: 0,
    agencyCommission: 0,
    movingExpenses: 0,
    customCheques: null,
  });

  // 50/30/20 Optional Guideline state
  const [ruleSplit, setRuleSplit] = useState({ needs: 50, wants: 30, savings: 20 });

  // Export / Share / Local-save / Save-to-CardWise UI state
  const [isExporting, setIsExporting] = useState(''); // '' | 'pdf' | 'excel'
  const [exportError, setExportError] = useState('');
  const [shareOpen, setShareOpen] = useState(false);
  const [hasLocalSaved, setHasLocalSaved] = useState(false);
  const [localSaveNotice, setLocalSaveNotice] = useState('');
  const [openFaqIdx, setOpenFaqIdx] = useState(0);

  // Authenticated Save Budget state
  const [saveBudgetStatus, setSaveBudgetStatus] = useState(null); // null | { status, conflicts, saved_count }
  const [isSavingBudget, setIsSavingBudget] = useState(false);

  useEffect(() => {
    trackConversionEvent('salary_calc_page_visited', { source: 'salary_calculator', oncePerSession: true });
    if (typeof window !== 'undefined') {
      try {
        if (window.localStorage.getItem(LOCAL_SAVE_KEY)) setHasLocalSaved(true);
      } catch {
        // ignore
      }
    }
    fetch('/api/tools/salary-calculator/fx-rates')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setFxState(d);
      })
      .catch(() => {});
  }, []);

  // Core live summary & detailed breakdown flags (prevents Quick edits from wiping detailed items)
  const summary = useMemo(() => calculateBudgetSummary(budget), [budget]);
  const detailedFlags = useMemo(() => detectDetailedBreakdowns(budget), [budget]);

  // Effective exchange rate (live or manual, never invented!)
  const activeFx = useMemo(() => {
    if (displayCurrency === 'AED') {
      return { code: 'AED', rate: 1, isLive: true, isManual: false, source: 'Base currency', updated: null };
    }
    const mRate = Number(manualRate);
    if (manualRate !== '' && Number.isFinite(mRate) && mRate > 0) {
      return { code: displayCurrency, rate: mRate, isLive: false, isManual: true, source: 'Manual rate entered by you', updated: null };
    }
    const liveRate = fxState.rates?.[displayCurrency];
    if (fxState.available && liveRate) {
      return {
        code: displayCurrency,
        rate: Number(liveRate),
        isLive: true,
        isManual: false,
        source: fxState.source,
        updated: fxState.last_updated,
      };
    }
    return { code: 'AED', rate: 1, isLive: false, isManual: false, source: null, updated: null, unavailableFor: displayCurrency };
  }, [displayCurrency, fxState, manualRate]);

  const fmtDisplay = (aedVal) => formatCurrency(aedVal, activeFx.code, activeFx.rate);

  // Derived Advanced Tool Calculations
  const whatIfResult = useMemo(() => computeWhatIfScenario(summary, whatIf), [summary, whatIf]);

  const goalResult = useMemo(
    () =>
      calculateSavingsGoal({
        ...goalInput,
        availableMonthlySurplus: summary.monthlySurplus,
      }),
    [goalInput, summary.monthlySurplus]
  );

  const essentialMonthly = useMemo(() => {
    return round2(
      summary.expenseGroups
        .filter((g) => efEssentialGroups[g.key])
        .reduce((acc, g) => acc + g.amount, 0)
    );
  }, [summary.expenseGroups, efEssentialGroups]);

  const emergencyResult = useMemo(
    () =>
      calculateEmergencyFund({
        months: efMonths,
        essentialMonthlyExpenses: essentialMonthly,
        existingSavings: efExisting,
        availableMonthlySurplus: summary.monthlySurplus,
      }),
    [efMonths, essentialMonthly, efExisting, summary.monthlySurplus]
  );

  const annualRentForCheques = useMemo(() => {
    if (budget.housing.rentMode === 'annual') return safePos(budget.housing.rentAmount);
    return round2(safePos(budget.housing.rentAmount) * 12);
  }, [budget.housing.rentMode, budget.housing.rentAmount]);

  const rentChequeResult = useMemo(
    () =>
      calculateRentChequePlan({
        annualRent: annualRentForCheques,
        numCheques: rentPlanInput.numCheques,
        firstPaymentDate: rentPlanInput.firstPaymentDate,
        securityDeposit: rentPlanInput.securityDeposit,
        agencyCommission: rentPlanInput.agencyCommission,
        movingExpenses: rentPlanInput.movingExpenses,
        monthlyIncome: summary.totalMonthlyIncome,
        customCheques: rentPlanInput.customCheques,
      }),
    [annualRentForCheques, rentPlanInput, summary.totalMonthlyIncome]
  );

  const ruleComparison = useMemo(
    () => calculateBudgetRuleComparison(budget, summary, ruleSplit),
    [budget, summary, ruleSplit]
  );

  const insights = useMemo(
    () => generateSmartInsights(budget, summary, emergencyResult),
    [budget, summary, emergencyResult]
  );

  // Field updaters
  const setField = (section, field, value) => {
    setIsSampleActive(false);
    setBudget((prev) => ({
      ...prev,
      [section]: {
        ...prev[section],
        [field]: value,
      },
    }));
  };

  // Safe, non-destructive Quick Mode updaters (NEVER wipe detailed expense breakdowns!)
  const updateQuickAdditionalIncome = (val) => {
    setIsSampleActive(false);
    setBudget((prev) => applyQuickGroupUpdate(prev, 'additionalIncome', val));
  };
  const updateQuickGroceries = (val) => {
    setIsSampleActive(false);
    setBudget((prev) => applyQuickGroupUpdate(prev, 'groceries', val));
  };
  const updateQuickUtilitiesMobile = (val) => {
    setIsSampleActive(false);
    setBudget((prev) => applyQuickGroupUpdate(prev, 'utilitiesMobile', val));
  };
  const updateQuickTransport = (val) => {
    setIsSampleActive(false);
    setBudget((prev) => applyQuickGroupUpdate(prev, 'transport', val));
  };
  const updateQuickLoans = (val) => {
    setIsSampleActive(false);
    setBudget((prev) => applyQuickGroupUpdate(prev, 'loans', val));
  };
  const updateQuickOther = (val) => {
    setIsSampleActive(false);
    setBudget((prev) => applyQuickGroupUpdate(prev, 'other', val));
  };

  const executeLoadSample = () => {
    setBudget(createSampleBudget());
    setIsSampleActive(true);
    setExpandedQuickGroup('');
    trackConversionEvent('salary_calc_sample_used', { source: 'salary_calculator' });
  };

  const executeResetAll = (clearLocal = false) => {
    setBudget(createEmptyBudget());
    setIsSampleActive(false);
    setExpandedQuickGroup('');
    setWhatIf({
      salaryIncrease: 0,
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
    setSavedScenarios([]);
    setExportError('');
    setSaveBudgetStatus(null);
    if (clearLocal && typeof window !== 'undefined') {
      try {
        window.localStorage.removeItem(LOCAL_SAVE_KEY);
        setHasLocalSaved(false);
        setLocalSaveNotice('All local calculator inputs have been cleared.');
      } catch {
        // ignore
      }
    }
  };

  const handleLoadSample = () => {
    if (hasMeaningfulCustomValues(budget, isSampleActive)) {
      setPendingConfirmAction({
        type: 'sample',
        title: 'Replace your current entries with sample data?',
        body: 'You have entered custom salary or expense figures. Continuing will replace them with the fictional UAE sample budget.',
      });
      return;
    }
    executeLoadSample();
  };

  const handleResetAll = (clearLocal = false) => {
    if (hasMeaningfulCustomValues(budget, isSampleActive)) {
      setPendingConfirmAction({
        type: clearLocal ? 'clear_local' : 'reset',
        title: clearLocal ? 'Clear all calculator data?' : 'Reset all calculator inputs?',
        body: clearLocal
          ? 'This will clear all entered salary and expense figures and remove any plan saved in this browser.'
          : 'You have entered custom salary or expense figures. Continuing will reset all fields to zero.',
      });
      return;
    }
    executeResetAll(clearLocal);
  };

  const handleConfirmPendingAction = () => {
    if (!pendingConfirmAction) return;
    const actionType = pendingConfirmAction.type;
    setPendingConfirmAction(null);
    if (actionType === 'sample') {
      executeLoadSample();
    } else if (actionType === 'clear_local') {
      executeResetAll(true);
    } else {
      executeResetAll(false);
    }
  };

  const handleSaveLocally = () => {
    if (typeof window === 'undefined') return;
    try {
      window.localStorage.setItem(LOCAL_SAVE_KEY, JSON.stringify({ budget, goalInput, savedAt: new Date().toISOString() }));
      setHasLocalSaved(true);
      setLocalSaveNotice('Saved privately in this browser only. You can clear it anytime.');
    } catch {
      setLocalSaveNotice('Browser storage is unavailable in private mode.');
    }
  };

  const handleLoadLocalSaved = () => {
    if (typeof window === 'undefined') return;
    try {
      const raw = window.localStorage.getItem(LOCAL_SAVE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed.budget) setBudget(parsed.budget);
      if (parsed.goalInput) setGoalInput(parsed.goalInput);
      setIsSampleActive(false);
      setLocalSaveNotice('Restored your locally saved plan.');
    } catch {
      // ignore
    }
  };

  const handleAddCustomExpense = (e) => {
    e.preventDefault();
    const amt = safePos(customDraft.amount);
    if (!customDraft.label.trim() || amt <= 0) return;
    setIsSampleActive(false);
    setBudget((prev) => ({
      ...prev,
      customExpenses: [
        ...prev.customExpenses,
        {
          id: `cx_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
          label: customDraft.label.trim(),
          amount: amt,
          frequency: customDraft.frequency,
          group: customDraft.group,
        },
      ],
    }));
    setCustomDraft({ label: '', amount: '', frequency: 'monthly', group: 'daily_living' });
  };

  const handleRemoveCustomExpense = (id) => {
    setBudget((prev) => ({
      ...prev,
      customExpenses: prev.customExpenses.filter((c) => c.id !== id),
    }));
  };

  const handleApplyWhatIf = () => {
    setIsSampleActive(false);
    setBudget((prev) => {
      const next = JSON.parse(JSON.stringify(prev));
      next.income.salary = round2(safePos(next.income.salary) + safePos(whatIf.salaryIncrease));
      next.income.additionalIncome = round2(safePos(next.income.additionalIncome) + safePos(whatIf.additionalIncome));
      const rentDeltaMo = safePos(whatIf.rentIncrease) - safePos(whatIf.rentReduction);
      if (rentDeltaMo !== 0) {
        if (next.housing.rentMode === 'annual') {
          next.housing.rentAmount = round2(Math.max(0, safePos(next.housing.rentAmount) + rentDeltaMo * 12));
        } else {
          next.housing.rentAmount = round2(Math.max(0, safePos(next.housing.rentAmount) + rentDeltaMo));
        }
      }
      next.transportation.carLoan = round2(safePos(next.transportation.carLoan) + safePos(whatIf.newCarEmi));
      next.financialCommitments.personalLoanEmi = round2(safePos(next.financialCommitments.personalLoanEmi) + safePos(whatIf.additionalLoan));
      next.dailyLiving.dining = round2(Math.max(0, safePos(next.dailyLiving.dining) - safePos(whatIf.reducedDining)));
      next.dailyLiving.otherLifestyle = round2(Math.max(0, safePos(next.dailyLiving.otherLifestyle) - safePos(whatIf.reducedShopping)));
      next.remittances.monthlyRemittance = round2(safePos(next.remittances.monthlyRemittance) + safePos(whatIf.increasedRemittance));
      if (Number(whatIf.customExpenseDelta || 0) !== 0) {
        next.dailyLiving.otherLifestyle = round2(Math.max(0, safePos(next.dailyLiving.otherLifestyle) + Number(whatIf.customExpenseDelta)));
      }
      return next;
    });
    setWhatIf({
      salaryIncrease: 0,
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
  };

  const handleSaveScenarioForCompare = () => {
    if (whatIfResult.monthlyDiff === 0) return;
    const parts = [];
    if (whatIf.salaryIncrease > 0) parts.push(`+AED ${whatIf.salaryIncrease} salary`);
    if (whatIf.rentIncrease > 0) parts.push(`+AED ${whatIf.rentIncrease} rent`);
    if (whatIf.rentReduction > 0) parts.push(`-AED ${whatIf.rentReduction} rent`);
    if (whatIf.newCarEmi > 0) parts.push(`+AED ${whatIf.newCarEmi} car EMI`);
    if (whatIf.additionalLoan > 0) parts.push(`+AED ${whatIf.additionalLoan} loan`);
    if (whatIf.reducedDining > 0) parts.push(`-AED ${whatIf.reducedDining} dining`);
    if (whatIf.reducedShopping > 0) parts.push(`-AED ${whatIf.reducedShopping} shopping`);
    if (whatIf.increasedRemittance > 0) parts.push(`+AED ${whatIf.increasedRemittance} remittance`);
    const name = parts.join(', ') || 'Custom Scenario';
    setSavedScenarios((prev) => [
      {
        id: `sc_${Date.now()}`,
        name,
        income_delta: whatIfResult.incomeDelta,
        expense_delta: whatIfResult.expenseDelta,
        new_monthly_savings: whatIfResult.newMonthlySavings,
        monthly_diff: whatIfResult.monthlyDiff,
        annual_diff: whatIfResult.annualDiff,
        five_year_diff: whatIfResult.fiveYearDiff,
      },
      ...prev.slice(0, 4),
    ]);
  };

  const buildExportPayload = () => ({
    total_monthly_income: summary.totalMonthlyIncome,
    total_monthly_expenses: summary.totalMonthlyExpenses,
    monthly_surplus: summary.monthlySurplus,
    is_shortfall: summary.isShortfall,
    shortfall_amount: summary.shortfallAmount,
    projected_annual_shortfall: summary.projectedAnnualShortfall,
    projected_five_year_shortfall: summary.projectedFiveYearShortfall,
    expense_excess_pct: summary.expenseExcessPct,
    shortfall_explanation: summary.shortfallExplanation,
    savings_rate_pct: summary.savingsRatePct,
    annual_savings: summary.annualSavings,
    five_year_savings: summary.fiveYearSavings,
    housing_pct: summary.housingPct,
    debt_pct: summary.debtPct,
    remittance_savings_monthly: summary.remittanceSavingsMonthly,
    one_time_expenses_total: summary.oneTimeExpensesTotal,
    income_items: summary.incomeItems,
    expense_items: summary.expenseItems,
    groups: summary.chartGroups.map((g) => ({
      key: g.key,
      label: g.label,
      amount: g.amount,
      pct_of_income: g.pctOfIncome,
    })),
    insights,
    goal:
      goalResult.targetAmount > 0
        ? {
            name: goalResult.name,
            target_amount: goalResult.targetAmount,
            current_savings: goalResult.currentSavings,
            monthly_contribution: goalResult.monthlyContribution,
            remaining_amount: goalResult.remainingAmount,
            progress_pct: goalResult.progressPct,
            timeline_label: goalResult.timelineLabel,
          }
        : null,
    scenarios:
      savedScenarios.length > 0
        ? savedScenarios
        : whatIfResult.monthlyDiff !== 0
        ? [
            {
              name: 'Active What-If Scenario',
              income_delta: whatIfResult.incomeDelta,
              expense_delta: whatIfResult.expenseDelta,
              new_monthly_savings: whatIfResult.newMonthlySavings,
              monthly_diff: whatIfResult.monthlyDiff,
              annual_diff: whatIfResult.annualDiff,
            },
          ]
        : [],
    display_currency:
      activeFx.code !== 'AED'
        ? { code: activeFx.code, rate: activeFx.rate, source: activeFx.source }
        : null,
  });

  const handleExport = async (fmt) => {
    setIsExporting(fmt);
    setExportError('');
    try {
      const res = await fetch(`/api/tools/salary-calculator/export/${fmt}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildExportPayload()),
      });
      if (!res.ok) {
        setExportError(`Could not generate your ${fmt.toUpperCase()} file right now. Please try again.`);
        return;
      }
      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fmt === 'pdf' ? 'CardWise_UAE_Budget_Report.pdf' : 'CardWise_UAE_Budget_Planner.xlsx';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => window.URL.revokeObjectURL(url), 1500);
    } catch {
      setExportError('Download failed. Please check your connection and try again.');
    } finally {
      setIsExporting('');
    }
  };

  const handleSaveToCardWiseAccount = async (confirmOverwrite = false) => {
    setIsSavingBudget(true);
    setSaveBudgetStatus(null);
    const items = [
      { category_name: 'rent', monthly_budget: summary.housingTotal },
      { category_name: 'groceries', monthly_budget: safePos(budget.dailyLiving.groceries) },
      { category_name: 'dining', monthly_budget: safePos(budget.dailyLiving.dining) },
      { category_name: 'fuel', monthly_budget: safePos(budget.transportation.fuel) },
      { category_name: 'utilities', monthly_budget: safePos(budget.housing.utilities) },
      { category_name: 'telecommunications', monthly_budget: round2(safePos(budget.housing.internet) + safePos(budget.dailyLiving.mobile)) },
      { category_name: 'subscriptions', monthly_budget: safePos(budget.dailyLiving.subscriptions) },
      { category_name: 'education', monthly_budget: round2(safePos(budget.familyEducation.schoolFeesAnnual) / 12 + safePos(budget.familyEducation.nursery)) },
      { category_name: 'healthcare', monthly_budget: safePos(budget.familyEducation.healthcare) },
      { category_name: 'remittances', monthly_budget: safePos(budget.remittances.monthlyRemittance) },
    ].filter((x) => x.monthly_budget > 0);

    if (items.length === 0) {
      setIsSavingBudget(false);
      return;
    }
    try {
      const res = await fetch('/api/tools/salary-calculator/save-budget', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ items, confirm_overwrite: confirmOverwrite }),
      });
      const data = await res.json().catch(() => ({}));
      setSaveBudgetStatus(data);
    } catch {
      setSaveBudgetStatus({ status: 'error', message: 'Could not save budget right now.' });
    } finally {
      setIsSavingBudget(false);
    }
  };

  const handleInsightJump = (target) => {
    if (target === 'whatif') {
      setOpenAdvanced((p) => ({ ...p, whatif: true }));
      setTimeout(() => whatIfRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
    } else if (target === 'goal') {
      setOpenAdvanced((p) => ({ ...p, goal: true }));
      setTimeout(() => goalRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
    } else if (target === 'emergency') {
      setOpenAdvanced((p) => ({ ...p, emergency: true }));
      setTimeout(() => emergencyRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
    } else if (target === 'housing' || target === 'financialCommitments') {
      setMode('detailed');
      setOpenDetailedSection(target);
      setTimeout(() => detailedRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
    } else {
      detailedRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  const handleChartCategoryClick = (sectionId) => {
    if (!sectionId) return;
    setMode('detailed');
    setOpenDetailedSection(sectionId);
    setTimeout(() => detailedRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
  };

  const detailedSections = [
    { id: 'income', label: 'A. Income Sources', icon: Wallet, total: summary.totalMonthlyIncome, tone: 'text-blue-300' },
    { id: 'housing', label: 'B. Housing & Utilities', icon: Home, total: summary.housingTotal, tone: 'text-slate-200' },
    { id: 'dailyLiving', label: 'C. Daily Living & Lifestyle', icon: ShoppingCart, total: summary.expenseGroups.find((g) => g.key === 'daily_living')?.amount || 0, tone: 'text-slate-200' },
    { id: 'transportation', label: 'D. Transportation', icon: Car, total: summary.expenseGroups.find((g) => g.key === 'transportation')?.amount || 0, tone: 'text-slate-200' },
    { id: 'familyEducation', label: 'E. Family & Education', icon: Users, total: summary.expenseGroups.find((g) => g.key === 'family_education')?.amount || 0, tone: 'text-slate-200' },
    { id: 'financialCommitments', label: 'F. Financial Commitments & Debt', icon: CreditCard, total: summary.expenseGroups.find((g) => g.key === 'financial_commitments')?.amount || 0, tone: 'text-amber-300' },
    { id: 'remittances', label: 'G. Remittances & Transfers', icon: Send, total: safePos(budget.remittances.monthlyRemittance) + safePos(budget.remittances.transferCharges) + safePos(budget.remittances.otherFamilyCommitments), tone: 'text-slate-200' },
    { id: 'annualIrregular', label: 'H. Annual, Irregular & Custom Expenses', icon: CalendarDays, total: summary.expenseGroups.find((g) => g.key === 'annual_provisions')?.amount || 0, tone: 'text-slate-200' },
  ];

  const shortfallChartData = [
    { name: 'Monthly Income', amount: summary.totalMonthlyIncome, fill: '#3b82f6' },
    { name: 'Monthly Expenses', amount: summary.totalMonthlyExpenses, fill: '#ef4444' },
  ];

  return (
    <FreeToolsLayout
      user={user}
      onNavigateHome={onNavigateHome}
      onOpenTool={onOpenTool}
      onExploreDemo={onExploreDemo}
      onSignIn={onSignIn}
      onGetStarted={() => {
        trackConversionEvent('salary_calc_signup_clicked', { source: 'salary_calculator' });
        if (onGetStarted) onGetStarted();
      }}
      onBackToDashboard={onBackToDashboard}
    >
      <div dir="ltr" className="pb-24 lg:pb-10">
        {/* Hero Header */}
        <section className="pt-8 pb-6 sm:pt-11 sm:pb-8 px-4 sm:px-6">
          <div className="max-w-6xl mx-auto text-center space-y-3.5">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-teal-500/10 border border-teal-500/30 text-teal-300 text-xs font-semibold">
              <Calculator className="w-3.5 h-3.5 shrink-0" />
              <span>UAE Salary &amp; Monthly Budget Planner • 100% Browser-Calculated</span>
            </div>

            <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-[1.12]">
              How Much Can You Save in the{' '}
              <span className="bg-gradient-to-r from-blue-400 via-cyan-400 to-teal-400 bg-clip-text text-transparent">
                UAE?
              </span>
            </h1>

            <p className="text-sm sm:text-base text-slate-300 max-w-2xl mx-auto leading-relaxed">
              Enter your salary and monthly expenses to discover your savings potential, plan your
              budget and achieve your financial goals.
            </p>

            <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-xs text-slate-300 pt-1">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-teal-400 shrink-0" /> Free to use
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-teal-400 shrink-0" /> No registration
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-teal-400 shrink-0" /> Instant results
              </span>
            </div>
          </div>
        </section>

        {/* Main 2-Column Calculator Workspace */}
        <section className="px-4 sm:px-6">
          <div className="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            {/* LEFT COLUMN: Inputs & Mode Switcher */}
            <div ref={detailedRef} className="lg:col-span-7 space-y-5">
              {/* Mode Bar & Quick Controls */}
              <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-4 sm:p-5 shadow-xl space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-1 self-start">
                    <button
                      type="button"
                      onClick={() => setMode('quick')}
                      className={`min-h-[38px] px-4 py-1.5 rounded-lg text-xs font-bold transition whitespace-nowrap ${
                        mode === 'quick' ? 'bg-blue-600 text-white shadow' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      Quick Calculator
                    </button>
                    <button
                      type="button"
                      onClick={() => setMode('detailed')}
                      className={`min-h-[38px] px-4 py-1.5 rounded-lg text-xs font-bold transition whitespace-nowrap ${
                        mode === 'detailed' ? 'bg-blue-600 text-white shadow' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      Detailed Calculator
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={handleLoadSample}
                      className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-teal-500/15 hover:bg-teal-500/25 border border-teal-500/35 text-teal-200 text-xs font-bold transition inline-flex items-center gap-1.5 whitespace-nowrap"
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>Try Sample Budget</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => handleResetAll(false)}
                      className="min-h-[38px] px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold transition inline-flex items-center gap-1.5 whitespace-nowrap"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      <span>Reset All</span>
                    </button>
                  </div>
                </div>

                {isSampleActive && (
                  <div className="px-3.5 py-2.5 rounded-xl bg-blue-500/10 border border-blue-500/30 text-xs text-blue-200 flex items-center gap-2">
                    <Info className="w-4 h-4 text-blue-400 shrink-0" />
                    <span>
                      <strong>Fictional example budget loaded</strong> (AED 15,000 income / AED 12,500
                      expenses). Edit any number to calculate your own monthly plan.
                    </span>
                  </div>
                )}

                {localSaveNotice && (
                  <div className="px-3.5 py-2.5 rounded-xl bg-teal-500/10 border border-teal-500/30 text-xs text-teal-200 flex items-center justify-between gap-2">
                    <span>{localSaveNotice}</span>
                    <button type="button" onClick={() => setLocalSaveNotice('')} className="text-teal-300 hover:text-white text-xs font-bold">
                      Dismiss
                    </button>
                  </div>
                )}

                {/* QUICK CALCULATOR MODE */}
                {mode === 'quick' && (
                  <div className="space-y-6 pt-1">
                    {/* Monthly Income */}
                    <div className="space-y-3.5">
                      <div className="flex items-center justify-between">
                        <h2 className="text-xs font-bold uppercase tracking-wider text-blue-400">
                          Monthly Income
                        </h2>
                        <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={showSliders}
                            onChange={(e) => setShowSliders(e.target.checked)}
                            className="rounded border-slate-600 bg-slate-950 text-blue-600"
                          />
                          <span>Show sliders</span>
                        </label>
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <MoneyInput
                          id="quick-salary"
                          label="Monthly take-home salary"
                          value={budget.income.salary}
                          onChange={(v) => setField('income', 'salary', v)}
                          sliderMax={showSliders ? 50000 : 0}
                          step={500}
                        />
                        {detailedFlags.additionalIncome ? (
                          <div className="space-y-2 p-3 rounded-xl bg-slate-950/90 border border-blue-500/35">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-slate-200">Additional monthly income</span>
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedQuickGroup((g) => (g === 'additionalIncome' ? '' : 'additionalIncome'))
                                }
                                className="text-[11px] font-bold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
                              >
                                <span>{expandedQuickGroup === 'additionalIncome' ? 'Hide breakdown' : 'Edit breakdown'}</span>
                                {expandedQuickGroup === 'additionalIncome' ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                              </button>
                            </div>
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-base font-mono font-bold text-white">
                                {formatAed(summary.quickSummary.additionalIncome)}
                              </span>
                              <span className="text-[10px] text-slate-400">Detailed income preserved</span>
                            </div>
                            {expandedQuickGroup === 'additionalIncome' && (
                              <div className="pt-2.5 border-t border-slate-800 space-y-2.5">
                                <MoneyInput id="qdet-add" label="Additional income" value={budget.income.additionalIncome} onChange={(v) => setField('income', 'additionalIncome', v)} />
                                <MoneyInput id="qdet-spouse" label="Spouse income" value={budget.income.spouseIncome} onChange={(v) => setField('income', 'spouseIncome', v)} />
                                <MoneyInput id="qdet-rental" label="Rental income" value={budget.income.rentalIncome} onChange={(v) => setField('income', 'rentalIncome', v)} />
                                <MoneyInput id="qdet-freelance" label="Freelance income" value={budget.income.freelanceIncome} onChange={(v) => setField('income', 'freelanceIncome', v)} />
                                <MoneyInput id="qdet-bonus" label="Annual bonus (÷ 12 when enabled)" value={budget.income.annualBonus} onChange={(v) => setField('income', 'annualBonus', v)} />
                              </div>
                            )}
                          </div>
                        ) : (
                          <MoneyInput
                            id="quick-add-income"
                            label="Additional monthly income"
                            value={summary.quickSummary.additionalIncome}
                            onChange={updateQuickAdditionalIncome}
                            sliderMax={showSliders ? 25000 : 0}
                            step={250}
                          />
                        )}
                      </div>
                    </div>

                    {/* Monthly Expenses */}
                    <div className="space-y-4 pt-4 border-t border-slate-800">
                      <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                        Monthly Expenses
                      </h2>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <MoneyInput
                          id="quick-rent"
                          label={budget.housing.rentMode === 'annual' ? 'Rent & housing (Annual)' : 'Rent & housing (Monthly)'}
                          value={budget.housing.rentAmount}
                          onChange={(v) => setField('housing', 'rentAmount', v)}
                          sliderMax={showSliders ? (budget.housing.rentMode === 'annual' ? 240000 : 20000) : 0}
                          step={budget.housing.rentMode === 'annual' ? 1000 : 250}
                          hint={
                            budget.housing.rentMode === 'annual' && budget.housing.rentAmount > 0
                              ? `Monthly equivalent: ${formatAed(summary.monthlyRent)} / month`
                              : ''
                          }
                          rightAddon={
                            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-700 p-0.5 text-[10px] font-bold">
                              <button
                                type="button"
                                onClick={() => setField('housing', 'rentMode', 'monthly')}
                                className={`px-2 py-0.5 rounded-md transition ${
                                  budget.housing.rentMode === 'monthly' ? 'bg-blue-600 text-white' : 'text-slate-400'
                                }`}
                              >
                                Monthly
                              </button>
                              <button
                                type="button"
                                onClick={() => setField('housing', 'rentMode', 'annual')}
                                className={`px-2 py-0.5 rounded-md transition ${
                                  budget.housing.rentMode === 'annual' ? 'bg-blue-600 text-white' : 'text-slate-400'
                                }`}
                              >
                                Annual
                              </button>
                            </div>
                          }
                        />

                        {detailedFlags.groceries ? (
                          <div className="space-y-2 p-3 rounded-xl bg-slate-950/90 border border-blue-500/35">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-slate-200">Groceries &amp; household expenses</span>
                              <button
                                type="button"
                                onClick={() => setExpandedQuickGroup((g) => (g === 'groceries' ? '' : 'groceries'))}
                                className="text-[11px] font-bold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
                              >
                                <span>{expandedQuickGroup === 'groceries' ? 'Hide breakdown' : 'Edit breakdown'}</span>
                                {expandedQuickGroup === 'groceries' ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                              </button>
                            </div>
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-base font-mono font-bold text-white">
                                {formatAed(summary.quickSummary.groceriesAndHousehold)}
                              </span>
                              <span className="text-[10px] text-slate-400">Detailed items preserved</span>
                            </div>
                            {expandedQuickGroup === 'groceries' && (
                              <div className="pt-2.5 border-t border-slate-800 space-y-2.5">
                                <MoneyInput id="qdet-groc" label="Groceries" value={budget.dailyLiving.groceries} onChange={(v) => setField('dailyLiving', 'groceries', v)} />
                                <MoneyInput id="qdet-hh" label="Household shopping" value={budget.dailyLiving.householdShopping} onChange={(v) => setField('dailyLiving', 'householdShopping', v)} />
                              </div>
                            )}
                          </div>
                        ) : (
                          <MoneyInput
                            id="quick-groceries"
                            label="Groceries & household expenses"
                            value={summary.quickSummary.groceriesAndHousehold}
                            onChange={updateQuickGroceries}
                            sliderMax={showSliders ? 8000 : 0}
                            step={100}
                          />
                        )}

                        {detailedFlags.utilitiesMobile ? (
                          <div className="space-y-2 p-3 rounded-xl bg-slate-950/90 border border-blue-500/35">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-slate-200">Utilities &amp; mobile bills</span>
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedQuickGroup((g) => (g === 'utilitiesMobile' ? '' : 'utilitiesMobile'))
                                }
                                className="text-[11px] font-bold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
                              >
                                <span>{expandedQuickGroup === 'utilitiesMobile' ? 'Hide breakdown' : 'Edit breakdown'}</span>
                                {expandedQuickGroup === 'utilitiesMobile' ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                              </button>
                            </div>
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-base font-mono font-bold text-white">
                                {formatAed(summary.quickSummary.utilitiesAndMobile)}
                              </span>
                              <span className="text-[10px] text-slate-400">Utilities breakdown preserved</span>
                            </div>
                            {expandedQuickGroup === 'utilitiesMobile' && (
                              <div className="pt-2.5 border-t border-slate-800 space-y-2.5">
                                <MoneyInput id="qdet-dewa" label="DEWA / SEWA / ADDC utilities" value={budget.housing.utilities} onChange={(v) => setField('housing', 'utilities', v)} />
                                <MoneyInput id="qdet-cool" label="District cooling" value={budget.housing.districtCooling} onChange={(v) => setField('housing', 'districtCooling', v)} />
                                <MoneyInput id="qdet-net" label="Home internet" value={budget.housing.internet} onChange={(v) => setField('housing', 'internet', v)} />
                                <MoneyInput id="qdet-gas" label="Gas" value={budget.housing.gas} onChange={(v) => setField('housing', 'gas', v)} />
                                <MoneyInput id="qdet-mob" label="Mobile phone" value={budget.dailyLiving.mobile} onChange={(v) => setField('dailyLiving', 'mobile', v)} />
                              </div>
                            )}
                          </div>
                        ) : (
                          <MoneyInput
                            id="quick-utilities"
                            label="Utilities & mobile bills"
                            value={summary.quickSummary.utilitiesAndMobile}
                            onChange={updateQuickUtilitiesMobile}
                            sliderMax={showSliders ? 4000 : 0}
                            step={50}
                          />
                        )}

                        {detailedFlags.transport ? (
                          <div className="space-y-2 p-3 rounded-xl bg-slate-950/90 border border-blue-500/35">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-slate-200">Transportation (fuel, car EMI, Salik, insurance)</span>
                              <button
                                type="button"
                                onClick={() => setExpandedQuickGroup((g) => (g === 'transport' ? '' : 'transport'))}
                                className="text-[11px] font-bold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
                              >
                                <span>{expandedQuickGroup === 'transport' ? 'Hide breakdown' : 'Edit breakdown'}</span>
                                {expandedQuickGroup === 'transport' ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                              </button>
                            </div>
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-base font-mono font-bold text-white">
                                {formatAed(summary.quickSummary.transportation)}
                              </span>
                              <span className="text-[10px] text-slate-400">Car EMI &amp; annual items preserved</span>
                            </div>
                            {expandedQuickGroup === 'transport' && (
                              <div className="pt-2.5 border-t border-slate-800 space-y-2.5">
                                <MoneyInput id="qdet-fuel" label="Fuel (monthly)" value={budget.transportation.fuel} onChange={(v) => setField('transportation', 'fuel', v)} />
                                <MoneyInput id="qdet-carloan" label="Car loan EMI (monthly)" value={budget.transportation.carLoan} onChange={(v) => setField('transportation', 'carLoan', v)} />
                                <MoneyInput id="qdet-carins" label="Car insurance (Annual ÷ 12)" value={budget.transportation.carInsuranceAnnual} onChange={(v) => setField('transportation', 'carInsuranceAnnual', v)} />
                                <MoneyInput id="qdet-carreg" label="Vehicle registration (Annual ÷ 12)" value={budget.transportation.vehicleRegAnnual} onChange={(v) => setField('transportation', 'vehicleRegAnnual', v)} />
                                <MoneyInput id="qdet-carmaint" label="Car maintenance (Annual ÷ 12)" value={budget.transportation.carMaintAnnual} onChange={(v) => setField('transportation', 'carMaintAnnual', v)} />
                                <MoneyInput id="qdet-salik" label="Salik (monthly)" value={budget.transportation.salik} onChange={(v) => setField('transportation', 'salik', v)} />
                                <MoneyInput id="qdet-park" label="Parking (monthly)" value={budget.transportation.parking} onChange={(v) => setField('transportation', 'parking', v)} />
                                <MoneyInput id="qdet-metro" label="Metro & bus (monthly)" value={budget.transportation.metroBus} onChange={(v) => setField('transportation', 'metroBus', v)} />
                                <MoneyInput id="qdet-taxi" label="Taxi & ride-hailing (monthly)" value={budget.transportation.taxiRideHailing} onChange={(v) => setField('transportation', 'taxiRideHailing', v)} />
                              </div>
                            )}
                          </div>
                        ) : (
                          <MoneyInput
                            id="quick-transport"
                            label="Transportation (fuel, car, Salik, metro)"
                            value={summary.quickSummary.transportation}
                            onChange={updateQuickTransport}
                            sliderMax={showSliders ? 6000 : 0}
                            step={100}
                          />
                        )}

                        {detailedFlags.loans ? (
                          <div className="space-y-2 p-3 rounded-xl bg-slate-950/90 border border-blue-500/35">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-slate-200">Loan &amp; EMI payments</span>
                              <button
                                type="button"
                                onClick={() => setExpandedQuickGroup((g) => (g === 'loans' ? '' : 'loans'))}
                                className="text-[11px] font-bold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
                              >
                                <span>{expandedQuickGroup === 'loans' ? 'Hide breakdown' : 'Edit breakdown'}</span>
                                {expandedQuickGroup === 'loans' ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                              </button>
                            </div>
                            <div className="flex items-baseline justify-between gap-2">
                              <span className="text-base font-mono font-bold text-white">
                                {formatAed(summary.quickSummary.loansAndEmis)}
                              </span>
                              <span className="text-[10px] text-slate-400">Loan breakdown preserved</span>
                            </div>
                            {expandedQuickGroup === 'loans' && (
                              <div className="pt-2.5 border-t border-slate-800 space-y-2.5">
                                <MoneyInput id="qdet-ploan" label="Personal loan EMI" value={budget.financialCommitments.personalLoanEmi} onChange={(v) => setField('financialCommitments', 'personalLoanEmi', v)} />
                                <MoneyInput id="qdet-ccdebt" label="Credit card debt repayments" value={budget.financialCommitments.creditCardDebtRepayment} onChange={(v) => setField('financialCommitments', 'creditCardDebtRepayment', v)} />
                                <MoneyInput id="qdet-bnpl" label="Buy Now Pay Later instalments" value={budget.financialCommitments.bnplInstalments} onChange={(v) => setField('financialCommitments', 'bnplInstalments', v)} />
                                <MoneyInput id="qdet-othcom" label="Other financial commitments" value={budget.financialCommitments.otherCommitments} onChange={(v) => setField('financialCommitments', 'otherCommitments', v)} />
                              </div>
                            )}
                          </div>
                        ) : (
                          <MoneyInput
                            id="quick-loans"
                            label="Loan & EMI payments"
                            value={summary.quickSummary.loansAndEmis}
                            onChange={updateQuickLoans}
                            sliderMax={showSliders ? 15000 : 0}
                            step={100}
                          />
                        )}

                        <MoneyInput
                          id="quick-remittance"
                          label="Money sent home (Remittances)"
                          value={budget.remittances.monthlyRemittance}
                          onChange={(v) => setField('remittances', 'monthlyRemittance', v)}
                          sliderMax={showSliders ? 15000 : 0}
                          step={100}
                          rightAddon={
                            <select
                              aria-label="Classify remittance type"
                              value={budget.remittances.classification}
                              onChange={(e) => setField('remittances', 'classification', e.target.value)}
                              className="bg-slate-950 border border-slate-700 rounded-lg px-2 py-0.5 text-[10px] text-slate-200"
                            >
                              <option value="family_support">Family support</option>
                              <option value="personal_savings">Personal savings</option>
                              <option value="investment">Investment</option>
                              <option value="other_transfer">Other transfer</option>
                            </select>
                          }
                        />

                        <div className="sm:col-span-2">
                          {detailedFlags.other ? (
                            <div className="space-y-2 p-3.5 rounded-xl bg-slate-950/90 border border-blue-500/35">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="text-xs font-semibold text-slate-200">
                                  Other monthly expenses (dining, school fees, subscriptions, annual provisions)
                                </span>
                                <div className="flex items-center gap-3">
                                  <button
                                    type="button"
                                    onClick={() => setExpandedQuickGroup((g) => (g === 'other' ? '' : 'other'))}
                                    className="text-[11px] font-bold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
                                  >
                                    <span>{expandedQuickGroup === 'other' ? 'Hide breakdown' : 'Edit breakdown'}</span>
                                    {expandedQuickGroup === 'other' ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setMode('detailed');
                                      setOpenDetailedSection('dailyLiving');
                                    }}
                                    className="text-[11px] font-semibold text-teal-400 hover:text-teal-300 underline"
                                  >
                                    Open Detailed Mode
                                  </button>
                                </div>
                              </div>
                              <div className="flex items-baseline justify-between gap-2">
                                <span className="text-base font-mono font-bold text-white">
                                  {formatAed(summary.quickSummary.otherExpenses)}
                                </span>
                                <span className="text-[10px] text-slate-400">Dining, school &amp; annual provisions preserved</span>
                              </div>
                              {expandedQuickGroup === 'other' && (
                                <div className="pt-2.5 border-t border-slate-800 grid grid-cols-1 sm:grid-cols-2 gap-3">
                                  <MoneyInput id="qdet-din" label="Dining & food delivery" value={budget.dailyLiving.dining} onChange={(v) => setField('dailyLiving', 'dining', v)} />
                                  <MoneyInput id="qdet-subs" label="Online subscriptions" value={budget.dailyLiving.subscriptions} onChange={(v) => setField('dailyLiving', 'subscriptions', v)} />
                                  <MoneyInput id="qdet-ent" label="Entertainment" value={budget.dailyLiving.entertainment} onChange={(v) => setField('dailyLiving', 'entertainment', v)} />
                                  <MoneyInput id="qdet-school" label="School fees (Annual ÷ 12)" value={budget.familyEducation.schoolFeesAnnual} onChange={(v) => setField('familyEducation', 'schoolFeesAnnual', v)} />
                                  <MoneyInput id="qdet-health" label="Healthcare & insurance" value={budget.familyEducation.healthcare} onChange={(v) => setField('familyEducation', 'healthcare', v)} />
                                  <MoneyInput id="qdet-flt" label="Annual flight tickets (÷ 12)" value={budget.annualIrregular.flights} onChange={(v) => setField('annualIrregular', 'flights', v)} />
                                  <MoneyInput id="qdet-loth" label="Other lifestyle expenses" value={budget.dailyLiving.otherLifestyle} onChange={(v) => setField('dailyLiving', 'otherLifestyle', v)} />
                                </div>
                              )}
                            </div>
                          ) : (
                            <MoneyInput
                              id="quick-other"
                              label="Other monthly expenses (dining, school, subscriptions, annual provisions)"
                              value={summary.quickSummary.otherExpenses}
                              onChange={updateQuickOther}
                              sliderMax={showSliders ? 12000 : 0}
                              step={100}
                            />
                          )}
                        </div>
                      </div>

                      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 pt-2">
                        <button
                          type="button"
                          onClick={() => resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
                          className="min-h-[46px] px-6 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold shadow-lg shadow-blue-600/25 transition inline-flex items-center justify-center gap-2"
                        >
                          <Calculator className="w-4 h-4" />
                          <span>Calculate My Savings</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setMode('detailed');
                            setOpenDetailedSection('housing');
                          }}
                          className="min-h-[46px] px-5 py-2.5 rounded-xl bg-slate-950 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs sm:text-sm font-semibold transition inline-flex items-center justify-center gap-2"
                        >
                          <Plus className="w-4 h-4 text-teal-400" />
                          <span>Add Detailed Expenses</span>
                        </button>
                      </div>
                    </div>
                  </div>
                )}

                {/* DETAILED CALCULATOR MODE (8 Collapsible Sections — 1 open at a time!) */}
                {mode === 'detailed' && (
                  <div className="space-y-2.5 pt-1">
                    <p className="text-xs text-slate-400">
                      Values stay synchronised with Quick Calculator — expand any section below to
                      fine-tune your monthly, quarterly, annual, or one-time expenses.
                    </p>

                    {detailedSections.map((sec) => {
                      const Icon = sec.icon;
                      const isOpen = openDetailedSection === sec.id;
                      return (
                        <div key={sec.id} className="rounded-xl bg-slate-950/75 border border-slate-800 overflow-hidden">
                          <button
                            type="button"
                            aria-expanded={isOpen}
                            onClick={() => setOpenDetailedSection(isOpen ? '' : sec.id)}
                            className="w-full min-h-[52px] px-4 py-3 flex items-center justify-between gap-2 text-left hover:bg-slate-800/40 transition"
                          >
                            <div className="flex items-center gap-2.5 min-w-0">
                              <Icon className="w-4 h-4 text-blue-400 shrink-0" />
                              <span className="text-xs sm:text-sm font-bold text-white truncate">{sec.label}</span>
                            </div>
                            <div className="flex items-center gap-2.5 shrink-0">
                              <span className={`text-xs font-mono font-bold ${sec.tone}`}>
                                {formatAed(sec.total)}/mo
                              </span>
                              {isOpen ? (
                                <ChevronUp className="w-4 h-4 text-slate-400" />
                              ) : (
                                <ChevronDown className="w-4 h-4 text-slate-400" />
                              )}
                            </div>
                          </button>

                          {isOpen && (
                            <div className="p-4 border-t border-slate-800/80 bg-slate-900/40 space-y-4">
                              {sec.id === 'income' && (
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                                  <MoneyInput id="det-salary" label="Monthly take-home salary" value={budget.income.salary} onChange={(v) => setField('income', 'salary', v)} />
                                  <MoneyInput id="det-spouse" label="Spouse income" value={budget.income.spouseIncome} onChange={(v) => setField('income', 'spouseIncome', v)} />
                                  <MoneyInput id="det-add" label="Additional income" value={budget.income.additionalIncome} onChange={(v) => setField('income', 'additionalIncome', v)} />
                                  <MoneyInput id="det-rental" label="Rental income" value={budget.income.rentalIncome} onChange={(v) => setField('income', 'rentalIncome', v)} />
                                  <MoneyInput id="det-freelance" label="Freelance income" value={budget.income.freelanceIncome} onChange={(v) => setField('income', 'freelanceIncome', v)} />
                                  <div className="space-y-1.5">
                                    <MoneyInput id="det-bonus" label="Annual bonus (optional)" value={budget.income.annualBonus} onChange={(v) => setField('income', 'annualBonus', v)} />
                                    <label className="inline-flex items-center gap-2 text-[11px] text-slate-300 cursor-pointer">
                                      <input
                                        type="checkbox"
                                        checked={budget.income.includeBonusInMonthly}
                                        onChange={(e) => setField('income', 'includeBonusInMonthly', e.target.checked)}
                                        className="rounded border-slate-600 bg-slate-950 text-blue-600"
                                      />
                                      <span>Include 1/12th of annual bonus in monthly income</span>
                                    </label>
                                  </div>
                                </div>
                              )}

                              {sec.id === 'housing' && (
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                                  <MoneyInput
                                    id="det-rent"
                                    label={budget.housing.rentMode === 'annual' ? 'Annual rent (auto ÷ 12)' : 'Monthly rent'}
                                    value={budget.housing.rentAmount}
                                    onChange={(v) => setField('housing', 'rentAmount', v)}
                                    hint={budget.housing.rentMode === 'annual' ? `Monthly equivalent: ${formatAed(summary.monthlyRent)}` : ''}
                                    rightAddon={
                                      <div className="inline-flex rounded-lg bg-slate-950 border border-slate-700 p-0.5 text-[10px] font-bold">
                                        <button type="button" onClick={() => setField('housing', 'rentMode', 'monthly')} className={`px-2 py-0.5 rounded-md ${budget.housing.rentMode === 'monthly' ? 'bg-blue-600 text-white' : 'text-slate-400'}`}>Monthly</button>
                                        <button type="button" onClick={() => setField('housing', 'rentMode', 'annual')} className={`px-2 py-0.5 rounded-md ${budget.housing.rentMode === 'annual' ? 'bg-blue-600 text-white' : 'text-slate-400'}`}>Annual</button>
                                      </div>
                                    }
                                  />
                                  <MoneyInput id="det-mortgage" label="Monthly mortgage" value={budget.housing.mortgage} onChange={(v) => setField('housing', 'mortgage', v)} />
                                  <MoneyInput id="det-maint" label="Maintenance charges" value={budget.housing.maintenance} onChange={(v) => setField('housing', 'maintenance', v)} />
                                  <MoneyInput id="det-dewa" label="DEWA / SEWA / ADDC utilities" value={budget.housing.utilities} onChange={(v) => setField('housing', 'utilities', v)} />
                                  <MoneyInput id="det-cool" label="District cooling (Empower/Emicool)" value={budget.housing.districtCooling} onChange={(v) => setField('housing', 'districtCooling', v)} />
                                  <MoneyInput id="det-net" label="Home internet" value={budget.housing.internet} onChange={(v) => setField('housing', 'internet', v)} />
                                  <MoneyInput id="det-gas" label="Gas" value={budget.housing.gas} onChange={(v) => setField('housing', 'gas', v)} />
                                  <MoneyInput id="det-hoth" label="Other housing expenses" value={budget.housing.otherHousing} onChange={(v) => setField('housing', 'otherHousing', v)} />
                                </div>
                              )}

                              {sec.id === 'dailyLiving' && (
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                                  <MoneyInput id="det-groc" label="Groceries" value={budget.dailyLiving.groceries} onChange={(v) => setField('dailyLiving', 'groceries', v)} />
                                  <MoneyInput id="det-din" label="Dining & food delivery" value={budget.dailyLiving.dining} onChange={(v) => setField('dailyLiving', 'dining', v)} />
                                  <MoneyInput id="det-hh" label="Household shopping" value={budget.dailyLiving.householdShopping} onChange={(v) => setField('dailyLiving', 'householdShopping', v)} />
                                  <MoneyInput id="det-mob" label="Mobile phone" value={budget.dailyLiving.mobile} onChange={(v) => setField('dailyLiving', 'mobile', v)} />
                                  <MoneyInput id="det-pc" label="Personal care" value={budget.dailyLiving.personalCare} onChange={(v) => setField('dailyLiving', 'personalCare', v)} />
                                  <MoneyInput id="det-cloth" label="Clothing" value={budget.dailyLiving.clothing} onChange={(v) => setField('dailyLiving', 'clothing', v)} />
                                  <MoneyInput id="det-ent" label="Entertainment" value={budget.dailyLiving.entertainment} onChange={(v) => setField('dailyLiving', 'entertainment', v)} />
                                  <MoneyInput id="det-subs" label="Online subscriptions" value={budget.dailyLiving.subscriptions} onChange={(v) => setField('dailyLiving', 'subscriptions', v)} />
                                  <MoneyInput id="det-loth" label="Other lifestyle expenses" value={budget.dailyLiving.otherLifestyle} onChange={(v) => setField('dailyLiving', 'otherLifestyle', v)} />
                                </div>
                              )}

                              {sec.id === 'transportation' && (
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                                  <MoneyInput id="det-fuel" label="Fuel (monthly)" value={budget.transportation.fuel} onChange={(v) => setField('transportation', 'fuel', v)} />
                                  <MoneyInput id="det-carloan" label="Car loan EMI (monthly)" value={budget.transportation.carLoan} onChange={(v) => setField('transportation', 'carLoan', v)} hint="Counted once here and automatically included in Debt Ratio." />
                                  <MoneyInput id="det-carins" label="Car insurance (Annual ÷ 12)" value={budget.transportation.carInsuranceAnnual} onChange={(v) => setField('transportation', 'carInsuranceAnnual', v)} />
                                  <MoneyInput id="det-carreg" label="Vehicle registration (Annual ÷ 12)" value={budget.transportation.vehicleRegAnnual} onChange={(v) => setField('transportation', 'vehicleRegAnnual', v)} />
                                  <MoneyInput id="det-carmaint" label="Car maintenance (Annual ÷ 12)" value={budget.transportation.carMaintAnnual} onChange={(v) => setField('transportation', 'carMaintAnnual', v)} />
                                  <MoneyInput id="det-salik" label="Salik (monthly)" value={budget.transportation.salik} onChange={(v) => setField('transportation', 'salik', v)} />
                                  <MoneyInput id="det-park" label="Parking (monthly)" value={budget.transportation.parking} onChange={(v) => setField('transportation', 'parking', v)} />
                                  <MoneyInput id="det-metro" label="Metro & bus (monthly)" value={budget.transportation.metroBus} onChange={(v) => setField('transportation', 'metroBus', v)} />
                                  <MoneyInput id="det-taxi" label="Taxi & ride-hailing (monthly)" value={budget.transportation.taxiRideHailing} onChange={(v) => setField('transportation', 'taxiRideHailing', v)} />
                                </div>
                              )}

                              {sec.id === 'familyEducation' && (
                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                                  <MoneyInput id="det-school" label="School fees (Annual ÷ 12)" value={budget.familyEducation.schoolFeesAnnual} onChange={(v) => setField('familyEducation', 'schoolFeesAnnual', v)} />
                                  <MoneyInput id="det-nurs" label="Nursery (monthly)" value={budget.familyEducation.nursery} onChange={(v) => setField('familyEducation', 'nursery', v)} />
                                  <MoneyInput id="det-sctrans" label="School transport (monthly)" value={budget.familyEducation.schoolTransport} onChange={(v) => setField('familyEducation', 'schoolTransport', v)} />
                                  <MoneyInput id="det-books" label="Books & uniforms (Annual ÷ 12)" value={budget.familyEducation.booksUniformsAnnual} onChange={(v) => setField('familyEducation', 'booksUniformsAnnual', v)} />
                                  <MoneyInput id="det-ccare" label="Childcare (monthly)" value={budget.familyEducation.childcare} onChange={(v) => setField('familyEducation', 'childcare', v)} />
                                  <MoneyInput id="det-dom" label="Domestic help (monthly)" value={budget.familyEducation.domesticHelp} onChange={(v) => setField('familyEducation', 'domesticHelp', v)} />
                                  <MoneyInput id="det-health" label="Healthcare & insurance (monthly)" value={budget.familyEducation.healthcare} onChange={(v) => setField('familyEducation', 'healthcare', v)} />
                                  <MoneyInput id="det-famsup" label="Family support (monthly)" value={budget.familyEducation.familySupport} onChange={(v) => setField('familyEducation', 'familySupport', v)} />
                                </div>
                              )}

                              {sec.id === 'financialCommitments' && (
                                <div className="space-y-3.5">
                                  <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200 flex items-start gap-2">
                                    <Info className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                                    <span>
                                      <strong>Avoid double-counting credit cards:</strong> Only enter
                                      existing revolving credit card debt paydowns here. If you pay
                                      your card in full each month for groceries or dining already
                                      entered above, leave Credit Card Debt Repayments at AED 0.
                                    </span>
                                  </div>
                                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                                    <MoneyInput id="det-ploan" label="Personal loan EMI" value={budget.financialCommitments.personalLoanEmi} onChange={(v) => setField('financialCommitments', 'personalLoanEmi', v)} />
                                    <MoneyInput id="det-ccdebt" label="Existing credit card debt repayments" value={budget.financialCommitments.creditCardDebtRepayment} onChange={(v) => setField('financialCommitments', 'creditCardDebtRepayment', v)} />
                                    <MoneyInput id="det-bnpl" label="Buy Now Pay Later instalments" value={budget.financialCommitments.bnplInstalments} onChange={(v) => setField('financialCommitments', 'bnplInstalments', v)} />
                                    <MoneyInput id="det-othcom" label="Other financial commitments" value={budget.financialCommitments.otherCommitments} onChange={(v) => setField('financialCommitments', 'otherCommitments', v)} />
                                  </div>
                                </div>
                              )}

                              {sec.id === 'remittances' && (
                                <div className="space-y-3.5">
                                  <div>
                                    <label htmlFor="det-rem-class" className="block text-xs font-semibold text-slate-200 mb-1.5">
                                      How should monthly money sent home be classified?
                                    </label>
                                    <select
                                      id="det-rem-class"
                                      value={budget.remittances.classification}
                                      onChange={(e) => setField('remittances', 'classification', e.target.value)}
                                      className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-xs text-white"
                                    >
                                      <option value="family_support">Family support (counted as monthly expense)</option>
                                      <option value="personal_savings">Personal savings account abroad (counted in personal savings, NOT lost expense)</option>
                                      <option value="investment">Investment transfer (counted in personal savings, NOT lost expense)</option>
                                      <option value="other_transfer">Other transfer (counted as monthly outflow)</option>
                                    </select>
                                  </div>
                                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
                                    <MoneyInput id="det-rem-amt" label="Monthly money sent home" value={budget.remittances.monthlyRemittance} onChange={(v) => setField('remittances', 'monthlyRemittance', v)} />
                                    <MoneyInput id="det-rem-fee" label="Transfer charges" value={budget.remittances.transferCharges} onChange={(v) => setField('remittances', 'transferCharges', v)} />
                                    <MoneyInput id="det-rem-oth" label="Other family commitments" value={budget.remittances.otherFamilyCommitments} onChange={(v) => setField('remittances', 'otherFamilyCommitments', v)} />
                                  </div>
                                </div>
                              )}

                              {sec.id === 'annualIrregular' && (
                                <div className="space-y-4">
                                  <p className="text-[11px] text-slate-400">
                                    Annual items are automatically divided by 12 into a monthly provision so big yearly bills don&apos;t derail your budget.
                                  </p>
                                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                                    <MoneyInput id="det-flt" label="Annual flight tickets (÷ 12)" value={budget.annualIrregular.flights} onChange={(v) => setField('annualIrregular', 'flights', v)} />
                                    <MoneyInput id="det-visa" label="Visa renewal (÷ 12)" value={budget.annualIrregular.visaRenewal} onChange={(v) => setField('annualIrregular', 'visaRenewal', v)} />
                                    <MoneyInput id="det-hol" label="Annual holidays (÷ 12)" value={budget.annualIrregular.holidays} onChange={(v) => setField('annualIrregular', 'holidays', v)} />
                                    <MoneyInput id="det-insr" label="Insurance renewals (÷ 12)" value={budget.annualIrregular.insuranceRenewals} onChange={(v) => setField('annualIrregular', 'insuranceRenewals', v)} />
                                    <MoneyInput id="det-ccfee" label="Annual credit card fees (÷ 12)" value={budget.annualIrregular.annualCardFees} onChange={(v) => setField('annualIrregular', 'annualCardFees', v)} />
                                    <MoneyInput id="det-emg" label="Emergency misc expenses (÷ 12)" value={budget.annualIrregular.emergencyMisc} onChange={(v) => setField('annualIrregular', 'emergencyMisc', v)} />
                                    <MoneyInput id="det-otha" label="Other annual expenses (÷ 12)" value={budget.annualIrregular.otherAnnual} onChange={(v) => setField('annualIrregular', 'otherAnnual', v)} />
                                  </div>

                                  {/* Custom Expense Rows (Monthly / Quarterly / Yearly / One-Time) */}
                                  <div className="pt-3 border-t border-slate-800 space-y-3">
                                    <h3 className="text-xs font-bold text-white">Add Custom Expense Row</h3>
                                    <form onSubmit={handleAddCustomExpense} className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                                      <input
                                        type="text"
                                        placeholder="Expense name (e.g. Gym)"
                                        value={customDraft.label}
                                        onChange={(e) => setCustomDraft((p) => ({ ...p, label: e.target.value }))}
                                        className="sm:col-span-4 min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-xs text-white"
                                      />
                                      <input
                                        type="number"
                                        min="0"
                                        step="any"
                                        placeholder="AED"
                                        value={customDraft.amount}
                                        onChange={(e) => setCustomDraft((p) => ({ ...p, amount: e.target.value }))}
                                        className="sm:col-span-3 min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-xs font-mono text-white"
                                      />
                                      <select
                                        value={customDraft.frequency}
                                        onChange={(e) => setCustomDraft((p) => ({ ...p, frequency: e.target.value }))}
                                        className="sm:col-span-3 min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-2 text-xs text-white"
                                      >
                                        <option value="monthly">Monthly</option>
                                        <option value="quarterly">Quarterly (÷ 3)</option>
                                        <option value="yearly">Yearly (÷ 12)</option>
                                        <option value="one_time">One-Time (separate)</option>
                                      </select>
                                      <button
                                        type="submit"
                                        className="sm:col-span-2 min-h-[40px] rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold"
                                      >
                                        Add
                                      </button>
                                    </form>

                                    {budget.customExpenses.length > 0 && (
                                      <div className="space-y-1.5">
                                        {budget.customExpenses.map((c) => (
                                          <div key={c.id} className="px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-2 text-xs">
                                            <span className="text-slate-200 truncate">
                                              <strong>{c.label}</strong> • {formatAed(c.amount)} ({c.frequency.replace('_', '-')})
                                            </span>
                                            <button
                                              type="button"
                                              onClick={() => handleRemoveCustomExpense(c.id)}
                                              aria-label={`Remove ${c.label}`}
                                              className="text-rose-400 hover:text-rose-300 p-1"
                                            >
                                              <Trash2 className="w-3.5 h-3.5" />
                                            </button>
                                          </div>
                                        ))}
                                      </div>
                                    )}
                                  </div>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* COLLAPSIBLE ADVANCED PLANNING TOOLS (All collapsed by default!) */}
              <div className="space-y-3">
                <p className="text-xs font-bold uppercase tracking-wider text-slate-400 px-1">
                  Optional Planning Tools (Expand as Needed)
                </p>

                {/* 1. Interactive What-If Simulator */}
                <div ref={whatIfRef} className="bg-slate-900/95 border border-slate-800 rounded-2xl overflow-hidden shadow-xl">
                  <button
                    type="button"
                    aria-expanded={openAdvanced.whatif}
                    onClick={() => setOpenAdvanced((p) => ({ ...p, whatif: !p.whatif }))}
                    className="w-full min-h-[56px] px-5 py-4 flex items-center justify-between gap-3 text-left hover:bg-slate-800/40 transition"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-9 h-9 rounded-xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-blue-400 shrink-0">
                        <Sliders className="w-4 h-4" />
                      </div>
                      <div>
                        <h3 className="text-sm font-bold text-white">What if my expenses change?</h3>
                        <p className="text-[11px] text-slate-400">Simulate salary raises, rent changes, new car EMIs, or spending cuts without altering your inputs.</p>
                      </div>
                    </div>
                    {openAdvanced.whatif ? <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" /> : <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />}
                  </button>

                  {openAdvanced.whatif && (
                    <div className="p-5 border-t border-slate-800 space-y-5">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                        <MoneyInput id="wi-sal" label="Salary increase (+/mo)" value={whatIf.salaryIncrease} onChange={(v) => setWhatIf((p) => ({ ...p, salaryIncrease: v }))} sliderMax={15000} step={250} />
                        <MoneyInput id="wi-addinc" label="Additional monthly income (+/mo)" value={whatIf.additionalIncome} onChange={(v) => setWhatIf((p) => ({ ...p, additionalIncome: v }))} sliderMax={10000} step={250} />
                        <MoneyInput id="wi-rentup" label="Rent increase (+/mo)" value={whatIf.rentIncrease} onChange={(v) => setWhatIf((p) => ({ ...p, rentIncrease: v }))} sliderMax={5000} step={100} />
                        <MoneyInput id="wi-rentdn" label="Rent reduction (-/mo)" value={whatIf.rentReduction} onChange={(v) => setWhatIf((p) => ({ ...p, rentReduction: v }))} sliderMax={5000} step={100} />
                        <MoneyInput id="wi-caremi" label="New car EMI (+/mo)" value={whatIf.newCarEmi} onChange={(v) => setWhatIf((p) => ({ ...p, newCarEmi: v }))} sliderMax={5000} step={100} />
                        <MoneyInput id="wi-loan" label="Additional personal loan (+/mo)" value={whatIf.additionalLoan} onChange={(v) => setWhatIf((p) => ({ ...p, additionalLoan: v }))} sliderMax={5000} step={100} />
                        <MoneyInput id="wi-din" label="Reduced dining expenses (-/mo)" value={whatIf.reducedDining} onChange={(v) => setWhatIf((p) => ({ ...p, reducedDining: v }))} sliderMax={3000} step={50} />
                        <MoneyInput id="wi-shop" label="Reduced shopping (-/mo)" value={whatIf.reducedShopping} onChange={(v) => setWhatIf((p) => ({ ...p, reducedShopping: v }))} sliderMax={3000} step={50} />
                        <MoneyInput id="wi-rem" label="Increased remittance (+/mo)" value={whatIf.increasedRemittance} onChange={(v) => setWhatIf((p) => ({ ...p, increasedRemittance: v }))} sliderMax={5000} step={100} />
                      </div>

                      {/* Before vs After Live Comparison */}
                      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
                        <div>
                          <span className="text-[10px] text-slate-400 block">Current Savings</span>
                          <span className="font-mono font-bold text-slate-200">{formatAed(whatIfResult.currentMonthlySavings)}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">New Monthly Savings</span>
                          <span className={`font-mono font-bold ${whatIfResult.newMonthlySavings >= 0 ? 'text-teal-300' : 'text-rose-300'}`}>
                            {formatAed(whatIfResult.newMonthlySavings)}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Monthly Diff</span>
                          <span className={`font-mono font-bold ${whatIfResult.monthlyDiff >= 0 ? 'text-teal-300' : 'text-rose-300'}`}>
                            {whatIfResult.monthlyDiff >= 0 ? '+' : ''}
                            {formatAed(whatIfResult.monthlyDiff)}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Annual Diff</span>
                          <span className={`font-mono font-bold ${whatIfResult.annualDiff >= 0 ? 'text-teal-300' : 'text-rose-300'}`}>
                            {whatIfResult.annualDiff >= 0 ? '+' : ''}
                            {formatAed(whatIfResult.annualDiff)}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">5-Year Diff</span>
                          <span className={`font-mono font-bold ${whatIfResult.fiveYearDiff >= 0 ? 'text-teal-300' : 'text-rose-300'}`}>
                            {whatIfResult.fiveYearDiff >= 0 ? '+' : ''}
                            {formatAed(whatIfResult.fiveYearDiff)}
                          </span>
                        </div>
                      </div>

                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={whatIfResult.monthlyDiff === 0}
                          onClick={handleApplyWhatIf}
                          className="min-h-[40px] px-4 py-2 rounded-xl bg-teal-600 hover:bg-teal-500 disabled:opacity-50 text-white text-xs font-bold transition"
                        >
                          Apply Scenario
                        </button>
                        <button
                          type="button"
                          disabled={whatIfResult.monthlyDiff === 0}
                          onClick={handleSaveScenarioForCompare}
                          className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600/20 hover:bg-blue-600/30 border border-blue-500/40 disabled:opacity-50 text-blue-200 text-xs font-bold transition"
                        >
                          Compare Scenarios
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setWhatIf({
                              salaryIncrease: 0,
                              additionalIncome: 0,
                              rentIncrease: 0,
                              rentReduction: 0,
                              newCarEmi: 0,
                              additionalLoan: 0,
                              reducedDining: 0,
                              reducedShopping: 0,
                              increasedRemittance: 0,
                              customExpenseDelta: 0,
                            })
                          }
                          className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold"
                        >
                          Reset Scenario
                        </button>
                      </div>

                      {savedScenarios.length > 0 && (
                        <div className="space-y-2 pt-2 border-t border-slate-800">
                          <p className="text-xs font-bold text-slate-300">Saved Comparison Scenarios</p>
                          {savedScenarios.map((sc) => (
                            <div key={sc.id} className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
                              <span className="font-semibold text-white">{sc.name}</span>
                              <span className="font-mono text-teal-300">
                                New: {formatAed(sc.new_monthly_savings)}/mo ({sc.annual_diff >= 0 ? '+' : ''}
                                {formatAed(sc.annual_diff)}/yr)
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* 2. Savings Goal Calculator */}
                <div ref={goalRef} className="bg-slate-900/95 border border-slate-800 rounded-2xl overflow-hidden shadow-xl">
                  <button
                    type="button"
                    aria-expanded={openAdvanced.goal}
                    onClick={() => setOpenAdvanced((p) => ({ ...p, goal: !p.goal }))}
                    className="w-full min-h-[56px] px-5 py-4 flex items-center justify-between gap-3 text-left hover:bg-slate-800/40 transition"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-9 h-9 rounded-xl bg-teal-500/15 border border-teal-500/30 flex items-center justify-center text-teal-300 shrink-0">
                        <Target className="w-4 h-4" />
                      </div>
                      <div>
                        <h3 className="text-sm font-bold text-white">When can I achieve my goal?</h3>
                        <p className="text-[11px] text-slate-400">Plan an emergency fund, car, down payment, wedding, holiday, or education target.</p>
                      </div>
                    </div>
                    {openAdvanced.goal ? <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" /> : <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />}
                  </button>

                  {openAdvanced.goal && (
                    <div className="p-5 border-t border-slate-800 space-y-4">
                      <div className="flex flex-wrap gap-1.5">
                        {GOAL_PRESETS.map((gp) => (
                          <button
                            key={gp}
                            type="button"
                            onClick={() => setGoalInput((p) => ({ ...p, name: gp }))}
                            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                              goalInput.name === gp ? 'bg-teal-600 text-white' : 'bg-slate-950 border border-slate-800 text-slate-300 hover:text-white'
                            }`}
                          >
                            {gp}
                          </button>
                        ))}
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                        <MoneyInput id="goal-target" label="Target amount" value={goalInput.targetAmount} onChange={(v) => setGoalInput((p) => ({ ...p, targetAmount: v }))} />
                        <MoneyInput id="goal-cur" label="Current savings" value={goalInput.currentSavings} onChange={(v) => setGoalInput((p) => ({ ...p, currentSavings: v }))} />
                        <MoneyInput id="goal-mo" label="Monthly contribution" value={goalInput.monthlyContribution} onChange={(v) => setGoalInput((p) => ({ ...p, monthlyContribution: v }))} />
                        <div className="space-y-1.5">
                          <label htmlFor="goal-date" className="text-xs font-semibold text-slate-200 block">
                            Optional target date
                          </label>
                          <input
                            id="goal-date"
                            type="date"
                            value={goalInput.targetDate}
                            onChange={(e) => setGoalInput((p) => ({ ...p, targetDate: e.target.value }))}
                            className="w-full min-h-[44px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                          />
                        </div>
                      </div>

                      {goalResult.surplusWarning && (
                        <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200 flex items-start gap-2">
                          <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                          <span>{goalResult.surplusWarning}</span>
                        </div>
                      )}

                      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-bold text-white">{goalResult.name}</span>
                          <span className="font-mono font-bold text-teal-300">{goalResult.progressPct.toFixed(1)}% saved</span>
                        </div>
                        <div className="w-full h-2.5 rounded-full bg-slate-800 overflow-hidden">
                          <div className="h-full bg-teal-500 rounded-full transition-all" style={{ width: `${goalResult.progressPct}%` }} />
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs pt-1">
                          <div>
                            <span className="text-[10px] text-slate-400 block">Remaining Required</span>
                            <span className="font-mono font-bold text-white">{fmtDisplay(goalResult.remainingAmount)}</span>
                          </div>
                          <div>
                            <span className="text-[10px] text-slate-400 block">Estimated Timeline</span>
                            <span className="font-bold text-teal-300">{goalResult.timelineLabel}</span>
                          </div>
                          {goalResult.requiredMonthlyForTargetDate !== null && (
                            <div>
                              <span className="text-[10px] text-slate-400 block">Needed for Target Date</span>
                              <span className="font-mono font-bold text-blue-300">
                                {formatAed(goalResult.requiredMonthlyForTargetDate)}/mo
                              </span>
                            </div>
                          )}
                        </div>
                        <p className="text-[11px] text-slate-500">Assumes 0% investment return by default; months rounded up to the next full month.</p>
                      </div>
                    </div>
                  )}
                </div>

                {/* 3. Emergency Fund Calculator */}
                <div ref={emergencyRef} className="bg-slate-900/95 border border-slate-800 rounded-2xl overflow-hidden shadow-xl">
                  <button
                    type="button"
                    aria-expanded={openAdvanced.emergency}
                    onClick={() => setOpenAdvanced((p) => ({ ...p, emergency: !p.emergency }))}
                    className="w-full min-h-[56px] px-5 py-4 flex items-center justify-between gap-3 text-left hover:bg-slate-800/40 transition"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-300 shrink-0">
                        <Shield className="w-4 h-4" />
                      </div>
                      <div>
                        <h3 className="text-sm font-bold text-white">Emergency Fund Planner</h3>
                        <p className="text-[11px] text-slate-400">Estimate 3 to 12 months of essential expenses as a personal planning scenario.</p>
                      </div>
                    </div>
                    {openAdvanced.emergency ? <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" /> : <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />}
                  </button>

                  {openAdvanced.emergency && (
                    <div className="p-5 border-t border-slate-800 space-y-4">
                      <div className="flex flex-wrap items-center gap-2">
                        {[3, 6, 9, 12].map((m) => (
                          <button
                            key={m}
                            type="button"
                            onClick={() => setEfMonths(m)}
                            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                              efMonths === m ? 'bg-blue-600 text-white' : 'bg-slate-950 border border-slate-800 text-slate-300'
                            }`}
                          >
                            {m} Months
                          </button>
                        ))}
                        <div className="inline-flex items-center gap-1.5 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-xs">
                          <span className="text-slate-400">Custom:</span>
                          <input
                            type="number"
                            min="1"
                            max="36"
                            aria-label="Custom emergency fund months"
                            value={efMonths}
                            onChange={(e) => setEfMonths(Math.max(1, Math.min(36, Number(e.target.value) || 1)))}
                            className="w-12 bg-transparent text-white font-mono text-center focus:outline-none"
                          />
                          <span className="text-slate-400">mo</span>
                        </div>
                      </div>

                      <div className="space-y-2">
                        <p className="text-xs font-semibold text-slate-300">Select which expenses are essential for your household:</p>
                        <div className="flex flex-wrap gap-2">
                          {summary.expenseGroups.map((g) => (
                            <label key={g.key} className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={Boolean(efEssentialGroups[g.key])}
                                onChange={(e) => setEfEssentialGroups((p) => ({ ...p, [g.key]: e.target.checked }))}
                                className="rounded border-slate-600 bg-slate-900 text-blue-600"
                              />
                              <span>{g.label}</span>
                            </label>
                          ))}
                        </div>
                      </div>

                      <MoneyInput id="ef-existing" label="Existing emergency savings" value={efExisting} onChange={setEfExisting} />

                      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                        <div>
                          <span className="text-[10px] text-slate-400 block">Essential / Month</span>
                          <span className="font-mono font-bold text-white">{formatAed(emergencyResult.essentialMonthlyExpenses)}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">{emergencyResult.months}-Month Target</span>
                          <span className="font-mono font-bold text-teal-300">{formatAed(emergencyResult.targetAmount)}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Remaining Needed</span>
                          <span className="font-mono font-bold text-white">{formatAed(emergencyResult.remainingAmount)}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Est. Time (at surplus)</span>
                          <span className="font-bold text-blue-300">
                            {emergencyResult.monthsToReach === 0
                              ? 'Funded'
                              : emergencyResult.monthsToReach !== null
                              ? `${emergencyResult.monthsToReach} months`
                              : 'Needs surplus'}
                          </span>
                        </div>
                      </div>
                    </div>
                  )}
                </div>

                {/* 4. UAE Rent Cheque Planner (Collapsed by default) */}
                <div className="bg-slate-900/95 border border-slate-800 rounded-2xl overflow-hidden shadow-xl">
                  <button
                    type="button"
                    aria-expanded={openAdvanced.rentCheque}
                    onClick={() => setOpenAdvanced((p) => ({ ...p, rentCheque: !p.rentCheque }))}
                    className="w-full min-h-[56px] px-5 py-4 flex items-center justify-between gap-3 text-left hover:bg-slate-800/40 transition"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-9 h-9 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-300 shrink-0">
                        <Home className="w-4 h-4" />
                      </div>
                      <div>
                        <h3 className="text-sm font-bold text-white">UAE Rent Cheque Planner</h3>
                        <p className="text-[11px] text-slate-400">Plan 1, 2, 4, 6, or 12 rent cheques, refundable deposit, and monthly cash reserves.</p>
                      </div>
                    </div>
                    {openAdvanced.rentCheque ? <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" /> : <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />}
                  </button>

                  {openAdvanced.rentCheque && (
                    <div className="p-5 border-t border-slate-800 space-y-4">
                      <p className="text-[11px] text-slate-400">
                        Uses your annual rent ({formatAed(annualRentForCheques)}) from Housing above — never double-counted in your monthly expenses. Refundable security deposit is shown separately from moving costs.
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                        <div className="space-y-1.5">
                          <label htmlFor="rc-num" className="text-xs font-semibold text-slate-200 block">Number of cheques</label>
                          <select
                            id="rc-num"
                            value={rentPlanInput.numCheques}
                            onChange={(e) => setRentPlanInput((p) => ({ ...p, numCheques: Number(e.target.value), customCheques: null }))}
                            className="w-full min-h-[44px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                          >
                            {[1, 2, 3, 4, 6, 12].map((n) => (
                              <option key={n} value={n}>{n} Cheque{n === 1 ? '' : 's'}</option>
                            ))}
                          </select>
                        </div>
                        <div className="space-y-1.5">
                          <label htmlFor="rc-date" className="text-xs font-semibold text-slate-200 block">First cheque date</label>
                          <input
                            id="rc-date"
                            type="date"
                            value={rentPlanInput.firstPaymentDate}
                            onChange={(e) => setRentPlanInput((p) => ({ ...p, firstPaymentDate: e.target.value, customCheques: null }))}
                            className="w-full min-h-[44px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                          />
                        </div>
                        <MoneyInput id="rc-dep" label="Refundable security deposit" value={rentPlanInput.securityDeposit} onChange={(v) => setRentPlanInput((p) => ({ ...p, securityDeposit: v }))} />
                        <MoneyInput id="rc-comm" label="Agency commission (non-refundable)" value={rentPlanInput.agencyCommission} onChange={(v) => setRentPlanInput((p) => ({ ...p, agencyCommission: v }))} />
                        <MoneyInput id="rc-mov" label="Ejari / DEWA / moving expenses" value={rentPlanInput.movingExpenses} onChange={(v) => setRentPlanInput((p) => ({ ...p, movingExpenses: v }))} />
                      </div>

                      <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                        <div>
                          <span className="text-[10px] text-slate-400 block">Monthly Reserve</span>
                          <span className="font-mono font-bold text-blue-300">{formatAed(rentChequeResult.monthlyReserveRequired)}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Est. Cheque Amount</span>
                          <span className="font-mono font-bold text-white">{formatAed(rentChequeResult.estimatedChequeAmount)}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Initial Cash Needed</span>
                          <span className="font-mono font-bold text-amber-300">{formatAed(rentChequeResult.initialCashNeeded)}</span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Rent % of Salary</span>
                          <span className="font-mono font-bold text-white">{rentChequeResult.rentSalaryPct.toFixed(1)}%</span>
                        </div>
                      </div>

                      {rentChequeResult.schedule.length > 0 && (
                        <div className="space-y-2">
                          <p className="text-xs font-bold text-slate-300">Editable Cheque Schedule</p>
                          <div className="space-y-1.5">
                            {rentChequeResult.schedule.map((ch, idx) => (
                              <div key={ch.index} className="grid grid-cols-12 gap-2 items-center text-xs bg-slate-950 border border-slate-800 rounded-xl p-2">
                                <span className="col-span-3 font-semibold text-slate-300 pl-1">Cheque #{ch.index}</span>
                                <input
                                  type="date"
                                  value={ch.date}
                                  onChange={(e) => {
                                    const next = rentChequeResult.schedule.map((row, i) =>
                                      i === idx ? { ...row, date: e.target.value } : row
                                    );
                                    setRentPlanInput((p) => ({ ...p, customCheques: next }));
                                  }}
                                  className="col-span-5 bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-xs text-white"
                                />
                                <input
                                  type="number"
                                  min="0"
                                  value={ch.amount}
                                  onChange={(e) => {
                                    const next = rentChequeResult.schedule.map((row, i) =>
                                      i === idx ? { ...row, amount: Number(e.target.value) || 0 } : row
                                    );
                                    setRentPlanInput((p) => ({ ...p, customCheques: next }));
                                  }}
                                  className="col-span-4 bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-xs font-mono text-white text-right"
                                />
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* 5. Optional 50/30/20 Budgeting Guideline */}
                <div className="bg-slate-900/95 border border-slate-800 rounded-2xl overflow-hidden shadow-xl">
                  <button
                    type="button"
                    aria-expanded={openAdvanced.rule503020}
                    onClick={() => setOpenAdvanced((p) => ({ ...p, rule503020: !p.rule503020 }))}
                    className="w-full min-h-[56px] px-5 py-4 flex items-center justify-between gap-3 text-left hover:bg-slate-800/40 transition"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-9 h-9 rounded-xl bg-purple-500/15 border border-purple-500/30 flex items-center justify-center text-purple-300 shrink-0">
                        <PieChartIcon className="w-4 h-4" />
                      </div>
                      <div>
                        <h3 className="text-sm font-bold text-white">Optional 50 / 30 / 20 Budget Comparison</h3>
                        <p className="text-[11px] text-slate-400">Compare your Needs, Wants, and Savings against a customizable guideline.</p>
                      </div>
                    </div>
                    {openAdvanced.rule503020 ? <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" /> : <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />}
                  </button>

                  {openAdvanced.rule503020 && (
                    <div className="p-5 border-t border-slate-800 space-y-4">
                      <p className="text-xs text-slate-400">
                        This is a general budgeting guideline and may not suit every UAE household.
                        Family support, healthcare, education, and contractual commitments are always
                        grouped under Needs, never unnecessary Wants.
                      </p>

                      <div className="grid grid-cols-3 gap-2.5 text-xs">
                        {['needs', 'wants', 'savings'].map((k) => (
                          <div key={k} className="p-2.5 rounded-xl bg-slate-950 border border-slate-800">
                            <label className="text-[10px] uppercase font-bold text-slate-400 block">{k} %</label>
                            <input
                              type="number"
                              min="0"
                              max="100"
                              value={ruleSplit[k]}
                              onChange={(e) => {
                                const val = Math.max(0, Math.min(100, Number(e.target.value) || 0));
                                setRuleSplit((prev) => {
                                  if (k === 'needs') {
                                    const rem = 100 - val;
                                    const w = Math.min(prev.wants, rem);
                                    return { needs: val, wants: w, savings: rem - w };
                                  }
                                  if (k === 'wants') {
                                    const rem = 100 - val;
                                    const n = Math.min(prev.needs, rem);
                                    return { needs: n, wants: val, savings: rem - n };
                                  }
                                  const rem = 100 - val;
                                  const n = Math.min(prev.needs, rem);
                                  return { needs: n, wants: rem - n, savings: val };
                                });
                              }}
                              className="w-full mt-1 bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 font-mono text-white"
                            />
                          </div>
                        ))}
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                        {[
                          { label: 'Needs', data: ruleComparison.needs, color: 'text-blue-300' },
                          { label: 'Wants', data: ruleComparison.wants, color: 'text-amber-300' },
                          { label: 'Savings', data: ruleComparison.savings, color: 'text-teal-300' },
                        ].map((b) => (
                          <div key={b.label} className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
                            <div className="flex items-center justify-between">
                              <span className="font-bold text-white">{b.label}</span>
                              <span className={`font-mono font-bold ${b.color}`}>
                                {b.data.actualPct.toFixed(1)}% / {b.data.targetPct}%
                              </span>
                            </div>
                            <p className="text-[11px] text-slate-400">
                              Actual: <strong className="text-slate-200">{formatAed(b.data.actualAmount)}</strong>
                            </p>
                            <p className="text-[11px] text-slate-500">Target: {formatAed(b.data.targetAmount)}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* RIGHT COLUMN: Sticky Live Financial Summary & Visualisations */}
            <div ref={resultsRef} className="lg:col-span-5 lg:sticky lg:top-20 space-y-5">
              <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-2xl space-y-5">
                {/* Primary Monthly Surplus / Shortfall Banner */}
                <div
                  className={`p-5 rounded-2xl border ${
                    summary.isShortfall
                      ? 'bg-rose-500/10 border-rose-500/40'
                      : 'bg-gradient-to-br from-teal-500/15 via-slate-950 to-blue-500/10 border-teal-500/35'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`text-xs font-bold uppercase tracking-wider ${
                        summary.isShortfall ? 'text-rose-300' : 'text-teal-300'
                      }`}
                    >
                      {summary.isShortfall ? 'Monthly Shortfall' : 'Potential Monthly Savings'}
                    </span>
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-xs font-mono font-bold ${
                        summary.isShortfall
                          ? 'bg-rose-500/20 text-rose-200'
                          : 'bg-teal-500/20 text-teal-200'
                      }`}
                    >
                      {summary.isShortfall
                        ? summary.expenseExcessPct !== null
                          ? `+${Number.isInteger(summary.expenseExcessPct) ? summary.expenseExcessPct : summary.expenseExcessPct.toFixed(1)}% over income`
                          : 'No income entered'
                        : `${summary.savingsRatePct.toFixed(2)}%`}
                    </span>
                  </div>

                  <p className="text-3xl sm:text-4xl font-mono font-extrabold text-white mt-2 tracking-tight tabular-nums">
                    {summary.isShortfall
                      ? `Monthly shortfall: ${fmtDisplay(summary.shortfallAmount)}`
                      : fmtDisplay(summary.monthlySurplus)}
                  </p>

                  {summary.isShortfall && summary.shortfallExplanation && (
                    <p className="text-xs text-rose-200/95 mt-2 font-medium">
                      {summary.shortfallExplanation}
                    </p>
                  )}

                  {summary.remittanceSavingsMonthly > 0 && (
                    <p className="text-[11px] text-teal-200/90 mt-2">
                      Includes {fmtDisplay(summary.remittanceSavingsMonthly)}/mo sent to your own
                      savings/investments (local cash remaining:{' '}
                      {fmtDisplay(summary.localCashAfterRemittanceSavings)}).
                    </p>
                  )}

                  {/* Monthly Savings Progress Indicator */}
                  <div className="mt-4 space-y-1">
                    <div className="flex items-center justify-between text-[11px] text-slate-400">
                      <span>Savings rate progress (20% reference)</span>
                      <span className="font-mono text-slate-200">
                        {summary.isShortfall ? '0%' : `${Math.min(100, summary.savingsRatePct).toFixed(1)}%`}
                      </span>
                    </div>
                    <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all ${
                          summary.isShortfall
                            ? 'bg-rose-500'
                            : summary.savingsRatePct >= 20
                            ? 'bg-teal-400'
                            : 'bg-amber-400'
                        }`}
                        style={{
                          width: summary.isShortfall
                            ? '100%'
                            : `${Math.min(100, Math.max(0, (summary.savingsRatePct / 20) * 100))}%`,
                        }}
                      />
                    </div>
                  </div>
                </div>

                {/* Key Metrics Grid */}
                <div className="grid grid-cols-2 gap-3">
                  <div className="p-3.5 rounded-xl bg-slate-950/85 border border-blue-500/25">
                    <span className="text-[11px] text-blue-300 block font-semibold">Monthly Income</span>
                    <span className="text-base sm:text-lg font-mono font-extrabold text-white mt-0.5 block tabular-nums">
                      {fmtDisplay(summary.totalMonthlyIncome)}
                    </span>
                  </div>
                  <div className="p-3.5 rounded-xl bg-slate-950/85 border border-slate-800">
                    <span className="text-[11px] text-slate-400 block font-semibold">Monthly Expenses</span>
                    <span className="text-base sm:text-lg font-mono font-extrabold text-white mt-0.5 block tabular-nums">
                      {fmtDisplay(summary.totalMonthlyExpenses)}
                    </span>
                  </div>
                  <div
                    className={`p-3.5 rounded-xl bg-slate-950/85 border ${
                      summary.isShortfall ? 'border-rose-500/35' : 'border-teal-500/25'
                    }`}
                  >
                    <span
                      className={`text-[11px] block font-semibold ${
                        summary.isShortfall ? 'text-rose-300' : 'text-teal-300'
                      }`}
                    >
                      {summary.isShortfall ? 'Projected Annual Shortfall' : 'Estimated Annual Savings'}
                    </span>
                    <span
                      className={`text-base font-mono font-extrabold mt-0.5 block tabular-nums ${
                        summary.isShortfall ? 'text-rose-300' : 'text-teal-200'
                      }`}
                    >
                      {summary.isShortfall
                        ? fmtDisplay(summary.projectedAnnualShortfall)
                        : fmtDisplay(summary.annualSavings)}
                    </span>
                  </div>
                  <div
                    className={`p-3.5 rounded-xl bg-slate-950/85 border ${
                      summary.isShortfall ? 'border-rose-500/35' : 'border-teal-500/25'
                    }`}
                  >
                    <span
                      className={`text-[11px] block font-semibold ${
                        summary.isShortfall ? 'text-rose-300' : 'text-teal-300'
                      }`}
                    >
                      {summary.isShortfall ? 'Projected Five-Year Shortfall' : '5-Year Potential'}
                    </span>
                    <span
                      className={`text-base font-mono font-extrabold mt-0.5 block tabular-nums ${
                        summary.isShortfall ? 'text-rose-300' : 'text-teal-200'
                      }`}
                    >
                      {summary.isShortfall
                        ? fmtDisplay(summary.projectedFiveYearShortfall)
                        : fmtDisplay(summary.fiveYearSavings)}
                    </span>
                  </div>
                </div>

                {/* Ratios Strip */}
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="px-3.5 py-2.5 rounded-xl bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-2">
                    <span className="text-slate-400">Housing &amp; Utilities %</span>
                    <span className={`font-mono font-bold ${summary.housingPct > 35 ? 'text-amber-300' : 'text-white'}`}>
                      {summary.housingPct.toFixed(1)}%
                    </span>
                  </div>
                  <div className="px-3.5 py-2.5 rounded-xl bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-2">
                    <span className="text-slate-400">Debt %</span>
                    <span className={`font-mono font-bold ${summary.debtPct > 30 ? 'text-amber-300' : 'text-white'}`}>
                      {summary.debtPct.toFixed(1)}%
                    </span>
                  </div>
                </div>

                {summary.oneTimeExpensesTotal > 0 && (
                  <div className="px-3.5 py-2 rounded-xl bg-slate-950/70 border border-slate-800 text-[11px] text-slate-400 flex items-center justify-between">
                    <span>One-time expenses (separate from monthly)</span>
                    <span className="font-mono font-bold text-slate-200">{formatAed(summary.oneTimeExpensesTotal)}</span>
                  </div>
                )}

                {/* Home Country Currency Selector */}
                <div className="p-3.5 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-300 inline-flex items-center gap-1.5">
                      <Globe2 className="w-3.5 h-3.5 text-blue-400" /> Display Currency
                    </span>
                    <select
                      aria-label="Home country display currency"
                      value={displayCurrency}
                      onChange={(e) => {
                        setDisplayCurrency(e.target.value);
                        setManualRate('');
                      }}
                      className="min-h-[34px] bg-slate-900 border border-slate-700 rounded-lg px-2.5 text-xs font-semibold text-white"
                    >
                      {CURRENCY_OPTIONS.map((c) => (
                        <option key={c.code} value={c.code}>
                          {c.code} — {c.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  {displayCurrency !== 'AED' && (
                    <div className="space-y-1.5 text-[11px] text-slate-400">
                      {activeFx.unavailableFor ? (
                        <p className="text-amber-300">
                          Live {displayCurrency} rate is currently unavailable — showing AED. You can
                          enter a manual rate below:
                        </p>
                      ) : (
                        <p>
                          Rate used: <strong className="text-slate-200">1 AED = {activeFx.rate.toFixed(4)} {activeFx.code}</strong>{' '}
                          ({activeFx.source}{activeFx.updated ? ` • ${activeFx.updated}` : ''})
                        </p>
                      )}
                      <div className="flex items-center gap-2">
                        <label htmlFor="manual-fx" className="text-[11px] text-slate-400 shrink-0">
                          Manual rate (optional):
                        </label>
                        <input
                          id="manual-fx"
                          type="number"
                          min="0"
                          step="any"
                          placeholder={`1 AED = ? ${displayCurrency}`}
                          value={manualRate}
                          onChange={(e) => setManualRate(e.target.value)}
                          className="flex-1 min-h-[32px] bg-slate-900 border border-slate-700 rounded-lg px-2 text-xs font-mono text-white"
                        />
                      </div>
                      <p className="text-[10px] text-slate-500">
                        Actual bank and remittance exchange rates and transfer fees may differ.
                      </p>
                    </div>
                  )}
                </div>

                {/* Visual Financial Summary: Donut Chart (or Income vs Expenses Bar Chart on Shortfall!) */}
                {(summary.totalMonthlyIncome > 0 || summary.totalMonthlyExpenses > 0) && (
                  <div className="space-y-3 pt-1">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                      {summary.isShortfall ? 'Income vs Expenses' : 'Salary Distribution'}
                    </h3>

                    {summary.isShortfall ? (
                      <div className="h-48 bg-slate-950/70 rounded-xl border border-slate-800 p-3">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={shortfallChartData} layout="vertical" margin={{ left: 10, right: 16 }}>
                            <XAxis type="number" hide />
                            <YAxis type="category" dataKey="name" width={110} tick={{ fill: '#cbd5e1', fontSize: 11 }} />
                            <Tooltip
                              formatter={(val) => fmtDisplay(val)}
                              contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '10px', fontSize: '12px' }}
                            />
                            <Bar dataKey="amount" radius={[0, 8, 8, 0]}>
                              {shortfallChartData.map((d) => (
                                <Cell key={d.name} fill={d.fill} />
                              ))}
                            </Bar>
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    ) : (
                      <div className="relative h-52 bg-slate-950/70 rounded-xl border border-slate-800 p-2">
                        <ResponsiveContainer width="100%" height="100%">
                          <PieChart>
                            <Pie
                              data={summary.chartGroups.filter((g) => g.amount > 0)}
                              dataKey="amount"
                              nameKey="label"
                              innerRadius="58%"
                              outerRadius="84%"
                              paddingAngle={2}
                              onClick={(entry) => handleChartCategoryClick(entry?.sectionId)}
                            >
                              {summary.chartGroups
                                .filter((g) => g.amount > 0)
                                .map((g) => (
                                  <Cell key={g.key} fill={g.color} className="cursor-pointer" />
                                ))}
                            </Pie>
                            <Tooltip
                              formatter={(val) => fmtDisplay(val)}
                              contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '10px', fontSize: '12px' }}
                            />
                          </PieChart>
                        </ResponsiveContainer>
                        {/* Clear Centre Label */}
                        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                          <span className="text-[10px] font-bold uppercase text-slate-400">Savings</span>
                          <span className="text-lg font-mono font-extrabold text-teal-300">
                            {summary.savingsRatePct.toFixed(1)}%
                          </span>
                        </div>
                      </div>
                    )}

                    {/* Clickable Horizontal Breakdown Bars */}
                    <div className="space-y-2">
                      {summary.chartGroups
                        .filter((g) => g.amount > 0)
                        .map((g) => (
                          <button
                            key={g.key}
                            type="button"
                            onClick={() => handleChartCategoryClick(g.sectionId)}
                            className="w-full text-left p-2.5 rounded-xl bg-slate-950/60 hover:bg-slate-800/60 border border-slate-800/80 transition space-y-1.5"
                          >
                            <div className="flex items-center justify-between gap-2 text-xs">
                              <span className="font-semibold text-slate-200 truncate">{g.label}</span>
                              <span className="font-mono text-white shrink-0">
                                {fmtDisplay(g.amount)}{' '}
                                <span className="text-slate-400">({g.pctOfIncome.toFixed(1)}%)</span>
                              </span>
                            </div>
                            <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden">
                              <div
                                className="h-full rounded-full"
                                style={{
                                  width: `${Math.min(100, Math.max(2, g.pctOfIncome))}%`,
                                  backgroundColor: g.color,
                                }}
                              />
                            </div>
                          </button>
                        ))}
                    </div>
                  </div>
                )}

                {/* Smart Financial Insights (Max 4) */}
                {insights.length > 0 && (
                  <div className="space-y-2.5 pt-2 border-t border-slate-800">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                      Smart Financial Insights
                    </h3>
                    {insights.map((ins) => (
                      <div
                        key={ins.id}
                        className="p-3 rounded-xl bg-slate-950/80 border border-slate-800 flex items-start justify-between gap-2.5 text-xs"
                      >
                        <p className="text-slate-200 leading-relaxed">{ins.text}</p>
                        <button
                          type="button"
                          onClick={() => handleInsightJump(ins.actionTarget)}
                          className="text-[11px] font-bold text-blue-400 hover:text-blue-300 shrink-0 whitespace-nowrap mt-0.5"
                        >
                          {ins.actionLabel}
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                {exportError && (
                  <p className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-xl p-3">
                    {exportError}
                  </p>
                )}

                {/* Free Download & Privacy-Safe Share Actions */}
                <div className="space-y-2.5 pt-2 border-t border-slate-800">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    <button
                      type="button"
                      disabled={Boolean(isExporting)}
                      onClick={() => handleExport('pdf')}
                      className="min-h-[44px] px-4 py-2.5 rounded-xl bg-teal-600 hover:bg-teal-500 disabled:opacity-60 text-white text-xs font-bold shadow-lg shadow-teal-600/20 transition inline-flex items-center justify-center gap-1.5 whitespace-nowrap"
                    >
                      <Download className="w-3.5 h-3.5 shrink-0" />
                      <span>{isExporting === 'pdf' ? 'Building PDF...' : 'Download PDF Report'}</span>
                    </button>
                    <button
                      type="button"
                      disabled={Boolean(isExporting)}
                      onClick={() => handleExport('excel')}
                      className="min-h-[44px] px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs font-bold transition inline-flex items-center justify-center gap-1.5 whitespace-nowrap"
                    >
                      <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" />
                      <span>{isExporting === 'excel' ? 'Building Excel...' : 'Download Excel Planner'}</span>
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setShareOpen(true)}
                      className="min-h-[38px] px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-100 font-semibold inline-flex items-center gap-1.5"
                    >
                      <Share2 className="w-3.5 h-3.5 text-teal-400" />
                      <span>Share Summary</span>
                    </button>

                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={handleSaveLocally}
                        className="min-h-[38px] px-2.5 py-1.5 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800 font-medium inline-flex items-center gap-1"
                        title="Optional: save privately in this browser only"
                      >
                        <BookmarkCheck className="w-3.5 h-3.5 text-blue-400" />
                        <span>Save Locally</span>
                      </button>
                      {hasLocalSaved && (
                        <button
                          type="button"
                          onClick={handleLoadLocalSaved}
                          className="min-h-[38px] px-2.5 py-1.5 rounded-xl text-blue-300 hover:text-blue-200 font-medium"
                        >
                          Restore
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleResetAll(true)}
                        className="min-h-[38px] px-2.5 py-1.5 rounded-xl text-rose-300 hover:bg-rose-500/10 font-semibold"
                      >
                        Clear My Data
                      </button>
                    </div>
                  </div>
                </div>
              </div>

              {/* Connect to CardWise CTA Card */}
              <div className="bg-gradient-to-br from-blue-950/70 via-slate-900 to-teal-950/50 border border-blue-500/35 rounded-2xl p-5 sm:p-6 shadow-2xl space-y-3.5">
                <h3 className="text-lg font-extrabold text-white">
                  Are your actual expenses higher than you think?
                </h3>
                <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
                  Upload your bank statement and discover where your money really goes — free and
                  without registration.
                </p>

                <div className="flex flex-col sm:flex-row flex-wrap gap-2.5">
                  <button
                    type="button"
                    onClick={() => onOpenTool && onOpenTool('/bank-statement-analyser')}
                    className="min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs sm:text-sm font-bold shadow-lg shadow-blue-600/25 transition inline-flex items-center justify-center gap-2"
                  >
                    <span>Analyse My Statement Free</span>
                    <ArrowRight className="w-4 h-4 shrink-0" />
                  </button>
                  {!user ? (
                    <button
                      type="button"
                      onClick={() => {
                        trackConversionEvent('salary_calc_signup_clicked', { source: 'salary_calculator' });
                        if (onGetStarted) onGetStarted();
                      }}
                      className="min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-100 text-xs sm:text-sm font-semibold transition"
                    >
                      Create My Free CardWise Account
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={isSavingBudget || summary.totalMonthlyExpenses <= 0}
                      onClick={() => handleSaveToCardWiseAccount(false)}
                      className="min-h-[44px] px-4 py-2.5 rounded-xl bg-teal-600 hover:bg-teal-500 disabled:opacity-50 text-white text-xs sm:text-sm font-bold transition"
                    >
                      {isSavingBudget ? 'Saving...' : 'Save Budget to My Account'}
                    </button>
                  )}
                </div>

                {saveBudgetStatus?.status === 'confirmation_required' && (
                  <div className="p-3.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-xs text-amber-100 space-y-2">
                    <p className="font-semibold">{saveBudgetStatus.message}</p>
                    <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                      {saveBudgetStatus.conflicts.map((c) => (
                        <li key={c.category}>
                          {c.category}: existing {formatAed(c.existing_budget)} → proposed {formatAed(c.proposed_budget)}
                        </li>
                      ))}
                    </ul>
                    <div className="flex gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => handleSaveToCardWiseAccount(true)}
                        className="px-3 py-1.5 rounded-lg bg-amber-500 text-slate-950 font-bold text-xs"
                      >
                        Confirm Overwrite
                      </button>
                      <button
                        type="button"
                        onClick={() => setSaveBudgetStatus(null)}
                        className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-200 text-xs"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}

                {saveBudgetStatus?.status === 'saved' && (
                  <p className="text-xs text-teal-300 font-semibold">
                    Saved {saveBudgetStatus.saved_count} monthly category budget(s) to your CardWise account.
                  </p>
                )}
              </div>
            </div>
          </div>
        </section>

        {/* PUBLIC SEO CONTENT SECTIONS */}
        <section id="how-it-works" className="mt-14 py-12 px-4 sm:px-6 border-t border-slate-800/70">
          <div className="max-w-5xl mx-auto space-y-8">
            <div className="text-center space-y-2">
              <h2 className="text-2xl sm:text-3xl font-extrabold text-white">
                How to Plan Your UAE Salary &amp; Monthly Savings
              </h2>
              <p className="text-xs sm:text-sm text-slate-400 max-w-2xl mx-auto">
                Practical guidance for Dubai, Abu Dhabi, Sharjah, and UAE residents — built around
                real UAE expenses like annual rent cheques, Salik, school fees, and remittances.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {[
                {
                  title: 'How to Calculate Monthly Savings in the UAE',
                  body: 'Subtract all recurring monthly expenses — plus 1/12th of annual costs like rent, flights, car insurance, and visa renewals — from your monthly take-home income. Your savings rate is Monthly Surplus ÷ Monthly Income × 100.',
                },
                {
                  title: 'How Much Rent Can You Afford in Dubai?',
                  body: 'Many UAE residents convert annual Ejari rent into a monthly figure (Annual Rent ÷ 12) and track housing as a percentage of take-home salary. Include DEWA, district cooling, and internet so you see the true housing share.',
                },
                {
                  title: 'How to Plan Annual & Cheque Expenses',
                  body: 'Because UAE rents, car registrations, and school terms often arrive as large lump sums, setting aside a monthly provision prevents sudden budget shortfalls during cheque months.',
                },
                {
                  title: 'How to Classify Remittances Accurately',
                  body: 'Money sent abroad for family support is a recurring monthly outflow, whereas transfers into your own home-country savings or investment account build your net worth and should not be counted as lost spending.',
                },
                {
                  title: 'How to Manage a UAE Family Budget',
                  body: 'Combine household income streams, divide annual school fees and uniforms into monthly reserves, and separate refundable security deposits from consumption expenses.',
                },
                {
                  title: 'Check Your Budget Against Real Statements',
                  body: 'Planning is step one — comparing your planned budget against your actual bank or credit card statements reveals hidden bank charges, subscriptions, and dining creep.',
                },
              ].map((card) => (
                <div key={card.title} className="p-5 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-2">
                  <h3 className="text-sm font-bold text-white">{card.title}</h3>
                  <p className="text-xs text-slate-400 leading-relaxed">{card.body}</p>
                </div>
              ))}
            </div>

            {/* Cross-Tool Recommendations */}
            <div className="p-5 rounded-2xl bg-slate-900/80 border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h3 className="text-sm font-bold text-white">Explore More Free UAE Tools</h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Convert PDF bank statements into Excel or run a full spending analysis without signing up.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => onOpenTool && onOpenTool('/bank-statement-analyser')}
                  className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600/20 hover:bg-blue-600/30 border border-blue-500/40 text-blue-200 text-xs font-bold transition"
                >
                  Bank Statement Analyser
                </button>
                <button
                  type="button"
                  onClick={() => onOpenTool && onOpenTool('/bank-statement-to-excel')}
                  className="min-h-[40px] px-4 py-2 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/40 text-emerald-200 text-xs font-bold transition"
                >
                  PDF to Excel Converter
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* FAQ SECTION */}
        <section id="faq" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
          <div className="max-w-3xl mx-auto space-y-5">
            <div className="text-center space-y-1.5">
              <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-teal-400">
                <HelpCircle className="w-4 h-4" /> FAQ
              </div>
              <h2 className="text-2xl sm:text-3xl font-extrabold text-white">
                UAE Salary &amp; Savings Questions
              </h2>
            </div>

            <div className="space-y-2.5">
              {SALARY_FAQS.map((item, idx) => {
                const isOpen = openFaqIdx === idx;
                return (
                  <div key={item.q} className="rounded-2xl bg-slate-900/70 border border-slate-800 overflow-hidden">
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      onClick={() => setOpenFaqIdx(isOpen ? -1 : idx)}
                      className="w-full min-h-[52px] px-5 py-3.5 text-left flex items-center justify-between gap-3 text-sm font-semibold text-white hover:bg-slate-800/40 transition"
                    >
                      <span>{item.q}</span>
                      <ChevronDown className={`w-4 h-4 text-slate-400 shrink-0 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
                    </button>
                    {isOpen && (
                      <div className="px-5 pb-4 pt-3 border-t border-slate-800/70 text-xs sm:text-sm text-slate-300 leading-relaxed">
                        {item.a}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* MOBILE COMPACT STICKY SUMMARY BAR (< lg only) */}
        <div className="lg:hidden fixed bottom-0 left-0 right-0 z-30 bg-[#0b0f19]/96 backdrop-blur-md border-t border-slate-800 px-4 py-3 shadow-2xl">
          <div className="max-w-lg mx-auto">
            <div className="flex items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => setMobileSummaryExpanded((v) => !v)}
                className="text-left min-w-0 flex-1"
              >
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block">
                  {summary.isShortfall ? 'Monthly Shortfall' : 'Potential Monthly Savings'}
                </span>
                <span
                  className={`text-base font-mono font-extrabold block truncate ${
                    summary.isShortfall ? 'text-rose-300' : 'text-teal-300'
                  }`}
                >
                  {summary.isShortfall
                    ? `Shortfall: ${fmtDisplay(summary.shortfallAmount)}`
                    : `${fmtDisplay(summary.monthlySurplus)} (${summary.savingsRatePct.toFixed(1)}%)`}
                </span>
              </button>
              <button
                type="button"
                onClick={() => resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
                className="min-h-[40px] px-3.5 py-2 rounded-xl bg-blue-600 text-white text-xs font-bold shrink-0 whitespace-nowrap"
              >
                Full Summary
              </button>
            </div>
            {mobileSummaryExpanded && (
              <div className="mt-2.5 pt-2.5 border-t border-slate-800 grid grid-cols-3 gap-2 text-[11px]">
                <div>
                  <span className="text-slate-400 block">Income</span>
                  <span className="font-mono font-bold text-white">{fmtDisplay(summary.totalMonthlyIncome)}</span>
                </div>
                <div>
                  <span className="text-slate-400 block">Expenses</span>
                  <span className="font-mono font-bold text-white">{fmtDisplay(summary.totalMonthlyExpenses)}</span>
                </div>
                <div>
                  <span className="text-slate-400 block">
                    {summary.isShortfall ? 'Annual Shortfall' : 'Annual Savings'}
                  </span>
                  <span
                    className={`font-mono font-bold ${
                      summary.isShortfall ? 'text-rose-300' : 'text-teal-300'
                    }`}
                  >
                    {summary.isShortfall
                      ? fmtDisplay(summary.projectedAnnualShortfall)
                      : fmtDisplay(summary.annualSavings)}
                  </span>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Confirmation Modal for Sample / Reset when custom user inputs exist */}
      {pendingConfirmAction && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="salary-confirm-title"
        >
          <div className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl p-5 space-y-4">
            <div className="flex items-start gap-3">
              <div className="w-10 h-10 rounded-xl bg-amber-500/15 border border-amber-500/35 flex items-center justify-center text-amber-300 shrink-0">
                <AlertTriangle className="w-5 h-5" />
              </div>
              <div className="space-y-1">
                <h2 id="salary-confirm-title" className="text-base font-bold text-white">
                  {pendingConfirmAction.title}
                </h2>
                <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
                  {pendingConfirmAction.body}
                </p>
              </div>
            </div>
            <div className="flex items-center justify-end gap-2.5 pt-2">
              <button
                type="button"
                onClick={() => setPendingConfirmAction(null)}
                className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs sm:text-sm font-semibold transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmPendingAction}
                className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs sm:text-sm font-bold transition"
              >
                Continue
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Privacy-Safe Share Summary Modal */}
      <ShareBudgetSummaryModal
        isOpen={shareOpen}
        onClose={() => setShareOpen(false)}
        summary={summary}
        goalResult={goalResult}
      />
    </FreeToolsLayout>
  );
}
