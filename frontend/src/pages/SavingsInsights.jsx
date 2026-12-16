import React, { useState, useEffect, useCallback } from 'react';
import {
  Sparkles,
  TrendingUp,
  TrendingDown,
  Minus,
  Repeat,
  AlertTriangle,
  Copy,
  Percent,
  Lightbulb,
  CalendarClock,
  Store,
  Target,
  CheckCircle2,
  XCircle,
  Edit2,
  RotateCcw,
  Info,
  X,
  ArrowUpRight,
  Layers,
  ShieldCheck,
  Receipt,
  ChevronRight,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
} from 'recharts';
import { api } from '../services/api';
import { formatCurrency } from '../utils/currency';

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload || !payload.length) return null;
  return (
    <div className="rounded-xl bg-slate-950/95 border border-slate-700 px-3 py-2 text-xs shadow-2xl space-y-1">
      {label && <div className="font-bold text-white border-b border-slate-800 pb-1">{label}</div>}
      {payload.map((entry, idx) => (
        <div key={idx} className="flex items-center justify-between gap-4 text-slate-200">
          <span className="flex items-center gap-1.5">
            <span
              className="w-2 h-2 rounded-full shrink-0"
              style={{ backgroundColor: entry.color || '#3b82f6' }}
            />
            <span>{entry.name}</span>
          </span>
          <span className="font-mono font-bold text-white whitespace-nowrap">
            {formatCurrency(entry.value)}
          </span>
        </div>
      ))}
    </div>
  );
}

function TransactionDrilldownModal({ modalState, onClose }) {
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
    >
      <div className="w-full max-w-2xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden max-h-[86vh] flex flex-col">
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-slate-800">
          <div className="min-w-0">
            <h3 id="tx-drilldown-title" className="text-base font-bold text-white truncate">
              {title}
            </h3>
            {subtitle && <p className="text-xs text-slate-400 mt-0.5">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close transactions list"
            className="min-w-[36px] min-h-[36px] flex items-center justify-center rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-5 py-2.5 bg-slate-950/70 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="text-slate-400">
            Showing <strong className="text-white">{transactions.length}</strong> underlying
            transaction{transactions.length === 1 ? '' : 's'}
          </span>
          <div className="flex items-center gap-4 font-mono">
            {totalDebits > 0 && (
              <span className="text-slate-200 whitespace-nowrap">
                Debits: <strong className="text-white">{formatCurrency(totalDebits)}</strong>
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
            <div className="p-8 text-center text-xs text-slate-400">No transactions to display.</div>
          ) : (
            transactions.map((tx) => (
              <div
                key={`${tx.id}-${tx.date}`}
                className="px-5 py-3 flex items-start sm:items-center justify-between gap-3 text-xs hover:bg-slate-800/35 transition"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="font-semibold text-white break-words">{tx.description}</div>
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-slate-400">
                    <span className="font-mono">{tx.date}</span>
                    <span>•</span>
                    <span>
                      {tx.card_bank} {tx.card_name} (*{tx.card_last4})
                    </span>
                    <span>•</span>
                    <span className="px-1.5 py-0.2 rounded bg-slate-800 text-slate-300 text-[10px]">
                      {tx.category_name}
                    </span>
                    {tx.bucket && (
                      <span className="px-1.5 py-0.2 rounded bg-blue-500/15 text-blue-300 text-[10px] font-mono">
                        {tx.bucket}
                      </span>
                    )}
                  </div>
                </div>
                <span
                  className={`font-mono font-bold tabular-nums whitespace-nowrap shrink-0 ${
                    tx.transaction_type === 'credit' ? 'text-emerald-400' : 'text-white'
                  }`}
                >
                  {tx.transaction_type === 'credit' ? '−' : ''}
                  {formatCurrency(tx.amount)}
                </span>
              </div>
            ))
          )}
        </div>

        <div className="px-5 py-3 border-t border-slate-800 bg-slate-950/60 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="min-h-[38px] px-4 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white transition"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}

export default function SavingsInsights({ selectedCardId, onOpenImport }) {
  const [data, setData] = useState(null);
  const [monthsWindow, setMonthsWindow] = useState(6);
  const [selectedMonth, setSelectedMonth] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [showMethodology, setShowMethodology] = useState(false);
  const [showDismissedSubs, setShowDismissedSubs] = useState(false);
  const [drilldown, setDrilldown] = useState(null);

  // Subscription inline edit state
  const [editingSubKey, setEditingSubKey] = useState(null);
  const [subForm, setSubForm] = useState({ display_name: '', cadence: 'monthly', expected_amount: '' });
  const [savingSubKey, setSavingSubKey] = useState(null);

  // Savings Target modal/form state
  const [isEditingTarget, setIsEditingTarget] = useState(false);
  const [targetForm, setTargetForm] = useState({
    monthly_target_aed: '',
    baseline_monthly_spend_aed: '',
    start_month: '',
    notes: '',
  });
  const [isSavingTarget, setIsSavingTarget] = useState(false);

  const loadInsights = useCallback(async () => {
    setIsLoading(true);
    setError('');
    try {
      const res = await api.getSavingsInsights({
        cardId: selectedCardId || null,
        months: monthsWindow,
        month: selectedMonth || null,
      });
      setData(res);
    } catch (err) {
      setError(err.message || 'Could not load Savings & Insights.');
    } finally {
      setIsLoading(false);
    }
  }, [selectedCardId, monthsWindow, selectedMonth]);

  useEffect(() => {
    loadInsights();
  }, [loadInsights]);

  const openTargetEditor = () => {
    const existing = data?.savings_target?.target;
    const suggestedBase = data?.savings_target?.suggested_baseline_monthly_spend_aed || 0;
    const defaultStart =
      existing?.start_month ||
      data?.monthly_summary?.reporting_month ||
      new Date().toISOString().slice(0, 7);
    setTargetForm({
      monthly_target_aed: existing?.monthly_target_aed ? String(existing.monthly_target_aed) : '500',
      baseline_monthly_spend_aed: existing?.baseline_monthly_spend_aed
        ? String(existing.baseline_monthly_spend_aed)
        : String(Math.max(100, Math.round(suggestedBase))),
      start_month: defaultStart,
      notes: existing?.notes || '',
    });
    setIsEditingTarget(true);
  };

  const handleSaveTarget = async (e) => {
    e.preventDefault();
    setIsSavingTarget(true);
    try {
      await api.saveSavingsTarget({
        monthly_target_aed: Number(targetForm.monthly_target_aed),
        baseline_monthly_spend_aed: Number(targetForm.baseline_monthly_spend_aed),
        start_month: targetForm.start_month,
        notes: targetForm.notes,
      });
      setIsEditingTarget(false);
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Failed to save savings target');
    } finally {
      setIsSavingTarget(false);
    }
  };

  const handleDeleteTarget = async () => {
    if (!window.confirm('Remove your active monthly savings target?')) return;
    setIsSavingTarget(true);
    try {
      await api.deleteSavingsTarget();
      setIsEditingTarget(false);
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Failed to remove target');
    } finally {
      setIsSavingTarget(false);
    }
  };

  const handleSubAction = async (sub, status) => {
    setSavingSubKey(sub.merchant_key);
    try {
      await api.updateSubscriptionOverride({
        merchant_key: sub.merchant_key,
        status,
        display_name: sub.display_name,
        cadence: sub.cadence,
        expected_amount: sub.current_amount,
      });
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Could not update subscription');
    } finally {
      setSavingSubKey(null);
    }
  };

  const handleResetSub = async (merchantKey) => {
    setSavingSubKey(merchantKey);
    try {
      await api.resetSubscriptionOverride(merchantKey);
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Could not restore subscription');
    } finally {
      setSavingSubKey(null);
    }
  };

  const startEditSub = (sub) => {
    setEditingSubKey(sub.merchant_key);
    setSubForm({
      display_name: sub.display_name || sub.merchant_key,
      cadence: sub.cadence || 'monthly',
      expected_amount: String(sub.current_amount || ''),
    });
  };

  const handleSaveSubEdit = async (e, merchantKey) => {
    e.preventDefault();
    setSavingSubKey(merchantKey);
    try {
      await api.updateSubscriptionOverride({
        merchant_key: merchantKey,
        status: 'confirmed',
        display_name: subForm.display_name,
        cadence: subForm.cadence,
        expected_amount: subForm.expected_amount ? Number(subForm.expected_amount) : undefined,
      });
      setEditingSubKey(null);
      await loadInsights();
    } catch (err) {
      alert(err.message || 'Could not save subscription correction');
    } finally {
      setSavingSubKey(null);
    }
  };

  if (isLoading && !data) {
    return (
      <div className="max-w-7xl mx-auto py-16 flex flex-col items-center justify-center gap-3 text-slate-400">
        <div className="w-8 h-8 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
        <p className="text-xs">Calculating Decimal-accurate spending insights &amp; savings...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="max-w-7xl mx-auto p-6 rounded-2xl bg-rose-950/30 border border-rose-500/35 text-rose-200 text-sm space-y-3">
        <div className="font-bold">Could not load Savings &amp; Insights</div>
        <p className="text-xs text-rose-200/80">{error}</p>
        <button
          type="button"
          onClick={loadInsights}
          className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-semibold"
        >
          Retry
        </button>
      </div>
    );
  }

  const summary = data?.monthly_summary || {};
  const comparison = data?.monthly_comparison || {};
  const meta = data?.accounting_metadata || {};
  const categoryChanges = data?.category_changes || [];
  const topMerchants = data?.top_merchants || [];
  const trendsMap = data?.spending_trends || {};
  const trendSeries = trendsMap[`${monthsWindow}m`] || trendsMap['6m'] || [];
  const subsData = data?.subscriptions || { items: [] };
  const priceIncreases = data?.subscription_price_increases || [];
  const unusualList = data?.unusual_spending || [];
  const duplicatesList = data?.possible_duplicates || [];
  const bankFees = data?.bank_fees_breakdown || { by_type: [], by_card: [], transactions: [] };
  const savingsOpp = data?.savings_opportunities || { recommendations: [] };
  const emiTimeline = data?.emi_timeline || { plans: [], monthly_schedule: [] };
  const savingsTarget = data?.savings_target || { has_target: false, tracking_history: [] };

  const visibleSubs = (subsData.items || []).filter(
    (s) => showDismissedSubs || s.status !== 'dismissed'
  );

  const hasAnyData = (summary.available_months || []).length > 0;

  return (
    <div className="max-w-7xl mx-auto space-y-6 sm:space-y-8 pb-10">
      {/* Header + Controls */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-2xl font-bold text-white tracking-tight flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-blue-400 shrink-0" />
              <span>Savings &amp; Insights</span>
            </h1>
            {summary.reporting_label && (
              <span
                className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border whitespace-nowrap ${
                  summary.is_complete
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35'
                    : 'bg-amber-500/15 text-amber-300 border-amber-500/35'
                }`}
              >
                {summary.reporting_label} • {summary.is_complete ? 'Complete Month' : 'Incomplete'}
              </span>
            )}
          </div>
          <p className="text-slate-400 text-xs sm:text-sm">
            Exact AED spending comparisons, recurring subscriptions, anomalies, bank fee audits, EMI
            completion schedule, and non-overlapping savings opportunities.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Reporting Month Picker */}
          {hasAnyData && (
            <select
              value={selectedMonth}
              onChange={(e) => setSelectedMonth(e.target.value)}
              aria-label="Select reporting month"
              className="min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-xs font-semibold text-slate-200 focus:outline-none focus:border-blue-500"
            >
              <option value="">Auto (Latest Complete Month)</option>
              {(summary.available_months || []).map((m) => (
                <option key={m.month} value={m.month}>
                  {m.label} {m.is_complete ? '' : '(Incomplete)'}
                </option>
              ))}
            </select>
          )}

          {/* 3M / 6M / 12M Trend Window */}
          <div className="inline-flex p-1 rounded-xl bg-slate-900 border border-slate-800">
            {[3, 6, 12].map((w) => (
              <button
                key={w}
                type="button"
                onClick={() => setMonthsWindow(w)}
                className={`min-h-[34px] px-3 rounded-lg text-xs font-bold transition whitespace-nowrap ${
                  monthsWindow === w
                    ? 'bg-blue-600 text-white shadow'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {w}M
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setShowMethodology((v) => !v)}
            className="inline-flex items-center gap-1.5 min-h-[40px] px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-300 transition whitespace-nowrap"
          >
            <Info className="w-3.5 h-3.5 text-blue-400" />
            <span>Methodology</span>
          </button>
        </div>
      </div>

      {/* Collapsible Accounting & Assumptions Transparency Panel */}
      {showMethodology && (
        <div className="p-4 sm:p-5 rounded-2xl bg-slate-900/95 border border-blue-500/35 space-y-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-bold text-white flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              <span>Financial Calculation Rules &amp; Active Safeguards</span>
            </h2>
            <button
              type="button"
              onClick={() => setShowMethodology(false)}
              className="text-slate-400 hover:text-white text-xs"
            >
              Hide
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
              <div className="text-[10px] uppercase font-bold text-slate-400">Arithmetic</div>
              <div className="font-mono font-bold text-white mt-0.5">
                Exact Decimal ({meta.decimal_precision || '2dp'})
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
              <div className="text-[10px] uppercase font-bold text-slate-400">
                Overlapping Imports Deduped
              </div>
              <div className="font-mono font-bold text-emerald-300 mt-0.5">
                {meta.deduplicated_overlapping_statement_rows || 0} row(s) excluded
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
              <div className="text-[10px] uppercase font-bold text-slate-400">
                Financed Purchases Excluded
              </div>
              <div className="font-mono font-bold text-purple-300 mt-0.5">
                {meta.financed_original_purchases_excluded_count || 0} (
                {formatCurrency(meta.financed_original_purchases_excluded_aed || 0)})
              </div>
            </div>
          </div>
          <ul className="list-disc list-inside space-y-1 text-slate-300">
            {(meta.assumptions || []).map((a, idx) => (
              <li key={idx}>{a}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Empty State when no statements uploaded yet */}
      {!hasAnyData ? (
        <div className="p-10 rounded-2xl bg-slate-900 border border-slate-800 text-center space-y-4">
          <div className="w-12 h-12 rounded-2xl bg-blue-500/15 border border-blue-500/30 text-blue-400 flex items-center justify-center mx-auto">
            <Sparkles className="w-6 h-6" />
          </div>
          <div className="space-y-1 max-w-md mx-auto">
            <h2 className="text-lg font-bold text-white">No statements analysed yet</h2>
            <p className="text-xs text-slate-400">
              Import your first UAE credit card statement to unlock monthly comparisons, subscription
              detection, bank fee audits, EMI completion dates, and personalised savings insights.
            </p>
          </div>
          {onOpenImport && (
            <button
              type="button"
              onClick={onOpenImport}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold shadow-lg shadow-blue-600/25 transition"
            >
              <span>Import Statement</span>
              <ChevronRight className="w-4 h-4" />
            </button>
          )}
        </div>
      ) : (
        <>
          {/* 1 & 12. Monthly Financial Summary + Monthly Spending Comparison */}
          <section className="space-y-4">
            {/* Comparison Period Context Strip */}
            <div className="p-3.5 rounded-2xl bg-slate-900/90 border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
              <div className="flex items-start sm:items-center gap-2 text-slate-300">
                <Layers className="w-4 h-4 text-blue-400 shrink-0 mt-0.5 sm:mt-0" />
                <span>{comparison.comparison_note}</span>
              </div>
              {comparison.current_month && (
                <button
                  type="button"
                  onClick={() =>
                    setDrilldown({
                      title: `${comparison.current_month.label} — All Statement Activity`,
                      subtitle: comparison.current_month.completeness_reason,
                      transactions: comparison.current_month.transactions || [],
                    })
                  }
                  className="inline-flex items-center gap-1 text-blue-400 hover:text-blue-300 font-semibold whitespace-nowrap shrink-0"
                >
                  <Receipt className="w-3.5 h-3.5" />
                  <span>Inspect {comparison.current_month.transactions?.length || 0} transactions</span>
                </button>
              )}
            </div>

            {/* 4 Executive Monthly Summary KPI Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
              {/* Net Purchasing Spend */}
              <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Net Purchasing Spend
                  </span>
                  {comparison.net_purchases_delta_pct !== null &&
                    comparison.net_purchases_delta_pct !== undefined && (
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border whitespace-nowrap ${
                          comparison.net_purchases_delta_pct > 0
                            ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                            : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                        }`}
                      >
                        {comparison.net_purchases_delta_pct > 0 ? (
                          <TrendingUp className="w-3 h-3" />
                        ) : (
                          <TrendingDown className="w-3 h-3" />
                        )}
                        {comparison.net_purchases_delta_pct > 0 ? '+' : ''}
                        {comparison.net_purchases_delta_pct}%
                      </span>
                    )}
                </div>
                <div className="text-2xl font-mono font-black text-white tabular-nums whitespace-nowrap">
                  {formatCurrency(summary.net_purchases_aed || 0)}
                </div>
                <div className="text-[11px] text-slate-400">
                  {comparison.previous_month ? (
                    <>
                      vs {comparison.previous_month.label}:{' '}
                      <span className="font-mono text-slate-200 whitespace-nowrap">
                        {formatCurrency(comparison.previous_month.net_purchases)}
                      </span>
                    </>
                  ) : (
                    <span>Excludes EMIs, bank fees &amp; card repayments</span>
                  )}
                </div>
              </div>

              {/* EMI Repayments (Principal) */}
              <div className="p-5 rounded-2xl bg-purple-950/20 border border-purple-500/30 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-purple-300">
                    EMI Principal Repayments
                  </span>
                  <CalendarClock className="w-4 h-4 text-purple-400 shrink-0" />
                </div>
                <div className="text-2xl font-mono font-black text-purple-100 tabular-nums whitespace-nowrap">
                  {formatCurrency(summary.emi_repayments_aed || 0)}
                </div>
                <div className="text-[11px] text-purple-200/75">
                  {emiTimeline.active_plans_count || 0} active plan
                  {emiTimeline.active_plans_count === 1 ? '' : 's'} • Separate from new purchases
                </div>
              </div>

              {/* Bank Interest & Fees */}
              <div className="p-5 rounded-2xl bg-rose-950/20 border border-rose-500/30 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-rose-300">
                    Interest &amp; Bank Fees
                  </span>
                  <Percent className="w-4 h-4 text-rose-400 shrink-0" />
                </div>
                <div className="text-2xl font-mono font-black text-rose-200 tabular-nums whitespace-nowrap">
                  {formatCurrency((summary.interest_aed || 0) + (summary.bank_fees_aed || 0))}
                </div>
                <div className="text-[11px] text-rose-200/75">
                  Interest {formatCurrency(summary.interest_aed || 0)} • Fees{' '}
                  {formatCurrency(summary.bank_fees_aed || 0)}
                </div>
              </div>

              {/* Estimated Savings */}
              <div className="p-5 rounded-2xl bg-emerald-950/20 border border-emerald-500/30 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
                    Est. Monthly Savings
                  </span>
                  <Lightbulb className="w-4 h-4 text-emerald-400 shrink-0" />
                </div>
                <div className="text-2xl font-mono font-black text-emerald-200 tabular-nums whitespace-nowrap">
                  {formatCurrency(savingsOpp.estimated_monthly_recurring_savings_aed || 0)}
                  <span className="text-xs font-normal text-emerald-300/80"> /mo</span>
                </div>
                <div className="text-[11px] text-emerald-200/75">
                  {savingsOpp.one_time_recoverable_savings_aed > 0 ? (
                    <span>
                      + {formatCurrency(savingsOpp.one_time_recoverable_savings_aed)} one-time
                      recoverable
                    </span>
                  ) : (
                    <span>Non-overlapping, evidence-backed estimates</span>
                  )}
                </div>
              </div>
            </div>

            {/* Statement Outflow Accounting Separation Strip + MTD Pace Card */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div
                className={`${
                  comparison.mtd_pace ? 'lg:col-span-7' : 'lg:col-span-12'
                } p-4 rounded-2xl bg-slate-900/80 border border-slate-800 grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs`}
              >
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block">
                    Total Outflow
                  </span>
                  <span className="font-mono font-bold text-white whitespace-nowrap">
                    {formatCurrency(summary.total_outflow_aed || 0)}
                  </span>
                </div>
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block">
                    Merchant Refunds
                  </span>
                  <span className="font-mono font-bold text-emerald-400 whitespace-nowrap">
                    −{formatCurrency(summary.merchant_refunds_aed || 0)}
                  </span>
                </div>
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block">
                    Subscriptions
                  </span>
                  <span className="font-mono font-bold text-indigo-300 whitespace-nowrap">
                    {formatCurrency(summary.active_subscriptions_monthly_aed || 0)}/mo
                  </span>
                </div>
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block">
                    Card Repayments
                  </span>
                  <span className="font-mono font-semibold text-slate-300 whitespace-nowrap">
                    {formatCurrency(summary.card_repayments_excluded_aed || 0)}
                  </span>
                  <span className="text-[10px] text-slate-500 block">Excluded from spend</span>
                </div>
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block">
                    Reporting Period
                  </span>
                  <span className="font-semibold text-slate-200 block">
                    {summary.reporting_label || '—'}
                  </span>
                  <span className="text-[10px] text-slate-400 block">
                    {summary.is_complete ? 'Full month' : 'Partial month'}
                  </span>
                </div>
              </div>

              {comparison.mtd_pace && (
                <div className="lg:col-span-5 p-4 rounded-2xl bg-amber-950/20 border border-amber-500/35 flex flex-col justify-between gap-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-amber-200">
                      Ongoing Month Pace ({comparison.mtd_pace.current_label})
                    </span>
                    <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-200 text-[10px] font-mono font-bold whitespace-nowrap">
                      {comparison.mtd_pace.window_label}
                    </span>
                  </div>
                  <div className="flex items-baseline justify-between gap-3 flex-wrap">
                    <div>
                      <span className="text-lg font-mono font-black text-white whitespace-nowrap">
                        {formatCurrency(comparison.mtd_pace.current_net_purchases)}
                      </span>
                      <span className="text-[11px] text-slate-400 ml-2">
                        vs {formatCurrency(comparison.mtd_pace.previous_same_period_net_purchases)}{' '}
                        same days in {comparison.mtd_pace.previous_label}
                      </span>
                    </div>
                    {comparison.mtd_pace.delta_pct !== null && (
                      <span
                        className={`font-mono font-bold ${
                          comparison.mtd_pace.delta_pct > 0 ? 'text-rose-300' : 'text-emerald-300'
                        }`}
                      >
                        {comparison.mtd_pace.delta_pct > 0 ? '+' : ''}
                        {comparison.mtd_pace.delta_pct}%
                      </span>
                    )}
                  </div>
                </div>
              )}
            </div>
          </section>

          {/* Savings Target Tracker */}
          <section className="p-5 sm:p-6 rounded-2xl bg-gradient-to-br from-slate-900 via-slate-900 to-emerald-950/25 border border-slate-800 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <Target className="w-4 h-4 text-emerald-400" />
                  <span>Monthly Savings Target &amp; Progress Tracker</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Set a monthly AED savings goal against your baseline spend — automatically tracked
                  across future statement uploads.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={openTargetEditor}
                  className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold transition whitespace-nowrap"
                >
                  {savingsTarget.has_target ? 'Edit Target' : 'Set Savings Target'}
                </button>
                {savingsTarget.has_target && (
                  <button
                    type="button"
                    onClick={handleDeleteTarget}
                    disabled={isSavingTarget}
                    className="min-h-[38px] px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-300 transition"
                  >
                    Remove
                  </button>
                )}
              </div>
            </div>

            {isEditingTarget && (
              <form
                onSubmit={handleSaveTarget}
                className="p-4 rounded-xl bg-slate-950/80 border border-emerald-500/35 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs"
              >
                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Monthly Savings Target (AED)
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="0.01"
                    required
                    value={targetForm.monthly_target_aed}
                    onChange={(e) =>
                      setTargetForm((f) => ({ ...f, monthly_target_aed: e.target.value }))
                    }
                    className="w-full min-h-[38px] px-3 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Baseline Monthly Spend (AED)
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="0.01"
                    required
                    value={targetForm.baseline_monthly_spend_aed}
                    onChange={(e) =>
                      setTargetForm((f) => ({ ...f, baseline_monthly_spend_aed: e.target.value }))
                    }
                    className="w-full min-h-[38px] px-3 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Track From Month (YYYY-MM)
                  </label>
                  <input
                    type="month"
                    required
                    value={targetForm.start_month}
                    onChange={(e) => setTargetForm((f) => ({ ...f, start_month: e.target.value }))}
                    className="w-full min-h-[38px] px-3 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono"
                  />
                </div>
                <div className="flex items-end gap-2">
                  <button
                    type="submit"
                    disabled={isSavingTarget}
                    className="flex-1 min-h-[38px] px-4 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-bold transition"
                  >
                    {isSavingTarget ? 'Saving...' : 'Save Goal'}
                  </button>
                  <button
                    type="button"
                    onClick={() => setIsEditingTarget(false)}
                    className="min-h-[38px] px-3 rounded-lg bg-slate-800 text-slate-300 hover:text-white"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}

            {savingsTarget.has_target && savingsTarget.target && (
              <div className="space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                  <div className="p-3.5 rounded-xl bg-slate-950/75 border border-slate-800">
                    <span className="text-[10px] uppercase font-bold text-slate-400 block">
                      Target / Baseline
                    </span>
                    <span className="font-mono font-bold text-white whitespace-nowrap block mt-0.5">
                      Save {formatCurrency(savingsTarget.target.monthly_target_aed)}/mo
                    </span>
                    <span className="text-[11px] text-slate-400">
                      vs {formatCurrency(savingsTarget.target.baseline_monthly_spend_aed)} baseline
                    </span>
                  </div>
                  <div className="p-3.5 rounded-xl bg-slate-950/75 border border-slate-800">
                    <span className="text-[10px] uppercase font-bold text-slate-400 block">
                      Cumulative Saved (Complete Months)
                    </span>
                    <span
                      className={`font-mono font-black text-base whitespace-nowrap block mt-0.5 ${
                        savingsTarget.cumulative_saved_aed >= 0
                          ? 'text-emerald-300'
                          : 'text-rose-300'
                      }`}
                    >
                      {formatCurrency(savingsTarget.cumulative_saved_aed)}
                    </span>
                  </div>
                  <div className="p-3.5 rounded-xl bg-slate-950/75 border border-slate-800">
                    <span className="text-[10px] uppercase font-bold text-slate-400 block">
                      Months Goal Achieved
                    </span>
                    <span className="font-mono font-black text-base text-white block mt-0.5">
                      {savingsTarget.months_met_target} / {savingsTarget.months_tracked}
                    </span>
                  </div>
                </div>

                {(savingsTarget.tracking_history || []).length > 0 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                    {savingsTarget.tracking_history.map((m) => (
                      <div
                        key={m.month}
                        className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 space-y-2 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-bold text-white">
                            {m.label}
                            {!m.is_complete && (
                              <span className="ml-1.5 text-[10px] text-amber-300 font-normal">
                                (Day 1–{m.days_covered} prorated)
                              </span>
                            )}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                              m.met_target
                                ? 'bg-emerald-500/20 text-emerald-300'
                                : 'bg-slate-800 text-slate-300'
                            }`}
                          >
                            {m.met_target ? 'Goal Met' : `${m.progress_pct}%`}
                          </span>
                        </div>
                        <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              m.met_target ? 'bg-emerald-400' : 'bg-blue-500'
                            }`}
                            style={{ width: `${Math.min(100, Math.max(0, m.progress_pct))}%` }}
                          />
                        </div>
                        <div className="flex items-center justify-between text-[11px] text-slate-400 font-mono">
                          <span>Actual: {formatCurrency(m.actual_spend_aed)}</span>
                          <span className={m.saved_aed >= 0 ? 'text-emerald-300' : 'text-rose-300'}>
                            {m.saved_aed >= 0 ? '+' : ''}
                            {formatCurrency(m.saved_aed)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* 10. Personalised Savings Opportunities (Zero Fabrication + Non-Overlapping) */}
          <section className="p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
                  <Lightbulb className="w-4 h-4 text-emerald-400" />
                  <span>Personalised Savings Opportunities</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  {savingsOpp.double_count_protection} All figures are clearly labeled estimates
                  derived strictly from your imported transactions.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
                <span className="px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 font-bold whitespace-nowrap">
                  Est. {formatCurrency(savingsOpp.estimated_monthly_recurring_savings_aed || 0)}/mo
                  ({formatCurrency(savingsOpp.estimated_annual_recurring_savings_aed || 0)}/yr)
                </span>
                {savingsOpp.one_time_recoverable_savings_aed > 0 && (
                  <span className="px-2.5 py-1 rounded-lg bg-amber-500/15 border border-amber-500/30 text-amber-200 font-bold whitespace-nowrap">
                    One-Time: {formatCurrency(savingsOpp.one_time_recoverable_savings_aed)}
                  </span>
                )}
              </div>
            </div>

            {savingsOpp.recommendations.length === 0 ? (
              <div className="p-5 rounded-xl bg-emerald-950/20 border border-emerald-500/30 flex items-center gap-3 text-xs text-emerald-200">
                <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                <span>
                  No avoidable bank fees, interest charges, duplicate charges, or budget overruns
                  detected in this reporting window. CardWise never fabricates savings.
                </span>
              </div>
            ) : (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {savingsOpp.recommendations.map((rec) => {
                  const isOneTime = rec.kind === 'one_time_recoverable';
                  return (
                    <div
                      key={rec.id}
                      className="p-4 sm:p-5 rounded-2xl bg-slate-950/80 border border-slate-800 flex flex-col justify-between space-y-3.5"
                    >
                      <div className="space-y-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                              {rec.category} •{' '}
                              {isOneTime ? 'One-Time Recoverable' : 'Estimated Recurring'}
                            </span>
                            <h3 className="text-sm font-bold text-white mt-0.5">{rec.title}</h3>
                          </div>
                          <div className="text-right shrink-0">
                            <span className="px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 font-mono font-black text-xs whitespace-nowrap inline-block">
                              {isOneTime
                                ? formatCurrency(rec.one_time_savings_aed)
                                : `${formatCurrency(rec.estimated_monthly_savings_aed)}/mo`}
                            </span>
                            {!isOneTime && (
                              <span className="text-[10px] text-slate-400 font-mono block mt-0.5 whitespace-nowrap">
                                {formatCurrency(rec.estimated_annual_savings_aed)}/yr est.
                              </span>
                            )}
                          </div>
                        </div>

                        <p className="text-xs text-slate-300 leading-relaxed">{rec.explanation}</p>

                        <div className="p-2.5 rounded-xl bg-slate-900 border border-slate-800 text-[11px] font-mono text-slate-300">
                          <span className="text-slate-500 uppercase font-sans font-bold text-[10px] block mb-0.5">
                            Calculation
                          </span>
                          {rec.calculation}
                        </div>

                        <div className="text-[11px] text-slate-400 space-y-1">
                          <span className="text-[10px] uppercase font-bold text-slate-500 block">
                            Assumptions
                          </span>
                          <ul className="list-disc list-inside space-y-0.5">
                            {(rec.assumptions || []).map((a, idx) => (
                              <li key={idx}>{a}</li>
                            ))}
                          </ul>
                        </div>

                        <div className="p-2.5 rounded-xl bg-blue-950/30 border border-blue-500/25 text-[11px] text-blue-200">
                          <strong className="text-blue-300">Suggested action:</strong>{' '}
                          {rec.suggested_action}
                        </div>
                      </div>

                      <div className="pt-1 flex justify-end">
                        <button
                          type="button"
                          onClick={() =>
                            setDrilldown({
                              title: rec.title,
                              subtitle: rec.calculation,
                              transactions: rec.transactions || [],
                            })
                          }
                          className="inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-blue-300 transition"
                        >
                          <Receipt className="w-3.5 h-3.5" />
                          <span>View {rec.transactions?.length || 0} underlying transactions</span>
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* 4. Spending Trends over 3, 6 & 12 Months */}
          <section className="p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="text-base sm:text-lg font-bold text-white">
                  Spending Trends ({monthsWindow} Months)
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Separated into Net Purchasing Spend, EMI Repayments, and Bank Interest &amp; Fees
                  (card repayments excluded)
                </p>
              </div>
              <div className="inline-flex p-1 rounded-xl bg-slate-950 border border-slate-800 self-start">
                {[3, 6, 12].map((w) => (
                  <button
                    key={w}
                    type="button"
                    onClick={() => setMonthsWindow(w)}
                    className={`min-h-[32px] px-3 rounded-lg text-xs font-bold transition ${
                      monthsWindow === w ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    {w} Months
                  </button>
                ))}
              </div>
            </div>

            <div className="h-64 w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={trendSeries.map((r) => ({
                    ...r,
                    chartLabel: r.is_complete ? r.label : `${r.label}*`,
                  }))}
                  margin={{ top: 10, right: 10, left: -8, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis
                    dataKey="chartLabel"
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v) => (v >= 1000 ? `${(v / 1000).toFixed(1)}k` : String(v))}
                  />
                  <Tooltip content={<ChartTooltip />} cursor={{ fill: 'rgba(59,130,246,0.08)' }} />
                  <Legend wrapperStyle={{ fontSize: 11, color: '#cbd5e1' }} />
                  <Bar
                    dataKey="net_purchases"
                    name="Net Purchases"
                    stackId="a"
                    fill="#3b82f6"
                    isAnimationActive={false}
                  />
                  <Bar
                    dataKey="emi_repayments"
                    name="EMI Principal"
                    stackId="a"
                    fill="#a855f7"
                    isAnimationActive={false}
                  />
                  <Bar
                    dataKey="interest_and_fees"
                    name="Interest & Fees"
                    stackId="a"
                    fill="#f43f5e"
                    radius={[4, 4, 0, 0]}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
            {trendSeries.some((r) => !r.is_complete) && (
              <p className="text-[11px] text-amber-300/85">
                * Indicates an incomplete month (ongoing or partial statement coverage).
              </p>
            )}
          </section>

          {/* 2 & 3. Category-Level Spending Changes + Top 10 Merchants */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Category-Level Spending Changes */}
            <div className="lg:col-span-6 p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
              <div>
                <h2 className="text-base font-bold text-white">Category-Level Spending Changes</h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  {comparison.current_month?.label || 'Current'} vs{' '}
                  {comparison.previous_month?.label || 'Prior Month'} (net of merchant refunds)
                </p>
              </div>

              {categoryChanges.length === 0 ? (
                <p className="text-xs text-slate-400">No category spending data in this period.</p>
              ) : (
                <div className="divide-y divide-slate-800/80 rounded-xl bg-slate-950/70 border border-slate-800">
                  {categoryChanges.map((cat) => (
                    <div
                      key={cat.category_name}
                      className="p-3.5 flex items-center justify-between gap-3 text-xs"
                    >
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span
                            className="w-2.5 h-2.5 rounded-full shrink-0"
                            style={{ backgroundColor: cat.color }}
                          />
                          <span className="font-bold text-white truncate">{cat.category_name}</span>
                          {cat.direction === 'up' && (
                            <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-rose-500/15 text-rose-300 text-[10px] font-bold">
                              <TrendingUp className="w-2.5 h-2.5" />
                              {cat.delta_pct !== null ? `+${cat.delta_pct}%` : 'Up'}
                            </span>
                          )}
                          {cat.direction === 'down' && (
                            <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-emerald-500/15 text-emerald-300 text-[10px] font-bold">
                              <TrendingDown className="w-2.5 h-2.5" />
                              {cat.delta_pct !== null ? `${cat.delta_pct}%` : 'Down'}
                            </span>
                          )}
                          {cat.direction === 'new' && (
                            <span className="px-1.5 py-0.2 rounded bg-blue-500/15 text-blue-300 text-[10px] font-bold">
                              New
                            </span>
                          )}
                          {cat.direction === 'flat' && (
                            <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded bg-slate-800 text-slate-400 text-[10px]">
                              <Minus className="w-2.5 h-2.5" /> Flat
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 font-mono">
                          Prev: {formatCurrency(cat.previous_amount)} •{' '}
                          <span
                            className={
                              cat.delta_amount > 0
                                ? 'text-rose-300'
                                : cat.delta_amount < 0
                                ? 'text-emerald-300'
                                : 'text-slate-400'
                            }
                          >
                            {cat.delta_amount > 0 ? '+' : ''}
                            {formatCurrency(cat.delta_amount)}
                          </span>
                        </div>
                      </div>

                      <div className="text-right shrink-0 space-y-1">
                        <div className="font-mono font-bold text-white whitespace-nowrap">
                          {formatCurrency(cat.current_amount)}
                        </div>
                        {cat.transactions?.length > 0 && (
                          <button
                            type="button"
                            onClick={() =>
                              setDrilldown({
                                title: `${cat.category_name} — ${comparison.current_month?.label || ''}`,
                                subtitle: `Current: ${formatCurrency(cat.current_amount)} vs Previous: ${formatCurrency(cat.previous_amount)}`,
                                transactions: cat.transactions,
                              })
                            }
                            className="text-[10px] font-semibold text-blue-400 hover:text-blue-300 underline"
                          >
                            {cat.transaction_count} tx{cat.transaction_count === 1 ? '' : 's'}
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Top 10 Merchants */}
            <div className="lg:col-span-6 p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <Store className="w-4 h-4 text-blue-400" />
                  <span>Top 10 Merchants ({monthsWindow}M Net Spend)</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Normalized across UAE branch locations with merchant refunds netted
                </p>
              </div>

              {topMerchants.length === 0 ? (
                <p className="text-xs text-slate-400">No merchant spending in this window.</p>
              ) : (
                <div className="divide-y divide-slate-800/80 rounded-xl bg-slate-950/70 border border-slate-800">
                  {topMerchants.map((m, idx) => {
                    const maxSpend = topMerchants[0]?.net_spend || 1;
                    const barPct = Math.max(5, Math.round((m.net_spend / maxSpend) * 100));
                    return (
                      <div key={m.merchant} className="p-3.5 space-y-1.5 text-xs">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span className="text-[10px] font-mono font-bold text-slate-500">
                                #{idx + 1}
                              </span>
                              <span className="font-bold text-white truncate">{m.merchant}</span>
                              <span className="px-1.5 py-0.2 rounded bg-slate-800 text-slate-300 text-[10px]">
                                {m.category}
                              </span>
                            </div>
                            <div className="text-[11px] text-slate-400 mt-0.5">
                              {m.transaction_count} tx{m.transaction_count === 1 ? '' : 's'} • Avg{' '}
                              {formatCurrency(m.avg_ticket)}
                              {m.refunds > 0 && (
                                <span className="text-emerald-400 ml-1.5">
                                  (−{formatCurrency(m.refunds)} refunded)
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <span className="font-mono font-bold text-white whitespace-nowrap block">
                              {formatCurrency(m.net_spend)}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                setDrilldown({
                                  title: `${m.merchant} — Transactions`,
                                  subtitle: `Net spend: ${formatCurrency(m.net_spend)} (${m.share_pct}% share)`,
                                  transactions: m.transactions || [],
                                })
                              }
                              className="text-[10px] font-semibold text-blue-400 hover:text-blue-300 underline"
                            >
                              {m.share_pct}% • View
                            </button>
                          </div>
                        </div>
                        <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-blue-600 to-indigo-400"
                            style={{ width: `${barPct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </section>

          {/* 5 & 6. Recurring Subscriptions & Subscription Price Increase Detection */}
          <section className="p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
                  <Repeat className="w-4 h-4 text-indigo-400" />
                  <span>Recurring Subscriptions &amp; Price Increases</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Detects monthly, quarterly, and annual patterns — confirm, dismiss, or correct any
                  subscription.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="px-2.5 py-1 rounded-lg bg-indigo-500/15 border border-indigo-500/35 text-indigo-200 font-mono font-bold whitespace-nowrap">
                  {subsData.active_count || 0} active •{' '}
                  {formatCurrency(subsData.total_monthly_equivalent_aed || 0)}/mo
                </span>
                {subsData.dismissed_count > 0 && (
                  <button
                    type="button"
                    onClick={() => setShowDismissedSubs((v) => !v)}
                    className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 font-semibold transition"
                  >
                    {showDismissedSubs
                      ? 'Hide Dismissed'
                      : `Show Dismissed (${subsData.dismissed_count})`}
                  </button>
                )}
              </div>
            </div>

            {/* Price Increase Alert Strip */}
            {priceIncreases.length > 0 && (
              <div className="p-4 rounded-xl bg-amber-950/25 border border-amber-500/40 space-y-2.5">
                <div className="text-xs font-bold text-amber-200 flex items-center gap-1.5">
                  <ArrowUpRight className="w-4 h-4 text-amber-400" />
                  <span>
                    {priceIncreases.length} Subscription Price Increase
                    {priceIncreases.length === 1 ? '' : 's'} Detected
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                  {priceIncreases.map((inc) => (
                    <div
                      key={inc.merchant_key}
                      className="p-3 rounded-xl bg-slate-950/80 border border-amber-500/25 flex items-center justify-between gap-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="font-bold text-white truncate">{inc.display_name}</div>
                        <div className="text-[11px] text-amber-200/85 font-mono">
                          {formatCurrency(inc.previous_amount)} →{' '}
                          {formatCurrency(inc.current_amount)} (+{inc.increase_pct}%)
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <span className="font-mono font-bold text-amber-300 whitespace-nowrap block">
                          +{formatCurrency(inc.annualized_extra_aed)}/yr
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setDrilldown({
                              title: `${inc.display_name} — Price Increase`,
                              subtitle: `Effective ${inc.effective_date}`,
                              transactions: inc.transactions || [],
                            })
                          }
                          className="text-[10px] text-blue-400 hover:text-blue-300 underline"
                        >
                          Compare txs
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {visibleSubs.length === 0 ? (
              <div className="p-6 rounded-xl bg-slate-950/60 border border-slate-800 text-center text-xs text-slate-400">
                No recurring subscriptions detected yet. Upload at least 2 months of statements to
                detect monthly, quarterly, and annual subscriptions.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                {visibleSubs.map((sub) => {
                  const isEditing = editingSubKey === sub.merchant_key;
                  const isBusy = savingSubKey === sub.merchant_key;
                  const confCls =
                    sub.confidence === 'high'
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35'
                      : sub.confidence === 'medium'
                      ? 'bg-amber-500/15 text-amber-300 border-amber-500/35'
                      : 'bg-slate-800 text-slate-300 border-slate-700';
                  return (
                    <div
                      key={sub.merchant_key}
                      className={`p-4 rounded-xl border space-y-3 text-xs ${
                        sub.status === 'dismissed'
                          ? 'bg-slate-950/40 border-slate-800/70 opacity-65'
                          : 'bg-slate-950/80 border-slate-800'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0 space-y-1">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="font-bold text-white text-sm truncate">
                              {sub.display_name}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300 text-[10px] font-bold uppercase">
                              {sub.cadence}
                            </span>
                            <span
                              className={`px-1.5 py-0.5 rounded text-[10px] font-bold border ${confCls}`}
                            >
                              {sub.confidence} ({sub.confidence_score}%)
                            </span>
                            {sub.status === 'confirmed' && (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-bold">
                                Confirmed
                              </span>
                            )}
                            {sub.status === 'dismissed' && (
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 text-[10px] font-bold">
                                Dismissed
                              </span>
                            )}
                          </div>
                          <p className="text-[11px] text-slate-400">{sub.confidence_reason}</p>
                          <p className="text-[11px] text-slate-500">
                            Last: {sub.last_charge_date} • Next est: {sub.next_expected_date}
                          </p>
                        </div>

                        <div className="text-right shrink-0">
                          <span className="font-mono font-black text-white text-sm whitespace-nowrap block">
                            {formatCurrency(sub.current_amount)}
                          </span>
                          <span className="font-mono text-[10px] text-indigo-300 whitespace-nowrap block">
                            {formatCurrency(sub.monthly_equivalent_aed)}/mo
                          </span>
                        </div>
                      </div>

                      {isEditing ? (
                        <form
                          onSubmit={(e) => handleSaveSubEdit(e, sub.merchant_key)}
                          className="p-3 rounded-lg bg-slate-900 border border-slate-700 space-y-2"
                        >
                          <input
                            type="text"
                            required
                            value={subForm.display_name}
                            onChange={(e) =>
                              setSubForm((f) => ({ ...f, display_name: e.target.value }))
                            }
                            placeholder="Subscription name"
                            className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-white"
                          />
                          <div className="grid grid-cols-2 gap-2">
                            <select
                              value={subForm.cadence}
                              onChange={(e) =>
                                setSubForm((f) => ({ ...f, cadence: e.target.value }))
                              }
                              className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-white"
                            >
                              <option value="monthly">Monthly</option>
                              <option value="quarterly">Quarterly</option>
                              <option value="annual">Annual</option>
                            </select>
                            <input
                              type="number"
                              step="0.01"
                              min="1"
                              value={subForm.expected_amount}
                              onChange={(e) =>
                                setSubForm((f) => ({ ...f, expected_amount: e.target.value }))
                              }
                              placeholder="AED amount"
                              className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-white font-mono"
                            />
                          </div>
                          <div className="flex justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setEditingSubKey(null)}
                              className="px-2.5 py-1 rounded bg-slate-800 text-slate-300"
                            >
                              Cancel
                            </button>
                            <button
                              type="submit"
                              disabled={isBusy}
                              className="px-3 py-1 rounded bg-blue-600 text-white font-semibold"
                            >
                              Save
                            </button>
                          </div>
                        </form>
                      ) : (
                        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-slate-800/70">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {sub.status !== 'confirmed' && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleSubAction(sub, 'confirmed')}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/30 text-emerald-300 font-semibold transition"
                              >
                                <CheckCircle2 className="w-3 h-3" />
                                <span>Confirm</span>
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => startEditSub(sub)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold transition"
                            >
                              <Edit2 className="w-3 h-3" />
                              <span>Edit</span>
                            </button>
                            {sub.status !== 'dismissed' ? (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleSubAction(sub, 'dismissed')}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-rose-950/60 hover:text-rose-300 text-slate-400 font-semibold transition"
                              >
                                <XCircle className="w-3 h-3" />
                                <span>Dismiss</span>
                              </button>
                            ) : (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleResetSub(sub.merchant_key)}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-blue-300 font-semibold transition"
                              >
                                <RotateCcw className="w-3 h-3" />
                                <span>Restore</span>
                              </button>
                            )}
                          </div>

                          <button
                            type="button"
                            onClick={() =>
                              setDrilldown({
                                title: `${sub.display_name} — Billing History`,
                                subtitle: `${sub.charge_count} recurring charges (${sub.cadence})`,
                                transactions: sub.transactions || [],
                              })
                            }
                            className="text-[11px] font-semibold text-blue-400 hover:text-blue-300 underline"
                          >
                            {sub.charge_count} charges
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* 7 & 8. Unusual Spending + Possible Duplicate Transactions */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Unusual Spending Detection */}
            <div className="lg:col-span-6 p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-400" />
                  <span>Unusual Spending Detection</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Outlier transactions and category spikes compared against your own history
                </p>
              </div>

              {unusualList.length === 0 ? (
                <div className="p-5 rounded-xl bg-slate-950/60 border border-slate-800 text-xs text-slate-400">
                  No unusual spending spikes or outlier charges detected in{' '}
                  {summary.reporting_label || 'the current period'}.
                </div>
              ) : (
                <div className="space-y-3">
                  {unusualList.map((u) => (
                    <div
                      key={u.id}
                      className="p-3.5 rounded-xl bg-slate-950/80 border border-amber-500/25 space-y-2 text-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <span
                            className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-bold uppercase mb-1 ${
                              u.severity === 'high'
                                ? 'bg-rose-500/20 text-rose-300'
                                : 'bg-amber-500/20 text-amber-300'
                            }`}
                          >
                            {u.severity} • {u.kind === 'category_spike' ? 'Category Spike' : 'Outlier Charge'}
                          </span>
                          <h3 className="font-bold text-white">{u.title}</h3>
                        </div>
                        <span className="font-mono font-black text-amber-200 whitespace-nowrap shrink-0">
                          {formatCurrency(u.amount)}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-300">{u.explanation}</p>
                      <button
                        type="button"
                        onClick={() =>
                          setDrilldown({
                            title: u.title,
                            subtitle: u.explanation,
                            transactions: u.transactions || [],
                          })
                        }
                        className="text-[11px] font-semibold text-blue-400 hover:text-blue-300 underline"
                      >
                        Inspect {u.transactions?.length || 0} transaction
                        {u.transactions?.length === 1 ? '' : 's'}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Possible Duplicate Transactions */}
            <div className="lg:col-span-6 p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <Copy className="w-4 h-4 text-rose-400" />
                  <span>Possible Duplicate Transactions</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Flags overlapping statement imports (auto-excluded) and repeat same-day / near-date
                  charges
                </p>
              </div>

              {duplicatesList.length === 0 ? (
                <div className="p-5 rounded-xl bg-slate-950/60 border border-slate-800 text-xs text-slate-400">
                  No duplicate charges or overlapping statement imports found.
                </div>
              ) : (
                <div className="space-y-3">
                  {duplicatesList.map((dup) => (
                    <div
                      key={dup.group_key}
                      className="p-3.5 rounded-xl bg-slate-950/80 border border-rose-500/25 space-y-2 text-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-1.5 flex-wrap mb-1">
                            <span
                              className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase ${
                                dup.excluded_from_totals
                                  ? 'bg-blue-500/20 text-blue-300'
                                  : dup.confidence === 'high'
                                  ? 'bg-rose-500/20 text-rose-300'
                                  : 'bg-amber-500/20 text-amber-300'
                              }`}
                            >
                              {dup.excluded_from_totals
                                ? 'Auto-Excluded Overlap'
                                : `${dup.confidence} confidence`}
                            </span>
                            <span className="font-bold text-white">{dup.merchant}</span>
                          </div>
                          <p className="text-[11px] text-slate-300">{dup.explanation}</p>
                        </div>
                        <span className="font-mono font-black text-rose-300 whitespace-nowrap shrink-0">
                          {formatCurrency(dup.amount)}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          setDrilldown({
                            title: `Possible Duplicate — ${dup.merchant}`,
                            subtitle: dup.explanation,
                            transactions: dup.transactions || [],
                          })
                        }
                        className="text-[11px] font-semibold text-blue-400 hover:text-blue-300 underline"
                      >
                        Compare {dup.transactions?.length || 0} transactions
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          {/* 9 & 11. Bank Fee & Interest Breakdown + EMI Completion Timeline */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Bank Fee & Interest Breakdown */}
            <div className="lg:col-span-6 p-5 sm:p-6 rounded-2xl bg-rose-950/10 border border-rose-500/30 space-y-4">
              <div className="flex items-start justify-between gap-2 flex-wrap">
                <div>
                  <h2 className="text-base font-bold text-white flex items-center gap-2">
                    <Percent className="w-4 h-4 text-rose-400" />
                    <span>Bank Fee &amp; Interest Breakdown ({monthsWindow}M)</span>
                  </h2>
                  <p className="text-xs text-rose-200/75 mt-0.5">
                    Gross {formatCurrency(bankFees.gross_charges || 0)} − Waivers{' '}
                    {formatCurrency(bankFees.waivers_and_reversals || 0)} = Net{' '}
                    {formatCurrency(bankFees.net_charges || 0)}
                  </p>
                </div>
                <span className="px-2.5 py-1 rounded-lg bg-rose-500/20 border border-rose-500/35 font-mono font-bold text-xs text-rose-200 whitespace-nowrap">
                  {formatCurrency(bankFees.net_charges || 0)}
                </span>
              </div>

              {(bankFees.by_type || []).length === 0 ? (
                <div className="p-5 rounded-xl bg-slate-950/70 border border-slate-800 text-xs text-emerald-300">
                  Zero bank interest or fee charges recorded in this {monthsWindow}-month window.
                </div>
              ) : (
                <div className="divide-y divide-rose-500/15 rounded-xl bg-slate-950/80 border border-rose-500/25">
                  {bankFees.by_type.map((row) => (
                    <div
                      key={row.subtype}
                      className="p-3.5 flex items-center justify-between gap-3 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="font-bold text-white">{row.label}</div>
                        <div className="text-[11px] text-slate-400">
                          {row.count} item{row.count === 1 ? '' : 's'} • {row.share_pct}% of bank
                          charges
                          {row.waivers_amount > 0 && (
                            <span className="text-emerald-400 ml-1.5">
                              (−{formatCurrency(row.waivers_amount)} waived)
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <span className="font-mono font-bold text-rose-300 whitespace-nowrap block">
                          {formatCurrency(row.net_amount)}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setDrilldown({
                              title: row.label,
                              subtitle: `Net charges across ${monthsWindow}M window`,
                              transactions: row.transactions || [],
                            })
                          }
                          className="text-[10px] text-blue-400 hover:text-blue-300 underline"
                        >
                          View txs
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* EMI Completion Timeline */}
            <div className="lg:col-span-6 p-5 sm:p-6 rounded-2xl bg-purple-950/10 border border-purple-500/30 space-y-4">
              <div className="flex items-start justify-between gap-2 flex-wrap">
                <div>
                  <h2 className="text-base font-bold text-white flex items-center gap-2">
                    <CalendarClock className="w-4 h-4 text-purple-400" />
                    <span>EMI Completion Timeline</span>
                  </h2>
                  <p className="text-xs text-purple-200/75 mt-0.5">
                    {emiTimeline.debt_free_label
                      ? `All tracked plans finish by ${emiTimeline.debt_free_label} • Remaining: ${formatCurrency(
                          emiTimeline.total_remaining_principal_aed || 0
                        )}`
                      : 'Projected installment payoff dates and monthly cash-flow release'}
                  </p>
                </div>
                <span className="px-2.5 py-1 rounded-lg bg-purple-500/20 border border-purple-500/35 font-mono font-bold text-xs text-purple-200 whitespace-nowrap">
                  {formatCurrency(emiTimeline.total_monthly_emi_aed || 0)}/mo
                </span>
              </div>

              {(emiTimeline.monthly_schedule || []).length > 0 && (
                <div className="h-44 w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart
                      data={emiTimeline.monthly_schedule}
                      margin={{ top: 8, right: 8, left: -12, bottom: 0 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                      <XAxis
                        dataKey="label"
                        tick={{ fill: '#94a3b8', fontSize: 10 }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <YAxis
                        tick={{ fill: '#94a3b8', fontSize: 10 }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <Tooltip content={<ChartTooltip />} />
                      <Area
                        type="stepAfter"
                        dataKey="total_emi_aed"
                        name="Projected Monthly EMI"
                        stroke="#a855f7"
                        fill="#a855f7"
                        fillOpacity={0.2}
                        strokeWidth={2}
                        isAnimationActive={false}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}

              {(emiTimeline.plans || []).length === 0 ? (
                <div className="p-5 rounded-xl bg-slate-950/70 border border-slate-800 text-xs text-slate-400">
                  No active EMI or installment plans detected across your cards.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {emiTimeline.plans.map((plan) => (
                    <div
                      key={plan.plan_key}
                      className="p-3.5 rounded-xl bg-slate-950/80 border border-purple-500/25 space-y-2 text-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            {plan.current_installment && plan.total_installments && (
                              <span className="px-1.5 py-0.5 rounded bg-purple-500/20 border border-purple-500/35 text-purple-200 font-mono text-[10px] font-bold">
                                EMI {plan.current_installment}/{plan.total_installments}
                              </span>
                            )}
                            <span className="text-[10px] text-slate-400">{plan.card_name}</span>
                          </div>
                          <div className="font-bold text-white mt-1 break-words">{plan.title}</div>
                        </div>
                        <div className="text-right shrink-0">
                          <span className="font-mono font-bold text-purple-200 whitespace-nowrap block">
                            {formatCurrency(plan.monthly_amount)}/mo
                          </span>
                          <span className="text-[10px] text-slate-400 whitespace-nowrap block">
                            Ends {plan.estimated_completion_label}
                          </span>
                        </div>
                      </div>
                      {plan.progress_pct !== null && (
                        <div className="space-y-1">
                          <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                            <div
                              className="h-full rounded-full bg-gradient-to-r from-purple-500 to-indigo-400"
                              style={{ width: `${plan.progress_pct}%` }}
                            />
                          </div>
                          <div className="flex items-center justify-between text-[10px] text-slate-400">
                            <span>
                              {plan.remaining_installments} installment
                              {plan.remaining_installments === 1 ? '' : 's'} remaining
                            </span>
                            <div className="flex items-center gap-3">
                              {plan.remaining_principal_aed !== null && (
                                <span className="font-mono">
                                  Left: {formatCurrency(plan.remaining_principal_aed)}
                                </span>
                              )}
                              <button
                                type="button"
                                onClick={() =>
                                  setDrilldown({
                                    title: plan.title,
                                    subtitle: `Completion: ${plan.estimated_completion_label}`,
                                    transactions: plan.transactions || [],
                                  })
                                }
                                className="text-blue-400 hover:text-blue-300 underline font-semibold"
                              >
                                History
                              </button>
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </>
      )}

      {/* Underlying Transactions Drill-down Modal */}
      <TransactionDrilldownModal modalState={drilldown} onClose={() => setDrilldown(null)} />
    </div>
  );
}
