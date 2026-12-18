import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  TrendingUp,
  DollarSign,
  ArrowUpRight,
  ArrowDownRight,
  CheckCircle2,
  ChevronRight,
  ChevronDown,
  ChevronUp,
  CalendarClock,
  Percent,
  Sparkles,
  Clock,
  UploadCloud,
  Tag,
  ShieldAlert,
  Info,
  RotateCcw,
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
import CategoryBadge from '../components/CategoryBadge';
import GlobalDateFilterBar from '../components/GlobalDateFilterBar';
import CategorizationReviewModal from '../components/CategorizationReviewModal';
import AllPaymentsModal, {
  PAYMENT_STATUS_STYLE,
  formatDueDateShort,
} from '../components/AllPaymentsModal';
import { summarizePaymentObligations } from '../utils/paymentSummary';
import { isInstallmentTransaction, extractInstallmentProgress } from '../utils/installments';
import {
  buildAnalyticsQueryParams,
  formatAed,
  formatRelativeFreshness,
} from '../utils/dateRange';

const TREND_SERIES_OPTIONS = [
  { id: 'total_period_expenditure', label: 'Combined', color: '#3b82f6' },
  { id: 'consumer_purchasing_spend', label: 'Purchases', color: '#6366f1' },
  { id: 'emi_principal', label: 'Instalments', color: '#a855f7' },
  { id: 'total_finance_and_fees', label: 'Bank Charges', color: '#f43f5e' },
  { id: 'card_repayments', label: 'Repayments', color: '#10b981' },
];

function TrendTooltip({ active, payload, label, hideAmounts, seriesMeta }) {
  if (!active || !payload || payload.length === 0) return null;
  const row = payload[0]?.payload;
  const hasData = row?.has_data !== false;
  return (
    <div className="bg-slate-950 border border-slate-700 rounded-xl px-3.5 py-2.5 shadow-2xl text-[13px] space-y-1">
      <div className="font-bold text-white">{label}</div>
      {!hasData ? (
        <div className="text-slate-400">No statement data available</div>
      ) : (
        <div className="flex items-center justify-between gap-4">
          <span className="text-slate-300">{seriesMeta.label}</span>
          <span className="font-mono font-bold text-white">
            {formatAed(row?.[seriesMeta.id], hideAmounts)}
          </span>
        </div>
      )}
    </div>
  );
}

/**
 * Redesigned CardWise Financial Overview Dashboard (8-step 10-second clarity):
 *  1. Greeting, statement coverage indicator, freshness & global date selector
 *  2. Four primary financial summary cards + expandable financial breakdown
 *  3. Credit utilisation indicator (unique deduplicated credit limits + balance freshness)
 *  4. Payments requiring attention (top 3 compact rows + View All Payments + Payment Planner)
 *  5. Top 3 prioritised actionable personalised insights (never empty filler)
 *  6. Reconciled horizontal category breakdown & adaptive spending trend chart
 *  7. Budget exceptions (AED-first overruns, capped 100% bars, top 3 overruns)
 *  8. Compact instalments summary + 5 recent transactions (normalised merchant names)
 */
export default function Dashboard({
  user = null,
  cards = [],
  categories = [],
  selectedCardId,
  dateRange,
  onChangeDateRange,
  hideAmounts = false,
  onInspectTransactions,
  onOpenImport,
  onOpenFinanceCharges,
  setActiveTab,
}) {
  const [summary, setSummary] = useState(null);
  const [categoryGrouped, setCategoryGrouped] = useState([]);
  const [categoryFull, setCategoryFull] = useState([]);
  const [trends, setTrends] = useState([]);
  const [trendMode, setTrendMode] = useState('adaptive'); // 'adaptive' | 'six_months'
  const [trendSeries, setTrendSeries] = useState('total_period_expenditure');
  const [paymentData, setPaymentData] = useState(null);
  const [reviewSummary, setReviewSummary] = useState(null);
  const [insightsSummary, setInsightsSummary] = useState(null);
  const [recentTransactions, setRecentTransactions] = useState([]);
  const [installmentTransactions, setInstallmentTransactions] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);
  const prevCardIdRef = useRef(selectedCardId);

  // Interactive UI panels / modals
  const [showBreakdown, setShowBreakdown] = useState(false);
  const [showPlanner, setShowPlanner] = useState(false);
  const [plannerMode, setPlannerMode] = useState('full'); // 'full' | 'minimum'
  const [isAllPaymentsOpen, setIsAllPaymentsOpen] = useState(false);
  const [isReviewModalOpen, setIsReviewModalOpen] = useState(false);
  const [expandedTxId, setExpandedTxId] = useState(null);
  const [paymentBusyKey, setPaymentBusyKey] = useState(null);

  const preset = dateRange?.preset || 'this_month';
  const startDate = dateRange?.startDate || '';
  const endDate = dateRange?.endDate || '';

  // Drop the previously selected card's figures immediately so they are never shown under the new card
  useEffect(() => {
    if (prevCardIdRef.current !== selectedCardId) {
      prevCardIdRef.current = selectedCardId;
      setSummary(null);
      setPaymentData(null);
    }
  }, [selectedCardId]);

  const loadDashboardData = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    if (abortRef.current) {
      try {
        abortRef.current.abort();
      } catch {
        // ignore
      }
    }
    const controller = new AbortController();
    const signal = controller.signal;
    abortRef.current = controller;

    setIsLoading(true);
    setLoadError('');
    try {
      const qParams = buildAnalyticsQueryParams(dateRange, selectedCardId);

      const [sum, catGrouped, catFull, trendRows, payments, review, txs, insights] =
        await Promise.all([
          api.getSummary(qParams, signal),
          api.getCategoryBreakdown({ ...qParams, top_n: 6 }, signal),
          api.getCategoryBreakdown(qParams, signal),
          api.getMonthlyTrends(
            selectedCardId || null,
            trendMode === 'six_months' ? 6 : null,
            preset === 'custom' ? startDate || null : null,
            preset === 'custom' ? endDate || null : null,
            preset,
            trendMode,
            signal
          ),
          api.getPaymentObligations(selectedCardId || null, signal).catch((e) => {
            if (e?.name === 'AbortError') throw e;
            return null;
          }),
          api.getCategorizationReview(qParams, signal).catch((e) => {
            if (e?.name === 'AbortError') throw e;
            return null;
          }),
          api.getTransactions(
            {
              card_id: selectedCardId || '',
              start_date: preset === 'custom' ? startDate || '' : '',
              end_date: preset === 'custom' ? endDate || '' : '',
              limit: 300,
            },
            signal
          ),
          api.getSavingsInsights({ cardId: selectedCardId || null, months: 6 }, signal).catch((e) => {
            if (e?.name === 'AbortError') throw e;
            return null;
          }),
        ]);

      if (seq !== requestSeqRef.current) return; // Discard outdated response

      setSummary(sum);
      setCategoryGrouped(catGrouped || []);
      setCategoryFull(catFull || []);
      setTrends(trendRows || []);
      setPaymentData(payments);
      setReviewSummary(review);
      setInsightsSummary(insights);

      const isInst = (tx) =>
        isInstallmentTransaction(tx.description) ||
        String(tx.category_name || '').toLowerCase() === 'installments';

      const pStart = sum?.period_start;
      const pEnd = sum?.period_end;
      const periodTxs =
        preset === 'all_time' || (!pStart && !pEnd)
          ? txs
          : txs.filter((tx) => (!pStart || tx.date >= pStart) && (!pEnd || tx.date <= pEnd));

      setInstallmentTransactions(periodTxs.filter(isInst));
      setRecentTransactions(periodTxs.filter((tx) => !isInst(tx)).slice(0, 5));
    } catch (err) {
      if (err?.name === 'AbortError' || seq !== requestSeqRef.current) return;
      console.error('Failed to load dashboard:', err);
      setLoadError(
        err?.message ||
          'We could not load your latest financial figures right now. Your saved cards and statements are unaffected.'
      );
    } finally {
      if (seq === requestSeqRef.current) {
        setIsLoading(false);
      }
    }
  }, [selectedCardId, preset, startDate, endDate, trendMode]);

  useEffect(() => {
    loadDashboardData();
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {
          // ignore
        }
      }
    };
  }, [loadDashboardData]);

  const handleQuickConfirmPaid = async (item) => {
    const key = `${item.card_id}:${item.statement_due_date}`;
    setPaymentBusyKey(key);
    try {
      await api.confirmCardPayment(item.card_id, {
        statement_due_date: item.statement_due_date,
        status: 'fully_paid',
        confirmed_amount_aed: item.original_statement_due_aed,
      });
      await loadDashboardData();
    } catch (err) {
      console.error(err);
    } finally {
      setPaymentBusyKey(null);
    }
  };

  const handleQuickUndo = async (item) => {
    const key = `${item.card_id}:${item.statement_due_date}`;
    setPaymentBusyKey(key);
    try {
      await api.undoCardPaymentConfirmation(item.card_id, item.statement_due_date);
      await loadDashboardData();
    } catch (err) {
      console.error(err);
    } finally {
      setPaymentBusyKey(null);
    }
  };

  const firstName = (user?.full_name || '').trim().split(/\s+/)[0] || 'there';
  const monthCount = summary?.month_count || 1;
  const isMultiMonth = monthCount > 1;
  const coverage = summary?.statement_coverage || {};

  // Budget exceptions sorted strictly by AED overrun (not misleading 525% ratios)
  const budgetedCategories = categoryFull.filter((c) => Number(c.monthly_budget || 0) > 0);
  const budgetRows = budgetedCategories.map((cat) => {
    const target = isMultiMonth
      ? Number(cat.period_budget || cat.monthly_budget * monthCount)
      : Number(cat.monthly_budget || 0);
    const spent = Number(cat.total_amount || 0);
    const diff = Number((spent - target).toFixed(2));
    const pct = target > 0 ? Math.min(100, Math.round((spent / target) * 100)) : 0;
    return { ...cat, target, spent, diff, over: diff > 0.01, barPct: pct };
  });
  const exceededBudgets = budgetRows.filter((b) => b.over).sort((a, b) => b.diff - a.diff);
  const displayBudgets =
    exceededBudgets.length > 0
      ? exceededBudgets.slice(0, 3)
      : budgetRows.sort((a, b) => b.spent - a.spent).slice(0, 3);

  // Payment attention summary (never claim "all up to date" while statement balances remain due)
  const topUrgentPayments = paymentData?.top_urgent || [];
  const allObligations = paymentData?.obligations || [];
  const paySummary = summarizePaymentObligations(allObligations);
  const confirmedOverdueCount = paySummary.overdue.count;
  const unconfirmedPastDueCount = paySummary.unconfirmed.count;
  const pastDueCount = paySummary.pastDueCount;
  const dueSoonCount = paySummary.dueSoonCount;
  const minimumCoveredCount = paySummary.minimumCovered.count;
  const partiallyPaidCount = paySummary.partiallyPaid.count;
  const upcomingCount = paySummary.upcoming.count;
  const fullyPaidCount = paySummary.fullyPaid.count;
  const remainingStatementDueTotal = paySummary.totalRemainingAed;
  const hasMinimumOrPartialRisk =
    paySummary.minAndPartialCount > 0 && paySummary.minAndPartialRemainingAed > 0.01;

  // Dashboard to Balances & Bank Charges deep link (charges tab, same card and reporting period)
  const openChargesForCurrentPeriod = () => {
    if (onOpenFinanceCharges) {
      onOpenFinanceCharges({
        subTab: 'charges',
        dateRange: { preset, startDate, endDate },
        scrollToLedger: true,
      });
    } else {
      setActiveTab('finance');
    }
  };

  let paymentHeadline = 'No confirmed overdue payments.';
  if (pastDueCount > 0 && dueSoonCount > 0) {
    paymentHeadline = `${pastDueCount} past due · ${dueSoonCount} upcoming due within 7 days`;
  } else if (pastDueCount > 0) {
    if (confirmedOverdueCount > 0 && unconfirmedPastDueCount > 0) {
      paymentHeadline = `${confirmedOverdueCount} confirmed overdue · ${unconfirmedPastDueCount} unconfirmed payment status`;
    } else if (confirmedOverdueCount > 0) {
      paymentHeadline = `${confirmedOverdueCount} ${confirmedOverdueCount === 1 ? 'card' : 'cards'} confirmed overdue`;
    } else {
      paymentHeadline = `${unconfirmedPastDueCount} ${unconfirmedPastDueCount === 1 ? 'card' : 'cards'} past due — unconfirmed payment status`;
    }
  } else if (dueSoonCount > 0) {
    paymentHeadline = `${dueSoonCount} upcoming ${dueSoonCount === 1 ? 'obligation' : 'obligations'} due within 7 days`;
  } else if (remainingStatementDueTotal > 0.01) {
    paymentHeadline = 'No confirmed overdue payments.';
  } else if (allObligations.length > 0) {
    paymentHeadline = 'No confirmed overdue payments — all statement balances paid.';
  }

  // Build top 3 prioritised actionable insights (NEVER show empty "0 subscriptions" filler!)
  const actionableInsights = [];
  if ((reviewSummary?.transactions_needing_review_count || 0) > 0) {
    actionableInsights.push({
      id: 'categorise',
      tone: 'amber',
      headline: `${reviewSummary.transactions_needing_review_count} transactions need categorisation`,
      explanation: `${formatAed(reviewSummary.total_value_needing_review_aed, hideAmounts)} in ${summary?.period_label || 'this period'} is currently uncategorised or unconfirmed.`,
      amount: formatAed(reviewSummary.total_value_needing_review_aed, hideAmounts),
      actionLabel: 'Review & Categorise',
      onAction: () => setIsReviewModalOpen(true),
    });
  }
  if ((coverage.missing_cards_count || 0) > 0) {
    actionableInsights.push({
      id: 'missing_stmt',
      tone: 'blue',
      headline: `${coverage.missing_cards_count} ${coverage.missing_cards_count === 1 ? 'card is' : 'cards are'} missing statements`,
      explanation: `Only ${coverage.cards_covered_count} of ${coverage.cards_expected_count} active cards have statements in ${summary?.period_label || 'this period'}.`,
      amount: `${coverage.cards_covered_count}/${coverage.cards_expected_count} covered`,
      actionLabel: 'Import Statements',
      onAction: () => (onOpenImport ? onOpenImport() : setActiveTab('import')),
    });
  }
  if (Number(summary?.total_finance_charges || 0) > 0) {
    actionableInsights.push({
      id: 'finance_charges',
      tone: 'red',
      headline: 'Review bank interest & fees',
      explanation: `${summary.finance_charges_count} ${summary.finance_charges_count === 1 ? 'charge' : 'charges'} totalled ${formatAed(summary.total_finance_charges, hideAmounts)} in ${summary?.period_label || 'this period'}.`,
      amount: formatAed(summary.total_finance_charges, hideAmounts),
      actionLabel: 'Inspect Charges',
      onAction: openChargesForCurrentPeriod,
    });
  }
  if (exceededBudgets.length > 0) {
    const topOver = exceededBudgets[0];
    actionableInsights.push({
      id: 'budgets_exceeded',
      tone: 'amber',
      headline: `${exceededBudgets.length} of ${budgetedCategories.length} budgets exceeded`,
      explanation: `${topOver.category_name} is ${formatAed(topOver.diff, hideAmounts)} over your ${formatAed(topOver.target, hideAmounts, { decimals: 0 })} limit.`,
      amount: `+${formatAed(topOver.diff, hideAmounts)}`,
      actionLabel: 'Review Budgets',
      onAction: () => setActiveTab('rules'),
    });
  }
  const dupAlerts = insightsSummary?.alerts?.duplicate_transactions || [];
  if (dupAlerts.length > 0) {
    actionableInsights.push({
      id: 'duplicates',
      tone: 'amber',
      headline: `${dupAlerts.length} possible duplicate ${dupAlerts.length === 1 ? 'charge' : 'charges'}`,
      explanation: 'Matching merchant charges appeared within a short window and should be verified.',
      amount: `${dupAlerts.length} flagged`,
      actionLabel: 'Check Alerts',
      onAction: () => setActiveTab('insights'),
    });
  }
  const emiSummary = insightsSummary?.emi_timeline || {};
  const activeEmiPlans = Array.isArray(emiSummary.active_plans) ? emiSummary.active_plans : [];
  if (activeEmiPlans.length > 0 && emiSummary.next_completion_month) {
    actionableInsights.push({
      id: 'emi_finishing',
      tone: 'green',
      headline: 'Instalment plan finishing soon',
      explanation: `${activeEmiPlans.length} active EMI ${activeEmiPlans.length === 1 ? 'plan' : 'plans'} tracked — next completion expected in ${emiSummary.next_completion_month}.`,
      amount: formatAed(emiSummary.current_monthly_emi_aed || summary?.emi_principal || 0, hideAmounts),
      actionLabel: 'View EMI Timeline',
      onAction: () => setActiveTab('insights'),
    });
  }
  const top3Insights = actionableInsights.slice(0, 3);

  // Trend chart preparation (render unavailable buckets as null so missing months are NEVER fake 0)
  const activeSeriesMeta =
    TREND_SERIES_OPTIONS.find((s) => s.id === trendSeries) || TREND_SERIES_OPTIONS[0];
  const chartData = trends.map((pt) => ({
    ...pt,
    displayValue: pt.has_data === false ? null : Number(pt[trendSeries] || 0),
  }));
  const unavailableCount = trends.filter((t) => t.has_data === false).length;
  const granularityLabel =
    trends[0]?.bucket_granularity === 'day'
      ? 'Daily view'
      : trends[0]?.bucket_granularity === 'week'
      ? 'Weekly view'
      : trends[0]?.bucket_granularity === 'year'
      ? 'Yearly view'
      : 'Monthly view';

  // Category reconciliation total & max bar width
  const categorySum = categoryGrouped.reduce((acc, c) => acc + Number(c.total_amount || 0), 0);
  const maxCatVal = Math.max(...categoryGrouped.map((c) => Number(c.total_amount || 0)), 1);

  // Credit utilisation helpers
  const utilPct = Number(summary?.overall_utilization || 0);
  const utilTone =
    utilPct >= 75
      ? 'bg-rose-500'
      : utilPct >= 35
      ? 'bg-amber-500'
      : 'bg-emerald-500';
  const utilTextTone =
    utilPct >= 75
      ? 'text-rose-400'
      : utilPct >= 35
      ? 'text-amber-400'
      : 'text-emerald-400';

  // Instalments compact summary
  const periodEmiTotal = Number(summary?.emi_principal || 0);
  const emiPlanCount = activeEmiPlans.length || installmentTransactions.length;
  const nextCompletion = emiSummary?.next_completion_month || null;

  const plannerDisjoint = paymentData?.planner?.disjoint_windows || {};
  const plannerCum = paymentData?.planner?.cumulative_upcoming || {};

  const isInitialLoading = isLoading && !summary;

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* 1. Greeting, Data Freshness, Statement Coverage & Date Selector */}
      <section className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-[26px] sm:text-[28px] font-bold text-white tracking-tight leading-tight">
              Welcome back, {firstName}
            </h1>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] sm:text-sm text-slate-400 mt-1">
              {isInitialLoading ? (
                <span className="inline-block h-4 w-52 rounded bg-slate-800 animate-pulse" aria-label="Loading statement status" />
              ) : (
                <>
                  <span className="inline-flex items-center gap-1.5">
                    <Clock className="w-4 h-4 text-blue-400 shrink-0" />
                    {formatRelativeFreshness(summary?.latest_import_at)}
                  </span>
                  {coverage.cards_expected_count > 0 && (
                    <span
                      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[13px] font-semibold border ${
                        coverage.is_complete_coverage
                          ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                          : 'bg-amber-500/10 text-amber-300 border-amber-500/30'
                      }`}
                    >
                      <span>
                        {coverage.cards_covered_count} of {coverage.cards_expected_count} cards covered
                      </span>
                    </span>
                  )}
                </>
              )}
            </div>
          </div>

          {(coverage.missing_cards_count || 0) > 0 && (
            <button
              type="button"
              onClick={() => (onOpenImport ? onOpenImport() : setActiveTab('import'))}
              className="inline-flex items-center justify-center gap-2 min-h-[42px] px-4 py-2 rounded-xl bg-blue-600/20 hover:bg-blue-600/30 border border-blue-500/40 text-blue-200 text-[14px] font-semibold transition shrink-0"
            >
              <UploadCloud className="w-4 h-4" />
              <span>Import Missing Statements</span>
            </button>
          )}
        </div>

        <GlobalDateFilterBar
          dateRange={dateRange}
          onChangeDateRange={onChangeDateRange}
          periodLabel={summary?.period_label || ''}
          isPartialPeriod={Boolean(summary?.is_partial_period)}
          compact
        />

        {/* Compact Statement Coverage Warning (only when incomplete / missing statements) */}
        {coverage.warning_message && !coverage.is_complete_coverage && (
          <div className="rounded-xl bg-amber-500/10 border border-amber-500/25 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-[14px] text-amber-100">
            <div className="flex items-start gap-2.5 min-w-0 flex-1">
              <Info className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <span>{coverage.warning_message}</span>
            </div>
            {coverage.latest_complete_month_key && preset === 'this_month' && (
              <button
                type="button"
                onClick={() =>
                  onChangeDateRange &&
                  onChangeDateRange({ preset: 'last_month', startDate: '', endDate: '' })
                }
                className="text-[13px] font-semibold text-amber-300 hover:text-amber-200 underline underline-offset-2 shrink-0"
              >
                View {coverage.latest_complete_month_label}
              </button>
            )}
          </div>
        )}
      </section>

      {/* Error banner (distinct from confirmed zero so delayed/failed API responses never look like missing data) */}
      {loadError && (
        <div
          role="alert"
          className="rounded-2xl bg-rose-500/10 border border-rose-500/30 p-4 flex flex-wrap items-center justify-between gap-3 text-[14px] text-rose-100"
        >
          <div className="flex items-start gap-2.5 min-w-0 flex-1">
            <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
            <span>{loadError}</span>
          </div>
          <button
            type="button"
            onClick={loadDashboardData}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-100 text-[13px] font-semibold transition shrink-0"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {/* 2. Four Primary Financial Summary Cards + Expandable Breakdown */}
      {isInitialLoading ? (
        <section className="space-y-4" aria-busy="true" aria-label="Loading financial overview">
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            {[0, 1, 2, 3].map((idx) => (
              <div
                key={idx}
                className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4 animate-pulse"
              >
                <div className="flex items-center justify-between">
                  <div className="h-3.5 w-28 rounded bg-slate-800" />
                  <div className="h-8 w-8 rounded-xl bg-slate-800" />
                </div>
                <div className="h-7 w-40 rounded bg-slate-800" />
                <div className="h-3.5 w-32 rounded bg-slate-800/80" />
              </div>
            ))}
          </div>
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-3 animate-pulse">
            <div className="flex items-center justify-between">
              <div className="h-5 w-40 rounded bg-slate-800" />
              <div className="h-5 w-16 rounded bg-slate-800" />
            </div>
            <div className="h-2.5 w-full rounded-full bg-slate-800" />
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="h-4 w-44 rounded bg-slate-800" />
              <div className="h-4 w-44 rounded bg-slate-800" />
              <div className="h-4 w-44 rounded bg-slate-800" />
            </div>
          </div>
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-3 animate-pulse">
            <div className="h-5 w-52 rounded bg-slate-800" />
            <div className="h-14 w-full rounded-xl bg-slate-800/70" />
            <div className="h-14 w-full rounded-xl bg-slate-800/70" />
          </div>
        </section>
      ) : (
        <>
      <section className="space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {/* KPI 1: Outstanding Balance (Point-in-time) */}
          <button
            type="button"
            onClick={() => setActiveTab('cards')}
            className="text-left bg-slate-900 hover:bg-slate-800/80 border border-slate-800 hover:border-blue-500/40 rounded-2xl p-5 shadow-lg transition group flex flex-col justify-between gap-2"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-semibold text-slate-400">Outstanding Balance</span>
              <div className="p-2 rounded-xl bg-blue-500/10 text-blue-400">
                <DollarSign className="w-4 h-4" />
              </div>
            </div>
            <div className="text-[26px] sm:text-[28px] font-bold text-white tabular-nums tracking-tight leading-none">
              {formatAed(summary?.total_current_balance, hideAmounts)}
            </div>
            <div className="flex items-center justify-between text-[13px] text-slate-400 pt-1">
              <span className="truncate">
                {summary?.balance_as_of_date
                  ? `Statements as of ${formatDueDateShort(summary.balance_as_of_date)}`
                  : 'All active cards'}
              </span>
              <ChevronRight className="w-4 h-4 text-slate-500 group-hover:text-blue-400 shrink-0" />
            </div>
          </button>

          {/* KPI 2: Purchases After Refunds */}
          <button
            type="button"
            onClick={() =>
              onInspectTransactions &&
              onInspectTransactions({
                transactionType: 'debit',
                startDate: summary?.period_start || '',
                endDate: summary?.period_end || '',
                label: `Purchases (${summary?.period_label || ''})`,
              })
            }
            className="text-left bg-slate-900 hover:bg-slate-800/80 border border-slate-800 hover:border-blue-500/40 rounded-2xl p-5 shadow-lg transition group flex flex-col justify-between gap-2"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-semibold text-slate-400">Purchases After Refunds</span>
              <div className="p-2 rounded-xl bg-blue-500/10 text-blue-400">
                <TrendingUp className="w-4 h-4" />
              </div>
            </div>
            <div className="text-[26px] sm:text-[28px] font-bold text-white tabular-nums tracking-tight leading-none">
              {formatAed(summary?.consumer_purchasing_spend, hideAmounts)}
            </div>
            <div className="flex items-center justify-between text-[13px] text-slate-400 pt-1">
              <span className="truncate">{summary?.period_label || 'Selected period'}</span>
              <ChevronRight className="w-4 h-4 text-slate-500 group-hover:text-blue-400 shrink-0" />
            </div>
          </button>

          {/* KPI 3: Instalments */}
          <button
            type="button"
            onClick={() => setActiveTab('insights')}
            className="text-left bg-slate-900 hover:bg-slate-800/80 border border-slate-800 hover:border-purple-500/40 rounded-2xl p-5 shadow-lg transition group flex flex-col justify-between gap-2"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-semibold text-slate-400">Instalments</span>
              <div className="p-2 rounded-xl bg-purple-500/15 text-purple-300">
                <CalendarClock className="w-4 h-4" />
              </div>
            </div>
            <div className="text-[26px] sm:text-[28px] font-bold text-white tabular-nums tracking-tight leading-none">
              {formatAed(summary?.emi_principal, hideAmounts)}
            </div>
            <div className="flex items-center justify-between text-[13px] text-slate-400 pt-1">
              <span className="truncate">
                {installmentTransactions.length}{' '}
                {installmentTransactions.length === 1 ? 'EMI charge' : 'EMI charges'} billed
              </span>
              <ChevronRight className="w-4 h-4 text-slate-500 group-hover:text-purple-300 shrink-0" />
            </div>
          </button>

          {/* KPI 4: Interest & Fees */}
          <button
            type="button"
            onClick={openChargesForCurrentPeriod}
            className="text-left bg-slate-900 hover:bg-slate-800/80 border border-rose-500/25 hover:border-rose-500/50 rounded-2xl p-5 shadow-lg transition group flex flex-col justify-between gap-2"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] font-semibold text-rose-300">Interest &amp; Fees</span>
              <div className="p-2 rounded-xl bg-rose-500/15 text-rose-400">
                <Percent className="w-4 h-4" />
              </div>
            </div>
            <div className="text-[26px] sm:text-[28px] font-bold text-rose-300 tabular-nums tracking-tight leading-none">
              {formatAed(summary?.total_finance_charges, hideAmounts)}
            </div>
            <div className="flex items-center justify-between text-[13px] text-slate-400 pt-1">
              <span className="truncate">
                {summary?.finance_charges_count || 0}{' '}
                {(summary?.finance_charges_count || 0) === 1 ? 'charge' : 'charges'}
              </span>
              <ChevronRight className="w-4 h-4 text-slate-500 group-hover:text-rose-300 shrink-0" />
            </div>
          </button>
        </div>

        {/* Expandable Financial Breakdown Strip */}
        <div className="bg-slate-900/70 border border-slate-800 rounded-2xl overflow-hidden">
          <button
            type="button"
            onClick={() => setShowBreakdown((v) => !v)}
            className="w-full px-5 py-3 flex flex-wrap items-center justify-between gap-2 text-[14px] hover:bg-slate-800/40 transition"
          >
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-left">
              <span className="font-semibold text-slate-200">
                Total Net Card Charges:{' '}
                <span className="font-mono font-bold text-white">
                  {formatAed(summary?.total_period_expenditure, hideAmounts)}
                </span>
              </span>
              <span className="text-slate-400">
                Card Repayments:{' '}
                <span className="font-mono font-semibold text-emerald-400">
                  {formatAed(summary?.card_repayments, hideAmounts)}
                </span>
              </span>
            </div>
            <span className="inline-flex items-center gap-1 text-[13px] font-semibold text-blue-400">
              <span>{showBreakdown ? 'Hide breakdown' : 'Full breakdown'}</span>
              {showBreakdown ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
            </span>
          </button>

          {showBreakdown && (
            <div className="px-5 pb-4 pt-2 border-t border-slate-800 space-y-3 text-[14px]">
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                <div className="rounded-xl bg-slate-950/60 p-3">
                  <div className="text-[12px] text-slate-400">Purchases After Refunds</div>
                  <div className="font-mono font-bold text-white mt-0.5">
                    {formatAed(summary?.consumer_purchasing_spend, hideAmounts)}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-950/60 p-3">
                  <div className="text-[12px] text-slate-400">Instalment Charges</div>
                  <div className="font-mono font-bold text-purple-300 mt-0.5">
                    {formatAed(summary?.emi_principal, hideAmounts)}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-950/60 p-3">
                  <div className="text-[12px] text-slate-400">Interest &amp; Fees</div>
                  <div className="font-mono font-bold text-rose-300 mt-0.5">
                    {formatAed(summary?.total_finance_charges, hideAmounts)}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-950/60 p-3">
                  <div className="text-[12px] text-slate-400">Total Net Card Charges</div>
                  <div className="font-mono font-bold text-blue-300 mt-0.5">
                    {formatAed(summary?.total_period_expenditure, hideAmounts)}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-950/60 p-3">
                  <div className="text-[12px] text-slate-400">Merchant Refunds</div>
                  <div className="font-mono font-bold text-emerald-300 mt-0.5">
                    {formatAed(summary?.merchant_refunds, hideAmounts)}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-950/60 p-3">
                  <div className="text-[12px] text-slate-400">Card Repayments</div>
                  <div className="font-mono font-bold text-emerald-400 mt-0.5">
                    {formatAed(summary?.card_repayments, hideAmounts)}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-slate-400">
                <span>
                  Card repayments settle balances and never reduce your reported spending. Statement charges are distinct from bank account cash flow.
                </span>
                {summary?.comparison_suppressed ? (
                  <span className="text-amber-300">
                    {summary.comparison_suppression_reason}
                    {summary.like_for_like_comparison &&
                      ` Like-for-like (${summary.like_for_like_comparison.common_cards_count} shared cards): ${
                        summary.like_for_like_comparison.change_pct >= 0 ? '+' : ''
                      }${summary.like_for_like_comparison.change_pct}%.`}
                  </span>
                ) : (
                  preset !== 'all_time' &&
                  summary?.comparison_note && (
                    <span className="inline-flex items-center gap-1 text-slate-300">
                      {(summary?.month_over_month_change_pct || 0) >= 0 ? (
                        <ArrowUpRight className="w-3.5 h-3.5 text-amber-400" />
                      ) : (
                        <ArrowDownRight className="w-3.5 h-3.5 text-emerald-400" />
                      )}
                      <span>
                        {(summary?.month_over_month_change_pct || 0) >= 0 ? '+' : ''}
                        {summary?.month_over_month_change_pct || 0}% vs {summary.comparison_note}
                      </span>
                    </span>
                  )
                )}
              </div>
            </div>
          )}
        </div>
      </section>

      {/* 3. Credit Utilisation Indicator */}
      <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[18px] sm:text-[19px] font-bold text-white">Credit Utilisation</h2>
            {summary?.has_shared_limits && (
              <span className="px-2.5 py-0.5 rounded-full text-[12px] font-semibold bg-blue-500/15 text-blue-300 border border-blue-500/30">
                Shared limits deduplicated
              </span>
            )}
          </div>
          <div className="flex items-center gap-3">
            <span className={`text-[18px] font-bold tabular-nums ${utilTextTone}`}>
              {hideAmounts ? '••%' : `${utilPct}%`}
            </span>
            <button
              type="button"
              onClick={() => setActiveTab('cards')}
              className="text-[13px] font-semibold text-blue-400 hover:text-blue-300"
            >
              Manage Limits
            </button>
          </div>
        </div>

        <div className="w-full h-2.5 rounded-full bg-slate-950 overflow-hidden">
          <div
            className={`h-full rounded-full transition-all ${utilTone}`}
            style={{ width: `${Math.min(100, Math.max(0, utilPct))}%` }}
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-[14px]">
          <div>
            <span className="text-slate-400">Outstanding Balance: </span>
            <span className="font-mono font-bold text-white">
              {formatAed(summary?.total_current_balance, hideAmounts)}
            </span>
          </div>
          <div>
            <span className="text-slate-400">Unique Credit Limit: </span>
            <span className="font-mono font-bold text-slate-200">
              {formatAed(summary?.total_unique_credit_limit ?? summary?.total_credit_limit, hideAmounts, { decimals: 0 })}
            </span>
          </div>
          <div>
            <span className="text-slate-400">Available Credit: </span>
            <span className="font-mono font-bold text-emerald-400">
              {formatAed(summary?.total_available_credit, hideAmounts)}
            </span>
          </div>
        </div>

        <p className="text-[13px] text-slate-400">
          {summary?.balance_source_note || 'Based on last imported statements (not a live bank balance)'}
          {summary?.balance_as_of_date ? ` · As of ${formatDueDateShort(summary.balance_as_of_date)}` : ''}.
          {!summary?.has_shared_limits && cards.length >= 2
            ? ' Cards from the same bank sharing one limit can be grouped in My Cards.'
            : ''}
        </p>
      </section>

      {/* 4. Payments Requiring Attention (Top 3 Compact) + Expandable Payment Planner */}
      {allObligations.length > 0 && (
        <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-[18px] sm:text-[19px] font-bold text-white">
                  Payments Requiring Attention
                </h2>
                <span className="text-[12px] font-semibold px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300">
                  As of {formatDueDateShort(paymentData?.as_of_date)}
                </span>
              </div>
              <p className="text-[14px] text-slate-300 mt-1 font-medium">
                {paymentHeadline}
              </p>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-slate-400 mt-1">
                <span>
                  Remaining statement balance:{' '}
                  <span className="font-mono font-semibold text-white">
                    {formatAed(paymentData?.totals?.remaining_statement_due_aed, hideAmounts)}
                  </span>
                </span>
                <span>
                  Original statement due:{' '}
                  <span className="font-mono text-slate-300">
                    {formatAed(paymentData?.totals?.original_statement_due_aed, hideAmounts)}
                  </span>
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2 mt-2 text-[12px]">
                {minimumCoveredCount > 0 && (
                  <span className="px-2.5 py-0.5 rounded-full bg-blue-500/15 text-blue-300 border border-blue-500/30 font-semibold">
                    {minimumCoveredCount} minimum covered · {formatAed(paySummary.minimumCovered.remainingAed, hideAmounts)} remaining
                  </span>
                )}
                {partiallyPaidCount > 0 && (
                  <span className="px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-200 border border-amber-500/35 font-semibold">
                    {partiallyPaidCount} partially paid · {formatAed(paySummary.partiallyPaid.remainingAed, hideAmounts)} remaining
                  </span>
                )}
                {upcomingCount > 0 && (
                  <span className="px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-200 border border-slate-700 font-semibold">
                    {upcomingCount} upcoming · {formatAed(paySummary.upcoming.remainingAed, hideAmounts)}
                  </span>
                )}
                {unconfirmedPastDueCount > 0 && (
                  <span className="px-2.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/40 font-semibold">
                    {unconfirmedPastDueCount} unconfirmed · {formatAed(paySummary.unconfirmed.remainingAed, hideAmounts)}
                  </span>
                )}
                {confirmedOverdueCount > 0 && (
                  <span className="px-2.5 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/40 font-semibold">
                    {confirmedOverdueCount} overdue · {formatAed(paySummary.overdue.remainingAed, hideAmounts)}
                  </span>
                )}
                {fullyPaidCount > 0 && (
                  <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-semibold">
                    {fullyPaidCount} fully paid
                  </span>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setActiveTab('rules')}
                className="inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold transition"
              >
                <span>Reminder Settings</span>
              </button>
              <button
                type="button"
                onClick={() => setShowPlanner((v) => !v)}
                className="inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold transition"
              >
                <span>Payment Planner</span>
                {showPlanner ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>
              <button
                type="button"
                onClick={() => setIsAllPaymentsOpen(true)}
                className="inline-flex items-center gap-1 min-h-[38px] px-3.5 py-1.5 rounded-xl bg-blue-600/20 hover:bg-blue-600/30 border border-blue-500/35 text-blue-200 text-[13px] font-semibold transition"
              >
                <span>View All Payments ({allObligations.length})</span>
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>

          {hasMinimumOrPartialRisk && (
            <p className="text-[12px] text-amber-200/90 flex items-start gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
              <span>
                {formatAed(paySummary.minAndPartialRemainingAed, hideAmounts)} remains on minimum-covered or
                partially paid cards. Paying only the minimum may result in additional financing charges.
              </span>
            </p>
          )}

          {/* Top 3 Most Urgent Compact Rows */}
          {topUrgentPayments.length === 0 ? (
            remainingStatementDueTotal > 0.01 ? (
              <div className="rounded-xl bg-blue-500/10 border border-blue-500/25 px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-[14px] text-blue-100">
                <div className="flex items-center gap-2.5">
                  <Info className="w-4 h-4 text-blue-400 shrink-0" />
                  <span>
                    No confirmed overdue payments. Remaining statement balance across upcoming or minimum-covered cards:{' '}
                    <strong className="font-mono text-white">
                      {formatAed(remainingStatementDueTotal, hideAmounts)}
                    </strong>
                    .
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setIsAllPaymentsOpen(true)}
                  className="text-[13px] font-semibold text-blue-300 hover:text-blue-200 underline underline-offset-2 shrink-0"
                >
                  Inspect all balances
                </button>
              </div>
            ) : (
              <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/25 px-4 py-3 flex items-center gap-2.5 text-[14px] text-emerald-200">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                <span>No confirmed overdue payments — all current statement balances are paid.</span>
              </div>
            )
          ) : (
            <div className="divide-y divide-slate-800/80 border border-slate-800 rounded-xl overflow-hidden bg-slate-950/40">
              {topUrgentPayments.map((item) => {
                const stStyle = PAYMENT_STATUS_STYLE[item.status] || PAYMENT_STATUS_STYLE.upcoming;
                const busy = paymentBusyKey === `${item.card_id}:${item.statement_due_date}`;
                return (
                  <div
                    key={`${item.card_id}-${item.statement_due_date}`}
                    className="p-3.5 sm:px-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[15px] font-bold text-white">
                          {item.bank} {item.card_name}{' '}
                          <span className="font-mono text-slate-400 text-[13px]">(*{item.last4})</span>
                        </span>
                        <span
                          className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[12px] font-semibold border ${stStyle.badge}`}
                        >
                          <span className={`w-1.5 h-1.5 rounded-full ${stStyle.dot}`} />
                          {item.status_label}
                        </span>
                      </div>
                      <div className="text-[13px] text-slate-400 flex flex-wrap items-center gap-x-3 gap-y-0.5">
                        <span>Due {formatDueDateShort(item.statement_due_date)}</span>
                        <span>
                          Confirmed: <strong className="font-mono text-emerald-400">{formatAed(item.confirmed_payments_aed, hideAmounts)}</strong>
                        </span>
                        {item.remaining_min_due_aed > 0 && (
                          <span>
                            Min due: <strong className="font-mono text-slate-200">{formatAed(item.remaining_min_due_aed, hideAmounts)}</strong>
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center justify-between sm:justify-end gap-3 shrink-0">
                      <div className="text-left sm:text-right">
                        <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                          Total Payment Due
                        </div>
                        <div className="text-[16px] font-mono font-bold text-white">
                          {formatAed(item.remaining_statement_due_aed, hideAmounts)}
                        </div>
                      </div>

                      {item.manual_confirmation ? (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleQuickUndo(item)}
                          className="inline-flex items-center gap-1 min-h-[36px] px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold transition"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          <span>Undo</span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleQuickConfirmPaid(item)}
                          className="inline-flex items-center gap-1 min-h-[36px] px-3 py-1.5 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/35 text-emerald-300 text-[13px] font-semibold transition"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>Mark Paid</span>
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Expandable Non-Overlapping Payment Planner */}
          {showPlanner && (
            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-[16px] font-bold text-white">Upcoming Cash Requirement Planner</h3>
                  <p className="text-[13px] text-slate-400">
                    Each card is placed in one non-overlapping time window so totals are never double counted.
                  </p>
                </div>
                <div className="inline-flex rounded-xl bg-slate-900 border border-slate-700 p-1">
                  <button
                    type="button"
                    onClick={() => setPlannerMode('full')}
                    className={`px-3 py-1.5 rounded-lg text-[13px] font-semibold transition ${
                      plannerMode === 'full' ? 'bg-blue-600 text-white' : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    Full Statement Due
                  </button>
                  <button
                    type="button"
                    onClick={() => setPlannerMode('minimum')}
                    className={`px-3 py-1.5 rounded-lg text-[13px] font-semibold transition ${
                      plannerMode === 'minimum' ? 'bg-amber-500 text-slate-950' : 'text-slate-300 hover:text-white'
                    }`}
                  >
                    Minimum Due
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {[
                  { key: 'past_due', accent: 'text-amber-300' },
                  { key: 'next_7_days', accent: 'text-rose-300' },
                  { key: 'days_8_to_15', accent: 'text-blue-300' },
                  { key: 'days_16_to_30', accent: 'text-slate-200' },
                ].map(({ key, accent }) => {
                  const win = plannerDisjoint[key] || {};
                  const val = plannerMode === 'full' ? win.full_due_aed : win.min_due_aed;
                  return (
                    <div key={key} className="rounded-xl bg-slate-900 border border-slate-800 p-3.5">
                      <div className="text-[12px] text-slate-400">{win.label || key}</div>
                      <div className={`text-[18px] font-mono font-bold mt-1 ${accent}`}>
                        {formatAed(val, hideAmounts)}
                      </div>
                      <div className="text-[12px] text-slate-500 mt-0.5">
                        {win.card_count || 0} {(win.card_count || 0) === 1 ? 'card' : 'cards'}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-[13px] text-slate-300 pt-1">
                <span>
                  Next 7d cumulative:{' '}
                  <strong className="font-mono text-white">
                    {formatAed(
                      plannerMode === 'full' ? plannerCum.next_7_days_full_aed : plannerCum.next_7_days_min_aed,
                      hideAmounts
                    )}
                  </strong>
                </span>
                <span>
                  Next 15d cumulative:{' '}
                  <strong className="font-mono text-white">
                    {formatAed(
                      plannerMode === 'full' ? plannerCum.next_15_days_full_aed : plannerCum.next_15_days_min_aed,
                      hideAmounts
                    )}
                  </strong>
                </span>
                <span>
                  Next 30d cumulative:{' '}
                  <strong className="font-mono text-white">
                    {formatAed(
                      plannerMode === 'full' ? plannerCum.next_30_days_full_aed : plannerCum.next_30_days_min_aed,
                      hideAmounts
                    )}
                  </strong>
                </span>
              </div>

              {plannerMode === 'minimum' && (
                <div className="flex items-start gap-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 text-[13px] text-amber-100">
                  <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                  <span>
                    {paymentData?.planner?.minimum_payment_warning ||
                      'Paying only the minimum due avoids late fees, NOT finance charges. Unpaid balances accrue monthly interest.'}
                  </span>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* 5. Top Three Prioritised Actionable Insights */}
      {top3Insights.length > 0 && (
        <section className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-blue-400 shrink-0" />
              <h2 className="text-[18px] sm:text-[19px] font-bold text-white">Key Actions</h2>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('insights')}
              className="text-[14px] font-semibold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
            >
              <span>All Savings &amp; Insights</span>
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {top3Insights.map((ins) => {
              const borderTone =
                ins.tone === 'red'
                  ? 'border-rose-500/30'
                  : ins.tone === 'amber'
                  ? 'border-amber-500/30'
                  : ins.tone === 'green'
                  ? 'border-emerald-500/30'
                  : 'border-blue-500/30';
              const badgeTone =
                ins.tone === 'red'
                  ? 'text-rose-300'
                  : ins.tone === 'amber'
                  ? 'text-amber-300'
                  : ins.tone === 'green'
                  ? 'text-emerald-300'
                  : 'text-blue-300';
              return (
                <div
                  key={ins.id}
                  className={`bg-slate-900 border ${borderTone} rounded-2xl p-4 sm:p-5 flex flex-col justify-between gap-3 shadow-lg`}
                >
                  <div className="space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-[16px] font-bold text-white leading-snug">{ins.headline}</h3>
                      {ins.amount && (
                        <span className={`font-mono text-[13px] font-bold shrink-0 ${badgeTone}`}>
                          {ins.amount}
                        </span>
                      )}
                    </div>
                    <p className="text-[14px] text-slate-400 leading-relaxed">{ins.explanation}</p>
                  </div>

                  <button
                    type="button"
                    onClick={ins.onAction}
                    className="self-start inline-flex items-center gap-1 text-[14px] font-semibold text-blue-400 hover:text-blue-300 transition"
                  >
                    <span>{ins.actionLabel}</span>
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* 6. Spending Breakdown (Reconciled Horizontal Bars) & Adaptive Spending Trend Chart */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Horizontal Category Breakdown */}
        <div className="lg:col-span-5 bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg flex flex-col justify-between gap-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="text-[18px] sm:text-[19px] font-bold text-white">Spending by Category</h2>
              <p className="text-[13px] text-slate-400 mt-0.5">
                {summary?.period_label || 'Selected period'} · Reconciled total{' '}
                <span className="font-mono text-slate-200 font-semibold">
                  {formatAed(categorySum, hideAmounts)}
                </span>
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('analytics')}
              className="text-[13px] font-semibold text-blue-400 hover:text-blue-300 shrink-0"
            >
              Details
            </button>
          </div>

          {isLoading ? (
            <div className="py-12 text-center text-[14px] text-slate-500">Loading breakdown...</div>
          ) : categoryGrouped.length === 0 ? (
            <div className="py-12 text-center text-[14px] text-slate-500">
              No card charges recorded in this period.
            </div>
          ) : (
            <div className="space-y-3">
              {categoryGrouped.map((cat) => {
                const widthPct = Math.max(4, Math.round((Number(cat.total_amount || 0) / maxCatVal) * 100));
                const isUncat = Boolean(cat.is_uncategorised);
                const isVisGroup = Boolean(cat.is_visual_group);

                return (
                  <button
                    key={cat.category_name}
                    type="button"
                    onClick={() => {
                      if (isUncat) {
                        setIsReviewModalOpen(true);
                      } else if (isVisGroup) {
                        setActiveTab('analytics');
                      } else if (onInspectTransactions) {
                        onInspectTransactions({
                          categoryId: cat.category_id || '',
                          startDate: summary?.period_start || '',
                          endDate: summary?.period_end || '',
                          label: `${cat.category_name} (${summary?.period_label || ''})`,
                        });
                      }
                    }}
                    className="w-full text-left group space-y-1.5 rounded-xl p-2 -mx-2 hover:bg-slate-800/50 transition"
                  >
                    <div className="flex items-center justify-between gap-2 text-[14px]">
                      <div className="flex items-center gap-2 min-w-0">
                        <span
                          className="w-2.5 h-2.5 rounded-full shrink-0"
                          style={{ backgroundColor: cat.color || '#6366f1' }}
                        />
                        <span className="font-semibold text-slate-200 group-hover:text-white truncate">
                          {cat.category_name}
                        </span>
                        {isUncat && (
                          <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 shrink-0">
                            Review
                          </span>
                        )}
                        {isVisGroup && cat.grouped_categories_count > 0 && (
                          <span
                            className="text-[11px] text-slate-400 shrink-0"
                            title={(cat.grouped_category_names || []).join(', ')}
                          >
                            ({cat.grouped_categories_count} smaller)
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2.5 font-mono shrink-0">
                        <span className="font-bold text-white">
                          {formatAed(cat.total_amount, hideAmounts)}
                        </span>
                        <span className="text-[13px] text-slate-400 w-11 text-right">
                          {cat.percentage}%
                        </span>
                      </div>
                    </div>
                    <div className="w-full h-2 rounded-full bg-slate-950 overflow-hidden">
                      <div
                        className="h-full rounded-full transition-all"
                        style={{
                          width: `${widthPct}%`,
                          backgroundColor: cat.color || '#6366f1',
                        }}
                      />
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {(reviewSummary?.transactions_needing_review_count || 0) > 0 && (
            <button
              type="button"
              onClick={() => setIsReviewModalOpen(true)}
              className="w-full min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-blue-300 text-[13px] font-semibold transition flex items-center justify-center gap-2"
            >
              <Tag className="w-4 h-4" />
              <span>Categorise {reviewSummary.transactions_needing_review_count} uncategorised transactions</span>
            </button>
          )}
        </div>

        {/* Adaptive Spending Trend Chart */}
        <div className="lg:col-span-7 bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg flex flex-col justify-between gap-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-[18px] sm:text-[19px] font-bold text-white">Spending Trend</h2>
              <p className="text-[13px] text-slate-400 mt-0.5">
                {trendMode === 'six_months' ? '6-month history' : granularityLabel}
                {unavailableCount > 0 && ` · ${unavailableCount} period(s) without statements shown as unavailable`}
              </p>
            </div>

            <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-1">
              <button
                type="button"
                onClick={() => setTrendMode('adaptive')}
                className={`px-3 py-1 rounded-lg text-[12px] font-semibold transition ${
                  trendMode === 'adaptive' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Selected Period
              </button>
              <button
                type="button"
                onClick={() => setTrendMode('six_months')}
                className={`px-3 py-1 rounded-lg text-[12px] font-semibold transition ${
                  trendMode === 'six_months' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                6 Months
              </button>
            </div>
          </div>

          {/* 5 Metric Series Toggles */}
          <div className="flex flex-wrap items-center gap-1.5">
            {TREND_SERIES_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setTrendSeries(opt.id)}
                className={`px-3 py-1.5 rounded-lg text-[13px] font-semibold border transition ${
                  trendSeries === opt.id
                    ? 'bg-slate-800 text-white border-blue-500/60'
                    : 'bg-slate-950/60 text-slate-400 border-slate-800 hover:text-slate-200'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="h-64 w-full">
            {chartData.length === 0 ? (
              <div className="h-full flex items-center justify-center text-[14px] text-slate-500">
                No trend data available yet.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis
                    dataKey="month_label"
                    stroke="#64748b"
                    fontSize={12}
                    tickLine={false}
                    interval="preserveStartEnd"
                  />
                  <YAxis
                    stroke="#64748b"
                    fontSize={12}
                    tickLine={false}
                    width={64}
                    tickFormatter={(val) =>
                      hideAmounts ? '•••' : `${Number(val).toLocaleString('en-US', { maximumFractionDigits: 0 })}`
                    }
                  />
                  <Tooltip
                    cursor={{ fill: 'rgba(148, 163, 184, 0.08)' }}
                    content={<TrendTooltip hideAmounts={hideAmounts} seriesMeta={activeSeriesMeta} />}
                  />
                  <Bar
                    dataKey="displayValue"
                    name={activeSeriesMeta.label}
                    fill={activeSeriesMeta.color}
                    radius={[6, 6, 0, 0]}
                    maxBarSize={44}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      </section>

      {/* 7. Budget Exceptions (AED-first, top 3 overruns, capped 100% bars) */}
      <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[18px] sm:text-[19px] font-bold text-white">Budget Exceptions</h2>
            <p className="text-[14px] text-slate-400 mt-0.5">
              {budgetedCategories.length === 0
                ? 'Set category budgets in Rules & Budgets to track monthly limits.'
                : exceededBudgets.length > 0
                ? `${exceededBudgets.length} of ${budgetedCategories.length} ${isMultiMonth ? `${monthCount}-month` : 'monthly'} budgets exceeded`
                : `All ${budgetedCategories.length} tracked budgets are within limit`}
            </p>
          </div>
          <button
            type="button"
            onClick={() => setActiveTab('rules')}
            className="text-[14px] font-semibold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
          >
            <span>View All Budgets</span>
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>

        {displayBudgets.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {displayBudgets.map((b) => (
              <button
                key={b.category_name}
                type="button"
                onClick={() =>
                  onInspectTransactions &&
                  onInspectTransactions({
                    categoryId: b.category_id || '',
                    startDate: summary?.period_start || '',
                    endDate: summary?.period_end || '',
                    label: `${b.category_name} (${summary?.period_label || ''})`,
                  })
                }
                className="text-left rounded-xl bg-slate-950/60 hover:bg-slate-800/70 border border-slate-800 p-4 space-y-2.5 transition"
              >
                <div className="flex items-center justify-between gap-2">
                  <CategoryBadge name={b.category_name} color={b.color} icon={b.icon} size="sm" />
                  <span
                    className={`text-[13px] font-mono font-bold ${
                      b.over ? 'text-rose-400' : 'text-emerald-400'
                    }`}
                  >
                    {b.over
                      ? `${formatAed(b.diff, hideAmounts)} over`
                      : `${formatAed(Math.abs(b.diff), hideAmounts)} left`}
                  </span>
                </div>
                <div className="w-full h-2 rounded-full bg-slate-900 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${b.over ? 'bg-rose-500' : 'bg-emerald-500'}`}
                    style={{ width: `${b.barPct}%` }}
                  />
                </div>
                <div className="flex items-center justify-between text-[13px] text-slate-400 font-mono">
                  <span>Spent {formatAed(b.spent, hideAmounts)}</span>
                  <span>Budget {formatAed(b.target, hideAmounts, { decimals: 0 })}</span>
                </div>
              </button>
            ))}
          </div>
        )}
      </section>

      {/* 8. Compact Instalments Summary + Five Recent Transactions */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Compact Instalments Summary (replaces long EMI list) */}
        <div className="lg:col-span-4 bg-slate-900 border border-purple-500/30 rounded-2xl p-5 shadow-lg flex flex-col justify-between gap-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-purple-500/15 text-purple-300">
                  <CalendarClock className="w-4 h-4" />
                </div>
                <h2 className="text-[18px] font-bold text-white">Instalments Summary</h2>
              </div>
            </div>

            <div className="space-y-3 pt-1">
              <div>
                <div className="text-[13px] text-slate-400">Period Instalment Charges</div>
                <div className="text-[26px] font-bold text-purple-200 tabular-nums leading-tight mt-0.5">
                  {formatAed(periodEmiTotal, hideAmounts)}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 pt-2 border-t border-slate-800 text-[14px]">
                <div>
                  <div className="text-[12px] text-slate-400">Active Plans</div>
                  <div className="font-bold text-white mt-0.5">{emiPlanCount}</div>
                </div>
                <div>
                  <div className="text-[12px] text-slate-400">Next Completion</div>
                  <div className="font-bold text-white mt-0.5">{nextCompletion || 'Check schedule'}</div>
                </div>
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setActiveTab('insights')}
            className="w-full min-h-[42px] px-4 py-2 rounded-xl bg-purple-500/15 hover:bg-purple-500/25 border border-purple-500/35 text-purple-200 text-[14px] font-semibold transition flex items-center justify-center gap-1.5"
          >
            <span>View All Instalments</span>
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>

        {/* Five Recent Transactions (normalised merchant names + preserved original description) */}
        <div className="lg:col-span-8 bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-[18px] sm:text-[19px] font-bold text-white">Recent Transactions</h2>
              <p className="text-[13px] text-slate-400">
                Latest 5 non-EMI entries in {summary?.period_label || 'selected period'}
              </p>
            </div>
            <button
              type="button"
              onClick={() =>
                onInspectTransactions
                  ? onInspectTransactions({
                      startDate: summary?.period_start || '',
                      endDate: summary?.period_end || '',
                      label: summary?.period_label || '',
                    })
                  : setActiveTab('transactions')
              }
              className="text-[14px] font-semibold text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
            >
              <span>View All</span>
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>

          {recentTransactions.length === 0 ? (
            <div className="py-10 text-center text-[15px] text-slate-500">
              No recent transactions recorded in this period.
            </div>
          ) : (
            <div className="divide-y divide-slate-800/80">
              {recentTransactions.map((tx) => {
                const displayName = tx.normalized_merchant || tx.description;
                const origDesc = tx.original_description || tx.description;
                const isExpanded = expandedTxId === tx.id;
                const progress = extractInstallmentProgress(tx.description);
                return (
                  <div key={tx.id} className="py-3">
                    <button
                      type="button"
                      onClick={() => setExpandedTxId(isExpanded ? null : tx.id)}
                      className="w-full text-left flex items-center justify-between gap-3"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="text-[15px] font-semibold text-white truncate">
                            {displayName}
                          </span>
                          {progress && (
                            <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-purple-500/20 text-purple-300">
                              {progress.label}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 text-[13px] text-slate-400">
                          <span>{formatDueDateShort(tx.date)}</span>
                          <span>•</span>
                          <span className="truncate">
                            {tx.card_name} (*{tx.card_last4})
                          </span>
                          {tx.category_name && (
                            <CategoryBadge
                              name={tx.category_name}
                              color={tx.category_color}
                              icon={tx.category_icon}
                              size="sm"
                            />
                          )}
                        </div>
                      </div>
                      <div
                        className={`text-[15px] font-mono font-bold shrink-0 ${
                          tx.transaction_type === 'credit' ? 'text-emerald-400' : 'text-white'
                        }`}
                      >
                        {tx.transaction_type === 'credit' ? '+' : ''}
                        {formatAed(tx.amount, hideAmounts)}
                      </div>
                    </button>
                    {isExpanded && (
                      <div className="mt-2 px-3 py-2 rounded-lg bg-slate-950/70 border border-slate-800 text-[13px] text-slate-400">
                        <span className="text-slate-500">Original bank description: </span>
                        <span className="text-slate-200">{origDesc}</span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>
        </>
      )}

      {/* Modals */}
      <CategorizationReviewModal
        isOpen={isReviewModalOpen}
        onClose={() => setIsReviewModalOpen(false)}
        categories={categories}
        queryParams={buildAnalyticsQueryParams(dateRange, selectedCardId)}
        hideAmounts={hideAmounts}
        onUpdated={loadDashboardData}
      />

      <AllPaymentsModal
        isOpen={isAllPaymentsOpen}
        onClose={() => setIsAllPaymentsOpen(false)}
        paymentData={paymentData}
        hideAmounts={hideAmounts}
        onRefresh={loadDashboardData}
      />
    </div>
  );
}
