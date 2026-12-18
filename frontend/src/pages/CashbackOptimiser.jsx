import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Award,
  Sparkles,
  Utensils,
  ShoppingCart,
  Fuel,
  ShoppingBag,
  Plane,
  Zap,
  Film,
  Globe,
  MoreHorizontal,
  ChevronDown,
  ChevronUp,
  AlertTriangle,
  CheckCircle2,
  CreditCard,
  ExternalLink,
  Info,
  Crown,
  SlidersHorizontal,
  ArrowRight,
  Calendar,
  UploadCloud,
  X,
  RefreshCw,
  Edit2,
  Eye,
  ShieldCheck,
  Clock,
} from 'lucide-react';
import { api } from '../services/api';
import { formatCurrency } from '../utils/currency';

const CATEGORY_TILES = [
  { id: 'Dining', label: 'Dining', icon: Utensils },
  { id: 'Groceries', label: 'Groceries', icon: ShoppingCart },
  { id: 'Fuel', label: 'Fuel', icon: Fuel },
  { id: 'Shopping', label: 'Shopping', icon: ShoppingBag },
  { id: 'Travel', label: 'Travel', icon: Plane },
  { id: 'Utilities', label: 'Utilities', icon: Zap },
  { id: 'Entertainment', label: 'Entertainment', icon: Film },
  { id: 'Online Shopping', label: 'Online Shopping', icon: Globe },
  { id: 'Other', label: 'Other', icon: MoreHorizontal },
];

const formatRate = (rate) => {
  const n = Number(rate ?? 0);
  if (Number.isNaN(n)) return '0%';
  return `${Number(n.toFixed(2))}%`;
};

const formatShortDate = (iso) => {
  if (!iso) return 'Not imported yet';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  } catch {
    return iso;
  }
};

const getTodayUaeIso = () => {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Asia/Dubai',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(new Date());
    const y = parts.find((p) => p.type === 'year')?.value;
    const m = parts.find((p) => p.type === 'month')?.value;
    const d = parts.find((p) => p.type === 'day')?.value;
    if (y && m && d) return `${y}-${m}-${d}`;
  } catch {
    // Fallback to local calendar date
  }
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
};

export default function CashbackOptimiser({
  user = null,
  onOpenPricing,
  onOpenImport,
  onCardsUpdated,
}) {
  const [activeTab, setActiveTab] = useState('which_card'); // which_card | my_cashback | compare_cards | my_cards
  const [overview, setOverview] = useState(null);
  const [catalog, setCatalog] = useState([]);
  const [selectedMonth, setSelectedMonth] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [requiresPro, setRequiresPro] = useState(false);

  // Tab 1: Which Card to Use?
  const [priority, setPriority] = useState('cashback'); // cashback | credit_days
  const [selectedCategory, setSelectedCategory] = useState('Dining');
  const [amountInput, setAmountInput] = useState('400');
  const [spendScope, setSpendScope] = useState('domestic');
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [merchantName, setMerchantName] = useState('');
  const [explicitMcc, setExplicitMcc] = useState('');
  const [calcMonth, setCalcMonth] = useState('');
  const [considerUsage, setConsiderUsage] = useState(true);
  const [recResult, setRecResult] = useState(null);
  const [isCalculating, setIsCalculating] = useState(false);
  const [calcError, setCalcError] = useState('');
  const [showHowCalculated, setShowHowCalculated] = useState(false);

  // Tab 1: Maximum Credit Days mode
  const todayUaeIso = useMemo(() => getTodayUaeIso(), []);
  const [creditPurchaseDate, setCreditPurchaseDate] = useState(() => getTodayUaeIso());
  const [creditAmountInput, setCreditAmountInput] = useState('');
  const [creditDaysResult, setCreditDaysResult] = useState(null);
  const [isCalculatingCreditDays, setIsCalculatingCreditDays] = useState(false);
  const [creditDaysError, setCreditDaysError] = useState('');
  const [showCreditDaysHow, setShowCreditDaysHow] = useState(false);
  const [expandedCreditCardId, setExpandedCreditCardId] = useState(null);

  // Tab 1: Expandable Cheat Sheet ("My Best Cards by Category")
  const [showCheatSheet, setShowCheatSheet] = useState(false);
  const [cheatSheetMode, setCheatSheetMode] = useState('current'); // current | max

  // Tab 2: My Cashback
  const [expandedCategory, setExpandedCategory] = useState(null);
  const [showExcludedTxs, setShowExcludedTxs] = useState(false);

  // Tab 3: Compare Cards
  const [compareFilter, setCompareFilter] = useState('all'); // my_cards | other | all
  const [expandedCompareId, setExpandedCompareId] = useState(null);

  // Tab 4: My Cards
  const [linkingCardId, setLinkingCardId] = useState(null);
  const [editingCardId, setEditingCardId] = useState(null);
  const [pendingSelectByCard, setPendingSelectByCard] = useState({});
  const [showUnmatched, setShowUnmatched] = useState(false);
  const [benefitsCard, setBenefitsCard] = useState(null);

  const loadData = useCallback(async (monthOverride = '') => {
    setIsLoading(true);
    setError('');
    setRequiresPro(false);
    try {
      const [ov, cat] = await Promise.all([
        api.getCashbackOverview(monthOverride || null),
        api.getCashbackCatalog(),
      ]);
      setOverview(ov);
      setCatalog(cat.products || []);
      if (!monthOverride && ov?.reporting_month) {
        setSelectedMonth(ov.reporting_month);
      }
      if ((ov?.linked_cards_count || 0) === 0) {
        setShowUnmatched(true);
      }
    } catch (err) {
      const msg = String(err.message || '');
      if (msg.toLowerCase().includes('cardwise pro') || msg.toLowerCase().includes('upgrade')) {
        setRequiresPro(true);
      } else {
        setError(msg || 'Could not load Cashback Optimiser.');
      }
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData('');
  }, [loadData]);

  const runRecommendation = useCallback(
    async (opts = {}) => {
      const catVal = opts.category ?? selectedCategory;
      const amtVal = parseFloat(opts.amount ?? amountInput);
      const scopeVal = opts.scope ?? spendScope;
      const merchVal = opts.merchant ?? merchantName;
      const mccVal = opts.mcc ?? explicitMcc;
      const monthVal = opts.month ?? calcMonth;
      const usageVal = opts.considerUsage ?? considerUsage;

      if (!amtVal || Number.isNaN(amtVal) || amtVal <= 0) {
        setCalcError('Please enter a purchase amount greater than AED 0.');
        return;
      }
      if (mccVal && !/^\d{4}$/.test(mccVal.trim())) {
        setCalcError('MCC code must be exactly 4 digits (for example, 5812 for restaurants).');
        return;
      }

      setCalcError('');
      setIsCalculating(true);
      try {
        const res = await api.recommendCardForPurchase({
          category_name: catVal,
          amount_aed: amtVal,
          spend_scope: scopeVal,
          merchant_name: merchVal.trim() || null,
          explicit_mcc: mccVal.trim() || null,
          consider_current_month_usage: usageVal,
          month: monthVal || null,
        });
        setRecResult(res);
      } catch (err) {
        setCalcError(err.message || 'Could not calculate best card right now.');
      } finally {
        setIsCalculating(false);
      }
    },
    [selectedCategory, amountInput, spendScope, merchantName, explicitMcc, calcMonth, considerUsage]
  );

  // Auto-run initial default lookup once overview finishes loading with linked cards
  useEffect(() => {
    if (overview && !recResult && !isCalculating && (overview.linked_cards_count || 0) > 0) {
      runRecommendation();
    }
  }, [overview, recResult, isCalculating, runRecommendation]);

  const runCreditDaysRecommendation = useCallback(
    async (opts = {}) => {
      const dateVal = opts.purchaseDate ?? creditPurchaseDate;
      const rawAmt = opts.amount !== undefined ? opts.amount : creditAmountInput;
      let parsedAmt = null;
      if (String(rawAmt || '').trim() !== '') {
        const n = parseFloat(rawAmt);
        if (Number.isNaN(n) || n <= 0) {
          setCreditDaysError('Optional purchase amount must be greater than AED 0.');
          return;
        }
        parsedAmt = n;
      }

      setCreditDaysError('');
      setIsCalculatingCreditDays(true);
      try {
        const res = await api.recommendCardForCreditDays({
          purchase_date: dateVal || null,
          amount_aed: parsedAmt,
        });
        setCreditDaysResult(res);
      } catch (err) {
        setCreditDaysError(err.message || 'Could not calculate credit days right now.');
      } finally {
        setIsCalculatingCreditDays(false);
      }
    },
    [creditPurchaseDate, creditAmountInput]
  );

  useEffect(() => {
    if (
      activeTab === 'which_card' &&
      priority === 'credit_days' &&
      overview &&
      !creditDaysResult &&
      !isCalculatingCreditDays
    ) {
      runCreditDaysRecommendation();
    }
  }, [activeTab, priority, overview, creditDaysResult, isCalculatingCreditDays, runCreditDaysRecommendation]);

  const handleMonthChange = (nextMonth) => {
    setSelectedMonth(nextMonth);
    setExpandedCategory(null);
    setShowExcludedTxs(false);
    loadData(nextMonth);
  };

  const handleLinkCard = async (cardId, rewardProductId) => {
    setLinkingCardId(cardId);
    try {
      await api.linkCardRewardProduct(cardId, rewardProductId ? Number(rewardProductId) : null);
      setEditingCardId(null);
      await loadData(selectedMonth);
      if (onCardsUpdated) onCardsUpdated();
      // Refresh active recommendation if one was already displayed
      setRecResult(null);
    } catch (err) {
      alert(err.message || 'Could not update card connection.');
    } finally {
      setLinkingCardId(null);
    }
  };

  const connectedCards = useMemo(
    () => (overview?.user_cards || []).filter((c) => c.is_linked),
    [overview]
  );
  const unmatchedCards = useMemo(
    () => (overview?.user_cards || []).filter((c) => !c.is_linked),
    [overview]
  );

  const compareRows = useMemo(() => {
    const cmp = overview?.annual_reward_comparison;
    if (!cmp) return [];
    if (compareFilter === 'my_cards') return cmp.owned_cards || [];
    if (compareFilter === 'other') return cmp.catalog_benchmark || [];
    return cmp.all_cards || [];
  }, [overview, compareFilter]);

  const monthOptions = useMemo(() => {
    const list = [...(overview?.available_months || [])];
    if (selectedMonth && !list.some((m) => m.month === selectedMonth)) {
      list.unshift({
        month: selectedMonth,
        label: overview?.reporting_label || selectedMonth,
        is_complete: false,
      });
    }
    return list;
  }, [overview, selectedMonth]);

  if (requiresPro) {
    return (
      <div className="max-w-3xl mx-auto my-8 rounded-3xl bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950/60 border border-blue-500/30 p-6 sm:p-10 text-center space-y-5 shadow-2xl">
        <div className="w-16 h-16 rounded-2xl bg-amber-500/15 border border-amber-400/30 flex items-center justify-center mx-auto text-amber-300">
          <Crown className="w-8 h-8" />
        </div>
        <h1 className="text-2xl sm:text-3xl font-bold text-white">
          Unlock CardWise Cashback Optimiser
        </h1>
        <p className="text-base text-slate-300 max-w-xl mx-auto leading-relaxed">
          Instantly see which of your UAE credit cards earns the most cashback before you pay,
          track minimum spending and monthly caps, and compare annual rewards across verified UAE cards.
        </p>
        <div className="pt-2">
          <button
            type="button"
            onClick={onOpenPricing}
            className="inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white text-base font-semibold shadow-lg shadow-blue-600/25 transition min-h-[48px]"
          >
            <Crown className="w-5 h-5" />
            <span>Upgrade to CardWise Pro</span>
          </button>
        </div>
      </div>
    );
  }

  if (isLoading && !overview) {
    return (
      <div className="max-w-5xl mx-auto py-16 text-center space-y-4">
        <div className="w-10 h-10 border-2 border-blue-500 border-t-transparent rounded-full animate-spin mx-auto" />
        <p className="text-base text-slate-300">Loading your cashback overview…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="max-w-2xl mx-auto my-10 rounded-2xl bg-slate-900 border border-rose-500/30 p-6 text-center space-y-4">
        <AlertTriangle className="w-8 h-8 text-rose-400 mx-auto" />
        <p className="text-base text-rose-200">{error}</p>
        <button
          type="button"
          onClick={() => loadData(selectedMonth)}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-base font-semibold transition"
        >
          <RefreshCw className="w-4 h-4" />
          <span>Try Again</span>
        </button>
      </div>
    );
  }

  const tabs = [
    { id: 'which_card', label: 'Which Card to Use?' },
    { id: 'my_cashback', label: 'My Cashback' },
    { id: 'compare_cards', label: 'Compare Cards' },
    {
      id: 'my_cards',
      label: 'My Cards',
      badge: `${overview?.linked_cards_count ?? 0}/${overview?.total_cards_count ?? 0}`,
    },
  ];

  const monthlyOpp = overview?.monthly_opportunity || {};
  const annualCmp = overview?.annual_reward_comparison || {};
  const cheatSheet = overview?.cheat_sheet || { rows: [], illustrative_amount_aed: 500 };
  const primaryRec = recResult?.recommended_card || null;
  const otherOwnedRecs = (recResult?.owned_card_rankings || []).slice(1);
  const primaryCreditCard = creditDaysResult?.recommended_card || null;
  const otherCreditCards = (creditDaysResult?.ranked_cards || []).slice(1);
  const unavailableCreditCards = creditDaysResult?.unavailable_cards || [];

  return (
    <div className="max-w-5xl mx-auto space-y-6 pb-8">
      {/* Compact Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-2 text-blue-400 text-sm font-semibold mb-1">
            <Award className="w-4 h-4" />
            <span>UAE Cashback Assistant</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold text-white tracking-tight">
            Cashback Optimiser
          </h1>
          <p className="text-base text-slate-300 mt-1">
            Find your best card in seconds, track monthly rewards, and compare UAE credit cards.
          </p>
        </div>
        {user?.plan_tier === 'pro' && (
          <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 text-sm font-semibold self-start sm:self-auto">
            <Crown className="w-4 h-4" />
            <span>CardWise Pro</span>
          </div>
        )}
      </div>

      {/* Four Clean Tabs — Responsive with Zero Overflow */}
      <nav
        aria-label="Cashback Optimiser sections"
        className="grid grid-cols-2 sm:grid-cols-4 gap-2 p-1.5 rounded-2xl bg-slate-900 border border-slate-800"
      >
        {tabs.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`min-h-[48px] px-3 py-2.5 rounded-xl text-sm sm:text-base font-semibold transition flex items-center justify-center gap-2 text-center ${
                isActive
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-lg shadow-blue-600/25'
                  : 'text-slate-300 hover:text-white hover:bg-slate-800/80'
              }`}
            >
              <span className="leading-tight">{tab.label}</span>
              {tab.badge && (
                <span
                  className={`text-xs px-2 py-0.5 rounded-full font-bold shrink-0 ${
                    isActive
                      ? 'bg-white/20 text-white'
                      : 'bg-slate-800 text-slate-300 border border-slate-700'
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* ===================================================================== */}
      {/* TAB 1: WHICH CARD TO USE?                                             */}
      {/* ===================================================================== */}
      {activeTab === 'which_card' && (
        <div className="space-y-6">
          <section className="rounded-3xl bg-slate-900 border border-slate-800 p-4 sm:p-7 space-y-6 shadow-xl">
            <div>
              <h2 className="text-xl sm:text-2xl font-bold text-white">
                Which card should I use?
              </h2>
              <p className="text-base text-slate-300 mt-1">
                {priority === 'cashback'
                  ? 'Pick what you are buying and enter the amount in AED.'
                  : 'Choose your purchase date to find the card with the longest repayment window.'}
              </p>
            </div>

            {/* Priority Selector */}
            <div className="space-y-2">
              <label className="block text-sm font-semibold text-slate-300">
                What is your priority?
              </label>
              <div
                role="radiogroup"
                aria-label="What is your priority?"
                className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 p-1.5 rounded-2xl bg-slate-950/80 border border-slate-800"
              >
                <button
                  type="button"
                  role="radio"
                  aria-checked={priority === 'cashback'}
                  onClick={() => setPriority('cashback')}
                  className={`min-h-[48px] px-4 py-2.5 rounded-xl text-sm sm:text-base font-semibold transition flex items-center justify-center gap-2 ${
                    priority === 'cashback'
                      ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-md shadow-blue-600/25'
                      : 'text-slate-300 hover:text-white hover:bg-slate-800/80'
                  }`}
                >
                  <Sparkles className="w-4 h-4 shrink-0" />
                  <span>Maximum Cashback</span>
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={priority === 'credit_days'}
                  onClick={() => {
                    setPriority('credit_days');
                    setShowCreditDaysHow(false);
                  }}
                  className={`min-h-[48px] px-4 py-2.5 rounded-xl text-sm sm:text-base font-semibold transition flex items-center justify-center gap-2 ${
                    priority === 'credit_days'
                      ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-md shadow-blue-600/25'
                      : 'text-slate-300 hover:text-white hover:bg-slate-800/80'
                  }`}
                >
                  <Clock className="w-4 h-4 shrink-0" />
                  <span>Maximum Credit Days</span>
                </button>
              </div>
            </div>

            {priority === 'cashback' ? (
              <>
            {/* Category Tiles */}
            <div className="space-y-2.5">
              <label className="block text-sm font-semibold text-slate-300">
                What are you spending on?
              </label>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 sm:gap-3">
                {CATEGORY_TILES.map((tile) => {
                  const Icon = tile.icon;
                  const active = selectedCategory === tile.id;
                  return (
                    <button
                      key={tile.id}
                      type="button"
                      onClick={() => {
                        setSelectedCategory(tile.id);
                        setShowHowCalculated(false);
                      }}
                      className={`min-h-[58px] px-3.5 py-3 rounded-2xl border text-left flex items-center gap-3 transition ${
                        active
                          ? 'bg-blue-600/20 border-blue-500 text-white ring-2 ring-blue-500/40'
                          : 'bg-slate-950/70 border-slate-800 text-slate-200 hover:border-slate-600 hover:bg-slate-800/70'
                      }`}
                    >
                      <span
                        className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
                          active ? 'bg-blue-600 text-white' : 'bg-slate-800 text-blue-400'
                        }`}
                      >
                        <Icon className="w-5 h-5" />
                      </span>
                      <span className="text-sm sm:text-base font-semibold leading-snug break-words">
                        {tile.label}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Large AED Amount Input + Prominent CTA */}
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-4 items-end">
              <div className="sm:col-span-7 space-y-2">
                <label
                  htmlFor="cashback-amount-input"
                  className="block text-sm font-semibold text-slate-300"
                >
                  Purchase amount
                </label>
                <div className="relative">
                  <span className="absolute left-4 top-1/2 -translate-y-1/2 text-lg font-bold text-slate-400 select-none">
                    AED
                  </span>
                  <input
                    id="cashback-amount-input"
                    type="number"
                    inputMode="decimal"
                    min="1"
                    step="any"
                    value={amountInput}
                    onChange={(e) => setAmountInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') runRecommendation();
                    }}
                    placeholder="400"
                    className="w-full min-h-[56px] pl-16 pr-4 py-3 rounded-2xl bg-slate-950 border border-slate-700 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/40 text-2xl font-bold text-white outline-none transition"
                  />
                </div>
              </div>

              <div className="sm:col-span-5">
                <button
                  type="button"
                  onClick={() => runRecommendation()}
                  disabled={isCalculating}
                  className="w-full min-h-[56px] px-6 py-3.5 rounded-2xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 disabled:opacity-60 text-white text-base sm:text-lg font-bold shadow-lg shadow-blue-600/30 transition flex items-center justify-center gap-2"
                >
                  <Sparkles className="w-5 h-5" />
                  <span>{isCalculating ? 'Checking…' : 'Find My Best Card'}</span>
                </button>
              </div>
            </div>

            {/* Visible Assumed Purchase Location + Change Toggle + Advanced Options Toggle */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1 border-t border-slate-800/80">
              <div className="flex flex-wrap items-center gap-2 text-sm sm:text-base text-slate-300">
                <span className="text-slate-400">Purchase location:</span>
                <span className="font-semibold text-white">
                  {spendScope === 'domestic'
                    ? 'United Arab Emirates (Domestic AED)'
                    : 'International (Non-AED)'}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    const nextScope = spendScope === 'domestic' ? 'international' : 'domestic';
                    setSpendScope(nextScope);
                    if (recResult) runRecommendation({ scope: nextScope });
                  }}
                  className="text-blue-400 hover:text-blue-300 font-semibold underline underline-offset-4 text-sm sm:text-base ml-1"
                >
                  Change
                </button>
              </div>

              <button
                type="button"
                onClick={() => setShowAdvanced((v) => !v)}
                className="inline-flex items-center gap-2 text-sm sm:text-base font-semibold text-slate-300 hover:text-white self-start sm:self-auto"
              >
                <SlidersHorizontal className="w-4 h-4 text-blue-400" />
                <span>Advanced Options</span>
                {showAdvanced ? (
                  <ChevronUp className="w-4 h-4" />
                ) : (
                  <ChevronDown className="w-4 h-4" />
                )}
              </button>
            </div>

            {/* Collapsible Advanced Options */}
            {showAdvanced && (
              <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 sm:p-5 grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label className="block text-sm font-medium text-slate-300">
                    Merchant name (optional)
                  </label>
                  <input
                    type="text"
                    value={merchantName}
                    onChange={(e) => setMerchantName(e.target.value)}
                    placeholder="e.g., Carrefour, ENOC, Noon"
                    className="w-full min-h-[44px] px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-base text-white placeholder-slate-500 focus:border-blue-500 outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="block text-sm font-medium text-slate-300">
                    Merchant category code / MCC (optional)
                  </label>
                  <input
                    type="text"
                    inputMode="numeric"
                    maxLength={4}
                    value={explicitMcc}
                    onChange={(e) => setExplicitMcc(e.target.value.replace(/\D/g, '').slice(0, 4))}
                    placeholder="4 digits, e.g. 5812"
                    className="w-full min-h-[44px] px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-base text-white placeholder-slate-500 focus:border-blue-500 outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="block text-sm font-medium text-slate-300">
                    Statement period
                  </label>
                  <select
                    value={calcMonth}
                    onChange={(e) => setCalcMonth(e.target.value)}
                    className="w-full min-h-[44px] px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-base text-white focus:border-blue-500 outline-none"
                  >
                    <option value="">Latest available period</option>
                    {monthOptions.map((m) => (
                      <option key={m.month} value={m.month}>
                        {m.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-2.5 flex flex-col justify-center">
                  <label className="inline-flex items-center gap-3 text-sm sm:text-base text-slate-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={spendScope === 'international'}
                      onChange={(e) =>
                        setSpendScope(e.target.checked ? 'international' : 'domestic')
                      }
                      className="w-5 h-5 rounded border-slate-600 bg-slate-900 text-blue-600 focus:ring-blue-500"
                    />
                    <span>International transaction (non-AED)</span>
                  </label>

                  <label className="inline-flex items-center gap-3 text-sm sm:text-base text-slate-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={considerUsage}
                      onChange={(e) => setConsiderUsage(e.target.checked)}
                      className="w-5 h-5 rounded border-slate-600 bg-slate-900 text-blue-600 focus:ring-blue-500"
                    />
                    <span>Include my current spending & monthly caps</span>
                  </label>
                </div>
              </div>
            )}

            {calcError && (
              <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-4 text-base text-rose-200 flex items-center gap-3">
                <AlertTriangle className="w-5 h-5 shrink-0 text-rose-400" />
                <span>{calcError}</span>
              </div>
            )}
              </>
            ) : (
              <>
                {/* Maximum Credit Days Inputs */}
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-4 items-end">
                  <div className="sm:col-span-5 space-y-2">
                    <label
                      htmlFor="credit-days-date-input"
                      className="block text-sm font-semibold text-slate-300"
                    >
                      Purchase date
                    </label>
                    <input
                      id="credit-days-date-input"
                      type="date"
                      min={todayUaeIso}
                      value={creditPurchaseDate}
                      onChange={(e) => {
                        const nextDate = e.target.value;
                        setCreditPurchaseDate(nextDate);
                        setShowCreditDaysHow(false);
                        setExpandedCreditCardId(null);
                        if (nextDate) {
                          runCreditDaysRecommendation({ purchaseDate: nextDate });
                        }
                      }}
                      className="w-full min-h-[56px] px-4 py-3 rounded-2xl bg-slate-950 border border-slate-700 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/40 text-base sm:text-lg font-semibold text-white outline-none transition"
                    />
                  </div>

                  <div className="sm:col-span-4 space-y-2">
                    <label
                      htmlFor="credit-days-amount-input"
                      className="block text-sm font-semibold text-slate-300"
                    >
                      Purchase amount <span className="text-slate-400 font-normal">(optional)</span>
                    </label>
                    <div className="relative">
                      <span className="absolute left-4 top-1/2 -translate-y-1/2 text-base font-bold text-slate-400 select-none">
                        AED
                      </span>
                      <input
                        id="credit-days-amount-input"
                        type="number"
                        inputMode="decimal"
                        min="1"
                        step="any"
                        value={creditAmountInput}
                        onChange={(e) => setCreditAmountInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') runCreditDaysRecommendation();
                        }}
                        placeholder="Optional"
                        className="w-full min-h-[56px] pl-14 pr-4 py-3 rounded-2xl bg-slate-950 border border-slate-700 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/40 text-lg font-semibold text-white placeholder-slate-500 outline-none transition"
                      />
                    </div>
                  </div>

                  <div className="sm:col-span-3">
                    <button
                      type="button"
                      onClick={() => runCreditDaysRecommendation()}
                      disabled={isCalculatingCreditDays}
                      className="w-full min-h-[56px] px-5 py-3.5 rounded-2xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 disabled:opacity-60 text-white text-base font-bold shadow-lg shadow-blue-600/30 transition flex items-center justify-center gap-2"
                    >
                      <Clock className="w-5 h-5 shrink-0" />
                      <span>{isCalculatingCreditDays ? 'Checking…' : 'Check Cards'}</span>
                    </button>
                  </div>
                </div>

                {creditDaysError && (
                  <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-4 text-base text-rose-200 flex items-center gap-3">
                    <AlertTriangle className="w-5 h-5 shrink-0 text-rose-400" />
                    <span>{creditDaysError}</span>
                  </div>
                )}
              </>
            )}
          </section>

          {/* Maximum Credit Days Results */}
          {priority === 'credit_days' && (
            <div className="space-y-5">
              {isCalculatingCreditDays && !creditDaysResult ? (
                <section className="rounded-3xl bg-slate-900 border border-slate-800 p-8 text-center space-y-3">
                  <div className="w-8 h-8 border-2 border-blue-500 border-t-transparent rounded-full animate-spin mx-auto" />
                  <p className="text-base text-slate-300">Checking verified billing dates…</p>
                </section>
              ) : primaryCreditCard ? (
                <section className="rounded-3xl bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950/50 border border-blue-500/40 p-5 sm:p-7 space-y-5 shadow-xl">
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                    <div className="space-y-1.5">
                      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-sm font-semibold">
                        <CheckCircle2 className="w-4 h-4" />
                        <span>Longest Repayment Window</span>
                      </span>
                      <h3 className="text-2xl sm:text-3xl font-bold text-white pt-1">
                        {primaryCreditCard.display_name}
                      </h3>
                      <p className="text-base text-slate-300">
                        Expected payment date:{' '}
                        <strong className="text-white">
                          {primaryCreditCard.expected_payment_date_label}
                        </strong>
                      </p>
                    </div>

                    <div className="sm:text-right bg-slate-950/70 sm:bg-transparent rounded-2xl p-4 sm:p-0 border border-slate-800 sm:border-0">
                      <div className="text-sm font-medium text-slate-400">
                        Estimated repayment days
                      </div>
                      <div className="text-3xl sm:text-4xl font-extrabold text-emerald-400 tracking-tight">
                        {primaryCreditCard.estimated_repayment_days} days
                      </div>
                    </div>
                  </div>

                  {/* Small Expandable Calculation Explanation */}
                  <div className="border-t border-slate-800 pt-4">
                    <button
                      type="button"
                      onClick={() => setShowCreditDaysHow((v) => !v)}
                      className="inline-flex items-center gap-2 text-base font-semibold text-blue-400 hover:text-blue-300 transition"
                    >
                      <Info className="w-5 h-5" />
                      <span>How did we calculate this?</span>
                      {showCreditDaysHow ? (
                        <ChevronUp className="w-5 h-5" />
                      ) : (
                        <ChevronDown className="w-5 h-5" />
                      )}
                    </button>

                    {showCreditDaysHow && (
                      <div className="mt-4 rounded-2xl bg-slate-950/90 border border-slate-800 p-4 sm:p-5 space-y-3">
                        <div className="divide-y divide-slate-800">
                          {(primaryCreditCard.calculation_breakdown || []).map((row, idx) => (
                            <div
                              key={idx}
                              className="py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-1 sm:gap-4 text-sm sm:text-base"
                            >
                              <span className="text-slate-300">{row.label}</span>
                              <span className="font-bold text-white sm:text-right">{row.value}</span>
                            </div>
                          ))}
                        </div>
                        {(primaryCreditCard.explanation_notes || []).map((note, idx) => (
                          <p key={idx} className="text-sm text-slate-400 leading-relaxed">
                            {note}
                          </p>
                        ))}
                      </div>
                    )}
                  </div>
                </section>
              ) : creditDaysResult ? (
                <section className="rounded-3xl bg-slate-900 border border-amber-500/30 p-6 sm:p-7 space-y-3">
                  <div className="flex items-start gap-3">
                    <AlertTriangle className="w-6 h-6 text-amber-400 shrink-0 mt-0.5" />
                    <div className="space-y-1.5">
                      <h3 className="text-xl font-bold text-white">Billing dates unavailable</h3>
                      <p className="text-base text-slate-300 leading-relaxed">
                        CardWise needs verified statement closing dates and payment due dates from
                        imported statements before ranking cards by credit days.
                      </p>
                    </div>
                  </div>
                </section>
              ) : null}

              {/* Other Ranked Eligible Cards */}
              {otherCreditCards.length > 0 && (
                <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
                  <h3 className="text-lg sm:text-xl font-bold text-white">Other eligible cards</h3>
                  <div className="divide-y divide-slate-800">
                    {otherCreditCards.map((item) => {
                      const isExpanded = expandedCreditCardId === item.card_id;
                      return (
                        <div key={item.card_id} className="py-3.5 first:pt-0 last:pb-0 space-y-3">
                          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                            <div className="min-w-0">
                              <div className="font-semibold text-white text-base break-words">
                                {item.display_name}
                              </div>
                              <div className="text-sm text-slate-400">
                                Expected payment date:{' '}
                                <span className="text-slate-200 font-medium">
                                  {item.expected_payment_date_label}
                                </span>
                              </div>
                            </div>
                            <div className="flex items-center justify-between sm:justify-end gap-4 shrink-0">
                              <span className="font-bold text-emerald-400 text-base sm:text-lg whitespace-nowrap">
                                {item.estimated_repayment_days} days
                              </span>
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedCreditCardId(isExpanded ? null : item.card_id)
                                }
                                className="inline-flex items-center gap-1 text-sm font-semibold text-blue-400 hover:text-blue-300"
                              >
                                <span>{isExpanded ? 'Hide' : 'Details'}</span>
                                {isExpanded ? (
                                  <ChevronUp className="w-4 h-4" />
                                ) : (
                                  <ChevronDown className="w-4 h-4" />
                                )}
                              </button>
                            </div>
                          </div>

                          {isExpanded && (
                            <div className="rounded-2xl bg-slate-950/90 border border-slate-800 p-4 space-y-2.5">
                              <div className="divide-y divide-slate-800">
                                {(item.calculation_breakdown || []).map((row, idx) => (
                                  <div
                                    key={idx}
                                    className="py-2 flex flex-col sm:flex-row sm:items-center justify-between gap-1 sm:gap-4 text-sm"
                                  >
                                    <span className="text-slate-400">{row.label}</span>
                                    <span className="font-semibold text-white sm:text-right">
                                      {row.value}
                                    </span>
                                  </div>
                                ))}
                              </div>
                              {(item.explanation_notes || []).map((note, idx) => (
                                <p key={idx} className="text-xs sm:text-sm text-slate-400 leading-relaxed">
                                  {note}
                                </p>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}

              {/* Cards Without Verified Billing Dates */}
              {unavailableCreditCards.length > 0 && (
                <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-3">
                  <h3 className="text-base sm:text-lg font-bold text-slate-200">
                    Cards with missing billing dates
                  </h3>
                  <div className="divide-y divide-slate-800">
                    {unavailableCreditCards.map((item) => (
                      <div
                        key={item.card_id}
                        className="py-3 first:pt-0 last:pb-0 flex flex-col sm:flex-row sm:items-center justify-between gap-1.5"
                      >
                        <span className="font-semibold text-white text-base">
                          {item.display_name}
                        </span>
                        <span className="text-sm font-medium text-amber-300">
                          {item.status_label}
                        </span>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* Short Planning & Interest Warning */}
              {creditDaysResult?.warning && (
                <div className="rounded-2xl bg-amber-500/10 border border-amber-500/30 p-4 flex items-start gap-3">
                  <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
                  <p className="text-sm text-amber-100/90 leading-relaxed">
                    {creditDaysResult.warning}
                  </p>
                </div>
              )}
            </div>
          )}

          {/* Primary Recommendation Result (Maximum Cashback mode only) */}
          {priority === 'cashback' && (connectedCards.length === 0 ? (
            <section className="rounded-3xl bg-slate-900 border border-blue-500/30 p-6 sm:p-8 text-center space-y-4">
              <div className="w-14 h-14 rounded-2xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center mx-auto text-blue-400">
                <CreditCard className="w-7 h-7" />
              </div>
              <h3 className="text-xl font-bold text-white">Connect your cards to get started</h3>
              <p className="text-base text-slate-300 max-w-lg mx-auto">
                Tell CardWise which UAE credit card products you own so we can recommend the best
                card in your wallet for every purchase.
              </p>
              <button
                type="button"
                onClick={() => setActiveTab('my_cards')}
                className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-base font-semibold transition min-h-[48px]"
              >
                <span>Go to My Cards</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </section>
          ) : recResult && !recResult.earns_any_cashback ? (
            <section className="rounded-3xl bg-slate-900 border border-amber-500/30 p-6 sm:p-7 space-y-3">
              <div className="flex items-start gap-3">
                <AlertTriangle className="w-6 h-6 text-amber-400 shrink-0 mt-0.5" />
                <div className="space-y-2">
                  <h3 className="text-xl font-bold text-white">
                    No card earns cashback on this purchase
                  </h3>
                  <p className="text-base text-slate-300 leading-relaxed">
                    {recResult.no_cashback_message}
                  </p>
                </div>
              </div>
            </section>
          ) : primaryRec ? (
            <section className="rounded-3xl bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950/50 border border-blue-500/40 p-5 sm:p-7 space-y-6 shadow-xl">
              {/* Top Recommendation Summary */}
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                <div className="space-y-1.5">
                  <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-sm font-semibold">
                    <CheckCircle2 className="w-4 h-4" />
                    <span>Best Card in Your Wallet</span>
                  </span>
                  <h3 className="text-2xl sm:text-3xl font-bold text-white pt-1">
                    {primaryRec.display_name}
                  </h3>
                  <p className="text-sm sm:text-base text-slate-400">
                    For {formatCurrency(recResult.query?.amount_aed)} on{' '}
                    {recResult.query?.category_name} ({recResult.query?.location_label})
                  </p>
                </div>

                <div className="sm:text-right bg-slate-950/70 sm:bg-transparent rounded-2xl p-4 sm:p-0 border border-slate-800 sm:border-0">
                  <div className="text-sm font-medium text-slate-400">Estimated cashback</div>
                  <div className="text-3xl sm:text-4xl font-extrabold text-emerald-400 tracking-tight">
                    {formatCurrency(primaryRec.direct_transaction_cashback_aed)}
                  </div>
                  {primaryRec.min_spend_unlock_bonus_aed > 0 && (
                    <div className="text-sm text-blue-300 font-medium mt-1">
                      + {formatCurrency(primaryRec.min_spend_unlock_bonus_aed)} unlocked on earlier
                      purchases this period
                    </div>
                  )}
                </div>
              </div>

              {/* Current Rate vs Maximum Possible Rate */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 flex items-center justify-between gap-2">
                  <span className="text-base text-slate-300">Current rate</span>
                  <span className="text-xl font-bold text-white">
                    {formatRate(primaryRec.current_rate_pct)}
                  </span>
                </div>
                <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 flex items-center justify-between gap-2">
                  <span className="text-base text-slate-300">Maximum possible rate</span>
                  <span className="text-xl font-bold text-blue-400">
                    {formatRate(primaryRec.max_possible_rate_pct)}
                  </span>
                </div>
              </div>

              {/* Plain-English Explanation */}
              <p className="text-base sm:text-lg text-slate-200 leading-relaxed">
                {primaryRec.plain_english_reason}
              </p>

              {/* Statement Data Warning (when missing / outdated / incomplete) */}
              {(recResult.data_warnings?.length > 0 ||
                primaryRec.data_freshness?.warning) && (
                <div className="rounded-2xl bg-amber-500/10 border border-amber-500/30 p-4 flex items-start gap-3">
                  <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
                  <div className="text-sm sm:text-base text-amber-100 space-y-1">
                    <div className="font-semibold">Limited spending records</div>
                    <p className="text-amber-200/90">
                      {primaryRec.data_freshness?.warning || recResult.data_warnings[0]}
                    </p>
                  </div>
                </div>
              )}

              {/* Minimum Spending Progress Bar */}
              {primaryRec.min_spend_status?.required_aed > 0 && (
                <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 sm:p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-base font-semibold text-white">
                      Spending needed for higher cashback
                    </span>
                    <span className="text-sm text-slate-400">
                      {primaryRec.min_spend_status.qualification_period_label} (
                      {primaryRec.min_spend_status.cycle_window})
                    </span>
                  </div>

                  {/* Two-layer progress bar: current spend + after this purchase */}
                  {(() => {
                    const req = primaryRec.min_spend_status.required_aed;
                    const curr = primaryRec.min_spend_status.current_eligible_spend_aed;
                    const after = primaryRec.min_spend_status.eligible_spend_after_purchase_aed;
                    const currPct = Math.min(100, Math.round((curr / req) * 100));
                    const afterPct = Math.min(100, Math.round((after / req) * 100));
                    return (
                      <div className="w-full h-3.5 rounded-full bg-slate-800 overflow-hidden relative">
                        <div
                          className="absolute inset-y-0 left-0 bg-blue-500/45 transition-all"
                          style={{ width: `${afterPct}%` }}
                        />
                        <div
                          className={`absolute inset-y-0 left-0 transition-all ${
                            primaryRec.min_spend_status.is_met_after
                              ? 'bg-emerald-500'
                              : 'bg-blue-500'
                          }`}
                          style={{ width: `${currPct}%` }}
                        />
                      </div>
                    );
                  })()}

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1 text-sm sm:text-base">
                    <div>
                      <div className="text-slate-400 text-xs sm:text-sm">Your spending so far</div>
                      <div className="font-bold text-white">
                        {primaryRec.data_freshness?.status === 'missing'
                          ? 'No records yet'
                          : formatCurrency(primaryRec.min_spend_status.current_eligible_spend_aed)}
                      </div>
                    </div>
                    <div>
                      <div className="text-slate-400 text-xs sm:text-sm">After this purchase</div>
                      <div className="font-bold text-blue-300">
                        {formatCurrency(
                          primaryRec.min_spend_status.eligible_spend_after_purchase_aed
                        )}
                      </div>
                    </div>
                    <div>
                      <div className="text-slate-400 text-xs sm:text-sm">Minimum required</div>
                      <div className="font-bold text-white">
                        {formatCurrency(primaryRec.min_spend_status.required_aed)}
                      </div>
                    </div>
                    <div>
                      <div className="text-slate-400 text-xs sm:text-sm">Remaining</div>
                      <div
                        className={`font-bold ${
                          primaryRec.min_spend_status.is_met_after
                            ? 'text-emerald-400'
                            : 'text-amber-300'
                        }`}
                      >
                        {primaryRec.min_spend_status.is_met_after
                          ? 'Minimum reached'
                          : formatCurrency(primaryRec.min_spend_status.remaining_after_purchase_aed)}
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* Expandable "How did we calculate this?" */}
              <div className="border-t border-slate-800 pt-4">
                <button
                  type="button"
                  onClick={() => setShowHowCalculated((v) => !v)}
                  className="inline-flex items-center gap-2 text-base font-semibold text-blue-400 hover:text-blue-300 transition"
                >
                  <Info className="w-5 h-5" />
                  <span>How did we calculate this?</span>
                  {showHowCalculated ? (
                    <ChevronUp className="w-5 h-5" />
                  ) : (
                    <ChevronDown className="w-5 h-5" />
                  )}
                </button>

                {showHowCalculated && (
                  <div className="mt-4 rounded-2xl bg-slate-950/90 border border-slate-800 p-4 sm:p-5 space-y-4">
                    <div className="divide-y divide-slate-800">
                      {(primaryRec.calculation_breakdown || []).map((row, idx) => (
                        <div
                          key={idx}
                          className="py-2.5 flex items-center justify-between gap-4 text-base"
                        >
                          <span className="text-slate-300">{row.label}</span>
                          <span className="font-bold text-white shrink-0">{row.value}</span>
                        </div>
                      ))}
                    </div>

                    {primaryRec.why_higher_rate_may_not_apply && (
                      <div className="rounded-xl bg-slate-900 border border-slate-800 p-3.5 text-sm sm:text-base text-slate-300">
                        <span className="font-semibold text-white">
                          Why the higher rate may not apply:{' '}
                        </span>
                        {primaryRec.why_higher_rate_may_not_apply}
                      </div>
                    )}

                    {recResult.mcc_uncertainty_notice && (
                      <p className="text-sm text-slate-400 leading-relaxed">
                        {recResult.mcc_uncertainty_notice}
                      </p>
                    )}

                    {primaryRec.official_source_url && (
                      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-400 pt-1">
                        <span>
                          Issuer terms last verified:{' '}
                          <strong className="text-slate-200">
                            {formatShortDate(primaryRec.last_verified_date)}
                          </strong>
                        </span>
                        <a
                          href={primaryRec.official_source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 text-blue-400 hover:text-blue-300 font-semibold"
                        >
                          <span>Official Bank Terms</span>
                          <ExternalLink className="w-4 h-4" />
                        </a>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </section>
          ) : null)}

          {/* Other Eligible Owned Cards Comparison */}
          {priority === 'cashback' && otherOwnedRecs.length > 0 && (
            <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
              <h3 className="text-lg sm:text-xl font-bold text-white">
                Your other connected cards for this purchase
              </h3>

              {/* Mobile Stacked Cards */}
              <div className="space-y-3 sm:hidden">
                {otherOwnedRecs.map((item) => (
                  <div
                    key={item.card_id}
                    className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="font-bold text-white text-base">{item.display_name}</div>
                      <div className="font-bold text-emerald-400 text-base shrink-0">
                        {formatCurrency(item.direct_transaction_cashback_aed)}
                      </div>
                    </div>
                    <div className="flex items-center gap-4 text-sm text-slate-300">
                      <span>Current: {formatRate(item.current_rate_pct)}</span>
                      <span>Max: {formatRate(item.max_possible_rate_pct)}</span>
                    </div>
                    <p className="text-sm text-slate-400">{item.plain_english_reason}</p>
                  </div>
                ))}
              </div>

              {/* Desktop / Tablet Clean Table */}
              <div className="hidden sm:block overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-800 text-sm text-slate-400">
                      <th className="py-3 pr-4 font-semibold">Card</th>
                      <th className="py-3 px-3 font-semibold">Current Rate</th>
                      <th className="py-3 px-3 font-semibold">Max Rate</th>
                      <th className="py-3 pl-3 text-right font-semibold">Estimated Cashback</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/80 text-base">
                    {otherOwnedRecs.map((item) => (
                      <tr key={item.card_id} className="hover:bg-slate-800/40">
                        <td className="py-3.5 pr-4">
                          <div className="font-semibold text-white">{item.display_name}</div>
                          <div className="text-sm text-slate-400 mt-0.5">
                            {item.plain_english_reason}
                          </div>
                        </td>
                        <td className="py-3.5 px-3 font-semibold text-white whitespace-nowrap">
                          {formatRate(item.current_rate_pct)}
                        </td>
                        <td className="py-3.5 px-3 text-blue-300 whitespace-nowrap">
                          {formatRate(item.max_possible_rate_pct)}
                        </td>
                        <td className="py-3.5 pl-3 text-right font-bold text-emerald-400 whitespace-nowrap">
                          {formatCurrency(item.direct_transaction_cashback_aed)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* Expandable Cashback Cheat Sheet: "My Best Cards by Category" */}
          {priority === 'cashback' && cheatSheet.rows?.length > 0 && (
            <section className="rounded-3xl bg-slate-900 border border-slate-800 overflow-hidden">
              <button
                type="button"
                onClick={() => setShowCheatSheet((v) => !v)}
                className="w-full p-5 sm:p-6 flex items-center justify-between gap-4 text-left hover:bg-slate-800/40 transition"
              >
                <div>
                  <h3 className="text-lg sm:text-xl font-bold text-white">
                    My Best Cards by Category
                  </h3>
                  <p className="text-sm sm:text-base text-slate-400 mt-0.5">
                    Quick cheat sheet across all 9 everyday categories.
                  </p>
                </div>
                <span className="w-10 h-10 rounded-xl bg-slate-800 flex items-center justify-center text-slate-200 shrink-0">
                  {showCheatSheet ? (
                    <ChevronUp className="w-5 h-5" />
                  ) : (
                    <ChevronDown className="w-5 h-5" />
                  )}
                </span>
              </button>

              {showCheatSheet && (
                <div className="px-5 sm:px-6 pb-6 space-y-4 border-t border-slate-800 pt-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-1 self-start">
                      <button
                        type="button"
                        onClick={() => setCheatSheetMode('current')}
                        className={`px-3.5 py-2 rounded-lg text-sm font-semibold transition ${
                          cheatSheetMode === 'current'
                            ? 'bg-blue-600 text-white'
                            : 'text-slate-300 hover:text-white'
                        }`}
                      >
                        Current Eligible Rates
                      </button>
                      <button
                        type="button"
                        onClick={() => setCheatSheetMode('max')}
                        className={`px-3.5 py-2 rounded-lg text-sm font-semibold transition ${
                          cheatSheetMode === 'max'
                            ? 'bg-blue-600 text-white'
                            : 'text-slate-300 hover:text-white'
                        }`}
                      >
                        Maximum Possible Rates
                      </button>
                    </div>
                    <span className="text-sm text-slate-400">
                      Illustrative amount: {formatCurrency(cheatSheet.illustrative_amount_aed || 500)}{' '}
                      UAE domestic purchase
                    </span>
                  </div>

                  <div className="divide-y divide-slate-800 rounded-2xl border border-slate-800 bg-slate-950/60 overflow-hidden">
                    {cheatSheet.rows.map((row) => {
                      const picked =
                        cheatSheetMode === 'current' ? row.best_current_card : row.best_max_card;
                      if (!picked) return null;
                      return (
                        <div
                          key={row.category_id}
                          className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                        >
                          <div className="space-y-0.5 min-w-0">
                            <div className="text-base font-bold text-white">
                              {row.category_label}
                            </div>
                            <div className="text-sm sm:text-base text-blue-300 font-medium">
                              {picked.display_name}
                            </div>
                            {picked.is_conditional && picked.condition_note && (
                              <div className="text-sm text-amber-300/90">
                                {picked.condition_note}
                              </div>
                            )}
                          </div>
                          <div className="flex items-center gap-4 shrink-0 pt-1 sm:pt-0">
                            <div className="text-left sm:text-right">
                              <div className="text-xs text-slate-400">Current rate</div>
                              <div className="text-base font-bold text-white">
                                {formatRate(picked.current_rate_pct)}
                              </div>
                            </div>
                            <div className="text-left sm:text-right">
                              <div className="text-xs text-slate-400">Max possible</div>
                              <div className="text-base font-bold text-emerald-400">
                                {formatRate(picked.max_possible_rate_pct)}
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 2: MY CASHBACK                                                    */}
      {/* ===================================================================== */}
      {activeTab === 'my_cashback' && (
        <div className="space-y-6">
          {/* Month Selector & Report Context Bar */}
          <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-xl sm:text-2xl font-bold text-white">Monthly Cashback Report</h2>
                <span className="px-2.5 py-0.5 rounded-full bg-blue-500/15 border border-blue-500/30 text-blue-300 text-xs font-semibold">
                  Estimated (not issuer-confirmed)
                </span>
              </div>
              <p className="text-sm sm:text-base text-slate-300">
                {overview?.reporting_date_range?.label || overview?.reporting_label || 'Selected period'}{' '}
                • <strong>{monthlyOpp.eligible_transactions_count ?? 0}</strong> eligible purchases •{' '}
                <strong>{monthlyOpp.linked_cards_analyzed_count ?? 0}</strong> connected cards
              </p>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <Calendar className="w-5 h-5 text-blue-400 shrink-0" />
              <select
                aria-label="Select reporting month"
                value={selectedMonth}
                onChange={(e) => handleMonthChange(e.target.value)}
                className="min-h-[46px] px-4 py-2 rounded-xl bg-slate-950 border border-slate-700 text-base font-semibold text-white focus:border-blue-500 outline-none"
              >
                {monthOptions.length === 0 ? (
                  <option value="">No statements yet</option>
                ) : (
                  monthOptions.map((m) => (
                    <option key={m.month} value={m.month}>
                      {m.label} {m.is_complete ? '' : '(In progress)'}
                    </option>
                  ))
                )}
              </select>
            </div>
          </section>

          {/* Zero Eligible Transactions Empty State (NO misleading AED 0.00 KPI cards) */}
          {(monthlyOpp.eligible_transactions_count ?? 0) === 0 ? (
            <section className="rounded-3xl bg-slate-900 border border-slate-800 p-6 sm:p-10 text-center space-y-5">
              <div className="w-14 h-14 rounded-2xl bg-slate-800 flex items-center justify-center mx-auto text-blue-400">
                <Info className="w-7 h-7" />
              </div>
              <div className="space-y-2 max-w-xl mx-auto">
                <h3 className="text-xl sm:text-2xl font-bold text-white">
                  No eligible transactions found for this period.
                </h3>
                <p className="text-base text-slate-300 leading-relaxed">
                  {connectedCards.length === 0
                    ? 'Connect your credit cards in My Cards so CardWise knows which cashback rules apply to your purchases.'
                    : 'Either no retail purchases were imported on your connected cards for this month, or all recorded entries were excluded (such as bill repayments, EMI instalments, or bank fees).'}
                </p>
              </div>

              <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
                {monthOptions.length > 1 && (
                  <button
                    type="button"
                    onClick={() => {
                      const alt = monthOptions.find((m) => m.month !== selectedMonth);
                      if (alt) handleMonthChange(alt.month);
                    }}
                    className="min-h-[46px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-base font-semibold transition inline-flex items-center gap-2"
                  >
                    <Calendar className="w-4 h-4" />
                    <span>Change Month</span>
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => setActiveTab('my_cards')}
                  className="min-h-[46px] px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-base font-semibold transition inline-flex items-center gap-2"
                >
                  <CreditCard className="w-4 h-4" />
                  <span>Link My Cards</span>
                </button>

                {onOpenImport && (
                  <button
                    type="button"
                    onClick={onOpenImport}
                    className="min-h-[46px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-base font-semibold transition inline-flex items-center gap-2"
                  >
                    <UploadCloud className="w-4 h-4" />
                    <span>Import Statement</span>
                  </button>
                )}

                {(monthlyOpp.excluded_transactions_count ?? 0) > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowExcludedTxs((v) => !v)}
                    className="min-h-[46px] px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-700 hover:border-slate-500 text-slate-200 text-base font-semibold transition inline-flex items-center gap-2"
                  >
                    <Eye className="w-4 h-4" />
                    <span>
                      View Excluded Transactions ({monthlyOpp.excluded_transactions_count})
                    </span>
                  </button>
                )}
              </div>
            </section>
          ) : (
            <>
              {/* Three Prominent Summary Cards */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-1.5">
                  <div className="text-sm sm:text-base font-medium text-slate-400">
                    Estimated Cashback Earned
                  </div>
                  <div className="text-3xl font-extrabold text-white">
                    {formatCurrency(monthlyOpp.actual_estimated_cashback_aed)}
                  </div>
                  <div className="text-sm text-slate-400">
                    Based on the cards you used this period
                  </div>
                </div>

                <div className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-1.5">
                  <div className="text-sm sm:text-base font-medium text-slate-400">
                    Best Estimated Cashback
                  </div>
                  <div className="text-3xl font-extrabold text-blue-400">
                    {formatCurrency(monthlyOpp.optimal_owned_cashback_aed)}
                  </div>
                  <div className="text-sm text-slate-400">
                    Optimal split across your connected cards
                  </div>
                </div>

                <div className="rounded-3xl bg-slate-900 border border-amber-500/30 p-5 sm:p-6 space-y-1.5">
                  <div className="text-sm sm:text-base font-medium text-amber-300">
                    Potential Missed Cashback
                  </div>
                  <div className="text-3xl font-extrabold text-amber-400">
                    {formatCurrency(monthlyOpp.estimated_missed_cashback_aed)}
                  </div>
                  <div className="text-sm text-slate-400">
                    Respects minimum spend & monthly caps
                  </div>
                </div>
              </div>

              {/* Plain-English Summary Banner */}
              <div className="rounded-2xl bg-blue-600/10 border border-blue-500/30 p-4 sm:p-5 text-base sm:text-lg text-white font-medium">
                {monthlyOpp.plain_english_summary}
              </div>

              {/* Category Comparison Table with Click-to-Inspect Transactions */}
              <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
                <div>
                  <h3 className="text-lg sm:text-xl font-bold text-white">
                    Cashback by Category
                  </h3>
                  <p className="text-sm sm:text-base text-slate-400 mt-0.5">
                    Tap any category to see transaction-by-transaction explanations.
                  </p>
                </div>

                <div className="divide-y divide-slate-800 rounded-2xl border border-slate-800 overflow-hidden">
                  {/* Desktop Header Row */}
                  <div className="hidden md:grid md:grid-cols-12 gap-3 px-4 py-3 bg-slate-950/90 text-sm font-semibold text-slate-400">
                    <div className="col-span-4">Category</div>
                    <div className="col-span-2 text-right">Total spending</div>
                    <div className="col-span-2 text-right">Estimated earned</div>
                    <div className="col-span-2 text-right">Best achievable</div>
                    <div className="col-span-2 text-right">Missed opportunity</div>
                  </div>

                  {(monthlyOpp.category_comparison || []).map((cat) => {
                    const isOpen = expandedCategory === cat.category_name;
                    return (
                      <div key={cat.category_name} className="bg-slate-900">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedCategory(isOpen ? null : cat.category_name)
                          }
                          className="w-full px-4 py-4 text-left hover:bg-slate-800/50 transition"
                        >
                          {/* Desktop Row */}
                          <div className="hidden md:grid md:grid-cols-12 gap-3 items-center text-base">
                            <div className="col-span-4 flex items-center gap-2 font-semibold text-white">
                              {isOpen ? (
                                <ChevronUp className="w-4 h-4 text-blue-400 shrink-0" />
                              ) : (
                                <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
                              )}
                              <span>{cat.category_name}</span>
                              <span className="text-xs text-slate-400 font-normal">
                                ({cat.transaction_count})
                              </span>
                            </div>
                            <div className="col-span-2 text-right text-slate-200">
                              {formatCurrency(cat.total_spending_aed)}
                            </div>
                            <div className="col-span-2 text-right text-white font-semibold">
                              {formatCurrency(cat.estimated_earned_aed)}
                            </div>
                            <div className="col-span-2 text-right text-blue-300 font-semibold">
                              {formatCurrency(cat.best_achievable_aed)}
                            </div>
                            <div
                              className={`col-span-2 text-right font-bold ${
                                cat.missed_opportunity_aed > 0
                                  ? 'text-amber-400'
                                  : 'text-emerald-400'
                              }`}
                            >
                              {formatCurrency(cat.missed_opportunity_aed)}
                            </div>
                          </div>

                          {/* Mobile Stacked Card */}
                          <div className="md:hidden space-y-2.5">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-base font-bold text-white flex items-center gap-2">
                                {cat.category_name}
                                <span className="text-xs text-slate-400 font-normal">
                                  ({cat.transaction_count})
                                </span>
                              </span>
                              {isOpen ? (
                                <ChevronUp className="w-5 h-5 text-blue-400 shrink-0" />
                              ) : (
                                <ChevronDown className="w-5 h-5 text-slate-400 shrink-0" />
                              )}
                            </div>
                            <div className="grid grid-cols-2 gap-2 text-sm">
                              <div>
                                <div className="text-slate-400">Spending</div>
                                <div className="font-semibold text-white">
                                  {formatCurrency(cat.total_spending_aed)}
                                </div>
                              </div>
                              <div>
                                <div className="text-slate-400">Estimated earned</div>
                                <div className="font-semibold text-white">
                                  {formatCurrency(cat.estimated_earned_aed)}
                                </div>
                              </div>
                              <div>
                                <div className="text-slate-400">Best achievable</div>
                                <div className="font-semibold text-blue-300">
                                  {formatCurrency(cat.best_achievable_aed)}
                                </div>
                              </div>
                              <div>
                                <div className="text-slate-400">Missed</div>
                                <div
                                  className={`font-bold ${
                                    cat.missed_opportunity_aed > 0
                                      ? 'text-amber-400'
                                      : 'text-emerald-400'
                                  }`}
                                >
                                  {formatCurrency(cat.missed_opportunity_aed)}
                                </div>
                              </div>
                            </div>
                          </div>
                        </button>

                        {/* Expanded Transaction-Level Explanations */}
                        {isOpen && (
                          <div className="bg-slate-950/90 border-t border-slate-800 px-4 py-4 space-y-3">
                            {(cat.transactions || []).map((tx) => (
                              <div
                                key={tx.tx_id}
                                className="rounded-2xl bg-slate-900 border border-slate-800 p-4 space-y-3"
                              >
                                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
                                  <div>
                                    <div className="text-base font-bold text-white">
                                      {tx.merchant}
                                    </div>
                                    <div className="text-sm text-slate-400">
                                      {formatShortDate(tx.date)} • {formatCurrency(tx.amount_aed)}
                                    </div>
                                  </div>
                                  {tx.potential_difference_aed > 0 ? (
                                    <span className="inline-flex items-center px-3 py-1 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 text-sm font-bold self-start">
                                      +{formatCurrency(tx.potential_difference_aed)} possible
                                    </span>
                                  ) : (
                                    <span className="inline-flex items-center px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-sm font-semibold self-start">
                                      Optimal card used
                                    </span>
                                  )}
                                </div>

                                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm sm:text-base">
                                  <div className="rounded-xl bg-slate-950/70 p-3 border border-slate-800/80">
                                    <div className="text-slate-400 text-xs">Card actually used</div>
                                    <div className="font-semibold text-white mt-0.5">
                                      {tx.actual_card_label}
                                    </div>
                                    <div className="text-slate-300 mt-0.5">
                                      Est. earned: <strong>{formatCurrency(tx.actual_cashback_aed)}</strong>{' '}
                                      ({formatRate(tx.actual_rate_pct)})
                                    </div>
                                  </div>

                                  <div className="rounded-xl bg-slate-950/70 p-3 border border-slate-800/80">
                                    <div className="text-slate-400 text-xs">Recommended card</div>
                                    <div className="font-semibold text-blue-300 mt-0.5">
                                      {tx.recommended_card_label}
                                    </div>
                                    <div className="text-slate-300 mt-0.5">
                                      Est. reward:{' '}
                                      <strong>{formatCurrency(tx.recommended_cashback_aed)}</strong> (
                                      {formatRate(tx.recommended_rate_pct)})
                                    </div>
                                  </div>
                                </div>

                                <p className="text-sm sm:text-base text-slate-300">{tx.reason}</p>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            </>
          )}

          {/* Excluded Transactions Explanation Drawer */}
          {(monthlyOpp.excluded_transactions_count ?? 0) > 0 && (
            <section className="rounded-3xl bg-slate-900 border border-slate-800 overflow-hidden">
              <button
                type="button"
                onClick={() => setShowExcludedTxs((v) => !v)}
                className="w-full p-5 flex items-center justify-between gap-3 text-left hover:bg-slate-800/40 transition"
              >
                <div>
                  <h3 className="text-base sm:text-lg font-bold text-white">
                    Excluded Transactions ({monthlyOpp.excluded_transactions_count})
                  </h3>
                  <p className="text-sm text-slate-400 mt-0.5">
                    See why repayments, EMI instalments, refunds, fees, or unlinked cards were excluded.
                  </p>
                </div>
                {showExcludedTxs ? (
                  <ChevronUp className="w-5 h-5 text-slate-300 shrink-0" />
                ) : (
                  <ChevronDown className="w-5 h-5 text-slate-300 shrink-0" />
                )}
              </button>

              {showExcludedTxs && (
                <div className="border-t border-slate-800 divide-y divide-slate-800 bg-slate-950/70">
                  {(monthlyOpp.excluded_transactions || []).map((ex, idx) => (
                    <div
                      key={`${ex.tx_id || idx}-${idx}`}
                      className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                    >
                      <div className="space-y-0.5">
                        <div className="text-base font-semibold text-white">{ex.description}</div>
                        <div className="text-sm text-slate-400">
                          {formatShortDate(ex.date)} • {ex.card_label}
                        </div>
                        <div className="text-sm text-amber-300/90">{ex.reason}</div>
                      </div>
                      <div className="text-base font-bold text-slate-200 shrink-0">
                        {formatCurrency(ex.amount_aed)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 3: COMPARE CARDS                                                  */}
      {/* ===================================================================== */}
      {activeTab === 'compare_cards' && (
        <div className="space-y-6">
          {/* Header + Filter Pills */}
          <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h2 className="text-xl sm:text-2xl font-bold text-white">
                  Annual Card Comparison
                </h2>
                <p className="text-base text-slate-300 mt-1">
                  Every card is simulated on the exact same eligible spending history, ranked by
                  estimated net annual benefit.
                </p>
              </div>

              <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-1 self-start shrink-0">
                {[
                  { id: 'my_cards', label: 'My Cards' },
                  { id: 'other', label: 'Other Cards' },
                  { id: 'all', label: 'All Cards' },
                ].map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setCompareFilter(f.id)}
                    className={`px-3.5 py-2 rounded-lg text-sm font-semibold transition ${
                      compareFilter === f.id
                        ? 'bg-blue-600 text-white'
                        : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Annual Period Distinction Notice */}
            {annualCmp.period_distinction_note && (
              <div className="rounded-2xl bg-blue-500/10 border border-blue-500/30 p-4 text-sm sm:text-base text-blue-100 flex items-start gap-3">
                <Info className="w-5 h-5 text-blue-400 shrink-0 mt-0.5" />
                <span>{annualCmp.period_distinction_note}</span>
              </div>
            )}

            {/* Limited History Warning */}
            {annualCmp.limited_history_warning && (
              <div className="rounded-2xl bg-amber-500/10 border border-amber-500/30 p-4 text-sm sm:text-base text-amber-100 flex items-start gap-3">
                <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
                <span>{annualCmp.limited_history_warning}</span>
              </div>
            )}

            {/* Months Analysed Pill Bar */}
            {(annualCmp.months_analyzed || []).length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-sm text-slate-300">
                <span className="font-semibold text-slate-400">Spending history used:</span>
                {annualCmp.months_analyzed.map((m) => (
                  <span
                    key={m.month}
                    className="px-3 py-1 rounded-full bg-slate-950 border border-slate-800 text-slate-200 font-medium"
                  >
                    {m.label} ({m.transaction_count} purchases)
                  </span>
                ))}
              </div>
            )}
          </section>

          {/* Cards Comparison List */}
          {compareRows.length === 0 ? (
            <div className="rounded-3xl bg-slate-900 border border-slate-800 p-8 text-center space-y-3">
              <p className="text-base text-slate-300">
                {compareFilter === 'my_cards'
                  ? 'You have not connected any cards yet. Connect your cards in My Cards to compare them here.'
                  : 'No cards match this filter.'}
              </p>
              {compareFilter === 'my_cards' && (
                <button
                  type="button"
                  onClick={() => setActiveTab('my_cards')}
                  className="px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-base font-semibold transition"
                >
                  Go to My Cards
                </button>
              )}
            </div>
          ) : (
            <div className="space-y-4">
              {compareRows.map((cardRow) => {
                const isOpen = expandedCompareId === cardRow.product_id;
                return (
                  <div
                    key={cardRow.product_id}
                    className={`rounded-3xl border overflow-hidden transition ${
                      cardRow.is_owned
                        ? 'bg-gradient-to-br from-slate-900 to-blue-950/30 border-blue-500/40'
                        : 'bg-slate-900 border-slate-800'
                    }`}
                  >
                    <div className="p-5 sm:p-6 space-y-4">
                      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-semibold text-blue-400">
                              {cardRow.bank}
                            </span>
                            {cardRow.is_owned ? (
                              <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs font-bold">
                                Card You Own
                              </span>
                            ) : (
                              <span className="px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300 text-xs font-semibold">
                                Other UAE Card
                              </span>
                            )}
                          </div>
                          <h3 className="text-xl font-bold text-white">{cardRow.product_name}</h3>
                          <p className="text-sm text-slate-400">
                            Based on {cardRow.months_analyzed?.length || 0}{' '}
                            {cardRow.months_analyzed?.length === 1 ? 'month' : 'months'} •{' '}
                            {cardRow.eligible_transactions_count} eligible purchases
                          </p>
                        </div>

                        <div className="sm:text-right">
                          <div className="text-sm text-slate-400">Estimated net annual benefit</div>
                          <div
                            className={`text-2xl sm:text-3xl font-extrabold ${
                              cardRow.estimated_annual_net_aed >= 0
                                ? 'text-emerald-400'
                                : 'text-rose-400'
                            }`}
                          >
                            {formatCurrency(cardRow.estimated_annual_net_aed)}
                          </div>
                        </div>
                      </div>

                      {/* 4 Clean Metric Cells */}
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
                        <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-3.5">
                          <div className="text-xs sm:text-sm text-slate-400">Monthly cashback</div>
                          <div className="text-base sm:text-lg font-bold text-white mt-0.5">
                            {formatCurrency(cardRow.estimated_monthly_cashback_aed)}
                          </div>
                        </div>

                        <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-3.5">
                          <div className="text-xs sm:text-sm text-slate-400">Annual cashback</div>
                          <div className="text-base sm:text-lg font-bold text-blue-300 mt-0.5">
                            {formatCurrency(cardRow.estimated_annual_gross_aed)}
                          </div>
                        </div>

                        <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-3.5">
                          <div className="text-xs sm:text-sm text-slate-400">Annual fee</div>
                          <div className="text-base sm:text-lg font-bold text-white mt-0.5 flex flex-wrap items-center gap-1.5">
                            <span>{formatCurrency(cardRow.annual_fee_aed)}</span>
                            {cardRow.annual_fee_waived && (
                              <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 font-semibold">
                                Waived
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-3.5">
                          <div className="text-xs sm:text-sm text-slate-400">Min monthly spend</div>
                          <div className="text-base sm:text-lg font-bold text-white mt-0.5">
                            {cardRow.min_monthly_spend_aed > 0
                              ? formatCurrency(cardRow.min_monthly_spend_aed, {
                                  minimumFractionDigits: 0,
                                  maximumFractionDigits: 0,
                                })
                              : 'None'}
                          </div>
                        </div>
                      </div>

                      {/* Expandable "How did we calculate this?" */}
                      <div className="pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedCompareId(isOpen ? null : cardRow.product_id)
                          }
                          className="inline-flex items-center gap-2 text-base font-semibold text-blue-400 hover:text-blue-300 transition"
                        >
                          <Info className="w-5 h-5" />
                          <span>How did we calculate this?</span>
                          {isOpen ? (
                            <ChevronUp className="w-5 h-5" />
                          ) : (
                            <ChevronDown className="w-5 h-5" />
                          )}
                        </button>
                      </div>
                    </div>

                    {isOpen && (
                      <div className="border-t border-slate-800 bg-slate-950/90 p-5 sm:p-6 space-y-5">
                        {/* Step-by-step plain-English math */}
                        <div className="space-y-2">
                          <h4 className="text-base font-bold text-white">Calculation Breakdown</h4>
                          <div className="rounded-2xl bg-slate-900 border border-slate-800 p-4 space-y-2 text-base text-slate-200">
                            {(cardRow.explanation_steps || []).map((step, i) => (
                              <div key={i} className="leading-relaxed">
                                {step}
                              </div>
                            ))}
                          </div>
                        </div>

                        {/* Monthly Breakdown */}
                        {(cardRow.monthly_breakdown || []).length > 0 && (
                          <div className="space-y-2">
                            <h4 className="text-base font-bold text-white">Months Analysed</h4>
                            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                              {cardRow.monthly_breakdown.map((mb) => (
                                <div
                                  key={mb.month}
                                  className="rounded-2xl bg-slate-900 border border-slate-800 p-3.5 space-y-1 text-sm sm:text-base"
                                >
                                  <div className="font-bold text-white">{mb.label}</div>
                                  <div className="text-slate-400 text-sm">
                                    Spending: {formatCurrency(mb.eligible_spend_aed)} (
                                    {mb.transaction_count} purchases)
                                  </div>
                                  <div className="font-semibold text-emerald-400">
                                    Est. cashback: {formatCurrency(mb.estimated_cashback_aed)}
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Category Breakdown */}
                        {(cardRow.category_breakdown || []).length > 0 && (
                          <div className="space-y-2">
                            <h4 className="text-base font-bold text-white">
                              Cashback by Category
                            </h4>
                            <div className="rounded-2xl bg-slate-900 border border-slate-800 divide-y divide-slate-800">
                              {cardRow.category_breakdown.map((cb) => (
                                <div
                                  key={cb.category_name}
                                  className="px-4 py-3 flex items-center justify-between gap-3 text-sm sm:text-base"
                                >
                                  <div>
                                    <span className="font-semibold text-white">
                                      {cb.category_name}
                                    </span>
                                    <span className="text-slate-400 ml-2">
                                      ({formatCurrency(cb.spend_aed)})
                                    </span>
                                  </div>
                                  <span className="font-bold text-emerald-400 shrink-0">
                                    {formatCurrency(cb.estimated_cashback_aed)}
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Sample Supporting Transactions */}
                        {(cardRow.sample_transactions || []).length > 0 && (
                          <div className="space-y-2">
                            <h4 className="text-base font-bold text-white">
                              Top Supporting Transactions
                            </h4>
                            <div className="rounded-2xl bg-slate-900 border border-slate-800 divide-y divide-slate-800 max-h-72 overflow-y-auto">
                              {cardRow.sample_transactions.slice(0, 10).map((st, idx) => (
                                <div
                                  key={idx}
                                  className="px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-1 text-sm sm:text-base"
                                >
                                  <div>
                                    <div className="font-semibold text-white">{st.merchant}</div>
                                    <div className="text-xs sm:text-sm text-slate-400">
                                      {formatShortDate(st.date)} • {st.category_name} •{' '}
                                      {formatCurrency(st.amount_aed)} at{' '}
                                      {formatRate(st.applied_rate_pct)}
                                    </div>
                                  </div>
                                  <span className="font-bold text-emerald-400 shrink-0">
                                    {formatCurrency(st.estimated_cashback_aed)}
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Fee Waiver, Redemption Note & Official Bank Link */}
                        <div className="rounded-2xl bg-slate-900 border border-slate-800 p-4 space-y-2 text-sm text-slate-300">
                          {cardRow.annual_fee_waiver_note && (
                            <div>
                              <strong className="text-white">Annual fee waiver: </strong>
                              {cardRow.annual_fee_waiver_note}
                            </div>
                          )}
                          {cardRow.redemption_value_note && (
                            <div>
                              <strong className="text-white">Reward value: </strong>
                              {cardRow.redemption_value_note}
                            </div>
                          )}
                          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
                            <span>
                              Last verified:{' '}
                              <strong className="text-white">
                                {formatShortDate(cardRow.last_verified_date)}
                              </strong>
                            </span>
                            {cardRow.official_source_url && (
                              <a
                                href={cardRow.official_source_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1.5 text-blue-400 hover:text-blue-300 font-semibold"
                              >
                                <span>Official Issuer Terms</span>
                                <ExternalLink className="w-4 h-4" />
                              </a>
                            )}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 4: MY CARDS                                                       */}
      {/* ===================================================================== */}
      {activeTab === 'my_cards' && (
        <div className="space-y-6">
          {/* Header Summary */}
          <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-xl sm:text-2xl font-bold text-white">
                {overview?.linked_cards_count ?? 0} of {overview?.total_cards_count ?? 0} cards
                connected
              </h2>
              <p className="text-base text-slate-300 mt-1">
                Connect each credit card to its verified UAE card product so cashback rates,
                minimum spending, and caps are tracked accurately.
              </p>
            </div>
          </section>

          {/* Connected Cards Grid */}
          {connectedCards.length > 0 && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {connectedCards.map((card) => {
                const isEditing = editingCardId === card.card_id;
                const minReq = Number(card.min_monthly_spend_aed || 0);
                const currSpend = Number(card.current_eligible_spend_aed || 0);
                const minPct =
                  minReq > 0 ? Math.min(100, Math.round((currSpend / minReq) * 100)) : 100;
                const totalCap = card.total_cap_aed;
                const earned = Number(card.earned_this_period_aed || 0);
                const capPct =
                  totalCap && totalCap > 0
                    ? Math.min(100, Math.round((earned / totalCap) * 100))
                    : 0;

                return (
                  <div
                    key={card.card_id}
                    className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-5 flex flex-col justify-between"
                  >
                    <div className="space-y-4">
                      {/* Card Title & Connected Pill */}
                      <div className="flex items-start justify-between gap-3">
                        <div className="space-y-1">
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs font-bold">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>Connected</span>
                          </span>
                          <h3 className="text-xl font-bold text-white pt-1">
                            {card.reward_product_name}
                          </h3>
                          <div className="text-sm sm:text-base text-slate-400">
                            {card.bank} • ending {card.last4}
                          </div>
                        </div>

                        <div className="text-right shrink-0">
                          <div className="text-xs text-slate-400">Current / Max rate</div>
                          <div className="text-lg font-bold text-white">
                            {formatRate(card.current_rate_pct)}{' '}
                            <span className="text-slate-500 font-normal">/</span>{' '}
                            <span className="text-blue-400">{formatRate(card.max_rate_pct)}</span>
                          </div>
                        </div>
                      </div>

                      {/* Data Missing / Outdated Notice */}
                      {card.data_freshness?.warning && (
                        <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 text-sm text-amber-200 flex items-start gap-2">
                          <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                          <span>{card.data_freshness.warning}</span>
                        </div>
                      )}

                      {/* Plain-English Minimum Spend Progress */}
                      {minReq > 0 && (
                        <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 space-y-2.5">
                          <div className="flex flex-wrap items-center justify-between gap-1 text-sm sm:text-base">
                            <span className="font-semibold text-white">
                              Spending needed for higher cashback
                            </span>
                            <span className="text-xs sm:text-sm text-slate-400">
                              {card.qualification_period_label}
                            </span>
                          </div>
                          <div className="w-full h-3 rounded-full bg-slate-800 overflow-hidden">
                            <div
                              className={`h-full transition-all ${
                                card.min_spend_met ? 'bg-emerald-500' : 'bg-blue-500'
                              }`}
                              style={{ width: `${minPct}%` }}
                            />
                          </div>
                          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                            <span className="text-slate-300">
                              Your spending so far:{' '}
                              <strong className="text-white">
                                {card.data_freshness?.status === 'missing'
                                  ? 'No records yet'
                                  : formatCurrency(currSpend)}
                              </strong>
                            </span>
                            <span
                              className={
                                card.min_spend_met
                                  ? 'text-emerald-400 font-semibold'
                                  : 'text-amber-300 font-semibold'
                              }
                            >
                              {card.min_spend_met
                                ? 'Minimum reached'
                                : `${formatCurrency(card.remaining_min_spend_aed)} remaining of ${formatCurrency(minReq, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`}
                            </span>
                          </div>
                        </div>
                      )}

                      {/* Plain-English Cashback Cap Progress */}
                      <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-1 text-sm sm:text-base">
                          <span className="font-semibold text-white">
                            Cashback remaining this month
                          </span>
                          <span className="text-xs sm:text-sm text-slate-400">
                            {card.qualification_period_label}
                          </span>
                        </div>

                        {totalCap ? (
                          <>
                            <div className="w-full h-3 rounded-full bg-slate-800 overflow-hidden">
                              <div
                                className="h-full bg-emerald-500 transition-all"
                                style={{ width: `${capPct}%` }}
                              />
                            </div>
                            <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                              <span className="text-slate-300">
                                Remaining:{' '}
                                <strong className="text-emerald-400">
                                  {formatCurrency(card.remaining_total_cap_aed)}
                                </strong>
                              </span>
                              <span className="text-slate-400">
                                Maximum cashback available:{' '}
                                <strong className="text-white">{formatCurrency(totalCap)}</strong>
                              </span>
                            </div>
                          </>
                        ) : (
                          <div className="text-sm text-slate-300">
                            No fixed overall monthly cap (category limits may still apply). Est.
                            earned this period:{' '}
                            <strong className="text-emerald-400">
                              {formatCurrency(earned)}
                            </strong>
                          </div>
                        )}
                      </div>

                      {/* Statement Cycle & Last Updated */}
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm text-slate-400">
                        <div>
                          Statement cycle:{' '}
                          <span className="text-slate-200 font-medium">
                            {card.statement_cycle_dates}
                          </span>
                        </div>
                        <div>
                          Last updated:{' '}
                          <span className="text-slate-200 font-medium">
                            {formatShortDate(card.last_updated_at)}
                          </span>
                        </div>
                      </div>

                      {/* Inline Edit Product Picker */}
                      {isEditing && (
                        <div className="rounded-2xl bg-slate-950 border border-blue-500/40 p-4 space-y-3">
                          <label className="block text-sm font-semibold text-white">
                            Change connected UAE card product
                          </label>
                          <select
                            value={
                              pendingSelectByCard[card.card_id] ??
                              String(card.reward_product_id || '')
                            }
                            onChange={(e) =>
                              setPendingSelectByCard((prev) => ({
                                ...prev,
                                [card.card_id]: e.target.value,
                              }))
                            }
                            className="w-full min-h-[44px] px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-base text-white"
                          >
                            <option value="">Disconnect card (exclude from cashback)</option>
                            {catalog.map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.bank} — {p.product_name}
                              </option>
                            ))}
                          </select>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              disabled={linkingCardId === card.card_id}
                              onClick={() =>
                                handleLinkCard(
                                  card.card_id,
                                  pendingSelectByCard[card.card_id] ?? card.reward_product_id
                                )
                              }
                              className="px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold transition"
                            >
                              {linkingCardId === card.card_id ? 'Saving…' : 'Save'}
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingCardId(null)}
                              className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm font-semibold transition"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Action Buttons: View Benefits & Edit */}
                    <div className="flex items-center gap-3 pt-2 border-t border-slate-800">
                      <button
                        type="button"
                        onClick={() => setBenefitsCard(card)}
                        className="flex-1 min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-sm sm:text-base font-semibold transition inline-flex items-center justify-center gap-2"
                      >
                        <Eye className="w-4 h-4 text-blue-400" />
                        <span>View Benefits</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setPendingSelectByCard((prev) => ({
                            ...prev,
                            [card.card_id]: String(card.reward_product_id || ''),
                          }));
                          setEditingCardId(isEditing ? null : card.card_id);
                        }}
                        className="min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-700 hover:border-slate-500 text-slate-200 text-sm sm:text-base font-semibold transition inline-flex items-center justify-center gap-2"
                      >
                        <Edit2 className="w-4 h-4" />
                        <span>Edit</span>
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Collapsible Unmatched Cards Section */}
          {unmatchedCards.length > 0 && (
            <section className="rounded-3xl bg-slate-900 border border-slate-800 overflow-hidden">
              <button
                type="button"
                onClick={() => setShowUnmatched((v) => !v)}
                className="w-full p-5 sm:p-6 flex items-center justify-between gap-4 text-left hover:bg-slate-800/40 transition"
              >
                <div>
                  <h3 className="text-lg sm:text-xl font-bold text-white">
                    Unmatched Cards ({unmatchedCards.length})
                  </h3>
                  <p className="text-sm sm:text-base text-slate-400 mt-0.5">
                    Unmatched cards are excluded from cashback calculations until you connect them.
                  </p>
                </div>
                <span className="w-10 h-10 rounded-xl bg-slate-800 flex items-center justify-center text-slate-200 shrink-0">
                  {showUnmatched ? (
                    <ChevronUp className="w-5 h-5" />
                  ) : (
                    <ChevronDown className="w-5 h-5" />
                  )}
                </span>
              </button>

              {showUnmatched && (
                <div className="border-t border-slate-800 divide-y divide-slate-800 bg-slate-950/60">
                  {unmatchedCards.map((card) => {
                    const suggestion = card.suggested_product;
                    const chosen = pendingSelectByCard[card.card_id] || '';
                    return (
                      <div key={card.card_id} className="p-5 space-y-3">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                          <div>
                            <div className="text-base sm:text-lg font-bold text-white">
                              {card.bank} — {card.name}
                            </div>
                            <div className="text-sm text-slate-400">
                              Ending {card.last4} • Last updated:{' '}
                              {formatShortDate(card.last_updated_at)}
                            </div>
                          </div>
                          <span className="px-2.5 py-1 rounded-full bg-slate-800 text-slate-300 text-xs font-semibold self-start sm:self-auto">
                            Excluded from calculations
                          </span>
                        </div>

                        {/* Smart Suggestion Banner (never bank-name-only) */}
                        {suggestion && (
                          <div className="rounded-2xl bg-blue-600/15 border border-blue-500/35 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                            <div className="space-y-0.5">
                              <div className="text-sm font-semibold text-blue-300">
                                Suggested match (please confirm)
                              </div>
                              <div className="text-base font-bold text-white">
                                {suggestion.bank} — {suggestion.product_name}
                              </div>
                              <div className="text-sm text-slate-300">{suggestion.reason}</div>
                            </div>
                            <button
                              type="button"
                              disabled={linkingCardId === card.card_id}
                              onClick={() => handleLinkCard(card.card_id, suggestion.product_id)}
                              className="min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm sm:text-base font-semibold transition shrink-0"
                            >
                              {linkingCardId === card.card_id
                                ? 'Connecting…'
                                : 'Confirm Match'}
                            </button>
                          </div>
                        )}

                        {/* Manual Product Selection */}
                        <div className="flex flex-col sm:flex-row gap-2.5">
                          <select
                            aria-label={`Select UAE card product for ${card.bank} ending ${card.last4}`}
                            value={chosen}
                            onChange={(e) =>
                              setPendingSelectByCard((prev) => ({
                                ...prev,
                                [card.card_id]: e.target.value,
                              }))
                            }
                            className="flex-1 min-h-[44px] px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-base text-white focus:border-blue-500 outline-none"
                          >
                            <option value="">Choose verified UAE card product…</option>
                            {catalog.map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.bank} — {p.product_name}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            disabled={!chosen || linkingCardId === card.card_id}
                            onClick={() => handleLinkCard(card.card_id, chosen)}
                            className="min-h-[44px] px-5 py-2.5 rounded-xl bg-slate-800 hover:bg-blue-600 disabled:opacity-40 text-white text-base font-semibold transition shrink-0"
                          >
                            {linkingCardId === card.card_id ? 'Saving…' : 'Connect'}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* Calm Plain-English Disclaimer */}
      <footer className="rounded-2xl bg-slate-900/70 border border-slate-800 p-4 sm:p-5 text-sm text-slate-400 flex items-start gap-3 leading-relaxed">
        <ShieldCheck className="w-5 h-5 text-slate-400 shrink-0 mt-0.5" />
        <p>
          {overview?.disclaimer ||
            'All cashback figures are estimates based on verified issuer terms and your available statement history. Actual rewards depend on the issuing bank’s terms and how each merchant is classified. Rankings are based strictly on estimated rewards, never referral commissions.'}
        </p>
      </footer>

      {/* Card Benefits Modal (from My Cards -> View Benefits) */}
      {benefitsCard && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setBenefitsCard(null)}
        >
          <div
            className="w-full max-w-xl max-h-[85vh] overflow-y-auto rounded-3xl bg-slate-900 border border-slate-700 p-6 space-y-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="text-sm font-semibold text-blue-400">{benefitsCard.bank}</div>
                <h3 className="text-2xl font-bold text-white">
                  {benefitsCard.reward_product_name}
                </h3>
                <p className="text-sm text-slate-400 mt-0.5">
                  Card ending {benefitsCard.last4} • {benefitsCard.qualification_period_label}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close card benefits"
                onClick={() => setBenefitsCard(null)}
                className="w-10 h-10 rounded-xl bg-slate-800 hover:bg-slate-700 flex items-center justify-center text-slate-300"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-2">
              <h4 className="text-base font-bold text-white">Category Cashback Rates</h4>
              <div className="rounded-2xl bg-slate-950 border border-slate-800 divide-y divide-slate-800">
                {(benefitsCard.max_category_rates || []).map((r, i) => (
                  <div
                    key={i}
                    className="px-4 py-3 flex items-center justify-between gap-3 text-base"
                  >
                    <span className="text-slate-200">{r.category_name}</span>
                    <span className="font-bold text-emerald-400">
                      {formatRate(r.rate_pct)}
                      {r.monthly_cap_aed ? (
                        <span className="text-sm font-normal text-slate-400">
                          {' '}
                          (cap {formatCurrency(r.monthly_cap_aed, { minimumFractionDigits: 0, maximumFractionDigits: 0 })})
                        </span>
                      ) : null}
                    </span>
                  </div>
                ))}
                <div className="px-4 py-3 flex items-center justify-between gap-3 text-base">
                  <span className="text-slate-300">Other UAE domestic purchases</span>
                  <span className="font-semibold text-white">
                    {formatRate(benefitsCard.base_domestic_rate_pct)}
                  </span>
                </div>
              </div>
            </div>

            {benefitsCard.domestic_conditions && (
              <div className="text-sm sm:text-base text-slate-300 space-y-1">
                <div className="font-bold text-white">Domestic rules</div>
                <p>{benefitsCard.domestic_conditions}</p>
              </div>
            )}

            {benefitsCard.international_conditions && (
              <div className="text-sm sm:text-base text-slate-300 space-y-1">
                <div className="font-bold text-white">International rules</div>
                <p>{benefitsCard.international_conditions}</p>
              </div>
            )}

            {benefitsCard.merchant_exclusions?.length > 0 && (
              <div className="text-sm sm:text-base text-slate-300 space-y-1">
                <div className="font-bold text-white">Common exclusions</div>
                <p>{benefitsCard.merchant_exclusions.join(', ')}</p>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-slate-800 text-sm text-slate-400">
              <span>
                Verified:{' '}
                <strong className="text-slate-200">
                  {formatShortDate(benefitsCard.last_verified_date)}
                </strong>
              </span>
              {benefitsCard.official_source_url && (
                <a
                  href={benefitsCard.official_source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 text-blue-400 hover:text-blue-300 font-semibold"
                >
                  <span>Official Bank Terms</span>
                  <ExternalLink className="w-4 h-4" />
                </a>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
