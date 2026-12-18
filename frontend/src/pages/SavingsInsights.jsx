import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import {
  Sparkles,
  TrendingUp,
  TrendingDown,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Calendar,
  CalendarClock,
  PiggyBank,
  Info,
  X,
  Plus,
  Check,
  ArrowRight,
  UploadCloud,
  RotateCcw,
  Tag,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import { api } from '../services/api';
import { formatCurrency } from '../utils/currency';

const CLASSIFICATION_OPTIONS = [
  { value: 'regular', label: 'Regular expense' },
  { value: 'one_time', label: 'One-time purchase' },
  { value: 'annual_insurance', label: 'Annual insurance' },
  { value: 'medical', label: 'Medical' },
  { value: 'education', label: 'Education' },
  { value: 'travel', label: 'Travel' },
  { value: 'business', label: 'Business' },
  { value: 'reimbursable', label: 'Reimbursable' },
];

const formatShortDate = (iso) => {
  if (!iso) return '—';
  try {
    const d = new Date(`${iso}T00:00:00`);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  } catch {
    return iso;
  }
};

function SimpleChartTooltip({ active, payload, label }) {
  if (!active || !payload || !payload.length) return null;
  return (
    <div className="rounded-xl bg-slate-950/95 border border-slate-700 px-3.5 py-2.5 text-sm shadow-2xl space-y-1">
      {label && <div className="font-bold text-white border-b border-slate-800 pb-1">{label}</div>}
      {payload.map((entry, idx) => (
        <div key={idx} className="flex items-center justify-between gap-4 text-slate-200">
          <span className="flex items-center gap-2">
            <span
              className="w-2.5 h-2.5 rounded-full shrink-0"
              style={{ backgroundColor: entry.color || '#3b82f6' }}
            />
            <span>{entry.name}</span>
          </span>
          <span className="font-bold text-white whitespace-nowrap">
            {formatCurrency(entry.value)}
          </span>
        </div>
      ))}
    </div>
  );
}

function TransactionDrilldownModal({ modalState, onClose, onClassifyTx, classifyingTxId }) {
  if (!modalState) return null;
  const { title, subtitle, transactions = [] } = modalState;
  const totalDebits = transactions
    .filter((t) => t.transaction_type !== 'credit')
    .reduce((s, t) => s + Number(t.amount || 0), 0);
  const totalCredits = transactions
    .filter((t) => t.transaction_type === 'credit')
    .reduce((s, t) => s + Number(t.amount || 0), 0);

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="tx-drilldown-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl bg-slate-900 border border-slate-700 rounded-3xl shadow-2xl overflow-hidden max-h-[86vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-slate-800">
          <div className="min-w-0">
            <h3 id="tx-drilldown-title" className="text-lg font-bold text-white break-words">
              {title}
            </h3>
            {subtitle && <p className="text-sm text-slate-400 mt-0.5">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close transactions"
            className="min-w-[40px] min-h-[40px] flex items-center justify-center rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 transition shrink-0"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="px-5 py-3 bg-slate-950/70 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="text-slate-300">
            Showing <strong className="text-white">{transactions.length}</strong> transaction
            {transactions.length === 1 ? '' : 's'}
          </span>
          <div className="flex flex-wrap items-center gap-4">
            {totalDebits > 0 && (
              <span className="text-slate-200 whitespace-nowrap">
                Charges: <strong className="text-white">{formatCurrency(totalDebits)}</strong>
              </span>
            )}
            {totalCredits > 0 && (
              <span className="text-emerald-300 whitespace-nowrap">
                Credits: <strong>{formatCurrency(totalCredits)}</strong>
              </span>
            )}
          </div>
        </div>

        <div className="overflow-y-auto divide-y divide-slate-800/80 flex-1">
          {transactions.length === 0 ? (
            <div className="p-8 text-center text-base text-slate-400">
              No transactions to display.
            </div>
          ) : (
            transactions.map((tx) => (
              <div
                key={`${tx.id}-${tx.date}`}
                className="px-5 py-4 space-y-2.5 hover:bg-slate-800/35 transition"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 space-y-1">
                    <div className="text-base font-semibold text-white break-words">
                      {tx.description}
                    </div>
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-slate-400">
                      <span>{formatShortDate(tx.date)}</span>
                      <span>•</span>
                      <span>
                        {tx.card_bank} {tx.card_name} (*{tx.card_last4})
                      </span>
                      <span>•</span>
                      <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-200 text-xs">
                        {tx.category_name}
                      </span>
                    </div>
                  </div>
                  <span
                    className={`text-base font-bold whitespace-nowrap shrink-0 ${
                      tx.transaction_type === 'credit' ? 'text-emerald-400' : 'text-white'
                    }`}
                  >
                    {tx.transaction_type === 'credit' ? '−' : ''}
                    {formatCurrency(tx.amount)}
                  </span>
                </div>

                {/* Inline One-Time / Irregular Classification Control for Purchases */}
                {tx.bucket === 'purchase' && onClassifyTx && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Tag className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                    <label className="text-xs text-slate-400" htmlFor={`cls-${tx.id}`}>
                      Classify:
                    </label>
                    <select
                      id={`cls-${tx.id}`}
                      disabled={classifyingTxId === tx.id}
                      value={tx.user_classification || 'regular'}
                      onChange={(e) => onClassifyTx(tx.id, e.target.value)}
                      className="min-h-[34px] px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 text-xs sm:text-sm text-slate-200 focus:border-blue-500 outline-none"
                    >
                      {CLASSIFICATION_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                    {tx.exclude_from_recurring && (
                      <span className="text-xs px-2 py-0.5 rounded-full bg-blue-500/15 text-blue-300">
                        Excluded from recurring forecasts
                      </span>
                    )}
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        <div className="px-5 py-3.5 border-t border-slate-800 bg-slate-950/60 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="min-h-[42px] px-5 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-white transition"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}

export default function SavingsInsights({
  selectedCardId,
  onOpenImport,
  onOpenAnalytics,
  onOpenBudgets,
}) {
  const [activeTab, setActiveTab] = useState('overview'); // overview | save_money | alerts | emis_fees
  const [data, setData] = useState(null);
  const [monthsWindow, setMonthsWindow] = useState(6);
  const [selectedMonth, setSelectedMonth] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');

  // Overview states
  const [showBreakdown, setShowBreakdown] = useState(false);
  const [trendSeries, setTrendSeries] = useState('purchases'); // purchases | instalments | bank_charges | combined
  const [showHowCalculateOverview, setShowHowCalculateOverview] = useState(false);

  // Save Money & Interactive Savings Plan Simulator states
  const [planTargetInput, setPlanTargetInput] = useState('');
  const [planItems, setPlanItems] = useState([]);
  const [excludedCategories, setExcludedCategories] = useState([]);
  const [discPctById, setDiscPctById] = useState({});
  const [customPctById, setCustomPctById] = useState({});
  const [expandedCalcIds, setExpandedCalcIds] = useState({});
  const [isSavingPlan, setIsSavingPlan] = useState(false);
  const [planSavedToast, setPlanSavedToast] = useState('');
  const [classifyingTxId, setClassifyingTxId] = useState(null);

  // Alerts & Subscriptions states
  const [busyAlertKey, setBusyAlertKey] = useState(null);
  const [showDismissedAlerts, setShowDismissedAlerts] = useState(false);
  const [savingSubKey, setSavingSubKey] = useState(null);

  // Shared drilldown modal
  const [drilldown, setDrilldown] = useState(null);
  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);
  const prevCardIdRef = useRef(selectedCardId);

  useEffect(() => {
    if (prevCardIdRef.current !== selectedCardId) {
      prevCardIdRef.current = selectedCardId;
      setData(null);
    }
  }, [selectedCardId]);

  const loadInsights = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    if (abortRef.current) {
      try {
        abortRef.current.abort();
      } catch {
        // ignore
      }
    }
    const controller = new AbortController();
    abortRef.current = controller;

    setIsLoading(true);
    setError('');
    try {
      const res = await api.getSavingsInsights(
        {
          cardId: selectedCardId || null,
          months: monthsWindow,
          month: selectedMonth || null,
        },
        controller.signal
      );
      if (seq !== requestSeqRef.current) return;
      setData(res);
      // Hydrate simulator from server-saved plan
      const sp = res?.savings_plan;
      if (sp) {
        setPlanItems(sp.selected_items || []);
        setExcludedCategories(sp.excluded_categories || []);
        setPlanTargetInput(
          sp.monthly_target_aed > 0
            ? String(sp.monthly_target_aed)
            : res?.savings_target?.target?.monthly_target_aed
              ? String(res.savings_target.target.monthly_target_aed)
              : '500'
        );
      }
    } catch (err) {
      if (err?.name === 'AbortError' || seq !== requestSeqRef.current) return;
      setError(err.message || 'Could not load Savings & Insights.');
    } finally {
      if (seq === requestSeqRef.current) {
        setIsLoading(false);
      }
    }
  }, [selectedCardId, monthsWindow, selectedMonth]);

  useEffect(() => {
    loadInsights();
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {
          // ignore
        }
      }
    };
  }, [loadInsights]);

  // Dynamic live calculations for Interactive Savings Simulator
  const simStats = useMemo(() => {
    const target = Math.max(0, parseFloat(planTargetInput) || 0);
    const seen = new Set();
    let plannedMonthly = 0;
    let plannedOneTime = 0;
    for (const it of planItems) {
      if (!it?.id || seen.has(it.id)) continue;
      seen.add(it.id);
      const amt = Math.max(0, Number(it.planned_monthly_aed || 0));
      if (it.is_one_time) {
        plannedOneTime += amt;
      } else {
        plannedMonthly += amt;
      }
    }
    plannedMonthly = Math.round(plannedMonthly * 100) / 100;
    plannedOneTime = Math.round(plannedOneTime * 100) / 100;
    const remaining = Math.max(0, Math.round((target - plannedMonthly) * 100) / 100);
    const progressPct = target > 0 ? Math.min(100, Math.round((plannedMonthly / target) * 1000) / 10) : 0;
    const annualBenefit = Math.round(plannedMonthly * 12 * 100) / 100;
    return { target, plannedMonthly, plannedOneTime, remaining, progressPct, annualBenefit };
  }, [planItems, planTargetInput]);

  const toggleCalc = (id) => {
    setExpandedCalcIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const isInPlan = (id) => planItems.some((i) => i.id === id);

  const upsertPlanItem = (item) => {
    setPlanItems((prev) => {
      const idx = prev.findIndex((x) => x.id === item.id);
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = item;
        return next;
      }
      return [...prev, item];
    });
    setPlanSavedToast('');
  };

  const removePlanItem = (id) => {
    setPlanItems((prev) => prev.filter((x) => x.id !== id));
    setPlanSavedToast('');
  };

  const toggleExcludeCategory = (catName) => {
    setExcludedCategories((prev) =>
      prev.includes(catName) ? prev.filter((c) => c !== catName) : [...prev, catName]
    );
    // Also remove any discretionary plan item for that category
    setPlanItems((prev) => prev.filter((x) => x.category_name !== catName));
    setPlanSavedToast('');
  };

  const handleSaveSavingsPlan = async () => {
    setIsSavingPlan(true);
    setPlanSavedToast('');
    try {
      const baseline =
        data?.savings_target?.target?.baseline_monthly_spend_aed ||
        data?.savings_target?.suggested_baseline_monthly_spend_aed ||
        data?.monthly_summary?.net_purchases_aed ||
        1000;
      await api.saveSavingsPlan({
        monthly_target_aed: simStats.target,
        selected_items: planItems,
        excluded_categories: excludedCategories,
        sync_target_baseline_aed: baseline > 0 ? baseline : undefined,
        start_month: data?.monthly_summary?.reporting_month || undefined,
      });
      setPlanSavedToast('Savings plan saved. Future statement imports will track your actual progress.');
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Could not save your savings plan.');
    } finally {
      setIsSavingPlan(false);
    }
  };

  const handleClassifyTx = async (txId, classification) => {
    setClassifyingTxId(txId);
    try {
      if (classification === 'regular') {
        await api.resetTransactionClassification(txId);
      } else {
        await api.classifyInsightTransaction(txId, {
          classification,
          exclude_from_recurring: true,
        });
      }
      // Update drilldown modal immediately if open
      setDrilldown((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          transactions: (prev.transactions || []).map((t) =>
            t.id === txId
              ? {
                  ...t,
                  user_classification: classification === 'regular' ? null : classification,
                  exclude_from_recurring: classification !== 'regular',
                }
              : t
          ),
        };
      });
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Could not save transaction classification.');
    } finally {
      setClassifyingTxId(null);
    }
  };

  const handleDismissAlert = async (alertKey, alertType, resolution) => {
    setBusyAlertKey(alertKey);
    try {
      await api.dismissInsightAlert({
        alert_key: alertKey,
        alert_type: alertType,
        resolution,
      });
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Could not update alert.');
    } finally {
      setBusyAlertKey(null);
    }
  };

  const handleRestoreAlert = async (alertKey) => {
    setBusyAlertKey(alertKey);
    try {
      await api.restoreInsightAlert(alertKey);
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Could not restore alert.');
    } finally {
      setBusyAlertKey(null);
    }
  };

  const handleSubAction = async (sub, status) => {
    setSavingSubKey(sub.merchant_key);
    try {
      await api.upsertSubscriptionOverride({
        merchant_key: sub.merchant_key,
        status,
        display_name: sub.display_name,
        cadence: sub.cadence,
        expected_amount: sub.current_amount,
      });
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Could not update subscription.');
    } finally {
      setSavingSubKey(null);
    }
  };

  if (isLoading && !data) {
    return (
      <div className="max-w-5xl mx-auto py-16 text-center space-y-4">
        <div className="w-10 h-10 border-2 border-blue-500 border-t-transparent rounded-full animate-spin mx-auto" />
        <p className="text-base text-slate-300">Loading your financial insights…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="max-w-2xl mx-auto my-10 rounded-3xl bg-slate-900 border border-rose-500/30 p-6 text-center space-y-4">
        <AlertTriangle className="w-8 h-8 text-rose-400 mx-auto" />
        <p className="text-base text-rose-200">{error}</p>
        <button
          type="button"
          onClick={loadInsights}
          className="min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-base font-semibold transition"
        >
          Try Again
        </button>
      </div>
    );
  }

  const summary = data?.monthly_summary || {};
  const comparison = data?.monthly_comparison || {};
  const categories = data?.category_changes || [];
  const trends = data?.spending_trends || {};
  const trendKey = `${monthsWindow}m`;
  const trendRows = trends[trendKey] || [];
  const trendCoverage = trends.coverage?.[trendKey] || null;
  const savOpp = data?.savings_opportunities || {};
  const savTarget = data?.savings_target || {};
  const alertsData = data?.alerts || { items: [], dismissed: [], active_count: 0 };
  const subsData = data?.subscriptions || { items: [], active_count: 0 };
  const emi = data?.emi_timeline || {};
  const fees = data?.bank_fees_breakdown || {};

  const hasAnyData = (summary.available_months || []).length > 0;

  if (!hasAnyData) {
    return (
      <div className="max-w-2xl mx-auto my-12 rounded-3xl bg-slate-900 border border-slate-800 p-8 text-center space-y-5">
        <div className="w-16 h-16 rounded-2xl bg-blue-600/15 border border-blue-500/30 flex items-center justify-center mx-auto text-blue-400">
          <Sparkles className="w-8 h-8" />
        </div>
        <h1 className="text-[26px] sm:text-[30px] font-bold text-white">Savings & Insights</h1>
        <p className="text-base text-slate-300 leading-relaxed">
          Import at least one UAE credit card statement to see your purchases after refunds, bank
          charges, instalments, alerts, and a personalised savings plan.
        </p>
        {onOpenImport && (
          <button
            type="button"
            onClick={onOpenImport}
            className="min-h-[48px] px-6 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-base font-semibold transition inline-flex items-center gap-2"
          >
            <UploadCloud className="w-5 h-5" />
            <span>Import Statement</span>
          </button>
        )}
      </div>
    );
  }

  const tabs = [
    { id: 'overview', label: 'Overview' },
    { id: 'save_money', label: 'Save Money' },
    {
      id: 'alerts',
      label: 'Alerts',
      badge: alertsData.active_count > 0 ? String(alertsData.active_count) : null,
    },
    { id: 'emis_fees', label: 'EMIs & Fees' },
  ];

  // Top category horizontal bars (group remaining under Other if > 6 categories)
  const activeCatRows = categories.filter((c) => Number(c.current_amount || 0) > 0);
  const topCatMax = Math.max(...activeCatRows.map((c) => Number(c.current_amount || 0)), 1);

  const chartData = trendRows.map((row) => ({
    label: row.label,
    Purchases: row.net_purchases,
    Instalments: row.emi_repayments,
    'Bank Charges': row.interest_and_fees,
    Combined: row.total_net_card_charges ?? row.total_outflow,
  }));

  const showPotentialSavingsValue =
    savOpp.has_defensible_potential_savings && Number(savOpp.estimated_monthly_recurring_savings_aed || 0) > 0;

  return (
    <div className="max-w-5xl mx-auto space-y-6 pb-8">
      {/* Single Clean Header + Consistent Month Filter */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <h1 className="text-[26px] sm:text-[30px] font-bold text-white tracking-tight leading-tight">
            Savings & Insights
          </h1>
          <p className="text-[15px] sm:text-base text-slate-300 mt-1">
            {summary.reporting_label || 'Latest Period'}
            {summary.reporting_date_range ? ` (${summary.reporting_date_range})` : ''} •{' '}
            {summary.cards_covered_count ?? 0} of {summary.total_cards_count ?? 0} cards with
            statements
          </p>
        </div>

        {/* Single Month Selector Shared Across Tabs */}
        <div className="flex items-center gap-2 self-start sm:self-auto shrink-0">
          <Calendar className="w-5 h-5 text-blue-400 shrink-0" />
          <select
            aria-label="Select reporting month"
            value={selectedMonth || summary.reporting_month || ''}
            onChange={(e) => setSelectedMonth(e.target.value)}
            className="min-h-[44px] px-4 py-2 rounded-xl bg-slate-900 border border-slate-700 text-sm sm:text-base font-semibold text-white focus:border-blue-500 outline-none"
          >
            {(summary.available_months || []).map((m) => (
              <option key={m.month} value={m.month}>
                {m.label} {m.is_complete ? '' : '(Partial)'}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Four Clean Tabs — Zero Horizontal Overflow Down to 320px */}
      <nav
        aria-label="Savings and Insights sections"
        className="grid grid-cols-2 sm:grid-cols-4 gap-2 p-1.5 rounded-2xl bg-slate-900 border border-slate-800"
      >
        {tabs.map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`min-h-[48px] px-3 py-2.5 rounded-xl text-sm sm:text-base font-semibold transition flex items-center justify-center gap-2 ${
                active
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-lg shadow-blue-600/25'
                  : 'text-slate-300 hover:text-white hover:bg-slate-800/80'
              }`}
            >
              <span>{tab.label}</span>
              {tab.badge && (
                <span
                  className={`text-xs px-2 py-0.5 rounded-full font-bold ${
                    active
                      ? 'bg-white/20 text-white'
                      : 'bg-amber-500/20 text-amber-300 border border-amber-500/35'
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
      {/* TAB 1: OVERVIEW                                                       */}
      {/* ===================================================================== */}
      {activeTab === 'overview' && (
        <div className="space-y-6">
          {/* Statement Coverage Warning & Like-for-Like Comparison */}
          {comparison.coverage_warning && (
            <div className="rounded-2xl bg-amber-500/10 border border-amber-500/35 p-4 sm:p-5 space-y-3">
              <div className="flex items-start gap-3">
                <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <div className="text-base font-bold text-amber-200">
                    Statement coverage differs between months
                  </div>
                  <p className="text-[15px] text-amber-100/90 leading-relaxed">
                    {comparison.coverage_warning}
                  </p>
                </div>
              </div>

              {comparison.like_for_like && (
                <div className="rounded-xl bg-slate-950/75 border border-slate-800 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="text-sm font-semibold text-blue-300">
                      Like-for-like comparison ({comparison.like_for_like.common_cards_count} card
                      {comparison.like_for_like.common_cards_count === 1 ? '' : 's'} in both months)
                    </div>
                    <div className="text-sm text-slate-300">
                      {comparison.previous_month?.label}:{' '}
                      <strong className="text-white">
                        {formatCurrency(comparison.like_for_like.previous_net_purchases_aed)}
                      </strong>{' '}
                      → {comparison.current_month?.label}:{' '}
                      <strong className="text-white">
                        {formatCurrency(comparison.like_for_like.current_net_purchases_aed)}
                      </strong>
                    </div>
                  </div>
                  <div
                    className={`text-base font-bold shrink-0 ${
                      comparison.like_for_like.delta_aed > 0 ? 'text-amber-300' : 'text-emerald-400'
                    }`}
                  >
                    {comparison.like_for_like.delta_aed > 0 ? '+' : ''}
                    {formatCurrency(comparison.like_for_like.delta_aed)}
                    {comparison.like_for_like.delta_pct !== null &&
                      ` (${comparison.like_for_like.delta_pct > 0 ? '+' : ''}${comparison.like_for_like.delta_pct}%)`}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Three Main Summary Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <button
              type="button"
              onClick={() =>
                setDrilldown({
                  title: `Purchases After Refunds — ${summary.reporting_label}`,
                  subtitle: summary.reporting_date_range,
                  transactions: (comparison.current_month?.transactions || []).filter(
                    (t) => t.bucket === 'purchase' || t.bucket === 'merchant_refund'
                  ),
                })
              }
              className="text-left rounded-3xl bg-slate-900 border border-slate-800 hover:border-blue-500/40 p-5 sm:p-6 space-y-2 transition"
            >
              <div className="text-sm sm:text-[15px] font-medium text-slate-400">
                Purchases After Refunds
              </div>
              <div className="text-[26px] sm:text-[32px] font-extrabold text-white tracking-tight leading-none">
                {formatCurrency(summary.net_purchases_aed)}
              </div>
              <div className="text-sm text-slate-400 pt-1">
                {summary.reporting_date_range || summary.reporting_label}
              </div>
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('emis_fees')}
              className="text-left rounded-3xl bg-slate-900 border border-slate-800 hover:border-amber-500/40 p-5 sm:p-6 space-y-2 transition"
            >
              <div className="text-sm sm:text-[15px] font-medium text-slate-400">
                Interest & Bank Fees
              </div>
              <div className="text-[26px] sm:text-[32px] font-extrabold text-amber-300 tracking-tight leading-none">
                {formatCurrency(summary.interest_and_fees_aed)}
              </div>
              <div className="text-sm text-slate-400 pt-1">
                {summary.reporting_label} • Tap for full breakdown
              </div>
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('save_money')}
              className="text-left rounded-3xl bg-slate-900 border border-emerald-500/30 hover:border-emerald-400/60 p-5 sm:p-6 space-y-2 transition"
            >
              <div className="text-sm sm:text-[15px] font-medium text-emerald-300">
                Savings Opportunities
              </div>
              {showPotentialSavingsValue ? (
                <>
                  <div className="text-[26px] sm:text-[32px] font-extrabold text-emerald-400 tracking-tight leading-none">
                    {formatCurrency(savOpp.estimated_monthly_recurring_savings_aed)}
                    <span className="text-base font-semibold text-slate-400">/mo</span>
                  </div>
                  <div className="text-sm text-slate-400 pt-1">
                    Avoidable charges & fee reductions only
                  </div>
                </>
              ) : (
                <>
                  <div className="text-xl sm:text-2xl font-bold text-white leading-snug pt-1">
                    Build your plan
                  </div>
                  <div className="text-sm text-slate-400">
                    Choose optional reductions in Save Money
                  </div>
                </>
              )}
            </button>
          </div>

          {/* Short Personalised Summary + Optional Spending This Month (MTD) */}
          <section className="rounded-2xl bg-blue-600/10 border border-blue-500/30 p-4 sm:p-5 space-y-2">
            <p className="text-[15px] sm:text-base text-white font-medium leading-relaxed">
              {comparison.personalised_summary || summary.personalised_summary}
            </p>
            {comparison.mtd_pace && (
              <p className="text-sm text-blue-200/90">
                <strong>Spending This Month ({comparison.mtd_pace.current_label}, {comparison.mtd_pace.window_label}):</strong>{' '}
                {formatCurrency(comparison.mtd_pace.current_net_purchases)} vs{' '}
                {formatCurrency(comparison.mtd_pace.previous_same_period_net_purchases)} in the same
                days of {comparison.mtd_pace.previous_label}.
              </p>
            )}
          </section>

          {/* Expandable Financial Breakdown */}
          <section className="rounded-3xl bg-slate-900 border border-slate-800 overflow-hidden">
            <button
              type="button"
              onClick={() => setShowBreakdown((v) => !v)}
              className="w-full p-5 sm:p-6 flex items-center justify-between gap-3 text-left hover:bg-slate-800/40 transition"
            >
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">
                  Financial Breakdown ({summary.reporting_label})
                </h2>
                <p className="text-sm text-slate-400 mt-0.5">
                  See purchases before refunds, refunds, interest, instalments, and card repayments separately.
                </p>
              </div>
              {showBreakdown ? (
                <ChevronUp className="w-5 h-5 text-slate-300 shrink-0" />
              ) : (
                <ChevronDown className="w-5 h-5 text-slate-300 shrink-0" />
              )}
            </button>

            {showBreakdown && (
              <div className="border-t border-slate-800 p-5 sm:p-6 space-y-4 bg-slate-950/50">
                <div className="divide-y divide-slate-800 text-[15px] sm:text-base">
                  <div className="py-2.5 flex justify-between gap-4">
                    <span className="text-slate-300">Purchases before refunds</span>
                    <span className="font-semibold text-white">
                      {formatCurrency(summary.gross_purchases_aed)}
                    </span>
                  </div>
                  <div className="py-2.5 flex justify-between gap-4">
                    <span className="text-slate-300">Refunds</span>
                    <span className="font-semibold text-emerald-400">
                      −{formatCurrency(summary.merchant_refunds_aed)}
                    </span>
                  </div>
                  <div className="py-2.5 flex justify-between gap-4">
                    <span className="font-semibold text-white">Net purchases (Purchases After Refunds)</span>
                    <span className="font-bold text-white">
                      {formatCurrency(summary.net_purchases_aed)}
                    </span>
                  </div>
                  <div className="py-2.5 flex justify-between gap-4">
                    <span className="text-slate-300">Interest and bank fees</span>
                    <span className="font-semibold text-amber-300">
                      {formatCurrency(summary.interest_and_fees_aed)}
                    </span>
                  </div>
                  <div className="py-2.5 flex justify-between gap-4">
                    <span className="text-slate-300">Instalment principal paid</span>
                    <span className="font-semibold text-purple-300">
                      {formatCurrency(summary.emi_repayments_aed)}
                    </span>
                  </div>
                  <div className="py-3 flex justify-between gap-4">
                    <span className="font-bold text-white">Total net card charges</span>
                    <span className="font-extrabold text-blue-400">
                      {formatCurrency(summary.total_net_card_charges_aed ?? summary.total_outflow_aed)}
                    </span>
                  </div>
                </div>

                {/* Card Repayments Strictly Separated */}
                <div className="rounded-2xl bg-slate-900 border border-slate-800 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-sm sm:text-base">
                  <div>
                    <div className="font-semibold text-white">Credit card repayments (shown separately)</div>
                    <div className="text-sm text-slate-400">
                      Bill payments do not reduce your purchases or count as spending.
                    </div>
                  </div>
                  <span className="font-bold text-emerald-400 whitespace-nowrap">
                    {formatCurrency(summary.card_repayments_excluded_aed)}
                  </span>
                </div>
              </div>
            )}
          </section>

          {/* Simple Horizontal Category Breakdown */}
          <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">Spending by Category</h2>
                <p className="text-sm text-slate-400 mt-0.5">
                  {summary.reporting_label} • Tap any category to view transactions.
                </p>
              </div>
            </div>

            {activeCatRows.length === 0 ? (
              <p className="text-base text-slate-400 py-4">
                No purchases recorded in {summary.reporting_label}.
              </p>
            ) : (
              <div className="space-y-3">
                {activeCatRows.map((cat) => {
                  const widthPct = Math.max(4, Math.round((Number(cat.current_amount) / topCatMax) * 100));
                  return (
                    <button
                      key={cat.category_name}
                      type="button"
                      onClick={() =>
                        setDrilldown({
                          title: `${cat.category_name} — ${summary.reporting_label}`,
                          subtitle: `${cat.transaction_count} transaction(s) • Total ${formatCurrency(cat.current_amount)}`,
                          transactions: cat.transactions || [],
                        })
                      }
                      className="w-full text-left rounded-2xl bg-slate-950/60 hover:bg-slate-800/60 border border-slate-800/80 p-3.5 sm:p-4 space-y-2 transition"
                    >
                      <div className="flex items-center justify-between gap-3 text-[15px] sm:text-base">
                        <span className="font-semibold text-white truncate">{cat.category_name}</span>
                        <span className="font-bold text-white whitespace-nowrap shrink-0">
                          {formatCurrency(cat.current_amount)}
                        </span>
                      </div>
                      <div className="w-full h-2.5 rounded-full bg-slate-800 overflow-hidden">
                        <div
                          className="h-full rounded-full transition-all"
                          style={{
                            width: `${widthPct}%`,
                            backgroundColor: cat.color || '#3b82f6',
                          }}
                        />
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          {/* Single Spending Trend Chart with Toggles & Single Historical Range Selector */}
          <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">Spending Over Time</h2>
                {trendCoverage && (
                  <p className="text-sm text-slate-400 mt-0.5">{trendCoverage.coverage_label}</p>
                )}
              </div>

              {/* Single Historical Range Selector */}
              <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-1 self-start">
                {[3, 6, 12].map((w) => (
                  <button
                    key={w}
                    type="button"
                    onClick={() => setMonthsWindow(w)}
                    className={`px-3 py-1.5 rounded-lg text-sm font-semibold transition ${
                      monthsWindow === w
                        ? 'bg-blue-600 text-white'
                        : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    {w} Months
                  </button>
                ))}
              </div>
            </div>

            {/* Series Toggles */}
            <div className="flex flex-wrap gap-2">
              {[
                { id: 'purchases', label: 'Purchases', color: '#3b82f6' },
                { id: 'instalments', label: 'Instalments', color: '#a855f7' },
                { id: 'bank_charges', label: 'Bank Charges', color: '#f59e0b' },
                { id: 'combined', label: 'Combined', color: '#10b981' },
              ].map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setTrendSeries(s.id)}
                  className={`min-h-[38px] px-3.5 py-1.5 rounded-xl text-sm font-semibold border transition ${
                    trendSeries === s.id
                      ? 'bg-slate-800 border-blue-500 text-white'
                      : 'bg-slate-950 border-slate-800 text-slate-300 hover:text-white'
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>

            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis dataKey="label" stroke="#94a3b8" fontSize={13} tickLine={false} />
                  <YAxis
                    stroke="#94a3b8"
                    fontSize={12}
                    tickLine={false}
                    axisLine={false}
                    tickFormatter={(v) => (v >= 1000 ? `${(v / 1000).toFixed(0)}k` : v)}
                  />
                  <Tooltip content={<SimpleChartTooltip />} />
                  {trendSeries === 'purchases' && (
                    <Bar dataKey="Purchases" fill="#3b82f6" radius={[8, 8, 0, 0]} maxBarSize={56} />
                  )}
                  {trendSeries === 'instalments' && (
                    <Bar dataKey="Instalments" fill="#a855f7" radius={[8, 8, 0, 0]} maxBarSize={56} />
                  )}
                  {trendSeries === 'bank_charges' && (
                    <Bar dataKey="Bank Charges" fill="#f59e0b" radius={[8, 8, 0, 0]} maxBarSize={56} />
                  )}
                  {trendSeries === 'combined' && (
                    <Bar dataKey="Combined" fill="#10b981" radius={[8, 8, 0, 0]} maxBarSize={56} />
                  )}
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800">
              <button
                type="button"
                onClick={() => setShowHowCalculateOverview((v) => !v)}
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-blue-400 hover:text-blue-300"
              >
                <Info className="w-4 h-4" />
                <span>How We Calculate</span>
              </button>

              {onOpenAnalytics && (
                <button
                  type="button"
                  onClick={onOpenAnalytics}
                  className="inline-flex items-center gap-1.5 text-sm sm:text-base font-semibold text-blue-400 hover:text-blue-300"
                >
                  <span>Open Analytics & Trends</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
              )}
            </div>

            {showHowCalculateOverview && (
              <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 space-y-1.5 text-sm text-slate-300">
                {(data?.accounting_metadata?.assumptions || []).map((a, i) => (
                  <div key={i}>• {a}</div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 2: SAVE MONEY                                                     */}
      {/* ===================================================================== */}
      {activeTab === 'save_money' && (
        <div className="space-y-6">
          {/* Interactive Savings Simulator & Plan */}
          <section className="rounded-3xl bg-gradient-to-br from-slate-900 via-slate-900 to-emerald-950/30 border border-emerald-500/35 p-5 sm:p-6 space-y-5 shadow-xl">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white flex items-center gap-2">
                  <PiggyBank className="w-5 h-5 text-emerald-400" />
                  <span>My Savings Plan</span>
                </h2>
                <p className="text-sm sm:text-[15px] text-slate-300 mt-0.5">
                  Choose realistic reductions below. Planned savings are tracked separately from
                  actual measured spending reductions.
                </p>
              </div>
              <button
                type="button"
                disabled={isSavingPlan}
                onClick={handleSaveSavingsPlan}
                className="min-h-[44px] px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white text-sm sm:text-base font-bold transition self-start sm:self-auto shrink-0"
              >
                {isSavingPlan ? 'Saving…' : 'Save Plan'}
              </button>
            </div>

            {/* Target Input + Live Metrics */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 space-y-1">
                <label htmlFor="monthly-target-input" className="block text-xs sm:text-sm text-slate-400">
                  Monthly target (AED)
                </label>
                <input
                  id="monthly-target-input"
                  type="number"
                  min="0"
                  step="50"
                  value={planTargetInput}
                  onChange={(e) => setPlanTargetInput(e.target.value)}
                  className="w-full bg-transparent text-xl sm:text-2xl font-extrabold text-white focus:outline-none border-b border-slate-700 focus:border-emerald-500 pb-0.5"
                />
              </div>

              <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 space-y-1">
                <div className="text-xs sm:text-sm text-slate-400">Planned monthly savings</div>
                <div className="text-xl sm:text-2xl font-extrabold text-emerald-400">
                  {formatCurrency(simStats.plannedMonthly)}
                </div>
              </div>

              <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 space-y-1">
                <div className="text-xs sm:text-sm text-slate-400">Remaining target</div>
                <div className="text-xl sm:text-2xl font-extrabold text-white">
                  {formatCurrency(simStats.remaining)}
                </div>
              </div>

              <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 space-y-1">
                <div className="text-xs sm:text-sm text-slate-400">Estimated annual benefit</div>
                <div className="text-xl sm:text-2xl font-extrabold text-blue-300">
                  {formatCurrency(simStats.annualBenefit)}
                </div>
              </div>
            </div>

            {/* Progress Bar */}
            <div className="space-y-1.5">
              <div className="flex justify-between text-sm">
                <span className="text-slate-300 font-medium">Plan progress toward monthly target</span>
                <span className="font-bold text-emerald-400">{simStats.progressPct}%</span>
              </div>
              <div className="w-full h-3 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-emerald-500 transition-all"
                  style={{ width: `${simStats.progressPct}%` }}
                />
              </div>
            </div>

            {/* Clear Three-Way Distinction: Potential vs Planned vs Measured */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-sm">
              <div className="rounded-xl bg-slate-950/60 border border-slate-800 px-3.5 py-2.5">
                <span className="text-slate-400">Potential avoidable charges: </span>
                <strong className="text-white">
                  {formatCurrency(savOpp.estimated_monthly_recurring_savings_aed)}/mo
                </strong>
              </div>
              <div className="rounded-xl bg-slate-950/60 border border-slate-800 px-3.5 py-2.5">
                <span className="text-slate-400">Your planned reductions: </span>
                <strong className="text-emerald-300">{formatCurrency(simStats.plannedMonthly)}/mo</strong>
              </div>
              <div className="rounded-xl bg-slate-950/60 border border-slate-800 px-3.5 py-2.5">
                <span className="text-slate-400">Measured reductions: </span>
                <strong className="text-blue-300">
                  {savTarget.months_tracked > 0
                    ? `${formatCurrency(savTarget.cumulative_saved_aed)} (${savTarget.months_tracked} mo)`
                    : 'Tracks on future imports'}
                </strong>
              </div>
            </div>

            {/* Selected Plan Items */}
            {planItems.length > 0 && (
              <div className="space-y-2 pt-1">
                <div className="text-sm font-semibold text-slate-300">
                  Selected in your plan ({planItems.length})
                </div>
                <div className="flex flex-wrap gap-2">
                  {planItems.map((it) => (
                    <span
                      key={it.id}
                      className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-slate-950 border border-emerald-500/35 text-sm text-white"
                    >
                      <span>
                        {it.label}: <strong className="text-emerald-400">{formatCurrency(it.planned_monthly_aed)}</strong>
                        {it.is_one_time ? ' (one-time)' : '/mo'}
                      </span>
                      <button
                        type="button"
                        aria-label={`Remove ${it.label} from plan`}
                        onClick={() => removePlanItem(it.id)}
                        className="text-slate-400 hover:text-rose-400"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </span>
                  ))}
                </div>
              </div>
            )}

            {planSavedToast && (
              <div className="rounded-xl bg-emerald-500/15 border border-emerald-500/35 px-4 py-3 text-sm text-emerald-200 flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
                <span>{planSavedToast}</span>
              </div>
            )}
          </section>

          {/* A. Potentially Avoidable Bank Charges & Optional Reviews */}
          {(savOpp.recommendations || []).length > 0 && (
            <section className="space-y-3">
              <h2 className="text-lg sm:text-xl font-bold text-white">
                Avoidable Bank Charges & Reviews
              </h2>
              <div className="space-y-3">
                {savOpp.recommendations.map((rec) => {
                  const isOneTime = rec.kind === 'one_time_recoverable';
                  const amt = isOneTime
                    ? rec.one_time_savings_aed
                    : rec.estimated_monthly_savings_aed;
                  const added = isInPlan(rec.id);
                  const openCalc = !!expandedCalcIds[rec.id];
                  return (
                    <div
                      key={rec.id}
                      className="rounded-3xl bg-slate-900 border border-slate-800 p-5 space-y-3"
                    >
                      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                        <div className="space-y-1">
                          <span className="text-xs font-semibold uppercase tracking-wide text-blue-400">
                            {rec.category}
                          </span>
                          <h3 className="text-lg font-bold text-white">{rec.title}</h3>
                          <p className="text-[15px] text-slate-300 leading-relaxed">
                            {rec.explanation}
                          </p>
                          <p className="text-sm text-slate-400">
                            <strong className="text-slate-200">Next step:</strong>{' '}
                            {rec.suggested_action}
                          </p>
                        </div>

                        <div className="sm:text-right shrink-0">
                          <div className="text-xs text-slate-400">
                            {isOneTime ? 'One-time recovery' : 'Potential monthly'}
                          </div>
                          <div className="text-2xl font-extrabold text-emerald-400">
                            {formatCurrency(amt)}
                            {!isOneTime && <span className="text-sm text-slate-400">/mo</span>}
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2.5 pt-2 border-t border-slate-800/80">
                        <button
                          type="button"
                          onClick={() =>
                            added
                              ? removePlanItem(rec.id)
                              : upsertPlanItem({
                                  id: rec.id,
                                  kind: 'avoidable_charge',
                                  label: rec.title,
                                  base_amount_aed: rec.past_charges_aed || amt,
                                  planned_monthly_aed: amt,
                                  is_one_time: isOneTime,
                                })
                          }
                          className={`min-h-[40px] px-4 py-2 rounded-xl text-sm font-semibold transition inline-flex items-center gap-1.5 ${
                            added
                              ? 'bg-emerald-600/20 border border-emerald-500/40 text-emerald-300'
                              : 'bg-blue-600 hover:bg-blue-500 text-white'
                          }`}
                        >
                          {added ? <Check className="w-4 h-4" /> : <Plus className="w-4 h-4" />}
                          <span>{added ? 'Added to Savings Plan' : 'Add to Savings Plan'}</span>
                        </button>

                        <button
                          type="button"
                          onClick={() =>
                            setDrilldown({
                              title: rec.title,
                              subtitle: rec.category,
                              transactions: rec.transactions || [],
                            })
                          }
                          className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-white transition"
                        >
                          View Transactions
                        </button>

                        <button
                          type="button"
                          onClick={() => toggleCalc(rec.id)}
                          className="min-h-[40px] px-3 py-2 rounded-xl text-sm font-semibold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
                        >
                          <span>How We Calculate</span>
                          {openCalc ? (
                            <ChevronUp className="w-4 h-4" />
                          ) : (
                            <ChevronDown className="w-4 h-4" />
                          )}
                        </button>
                      </div>

                      {openCalc && (
                        <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 space-y-2 text-sm text-slate-300">
                          <div className="font-semibold text-white">{rec.calculation}</div>
                          {(rec.assumptions || []).map((a, idx) => (
                            <div key={idx} className="text-slate-400">
                              • {a}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* B. Adjustable Discretionary Spending */}
          {(savOpp.discretionary_spending || []).length > 0 && (
            <section className="space-y-3">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">
                  Adjust Everyday Discretionary Spending
                </h2>
                <p className="text-sm text-slate-400 mt-0.5">
                  Essential bills, utilities, school fees, medical expenses, and items marked
                  one-time are excluded automatically.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {savOpp.discretionary_spending.map((card) => {
                  const isExcluded = excludedCategories.includes(card.category_name);
                  const chosenPct = discPctById[card.id] ?? card.default_reduction_pct ?? 15;
                  const savingAmt =
                    Math.round(((card.current_month_spend_aed * chosenPct) / 100) * 100) / 100;
                  const added = isInPlan(card.id);
                  const openCalc = !!expandedCalcIds[card.id];

                  return (
                    <div
                      key={card.id}
                      className={`rounded-3xl border p-5 space-y-4 transition ${
                        isExcluded
                          ? 'bg-slate-900/50 border-slate-800 opacity-65'
                          : 'bg-slate-900 border-slate-800'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <h3 className="text-lg font-bold text-white">{card.title}</h3>
                          <p className="text-[15px] text-slate-300 mt-0.5">{card.explanation}</p>
                        </div>
                        <button
                          type="button"
                          onClick={() => toggleExcludeCategory(card.category_name)}
                          className="text-xs font-semibold text-slate-400 hover:text-white underline underline-offset-2 shrink-0"
                        >
                          {isExcluded ? 'Include' : 'Exclude'}
                        </button>
                      </div>

                      {!isExcluded && (
                        <>
                          {/* Percentage Selector: 5%, 10%, 15%, 20% or custom */}
                          <div className="space-y-2">
                            <div className="flex flex-wrap items-center gap-2">
                              {[5, 10, 15, 20].map((pct) => (
                                <button
                                  key={pct}
                                  type="button"
                                  onClick={() => {
                                    setDiscPctById((prev) => ({ ...prev, [card.id]: pct }));
                                    if (added) {
                                      upsertPlanItem({
                                        id: card.id,
                                        kind: 'discretionary_reduction',
                                        label: `${card.title} (${pct}%)`,
                                        category_name: card.category_name,
                                        reduction_pct: pct,
                                        base_amount_aed: card.current_month_spend_aed,
                                        planned_monthly_aed:
                                          Math.round(
                                            ((card.current_month_spend_aed * pct) / 100) * 100
                                          ) / 100,
                                        is_one_time: false,
                                      });
                                    }
                                  }}
                                  className={`min-h-[38px] px-3 py-1.5 rounded-xl text-sm font-semibold border transition ${
                                    chosenPct === pct
                                      ? 'bg-blue-600 border-blue-500 text-white'
                                      : 'bg-slate-950 border-slate-700 text-slate-300 hover:text-white'
                                  }`}
                                >
                                  {pct}%
                                </button>
                              ))}
                              <div className="inline-flex items-center gap-1 rounded-xl bg-slate-950 border border-slate-700 px-2.5 min-h-[38px]">
                                <input
                                  aria-label={`Custom reduction percent for ${card.category_name}`}
                                  type="number"
                                  min="1"
                                  max="100"
                                  placeholder="Custom"
                                  value={customPctById[card.id] ?? ''}
                                  onChange={(e) => {
                                    const raw = e.target.value;
                                    setCustomPctById((prev) => ({ ...prev, [card.id]: raw }));
                                    const num = Math.max(0, Math.min(100, parseFloat(raw) || 0));
                                    if (num > 0) {
                                      setDiscPctById((prev) => ({ ...prev, [card.id]: num }));
                                    }
                                  }}
                                  className="w-16 bg-transparent text-sm text-white placeholder-slate-500 focus:outline-none"
                                />
                                <span className="text-xs text-slate-400">%</span>
                              </div>
                            </div>

                            <div className="text-base font-bold text-emerald-400">
                              {chosenPct}% reduction = {formatCurrency(savingAmt)} potential saving
                            </div>
                          </div>

                          <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-800/80">
                            <button
                              type="button"
                              onClick={() =>
                                added
                                  ? removePlanItem(card.id)
                                  : upsertPlanItem({
                                      id: card.id,
                                      kind: 'discretionary_reduction',
                                      label: `${card.title} (${chosenPct}%)`,
                                      category_name: card.category_name,
                                      reduction_pct: chosenPct,
                                      base_amount_aed: card.current_month_spend_aed,
                                      planned_monthly_aed: savingAmt,
                                      is_one_time: false,
                                    })
                              }
                              className={`min-h-[40px] px-4 py-2 rounded-xl text-sm font-semibold transition inline-flex items-center gap-1.5 ${
                                added
                                  ? 'bg-emerald-600/20 border border-emerald-500/40 text-emerald-300'
                                  : 'bg-blue-600 hover:bg-blue-500 text-white'
                              }`}
                            >
                              {added ? <Check className="w-4 h-4" /> : <Plus className="w-4 h-4" />}
                              <span>{added ? 'In Savings Plan' : 'Add to Savings Plan'}</span>
                            </button>

                            <button
                              type="button"
                              onClick={() =>
                                setDrilldown({
                                  title: `${card.category_name} — ${card.current_month_label}`,
                                  subtitle: 'Regular purchases included in discretionary spending',
                                  transactions: card.transactions || [],
                                })
                              }
                              className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-white transition"
                            >
                              View Transactions
                            </button>

                            <button
                              type="button"
                              onClick={() => toggleCalc(card.id)}
                              className="min-h-[40px] px-2 py-2 text-sm font-semibold text-blue-400 hover:text-blue-300"
                            >
                              How We Calculate
                            </button>
                          </div>

                          {openCalc && (
                            <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-3.5 space-y-1.5 text-sm text-slate-300">
                              <div className="font-semibold text-white">
                                {chosenPct}% × {formatCurrency(card.current_month_spend_aed)} ={' '}
                                {formatCurrency(savingAmt)}/month
                              </div>
                              {(card.assumptions || []).map((a, idx) => (
                                <div key={idx} className="text-slate-400">
                                  • {a}
                                </div>
                              ))}
                            </div>
                          )}
                        </>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* C. Over Budget Alerts (Strictly NOT auto-counted as savings!) */}
          {(savOpp.budget_overruns || []).length > 0 && (
            <section className="space-y-3">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">Over Budget</h2>
                <p className="text-sm text-slate-400 mt-0.5">
                  Categories that went over your monthly budget. Overruns are shown as alerts —
                  never automatically counted as recurring savings.
                </p>
              </div>

              <div className="space-y-3">
                {savOpp.budget_overruns.map((b) => (
                  <div
                    key={b.id}
                    className="rounded-3xl bg-slate-900 border border-amber-500/30 p-5 space-y-4"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
                      <div>
                        <h3 className="text-lg font-bold text-white">{b.category_name}</h3>
                        <p className="text-[15px] text-slate-300 mt-0.5">{b.explanation}</p>
                      </div>
                      <span className="px-3 py-1 rounded-full bg-amber-500/15 border border-amber-500/35 text-amber-300 text-sm font-bold self-start shrink-0">
                        Over by {formatCurrency(b.over_budget_aed)}
                      </span>
                    </div>

                    <div className="grid grid-cols-3 gap-3 text-sm sm:text-base">
                      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3">
                        <div className="text-xs text-slate-400">Actual spending</div>
                        <div className="font-bold text-white mt-0.5">
                          {formatCurrency(b.actual_spend_aed)}
                        </div>
                      </div>
                      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3">
                        <div className="text-xs text-slate-400">Monthly budget</div>
                        <div className="font-bold text-white mt-0.5">
                          {formatCurrency(b.budget_aed)}
                        </div>
                      </div>
                      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3">
                        <div className="text-xs text-slate-400">Amount over budget</div>
                        <div className="font-bold text-amber-300 mt-0.5">
                          {formatCurrency(b.over_budget_aed)}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap gap-2.5 pt-1">
                      <button
                        type="button"
                        onClick={() =>
                          setDrilldown({
                            title: `Mark One-Time Expenses in ${b.category_name}`,
                            subtitle: 'Select a classification on any irregular payment below to exclude it from recurring forecasts.',
                            transactions: b.transactions || [],
                          })
                        }
                        className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-white transition"
                      >
                        Mark as One-Time Expense
                      </button>
                      {onOpenBudgets && (
                        <button
                          type="button"
                          onClick={onOpenBudgets}
                          className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-950 border border-slate-700 hover:border-slate-500 text-sm font-semibold text-slate-200 transition"
                        >
                          Adjust Budget
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          setDrilldown({
                            title: `${b.category_name} — ${b.month_label}`,
                            subtitle: `Actual ${formatCurrency(b.actual_spend_aed)} vs Budget ${formatCurrency(b.budget_aed)}`,
                            transactions: b.transactions || [],
                          })
                        }
                        className="min-h-[40px] px-4 py-2 rounded-xl text-sm font-semibold text-blue-400 hover:text-blue-300"
                      >
                        View Transactions
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* D. One-Time & Irregular Expenses Classification */}
          {(savOpp.one_time_expenses || []).length > 0 && (
            <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">
                  One-Time & Irregular Expenses
                </h2>
                <p className="text-sm text-slate-400 mt-0.5">
                  Large or irregular payments stay in your historical spending, and can be excluded
                  from recurring spending forecasts.
                </p>
              </div>

              <div className="divide-y divide-slate-800 rounded-2xl border border-slate-800 bg-slate-950/60 overflow-hidden">
                {savOpp.one_time_expenses.slice(0, 10).map((item) => (
                  <div
                    key={item.tx_id}
                    className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                  >
                    <div className="space-y-0.5 min-w-0">
                      <div className="text-base font-semibold text-white break-words">
                        {item.description}
                      </div>
                      <div className="text-sm text-slate-400">
                        {formatShortDate(item.date)} • {item.category_name} •{' '}
                        <strong className="text-white">{formatCurrency(item.amount_aed)}</strong>
                      </div>
                      {!item.user_classification && item.suggested_classification_label && (
                        <div className="text-xs text-blue-300">
                          Suggested: {item.suggested_classification_label} (not applied until you confirm)
                        </div>
                      )}
                    </div>

                    <select
                      aria-label={`Classify ${item.description}`}
                      disabled={classifyingTxId === item.tx_id}
                      value={item.user_classification || 'regular'}
                      onChange={(e) => handleClassifyTx(item.tx_id, e.target.value)}
                      className="min-h-[42px] px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-sm font-semibold text-white focus:border-blue-500 outline-none shrink-0"
                    >
                      {CLASSIFICATION_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 3: ALERTS                                                         */}
      {/* ===================================================================== */}
      {activeTab === 'alerts' && (
        <div className="space-y-6">
          <section className="space-y-3">
            <div>
              <h2 className="text-lg sm:text-xl font-bold text-white">
                Active Alerts ({alertsData.active_count || 0})
              </h2>
              <p className="text-sm text-slate-400 mt-0.5">
                Possible duplicates, higher-than-usual spending, price increases, unexpected bank
                charges, and missing statements.
              </p>
            </div>

            {(alertsData.items || []).length === 0 ? (
              <div className="rounded-3xl bg-slate-900 border border-slate-800 p-8 text-center space-y-2">
                <CheckCircle2 className="w-10 h-10 text-emerald-400 mx-auto" />
                <h3 className="text-lg font-bold text-white">No active alerts</h3>
                <p className="text-[15px] text-slate-400">
                  Everything looks consistent across your recent statements.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {alertsData.items.map((alert) => {
                  const busy = busyAlertKey === alert.alert_key;
                  return (
                    <div
                      key={alert.alert_key}
                      className="rounded-3xl bg-slate-900 border border-slate-800 p-5 space-y-3"
                    >
                      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
                        <div className="space-y-1">
                          <h3 className="text-lg font-bold text-white">{alert.title}</h3>
                          <p className="text-[15px] text-slate-300 leading-relaxed">
                            {alert.summary}
                          </p>
                        </div>
                        {alert.amount_aed > 0 && (
                          <div className="text-xl font-extrabold text-amber-300 whitespace-nowrap shrink-0">
                            {formatCurrency(alert.amount_aed)}
                          </div>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-2.5 pt-2 border-t border-slate-800/80">
                        {alert.alert_type === 'duplicate' && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              handleDismissAlert(alert.alert_key, 'duplicate', 'both_correct')
                            }
                            className="min-h-[40px] px-4 py-2 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/35 text-sm font-semibold text-emerald-300 transition"
                          >
                            Both Are Correct
                          </button>
                        )}

                        {alert.alert_type === 'unusual' && (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                handleDismissAlert(alert.alert_key, 'unusual', 'expected')
                              }
                              className="min-h-[40px] px-4 py-2 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/35 text-sm font-semibold text-emerald-300 transition"
                            >
                              Expected Expense
                            </button>
                            {alert.tx_id && (
                              <button
                                type="button"
                                disabled={classifyingTxId === alert.tx_id}
                                onClick={() => handleClassifyTx(alert.tx_id, 'one_time')}
                                className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-white transition"
                              >
                                Mark as One-Time
                              </button>
                            )}
                          </>
                        )}

                        {(alert.transactions || []).length > 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              setDrilldown({
                                title: alert.title,
                                subtitle: alert.summary,
                                transactions: alert.transactions,
                              })
                            }
                            className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-white transition"
                          >
                            Review Transactions
                          </button>
                        )}

                        {alert.alert_type === 'missing_statement' && onOpenImport && (
                          <button
                            type="button"
                            onClick={onOpenImport}
                            className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-sm font-semibold text-white transition"
                          >
                            Import Statement
                          </button>
                        )}

                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            handleDismissAlert(
                              alert.alert_key,
                              alert.alert_type === 'subscription_increase'
                                ? 'general'
                                : alert.alert_type,
                              'dismissed'
                            )
                          }
                          className="min-h-[40px] px-3.5 py-2 rounded-xl text-sm font-semibold text-slate-400 hover:text-white transition"
                        >
                          Dismiss
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Dismissed Alerts Recovery */}
            {(alertsData.dismissed || []).length > 0 && (
              <div className="pt-1">
                <button
                  type="button"
                  onClick={() => setShowDismissedAlerts((v) => !v)}
                  className="text-sm font-semibold text-slate-400 hover:text-white inline-flex items-center gap-1.5"
                >
                  <span>Dismissed alerts ({alertsData.dismissed.length})</span>
                  {showDismissedAlerts ? (
                    <ChevronUp className="w-4 h-4" />
                  ) : (
                    <ChevronDown className="w-4 h-4" />
                  )}
                </button>
                {showDismissedAlerts && (
                  <div className="mt-3 space-y-2">
                    {alertsData.dismissed.map((da) => (
                      <div
                        key={da.alert_key}
                        className="rounded-2xl bg-slate-900/60 border border-slate-800 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-sm"
                      >
                        <div>
                          <div className="font-semibold text-slate-200">{da.title}</div>
                          <div className="text-slate-400">Marked as: {da.resolution.replace('_', ' ')}</div>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleRestoreAlert(da.alert_key)}
                          className="inline-flex items-center gap-1.5 text-blue-400 hover:text-blue-300 font-semibold self-start sm:self-auto"
                        >
                          <RotateCcw className="w-4 h-4" />
                          <span>Restore</span>
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Recurring Subscriptions Section */}
          <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">Recurring Subscriptions</h2>
                <p className="text-sm text-slate-400 mt-0.5">
                  {alertsData.subscription_detection_note}
                </p>
              </div>
              <div className="text-base font-bold text-white shrink-0">
                {formatCurrency(subsData.total_monthly_equivalent_aed)}/mo
              </div>
            </div>

            {(subsData.items || []).filter((s) => s.status !== 'dismissed').length === 0 ? (
              <p className="text-[15px] text-slate-400 py-3">
                No active recurring subscriptions detected yet.
              </p>
            ) : (
              <div className="divide-y divide-slate-800 rounded-2xl border border-slate-800 bg-slate-950/60 overflow-hidden">
                {subsData.items
                  .filter((s) => s.status !== 'dismissed')
                  .map((sub) => (
                    <div
                      key={sub.merchant_key}
                      className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                    >
                      <div className="space-y-0.5 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-base font-bold text-white">{sub.display_name}</span>
                          <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-200 text-xs font-semibold capitalize">
                            {sub.cadence}
                          </span>
                          {sub.status === 'confirmed' && (
                            <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 text-xs font-semibold">
                              Confirmed
                            </span>
                          )}
                        </div>
                        <div className="text-sm text-slate-400">
                          {sub.reliability_note || sub.confidence_reason} • Next expected:{' '}
                          {formatShortDate(sub.next_expected_date)}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        <span className="text-base font-bold text-white mr-2">
                          {formatCurrency(sub.current_amount)}
                        </span>
                        {sub.status !== 'confirmed' && (
                          <button
                            type="button"
                            disabled={savingSubKey === sub.merchant_key}
                            onClick={() => handleSubAction(sub, 'confirmed')}
                            className="min-h-[38px] px-3 py-1.5 rounded-xl bg-emerald-600/20 border border-emerald-500/35 text-xs sm:text-sm font-semibold text-emerald-300"
                          >
                            Confirm
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={savingSubKey === sub.merchant_key}
                          onClick={() => handleSubAction(sub, 'dismissed')}
                          className="min-h-[38px] px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs sm:text-sm font-semibold text-slate-300"
                        >
                          Not a Subscription
                        </button>
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 4: EMIS & FEES                                                    */}
      {/* ===================================================================== */}
      {activeTab === 'emis_fees' && (
        <div className="space-y-6">
          {/* EMI Commitment Summary Cards */}
          <section className="space-y-4">
            <div>
              <h2 className="text-lg sm:text-xl font-bold text-white">
                Instalment Plans & Future Commitments
              </h2>
              <p className="text-sm text-slate-400 mt-0.5">
                {emi.framing_note ||
                  'Completed instalments reduce your future monthly commitments and are kept separate from savings.'}
              </p>
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <div className="rounded-3xl bg-slate-900 border border-slate-800 p-5 space-y-1">
                <div className="text-xs sm:text-sm text-slate-400">Current monthly EMI</div>
                <div className="text-2xl sm:text-[28px] font-extrabold text-purple-300">
                  {formatCurrency(emi.current_scheduled_monthly_emi_aed ?? emi.total_monthly_emi_aed)}
                </div>
              </div>

              <div className="rounded-3xl bg-slate-900 border border-slate-800 p-5 space-y-1">
                <div className="text-xs sm:text-sm text-slate-400">Remaining obligations</div>
                <div className="text-2xl sm:text-[28px] font-extrabold text-white">
                  {formatCurrency(emi.total_remaining_principal_aed)}
                </div>
              </div>

              <div className="rounded-3xl bg-slate-900 border border-slate-800 p-5 space-y-1">
                <div className="text-xs sm:text-sm text-slate-400">Active plans</div>
                <div className="text-2xl sm:text-[28px] font-extrabold text-white">
                  {emi.active_plans_count ?? 0}
                </div>
              </div>

              <div className="rounded-3xl bg-slate-900 border border-slate-800 p-5 space-y-1">
                <div className="text-xs sm:text-sm text-slate-400">Expected final payment</div>
                <div className="text-xl sm:text-2xl font-extrabold text-emerald-400 pt-1">
                  {emi.debt_free_label || 'None active'}
                </div>
              </div>
            </div>

            {/* Differentiate Recorded Monthly Principal vs Next Month Scheduled EMI */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm sm:text-base">
              <div className="rounded-2xl bg-slate-900 border border-slate-800 px-4 py-3 flex justify-between gap-3">
                <span className="text-slate-300">
                  Instalment principal paid ({emi.selected_month_label || summary.reporting_label})
                </span>
                <strong className="text-white">
                  {formatCurrency(emi.emi_principal_recorded_in_month_aed ?? summary.emi_repayments_aed)}
                </strong>
              </div>
              <div className="rounded-2xl bg-slate-900 border border-slate-800 px-4 py-3 flex justify-between gap-3">
                <span className="text-slate-300">Next month’s scheduled EMI</span>
                <strong className="text-purple-300">
                  {formatCurrency(emi.next_month_scheduled_emi_aed)}
                </strong>
              </div>
            </div>

            {emi.reconciliation_note && (
              <div className="rounded-2xl bg-blue-500/10 border border-blue-500/30 p-4 text-sm sm:text-[15px] text-blue-100 flex items-start gap-2.5">
                <Info className="w-5 h-5 text-blue-400 shrink-0 mt-0.5" />
                <span>{emi.reconciliation_note}</span>
              </div>
            )}

            {/* Payment Reduction Timeline */}
            {(emi.monthly_schedule || []).length > 0 && (
              <div className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
                <div>
                  <h3 className="text-lg font-bold text-white">Payment Reduction Timeline</h3>
                  <p className="text-sm text-slate-400 mt-0.5">
                    Shows when each instalment plan finishes and your monthly commitments step down.
                  </p>
                </div>
                <div className="divide-y divide-slate-800 rounded-2xl border border-slate-800 bg-slate-950/60 overflow-hidden">
                  {emi.monthly_schedule.slice(0, 12).map((row) => (
                    <div
                      key={row.month}
                      className="px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-sm sm:text-base"
                    >
                      <div>
                        <span className="font-bold text-white">{row.label}</span>
                        {(row.completing_plans || []).length > 0 && (
                          <div className="text-xs sm:text-sm text-emerald-400 mt-0.5">
                            Finishes:{' '}
                            {row.completing_plans
                              .map((p) => `${p.plan_title} (−${formatCurrency(p.monthly_freed_aed)}/mo after this month)`)
                              .join(', ')}
                          </div>
                        )}
                      </div>
                      <span className="font-bold text-purple-300 whitespace-nowrap">
                        {formatCurrency(row.total_emi_aed)}/mo
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Active Plans List */}
            {(emi.plans || []).length > 0 && (
              <div className="space-y-3">
                {emi.plans.map((p) => (
                  <div
                    key={p.plan_key}
                    className="rounded-3xl bg-slate-900 border border-slate-800 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="text-base font-bold text-white break-words">{p.title}</div>
                      <div className="text-sm text-slate-400">
                        {p.card_name} •{' '}
                        {p.current_installment && p.total_installments
                          ? `Instalment ${p.current_installment} of ${p.total_installments} (${p.remaining_installments} left)`
                          : p.estimated_completion_label}{' '}
                        • Ends {p.estimated_completion_label}
                      </div>
                    </div>
                    <div className="flex items-center gap-4 shrink-0">
                      <div className="text-left sm:text-right">
                        <div className="text-base font-bold text-white">
                          {formatCurrency(p.monthly_amount)}/mo
                        </div>
                        {p.remaining_principal_aed !== null && (
                          <div className="text-xs text-slate-400">
                            {formatCurrency(p.remaining_principal_aed)} remaining
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          setDrilldown({
                            title: p.title,
                            subtitle: p.card_name,
                            transactions: p.transactions || [],
                          })
                        }
                        className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-white transition"
                      >
                        View Transactions
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Bank Charges Breakdown */}
          <section className="rounded-3xl bg-slate-900 border border-slate-800 p-5 sm:p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">Bank Charges Breakdown</h2>
                <p className="text-sm text-slate-400 mt-0.5">
                  Reporting period: <strong className="text-slate-200">{fees.reporting_period_label}</strong>{' '}
                  • Tap any charge type to view supporting transactions.
                </p>
              </div>
              <div className="text-left sm:text-right">
                <div className="text-xs text-slate-400">Net bank charges</div>
                <div className="text-2xl font-extrabold text-amber-300">
                  {formatCurrency(fees.net_charges)}
                </div>
              </div>
            </div>

            {fees.waivers_and_reversals > 0 && (
              <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 px-4 py-2.5 text-sm text-emerald-200">
                Gross charges {formatCurrency(fees.gross_charges)} minus reversals/waivers{' '}
                {formatCurrency(fees.waivers_and_reversals)} ={' '}
                <strong>{formatCurrency(fees.net_charges)}</strong> net.
              </div>
            )}

            {(fees.by_type || []).length === 0 ? (
              <p className="text-[15px] text-slate-400 py-3">
                No interest or bank fees detected during {fees.reporting_period_label}.
              </p>
            ) : (
              <div className="divide-y divide-slate-800 rounded-2xl border border-slate-800 bg-slate-950/60 overflow-hidden">
                {fees.by_type.map((row) => (
                  <button
                    key={row.subtype}
                    type="button"
                    onClick={() =>
                      setDrilldown({
                        title: `${row.label} (${fees.reporting_period_label})`,
                        subtitle: `${row.count} transaction(s) • Net ${formatCurrency(row.net_amount)}`,
                        transactions: row.transactions || [],
                      })
                    }
                    className="w-full px-4 py-4 flex items-center justify-between gap-4 text-left hover:bg-slate-800/50 transition"
                  >
                    <div>
                      <div className="text-base font-semibold text-white">{row.label}</div>
                      <div className="text-sm text-slate-400">
                        {row.count} charge{row.count === 1 ? '' : 's'}
                        {row.waivers_amount > 0
                          ? ` • includes ${formatCurrency(row.waivers_amount)} reversed`
                          : ''}
                      </div>
                    </div>
                    <span className="text-base font-bold text-amber-300 whitespace-nowrap">
                      {formatCurrency(row.net_amount)}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* Supporting Transactions & Inline One-Time Classification Modal */}
      <TransactionDrilldownModal
        modalState={drilldown}
        onClose={() => setDrilldown(null)}
        onClassifyTx={handleClassifyTx}
        classifyingTxId={classifyingTxId}
      />
    </div>
  );
}
