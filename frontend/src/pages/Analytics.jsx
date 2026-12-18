import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  BarChart3,
  PieChart as PieIcon,
  TrendingUp,
  Store,
  CreditCard,
  Info,
  ChevronDown,
  ChevronUp,
  ArrowLeftRight,
  Download,
  FileText,
  Calendar,
  AlertTriangle,
  RefreshCw,
  UploadCloud,
  Sparkles,
  ArrowRight,
} from 'lucide-react';
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
} from 'recharts';
import { api } from '../services/api';
import CategoryBadge from '../components/CategoryBadge';
import CategoryDetailModal from '../components/CategoryDetailModal';
import PeriodCompareModal from '../components/PeriodCompareModal';
import SpendingCalendarHeatmap from '../components/SpendingCalendarHeatmap';
import MerchantHistoryModal from '../components/MerchantHistoryModal';
import { GLOBAL_DATE_PRESETS, formatAed } from '../utils/dateRange';

const TABS = [
  { id: 'overview', label: 'Overview', icon: TrendingUp },
  { id: 'categories', label: 'Categories', icon: BarChart3 },
  { id: 'merchants', label: 'Merchants', icon: Store },
  { id: 'by_card', label: 'By Card', icon: CreditCard },
];

const ATTRIBUTE_OPTIONS = [
  { id: 'all', label: 'All Purchases' },
  { id: 'regular', label: 'Regular Spending' },
  { id: 'one_time', label: 'One-Time Expenses' },
  { id: 'annual', label: 'Annual Expenses' },
  { id: 'business', label: 'Business Expenses' },
  { id: 'reimbursable', label: 'Reimbursable Expenses' },
];

const TREND_MODES = [
  { id: 'purchases', label: 'Purchases' },
  { id: 'total_charges', label: 'Total Charges' },
  { id: 'payments', label: 'Payments' },
  { id: 'compare', label: 'Charges vs Payments' },
];

const MERCHANT_VIEWS = [
  { id: 'highest_spending', label: 'Highest Spending' },
  { id: 'most_frequent', label: 'Most Frequent' },
  { id: 'largest_purchases', label: 'Largest Purchases' },
];

const CARD_SORT_OPTIONS = [
  { id: 'highest_expenditure', label: 'Highest Expenditure' },
  { id: 'highest_frequency', label: 'Most Frequent' },
  { id: 'highest_interest', label: 'Highest Interest' },
  { id: 'highest_fees', label: 'Highest Bank Fees' },
  { id: 'lowest_usage', label: 'Lowest Recorded Usage' },
];

function SkeletonLoader() {
  return (
    <div className="space-y-5 animate-pulse" aria-label="Loading analytics data">
      <div className="h-28 rounded-2xl bg-slate-900 border border-slate-800" />
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="h-28 rounded-2xl bg-slate-900 border border-slate-800" />
        <div className="h-28 rounded-2xl bg-slate-900 border border-slate-800" />
        <div className="h-28 rounded-2xl bg-slate-900 border border-slate-800" />
        <div className="h-28 rounded-2xl bg-slate-900 border border-slate-800" />
      </div>
      <div className="h-72 rounded-2xl bg-slate-900 border border-slate-800" />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="h-64 rounded-2xl bg-slate-900 border border-slate-800" />
        <div className="h-64 rounded-2xl bg-slate-900 border border-slate-800" />
      </div>
    </div>
  );
}

export default function Analytics({
  selectedCardId,
  dateRange,
  onChangeDateRange,
  hideAmounts = false,
  onInspectTransactions,
  setActiveTab: navigateAppTab,
  onCategoriesUpdated,
}) {
  const [activeSubTab, setActiveSubTab] = useState('overview');
  const [metricMode, setMetricMode] = useState('purchases_only'); // purchases_only | all_charges
  const [includeCurrentMonth, setIncludeCurrentMonth] = useState(false); // Complete Months Only default
  const [spendingAttribute, setSpendingAttribute] = useState('all');
  const [merchantSort, setMerchantSort] = useState('highest_spending');
  const [cardSort, setCardSort] = useState('highest_expenditure');
  const [trendView, setTrendView] = useState('total_charges');
  const [categoryChartMode, setCategoryChartMode] = useState('bars'); // bars default | donut
  const [showHowWeCalculate, setShowHowWeCalculate] = useState(false);
  const [showCalendarHeatmap, setShowCalendarHeatmap] = useState(false);
  const [showAllMerchants, setShowAllMerchants] = useState(false);

  // Modals
  const [isCompareOpen, setIsCompareOpen] = useState(false);
  const [categoryDetailTarget, setCategoryDetailTarget] = useState(null);
  const [merchantHistoryTarget, setMerchantHistoryTarget] = useState(null);

  // Async state with stale-response prevention
  const [workspace, setWorkspace] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState('');
  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);

  const preset = dateRange?.preset || 'this_month';
  const startDate = dateRange?.startDate || '';
  const endDate = dateRange?.endDate || '';

  const buildParams = useCallback(() => {
    const p = {
      preset,
      metric_mode: metricMode,
      include_current_month: includeCurrentMonth ? 'true' : 'false',
      spending_attribute: spendingAttribute,
      merchant_sort: merchantSort,
      card_sort: cardSort,
    };
    if (selectedCardId) p.card_id = selectedCardId;
    if (preset === 'custom') {
      if (startDate) p.start_date = startDate;
      if (endDate) p.end_date = endDate;
    }
    return p;
  }, [preset, startDate, endDate, selectedCardId, metricMode, includeCurrentMonth, spendingAttribute, merchantSort, cardSort]);

  const loadWorkspace = useCallback(async () => {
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
    setErrorMsg('');

    try {
      const data = await api.getAnalyticsWorkspace(buildParams(), controller.signal);
      if (seq !== requestSeqRef.current) return; // Discard stale response
      setWorkspace(data);
    } catch (err) {
      if (err?.name === 'AbortError' || seq !== requestSeqRef.current) return;
      setErrorMsg(err?.message || 'Unable to calculate analytics right now.');
    } finally {
      if (seq === requestSeqRef.current) {
        setIsLoading(false);
      }
    }
  }, [buildParams]);

  useEffect(() => {
    loadWorkspace();
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {
          // ignore
        }
      }
    };
  }, [loadWorkspace]);

  const selectPreset = (presetId) => {
    if (presetId === 'custom') {
      onChangeDateRange({ preset: 'custom', startDate, endDate });
    } else {
      onChangeDateRange({ preset: presetId, startDate: '', endDate: '' });
    }
  };

  const reportParams = {
    ...buildParams(),
    hide_amounts: hideAmounts ? 'true' : 'false',
  };

  const period = workspace?.period;
  const ov = workspace?.overview;
  const catTab = workspace?.categories_tab;
  const merchTab = workspace?.merchants_tab;
  const cardTab = workspace?.by_card_tab;
  const cov = period?.statement_coverage;
  const attrInfo = period?.attribute_filter;

  const isMultiMonthWithCurrent =
    (period?.month_count || 1) > 1 && Boolean(period?.month_coverage?.has_current_month);

  const bucketItems = [
    { key: 'purchases', label: 'Gross Purchases', tone: 'text-white' },
    { key: 'emi_principal', label: 'Instalments (EMI)', tone: 'text-purple-300' },
    { key: 'interest', label: 'Interest / Profit', tone: 'text-rose-300' },
    { key: 'financing_charges', label: 'Financing Charges', tone: 'text-rose-300' },
    { key: 'bank_fees', label: 'Bank Fees & VAT', tone: 'text-amber-300' },
    { key: 'merchant_refunds', label: 'Merchant Refunds', tone: 'text-emerald-300' },
    { key: 'card_repayments', label: 'Payments Made', tone: 'text-emerald-400' },
    { key: 'cashback_credits', label: 'Cashback Received', tone: 'text-cyan-300' },
    { key: 'reversals', label: 'Reversals / Waivers', tone: 'text-teal-300' },
    { key: 'other_credits', label: 'Other Credits', tone: 'text-slate-300' },
  ];

  const openLatestCompleteMonth = () => {
    const mk = cov?.latest_complete_month_key;
    if (!mk || mk.length !== 7) {
      selectPreset('last_month');
      return;
    }
    const y = parseInt(mk.slice(0, 4), 10);
    const m = parseInt(mk.slice(5, 7), 10);
    const lastDay = new Date(Date.UTC(y, m, 0)).getUTCDate();
    onChangeDateRange({
      preset: 'custom',
      startDate: `${mk}-01`,
      endDate: `${mk}-${String(lastDay).padStart(2, '0')}`,
    });
  };

  const renderCategoryBars = (items, totalDenominator, limit = null, onClickItem = null) => {
    const visible = limit ? items.slice(0, limit) : items;
    if (!visible.length) {
      return (
        <p className="text-sm text-slate-400 py-8 text-center">
          No category spending recorded for this selection.
        </p>
      );
    }
    return (
      <div className="space-y-3">
        {visible.map((cat) => {
          const pct = totalDenominator > 0 ? Math.min(100, (cat.total_amount / totalDenominator) * 100) : cat.percentage || 0;
          return (
            <button
              key={cat.category_name}
              type="button"
              onClick={() => onClickItem && onClickItem(cat)}
              className="w-full text-left rounded-xl bg-slate-950/60 hover:bg-slate-800/70 border border-slate-800 p-3.5 transition space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <CategoryBadge name={cat.category_name} color={cat.color} icon={cat.icon} size="sm" />
                  <span className="text-xs sm:text-sm text-slate-400">
                    {cat.transaction_count} {cat.transaction_count === 1 ? 'transaction' : 'transactions'}
                  </span>
                </div>
                <div className="text-right shrink-0">
                  <span className="text-sm sm:text-base font-bold text-white">
                    {formatAed(cat.total_amount, hideAmounts)}
                  </span>
                  <span className="text-xs sm:text-sm text-slate-400 ml-2">({cat.percentage}%)</span>
                </div>
              </div>
              <div className="w-full bg-slate-900 rounded-full h-2.5 overflow-hidden">
                <div
                  className="h-full rounded-full transition-all"
                  style={{ width: `${Math.max(2, pct)}%`, backgroundColor: cat.color || '#3b82f6' }}
                />
              </div>
            </button>
          );
        })}
      </div>
    );
  };

  const renderCategoryDonut = (donutItems, totalLabelValue) => {
    if (!donutItems?.length) {
      return (
        <p className="text-sm text-slate-400 py-8 text-center">
          No category spending recorded for this selection.
        </p>
      );
    }
    const displayItems = donutItems.map((d) => ({
      ...d,
      display_name: d.is_visual_group ? 'Smaller Categories' : d.category_name,
    }));

    return (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-center">
        <div className="h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={displayItems}
                dataKey="total_amount"
                nameKey="display_name"
                cx="50%"
                cy="50%"
                innerRadius={56}
                outerRadius={94}
                paddingAngle={2}
                isAnimationActive={false}
                onClick={(entry) => {
                  if (!entry?.is_visual_group) {
                    setCategoryDetailTarget({ categoryId: entry.category_id, categoryName: entry.category_name });
                  }
                }}
              >
                {displayItems.map((entry, idx) => (
                  <Cell key={`slice-${idx}`} fill={entry.color || '#3b82f6'} cursor="pointer" />
                ))}
              </Pie>
              <Tooltip
                contentStyle={{
                  backgroundColor: '#0f172a',
                  borderColor: '#334155',
                  borderRadius: '12px',
                  fontSize: '13px',
                }}
                formatter={(val, name) => [formatAed(val, hideAmounts), name]}
              />
            </PieChart>
          </ResponsiveContainer>
        </div>
        <div className="space-y-2">
          <div className="text-xs text-slate-400 mb-2">
            Total: <strong className="text-white">{formatAed(totalLabelValue, hideAmounts)}</strong>
          </div>
          {displayItems.map((d) => (
            <div key={d.display_name} className="flex items-center justify-between gap-2 text-sm">
              <div className="flex items-center gap-2 min-w-0">
                <span className="w-3 h-3 rounded-full shrink-0" style={{ backgroundColor: d.color || '#3b82f6' }} />
                <span className="text-slate-200 truncate">{d.display_name}</span>
              </div>
              <div className="text-right shrink-0">
                <span className="font-semibold text-white">{formatAed(d.total_amount, hideAmounts)}</span>
                <span className="text-xs text-slate-400 ml-1.5">({d.percentage}%)</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-5 max-w-7xl mx-auto">
      {/* Header + Primary Actions */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-3">
        <div>
          <h1 className="text-[26px] sm:text-[30px] leading-tight font-bold text-white tracking-tight">
            Analytics &amp; Trends
          </h1>
          <p className="text-sm sm:text-[15px] text-slate-400 mt-1">
            {period
              ? `${period.label}${period.start_date && period.end_date ? ` · ${period.start_date} to ${period.end_date}` : ''}`
              : 'Understand where your money goes, how spending changes, and which cards you use most.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setIsCompareOpen(true)}
            className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-sm font-semibold text-white inline-flex items-center gap-2 transition"
          >
            <ArrowLeftRight className="w-4 h-4 text-blue-400" />
            <span>Compare Periods</span>
          </button>

          <a
            href={api.analyticsReportPdfUrl(reportParams)}
            className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-sm font-semibold text-slate-200 hover:text-white inline-flex items-center gap-2 transition"
          >
            <FileText className="w-4 h-4 text-blue-400" />
            <span>PDF Report</span>
          </a>

          <a
            href={api.analyticsReportCsvUrl(reportParams)}
            className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-sm font-semibold text-slate-200 hover:text-white inline-flex items-center gap-2 transition"
          >
            <Download className="w-4 h-4 text-emerald-400" />
            <span>CSV</span>
          </a>
        </div>
      </div>

      {/* Unified Date Range & Spending Attribute Control Bar (Zero Duplicated Controls) */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {GLOBAL_DATE_PRESETS.map((p) => {
            const active = preset === p.id;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => selectPreset(p.id)}
                className={`min-h-[38px] px-3 py-1.5 rounded-xl text-xs sm:text-sm font-semibold transition whitespace-nowrap ${
                  active
                    ? 'bg-blue-600 text-white shadow-md shadow-blue-600/25'
                    : 'bg-slate-800/80 text-slate-300 hover:bg-slate-700 hover:text-white border border-slate-700/70'
                }`}
              >
                <span className="sm:hidden">{p.shortLabel}</span>
                <span className="hidden sm:inline">{p.label}</span>
              </button>
            );
          })}
        </div>

        {preset === 'custom' && (
          <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-slate-800">
            <div className="flex items-center gap-2">
              <label htmlFor="ana-from" className="text-xs font-semibold text-slate-400">From</label>
              <input
                id="ana-from"
                type="date"
                value={startDate}
                max={endDate || undefined}
                onChange={(e) => onChangeDateRange({ preset: 'custom', startDate: e.target.value, endDate })}
                className="min-h-[38px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 text-sm text-white"
              />
            </div>
            <div className="flex items-center gap-2">
              <label htmlFor="ana-to" className="text-xs font-semibold text-slate-400">To</label>
              <input
                id="ana-to"
                type="date"
                value={endDate}
                min={startDate || undefined}
                onChange={(e) => onChangeDateRange({ preset: 'custom', startDate, endDate: e.target.value })}
                className="min-h-[38px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 text-sm text-white"
              />
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800/80">
          {/* Spending Attribute Filter */}
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="spending-attr-select" className="text-xs sm:text-sm font-semibold text-slate-400">
              Spending Type:
            </label>
            <select
              id="spending-attr-select"
              value={spendingAttribute}
              onChange={(e) => setSpendingAttribute(e.target.value)}
              className="min-h-[38px] bg-slate-800 border border-slate-700 rounded-xl px-3 text-sm font-medium text-white focus:outline-none focus:border-blue-500"
            >
              {ATTRIBUTE_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          {/* Complete Months Only vs Include Current Month Toggle */}
          {isMultiMonthWithCurrent && (
            <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-0.5 text-xs sm:text-sm">
              <button
                type="button"
                onClick={() => setIncludeCurrentMonth(false)}
                className={`px-3 py-1.5 rounded-lg font-semibold transition ${
                  !includeCurrentMonth ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Complete Months Only
              </button>
              <button
                type="button"
                onClick={() => setIncludeCurrentMonth(true)}
                className={`px-3 py-1.5 rounded-lg font-semibold transition ${
                  includeCurrentMonth ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Include Current Month
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Four Clean Tabs */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 pb-3" role="tablist">
        {TABS.map((t) => {
          const Icon = t.icon;
          const active = activeSubTab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveSubTab(t.id)}
              className={`min-h-[42px] px-4 py-2 rounded-xl text-sm sm:text-[15px] font-semibold inline-flex items-center gap-2 transition ${
                active
                  ? 'bg-blue-600 text-white shadow-md shadow-blue-600/25'
                  : 'bg-slate-900 text-slate-300 hover:bg-slate-800 hover:text-white border border-slate-800'
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {/* Loading / Error / Empty States (NEVER shows fake AED 0.00 while loading!) */}
      {isLoading && !workspace ? (
        <SkeletonLoader />
      ) : errorMsg ? (
        <div className="bg-slate-900 border border-rose-500/40 rounded-2xl p-6 text-center space-y-3">
          <AlertTriangle className="w-8 h-8 text-rose-400 mx-auto" />
          <h2 className="text-lg font-bold text-white">Could not load analytics</h2>
          <p className="text-sm text-slate-300 max-w-md mx-auto">{errorMsg}</p>
          <button
            type="button"
            onClick={loadWorkspace}
            className="min-h-[42px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2"
          >
            <RefreshCw className="w-4 h-4" />
            <span>Retry</span>
          </button>
        </div>
      ) : workspace?.state === 'no_statements' ? (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-8 text-center space-y-4">
          <UploadCloud className="w-10 h-10 text-blue-400 mx-auto" />
          <h2 className="text-xl font-bold text-white">No statements imported yet</h2>
          <p className="text-sm sm:text-base text-slate-400 max-w-md mx-auto">
            Import your first UAE credit card statement to see where your money goes, track monthly trends, and review budgets.
          </p>
          {navigateAppTab && (
            <button
              type="button"
              onClick={() => navigateAppTab('import')}
              className="min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2"
            >
              <UploadCloud className="w-4 h-4" />
              <span>Import Statement</span>
            </button>
          )}
        </div>
      ) : workspace?.state === 'missing_coverage' ? (
        <div className="bg-slate-900 border border-amber-500/30 rounded-2xl p-7 text-center space-y-4">
          <AlertTriangle className="w-9 h-9 text-amber-400 mx-auto" />
          <h2 className="text-xl font-bold text-white">No statement data for {period?.label}</h2>
          <p className="text-sm sm:text-base text-slate-300 max-w-lg mx-auto">
            {cov?.warning_message || 'We have not received statements for this period yet, so spending is unavailable rather than AED 0.00.'}
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3">
            {cov?.latest_complete_month_label && (
              <button
                type="button"
                onClick={openLatestCompleteMonth}
                className="min-h-[42px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold"
              >
                View {cov.latest_complete_month_label}
              </button>
            )}
            <button
              type="button"
              onClick={() => selectPreset('last_3m')}
              className="min-h-[42px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-white text-sm font-semibold"
            >
              Last 3 Months
            </button>
            {navigateAppTab && (
              <button
                type="button"
                onClick={() => navigateAppTab('import')}
                className="min-h-[42px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-sm font-semibold"
              >
                Import Missing Statements
              </button>
            )}
          </div>
        </div>
      ) : workspace ? (
        <div className={`space-y-6 transition-opacity ${isLoading ? 'opacity-60 pointer-events-none' : ''}`}>
          {/* Statement Coverage & Exclusion Context Banners */}
          {cov?.warning_message && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-amber-500/10 border border-amber-500/30 px-4 py-3 text-sm text-amber-100">
              <div className="flex items-start gap-2.5 min-w-0">
                <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <span>{cov.warning_message}</span>
              </div>
              {navigateAppTab && cov.missing_cards_count > 0 && (
                <button
                  type="button"
                  onClick={() => navigateAppTab('import')}
                  className="text-xs font-semibold px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-100 whitespace-nowrap"
                >
                  Import Missing Statements
                </button>
              )}
            </div>
          )}

          {((attrInfo?.excluded_by_attribute_count || 0) > 0 || (attrInfo?.manually_excluded_count || 0) > 0) && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-blue-500/10 border border-blue-500/25 px-4 py-2.5 text-sm text-blue-100">
              <span>
                {attrInfo.excluded_by_attribute_count > 0 && (
                  <>
                    Showing <strong>{ATTRIBUTE_OPTIONS.find((a) => a.id === spendingAttribute)?.label}</strong>:{' '}
                    {attrInfo.excluded_by_attribute_count} other purchases ({formatAed(attrInfo.excluded_by_attribute_aed, hideAmounts)}) are filtered out of totals and averages.{' '}
                  </>
                )}
                {attrInfo.manually_excluded_count > 0 && (
                  <>
                    {attrInfo.manually_excluded_count} manually excluded{' '}
                    {attrInfo.manually_excluded_count === 1 ? 'transaction' : 'transactions'} (
                    {formatAed(attrInfo.manually_excluded_aed, hideAmounts)}) remain in your ledger but are excluded from analysis.
                  </>
                )}
              </span>
              {spendingAttribute !== 'all' && (
                <button
                  type="button"
                  onClick={() => setSpendingAttribute('all')}
                  className="text-xs font-semibold text-blue-300 hover:text-white underline"
                >
                  Show All Purchases
                </button>
              )}
            </div>
          )}

          {/* ================= TAB 1: OVERVIEW ================= */}
          {activeSubTab === 'overview' && (
            <div className="space-y-6">
              {/* Prominent Total Card Charges Banner + 4 Simple Primary Cards */}
              <div className="bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950/40 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-5">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <div className="text-xs sm:text-sm font-semibold uppercase tracking-wider text-blue-300">
                      Total Card Charges
                    </div>
                    <div className="text-[28px] sm:text-[32px] leading-tight font-bold text-white mt-1">
                      {formatAed(ov.total_card_charges, hideAmounts)}
                    </div>
                    <p className="text-xs sm:text-sm text-slate-400 mt-1">
                      Purchases after refunds + instalments + interest &amp; fees · {ov.transaction_count}{' '}
                      {ov.transaction_count === 1 ? 'transaction' : 'transactions'} ·{' '}
                      {cov.cards_covered_count} of {cov.cards_expected_count} cards covered
                    </p>
                  </div>

                  {ov.merchant_refunds > 0 && (
                    <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 px-4 py-2.5 text-sm">
                      <div className="text-xs font-semibold text-emerald-300">Merchant Refunds Applied</div>
                      <div className="text-base font-bold text-emerald-200 mt-0.5">
                        -{formatAed(ov.merchant_refunds, hideAmounts)}
                      </div>
                    </div>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5">
                  <button
                    type="button"
                    onClick={() =>
                      onInspectTransactions &&
                      onInspectTransactions({
                        quickFilter: 'purchases',
                        startDate: period.start_date || '',
                        endDate: period.end_date || '',
                        label: `Purchases (${period.label})`,
                      })
                    }
                    className="text-left rounded-2xl bg-slate-950/75 hover:bg-slate-800/80 border border-slate-800 hover:border-blue-500/40 p-4 transition"
                  >
                    <div className="text-xs sm:text-sm font-semibold text-blue-300">Purchases After Refunds</div>
                    <div className="text-2xl font-bold text-white mt-1.5">
                      {formatAed(ov.purchases_after_refunds, hideAmounts)}
                    </div>
                    <div className="text-xs text-slate-400 mt-1">
                      Gross {formatAed(ov.gross_purchases, hideAmounts)}
                    </div>
                  </button>

                  <button
                    type="button"
                    onClick={() =>
                      onInspectTransactions &&
                      onInspectTransactions({
                        quickFilter: 'instalments',
                        startDate: period.start_date || '',
                        endDate: period.end_date || '',
                        label: `Instalments (${period.label})`,
                      })
                    }
                    className="text-left rounded-2xl bg-slate-950/75 hover:bg-slate-800/80 border border-slate-800 hover:border-purple-500/40 p-4 transition"
                  >
                    <div className="text-xs sm:text-sm font-semibold text-purple-300">Instalments</div>
                    <div className="text-2xl font-bold text-purple-200 mt-1.5">
                      {formatAed(ov.instalments, hideAmounts)}
                    </div>
                    <div className="text-xs text-slate-400 mt-1">Monthly EMI &amp; financing plans</div>
                  </button>

                  <button
                    type="button"
                    onClick={() =>
                      onInspectTransactions &&
                      onInspectTransactions({
                        quickFilter: 'bank_fees',
                        startDate: period.start_date || '',
                        endDate: period.end_date || '',
                        label: `Interest & Fees (${period.label})`,
                      })
                    }
                    className="text-left rounded-2xl bg-slate-950/75 hover:bg-slate-800/80 border border-slate-800 hover:border-rose-500/40 p-4 transition"
                  >
                    <div className="text-xs sm:text-sm font-semibold text-rose-300">Interest &amp; Fees</div>
                    <div className="text-2xl font-bold text-rose-200 mt-1.5">
                      {formatAed(ov.interest_and_fees, hideAmounts)}
                    </div>
                    <div className="text-xs text-slate-400 mt-1">Interest, profit, fees &amp; VAT</div>
                  </button>

                  <button
                    type="button"
                    onClick={() =>
                      onInspectTransactions &&
                      onInspectTransactions({
                        quickFilter: 'card_payments',
                        startDate: period.start_date || '',
                        endDate: period.end_date || '',
                        label: `Payments Made (${period.label})`,
                      })
                    }
                    className="text-left rounded-2xl bg-slate-950/75 hover:bg-slate-800/80 border border-slate-800 hover:border-emerald-500/40 p-4 transition"
                  >
                    <div className="text-xs sm:text-sm font-semibold text-emerald-400">Payments Made</div>
                    <div className="text-2xl font-bold text-emerald-300 mt-1.5">
                      {formatAed(ov.payments_made, hideAmounts)}
                    </div>
                    <div className="text-xs text-slate-400 mt-1">Card repayments (not subtracted)</div>
                  </button>
                </div>

                {/* Collapsed-by-default "How We Calculate" expandable breakdown */}
                <div className="pt-2 border-t border-slate-800/80">
                  <button
                    type="button"
                    onClick={() => setShowHowWeCalculate((v) => !v)}
                    className="w-full flex items-center justify-between gap-2 text-left py-1"
                  >
                    <span className="inline-flex items-center gap-2 text-sm font-semibold text-slate-200">
                      <Info className="w-4 h-4 text-blue-400" />
                      <span>How We Calculate (Net Card Activity &amp; 10 Transaction Types)</span>
                    </span>
                    <span className="inline-flex items-center gap-1 text-xs sm:text-sm font-semibold text-blue-400">
                      {showHowWeCalculate ? 'Hide' : 'Show details'}
                      {showHowWeCalculate ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </span>
                  </button>

                  {showHowWeCalculate && (
                    <div className="mt-4 space-y-4">
                      <div className="rounded-xl bg-slate-950/80 border border-blue-500/25 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                        <div>
                          <div className="text-sm font-bold text-blue-300">Net Card Activity</div>
                          <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
                            Total Debits ({formatAed(ov.total_debits, hideAmounts)}) minus All Credits (
                            {formatAed(ov.total_credits, hideAmounts)}). Negative means you paid down your balance.
                          </p>
                        </div>
                        <div className="text-xl font-bold text-blue-200 shrink-0">
                          {formatAed(ov.net_card_activity, hideAmounts)}
                        </div>
                      </div>

                      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                        {bucketItems.map((b) => (
                          <div
                            key={b.key}
                            className="rounded-xl bg-slate-950/70 border border-slate-800 p-3"
                          >
                            <div className="text-xs text-slate-400">{b.label}</div>
                            <div className={`text-sm font-bold mt-1 ${b.tone}`}>
                              {formatAed(ov.how_we_calculate.buckets[b.key] || 0, hideAmounts)}
                            </div>
                          </div>
                        ))}
                      </div>

                      <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-3.5 text-xs sm:text-sm text-slate-300 space-y-1">
                        <div className="font-semibold text-white">Refund Attribution &amp; Reconciliation Policy</div>
                        <p className="text-slate-400">{ov.refund_reconciliation.policy_note}</p>
                        {ov.refund_reconciliation.unallocated_refunds_aed > 0 && (
                          <p className="text-emerald-300">
                            Unmatched / Prior-Period Refunds: -
                            {formatAed(ov.refund_reconciliation.unallocated_refunds_aed, hideAmounts)} (reconciled total:{' '}
                            {formatAed(ov.refund_reconciliation.reconciled_category_total_aed, hideAmounts)})
                          </p>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* Max 3 Personalised Spending Insights */}
              {ov.insights?.length > 0 && (
                <div className="space-y-3">
                  <div className="flex items-center gap-2">
                    <Sparkles className="w-5 h-5 text-blue-400" />
                    <h2 className="text-lg sm:text-xl font-bold text-white">Key Insights</h2>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                    {ov.insights.map((ins) => (
                      <div
                        key={ins.id}
                        className="rounded-2xl bg-slate-900 border border-slate-800 p-4 flex flex-col justify-between gap-3"
                      >
                        <div className="space-y-1.5">
                          <div className="text-base font-bold text-white">{ins.title}</div>
                          <p className="text-sm text-slate-300 leading-relaxed">
                            {hideAmounts ? 'Amount hidden while Privacy Mode is enabled.' : ins.message}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => onInspectTransactions && onInspectTransactions(ins.drilldown)}
                          className="self-start inline-flex items-center gap-1.5 text-sm font-semibold text-blue-400 hover:text-blue-300"
                        >
                          <span>{ins.action_label}</span>
                          <ArrowRight className="w-4 h-4" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Adaptive Spending Trend Chart */}
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg sm:text-xl font-bold text-white">Spending Trend</h2>
                    <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
                      Missing periods are marked unavailable (never treated as zero). Ongoing months are tagged Month to Date.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {TREND_MODES.map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setTrendView(m.id)}
                        className={`min-h-[34px] px-3 py-1 rounded-xl text-xs sm:text-sm font-semibold transition ${
                          trendView === m.id
                            ? 'bg-blue-600 text-white'
                            : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
                        }`}
                      >
                        {m.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={ov.trend} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
                      <XAxis dataKey="month_label" stroke="#94a3b8" fontSize={12} tickLine={false} />
                      <YAxis
                        stroke="#94a3b8"
                        fontSize={12}
                        tickLine={false}
                        width={68}
                        tickFormatter={(v) => (hideAmounts ? '•••' : `${Math.round(v)}`)}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          borderColor: '#334155',
                          borderRadius: '12px',
                          fontSize: '13px',
                        }}
                        formatter={(val, name, item) => {
                          if (!item?.payload?.has_data) return ['Unavailable (no statement)', name];
                          return [formatAed(val, hideAmounts), name];
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: '13px', paddingTop: '8px' }} />
                      {(trendView === 'purchases') && (
                        <Bar
                          dataKey="consumer_purchasing_spend"
                          name="Purchases After Refunds"
                          fill="#3b82f6"
                          radius={[6, 6, 0, 0]}
                          isAnimationActive={false}
                        />
                      )}
                      {(trendView === 'total_charges' || trendView === 'compare') && (
                        <Bar
                          dataKey="total_period_expenditure"
                          name="Total Card Charges"
                          fill="#3b82f6"
                          radius={[6, 6, 0, 0]}
                          isAnimationActive={false}
                        />
                      )}
                      {(trendView === 'payments' || trendView === 'compare') && (
                        <Bar
                          dataKey="card_repayments"
                          name="Payments Made"
                          fill="#10b981"
                          radius={[6, 6, 0, 0]}
                          isAnimationActive={false}
                        />
                      )}
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                {/* Unavailable period indicator chips */}
                {ov.trend.some((t) => !t.has_data) && (
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
                    <span className="font-semibold text-slate-300">Unavailable periods:</span>
                    {ov.trend
                      .filter((t) => !t.has_data)
                      .slice(0, 6)
                      .map((t) => (
                        <span
                          key={t.month_key}
                          className="px-2 py-0.5 rounded-lg bg-slate-950 border border-dashed border-slate-700"
                        >
                          {t.month_label}
                        </span>
                      ))}
                  </div>
                )}
              </div>

              {/* Where Your Money Went (Horizontal Bars Default + Optional Donut) & Top Merchants */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-lg sm:text-xl font-bold text-white">Where Your Money Went</h2>
                      <p className="text-xs sm:text-sm text-slate-400">
                        Reconciled total: <strong className="text-white">{formatAed(ov.total_card_charges, hideAmounts)}</strong>
                      </p>
                    </div>
                    <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-0.5 text-xs">
                      <button
                        type="button"
                        onClick={() => setCategoryChartMode('bars')}
                        className={`px-2.5 py-1.5 rounded-lg font-semibold inline-flex items-center gap-1 ${
                          categoryChartMode === 'bars' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                        }`}
                      >
                        <BarChart3 className="w-3.5 h-3.5" />
                        <span>Bars</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setCategoryChartMode('donut')}
                        className={`px-2.5 py-1.5 rounded-lg font-semibold inline-flex items-center gap-1 ${
                          categoryChartMode === 'donut' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                        }`}
                      >
                        <PieIcon className="w-3.5 h-3.5" />
                        <span>Donut</span>
                      </button>
                    </div>
                  </div>

                  {categoryChartMode === 'bars'
                    ? renderCategoryBars(
                        ov.top_categories_bars,
                        ov.total_card_charges,
                        5,
                        (cat) => setCategoryDetailTarget({ categoryId: cat.category_id, categoryName: cat.category_name })
                      )
                    : renderCategoryDonut(ov.top_categories_donut, ov.total_card_charges)}

                  {ov.all_categories_count > 5 && (
                    <button
                      type="button"
                      onClick={() => setActiveSubTab('categories')}
                      className="w-full min-h-[40px] rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-blue-300 inline-flex items-center justify-center gap-1.5 transition"
                    >
                      <span>View All {ov.all_categories_count} Categories</span>
                      <ArrowRight className="w-4 h-4" />
                    </button>
                  )}
                </div>

                {/* Top 5 Retail Merchants */}
                <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <h2 className="text-lg sm:text-xl font-bold text-white">Top Merchants</h2>
                      <p className="text-xs sm:text-sm text-slate-400">
                        Retail purchases after refunds (excludes balance transfers, EMIs &amp; fees)
                      </p>
                    </div>
                  </div>

                  {ov.top_merchants.length === 0 ? (
                    <p className="text-sm text-slate-400 py-8 text-center">
                      No eligible retail merchant purchases recorded in this period.
                    </p>
                  ) : (
                    <div className="space-y-2.5">
                      {ov.top_merchants.map((m, idx) => (
                        <button
                          key={`${m.merchant_key}-${idx}`}
                          type="button"
                          onClick={() => setMerchantHistoryTarget({ merchantPattern: m.merchant_key, merchantName: m.merchant })}
                          className="w-full text-left flex items-center justify-between gap-3 p-3.5 rounded-xl bg-slate-950/60 hover:bg-slate-800/80 border border-slate-800 transition"
                        >
                          <div className="flex items-center gap-3 min-w-0">
                            <span className="w-7 h-7 rounded-lg bg-slate-800 text-xs font-bold text-slate-300 flex items-center justify-center shrink-0">
                              {idx + 1}
                            </span>
                            <div className="min-w-0">
                              <span className="text-sm sm:text-[15px] font-semibold text-white block truncate">
                                {m.merchant}
                              </span>
                              <span className="text-xs text-slate-400">
                                {m.count} {m.count === 1 ? 'transaction' : 'transactions'} · Avg{' '}
                                {formatAed(m.average_purchase, hideAmounts)}
                              </span>
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <span className="text-sm sm:text-base font-bold text-white block">
                              {formatAed(m.total_spent, hideAmounts)}
                            </span>
                            <span className="text-xs text-slate-400">{m.percentage}%</span>
                          </div>
                        </button>
                      ))}
                    </div>
                  )}

                  {ov.all_merchants_count > 5 && (
                    <button
                      type="button"
                      onClick={() => setActiveSubTab('merchants')}
                      className="w-full min-h-[40px] rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-blue-300 inline-flex items-center justify-center gap-1.5 transition"
                    >
                      <span>View All {ov.all_merchants_count} Merchants</span>
                      <ArrowRight className="w-4 h-4" />
                    </button>
                  )}
                </div>
              </div>

              {/* Optional Interactive Daily Spending Calendar Toggle */}
              <div className="space-y-3">
                <button
                  type="button"
                  onClick={() => setShowCalendarHeatmap((v) => !v)}
                  className="min-h-[42px] px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-sm font-semibold text-slate-200 inline-flex items-center gap-2 transition"
                >
                  <Calendar className="w-4 h-4 text-blue-400" />
                  <span>{showCalendarHeatmap ? 'Hide Daily Spending Calendar' : 'Show Daily Spending Calendar'}</span>
                  {showCalendarHeatmap ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                </button>

                {showCalendarHeatmap && (
                  <SpendingCalendarHeatmap
                    selectedCardId={selectedCardId}
                    spendingAttribute={spendingAttribute}
                    hideAmounts={hideAmounts}
                    onSelectDate={(isoDate) =>
                      onInspectTransactions &&
                      onInspectTransactions({
                        startDate: isoDate,
                        endDate: isoDate,
                        label: `Spending on ${isoDate}`,
                      })
                    }
                  />
                )}
              </div>
            </div>
          )}

          {/* ================= TAB 2: CATEGORIES ================= */}
          {activeSubTab === 'categories' && (
            <div className="space-y-5">
              {/* Purchases Only (Default) vs All Card Charges + Uncategorised Review CTA */}
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg sm:text-xl font-bold text-white">Budget Performance &amp; Categories</h2>
                    <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
                      {period.complete_months_count > 0 && !includeCurrentMonth
                        ? `Monthly averages use ${period.complete_months_count} complete ${
                            period.complete_months_count === 1 ? 'month' : 'months'
                          } with statement data (excluding ongoing months).`
                        : 'Click any category to inspect monthly trend, merchants, cards, and edit your budget.'}
                    </p>
                  </div>

                  <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-0.5 text-sm">
                    <button
                      type="button"
                      onClick={() => setMetricMode('purchases_only')}
                      className={`px-3.5 py-1.5 rounded-lg font-semibold transition ${
                        metricMode === 'purchases_only' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      Purchases Only
                    </button>
                    <button
                      type="button"
                      onClick={() => setMetricMode('all_charges')}
                      className={`px-3.5 py-1.5 rounded-lg font-semibold transition ${
                        metricMode === 'all_charges' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      All Card Charges
                    </button>
                  </div>
                </div>

                {/* Uncategorised vs Explicit Other Distinction */}
                {catTab.other_vs_uncategorised.uncategorised_count > 0 && (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-amber-500/10 border border-amber-500/30 p-3.5">
                    <div className="text-sm text-amber-100">
                      <strong>
                        {catTab.other_vs_uncategorised.uncategorised_count}{' '}
                        {catTab.other_vs_uncategorised.uncategorised_count === 1 ? 'transaction' : 'transactions'}
                      </strong>{' '}
                      ({formatAed(catTab.other_vs_uncategorised.uncategorised_amount_aed, hideAmounts)}) are{' '}
                      <strong>Uncategorised</strong>
                      {catTab.other_vs_uncategorised.explicit_other_count > 0
                        ? ` (separate from ${catTab.other_vs_uncategorised.explicit_other_count} explicitly marked Other).`
                        : '.'}
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        onInspectTransactions &&
                        onInspectTransactions({
                          quickFilter: 'needs_review',
                          startDate: period.start_date || '',
                          endDate: period.end_date || '',
                          label: 'Review Uncategorised Transactions',
                        })
                      }
                      className="min-h-[36px] px-3.5 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs sm:text-sm font-bold whitespace-nowrap"
                    >
                      Review Categories
                    </button>
                  </div>
                )}

                {/* Reconciled Total & Unallocated Refunds */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-300 bg-slate-950/60 border border-slate-800 rounded-xl px-4 py-2.5">
                  <span>
                    Reconciled {metricMode === 'purchases_only' ? 'Purchases After Refunds' : 'Total Card Charges'}:{' '}
                    <strong className="text-white">{formatAed(catTab.reconciled_total, hideAmounts)}</strong>
                  </span>
                  {catTab.unallocated_refunds_aed > 0 && (
                    <span className="text-emerald-300 text-xs sm:text-sm">
                      Includes -{formatAed(catTab.unallocated_refunds_aed, hideAmounts)} prior-period / unmatched refunds
                    </span>
                  )}
                </div>

                {/* Category Cards with Plain AED Budget Differences */}
                {catTab.categories.length === 0 ? (
                  <p className="text-sm text-slate-400 py-10 text-center">
                    No category transactions recorded for this period.
                  </p>
                ) : (
                  <div className="space-y-3">
                    {catTab.categories.map((cat) => {
                      const hasBudget = cat.effective_budget > 0;
                      const isOver = cat.budget_status === 'over';
                      const pctOfBudget = hasBudget ? Math.min(100, (cat.total_amount / cat.effective_budget) * 100) : 0;

                      return (
                        <button
                          key={cat.category_name}
                          type="button"
                          onClick={() =>
                            setCategoryDetailTarget({ categoryId: cat.category_id, categoryName: cat.category_name })
                          }
                          className="w-full text-left rounded-2xl bg-slate-950/65 hover:bg-slate-800/75 border border-slate-800 p-4 space-y-2.5 transition"
                        >
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2 min-w-0">
                              <CategoryBadge name={cat.category_name} color={cat.color} icon={cat.icon} size="sm" />
                              <span className="text-xs sm:text-sm text-slate-400">
                                {cat.transaction_count} {cat.transaction_count === 1 ? 'transaction' : 'transactions'} · Avg{' '}
                                {formatAed(cat.average_transaction, hideAmounts)}
                              </span>
                              {cat.period_change && (
                                <span
                                  className={`text-xs font-semibold px-2 py-0.5 rounded-full ${
                                    cat.period_change.direction === 'new'
                                      ? 'bg-blue-500/20 text-blue-300'
                                      : cat.period_change.direction === 'up'
                                      ? 'bg-amber-500/15 text-amber-300'
                                      : 'bg-emerald-500/15 text-emerald-300'
                                  }`}
                                >
                                  {cat.period_change.change_label}
                                </span>
                              )}
                            </div>

                            <div className="text-right shrink-0">
                              <div className="text-base sm:text-lg font-bold text-white">
                                {formatAed(cat.total_amount, hideAmounts)}
                                <span className="text-xs sm:text-sm text-slate-400 font-normal ml-2">
                                  ({cat.percentage}%)
                                </span>
                              </div>
                              {cat.refund_amount > 0 && (
                                <div className="text-xs text-emerald-400">
                                  After {formatAed(cat.refund_amount, hideAmounts)} refund
                                </div>
                              )}
                            </div>
                          </div>

                          {/* Complete-month average vs separate Month to Date */}
                          {(period.month_count > 1 || cat.current_month_mtd_amount > 0) && (
                            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs sm:text-sm text-slate-400">
                              <span>
                                Monthly avg ({cat.complete_months_count > 0 && !includeCurrentMonth ? `${cat.complete_months_count} complete mo` : `${period.month_count} mo`}):{' '}
                                <strong className="text-slate-200">{formatAed(cat.monthly_average, hideAmounts)}</strong>
                              </span>
                              {cat.current_month_mtd_amount > 0 && period.month_count > 1 && (
                                <span>
                                  Current Month to Date:{' '}
                                  <strong className="text-slate-200">
                                    {formatAed(cat.current_month_mtd_amount, hideAmounts)}
                                  </strong>
                                </span>
                              )}
                            </div>
                          )}

                          {/* Plain AED Budget Performance */}
                          {hasBudget ? (
                            <div className="space-y-1.5 pt-1">
                              <div className="flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm">
                                <span className={isOver ? 'font-semibold text-rose-300' : 'font-semibold text-emerald-300'}>
                                  {hideAmounts
                                    ? isOver
                                      ? 'Over budget'
                                      : 'Within budget'
                                    : `${cat.category_name} — ${cat.budget_label}`}
                                </span>
                                <span className="text-slate-400">
                                  Budget: {formatAed(cat.effective_budget, hideAmounts, { decimals: 0 })}
                                  {period.month_count > 1 ? ` (${formatAed(cat.monthly_budget, hideAmounts, { decimals: 0 })}/mo)` : '/mo'}
                                </span>
                              </div>
                              <div className="w-full bg-slate-900 rounded-full h-2 overflow-hidden">
                                <div
                                  className={`h-full rounded-full ${isOver ? 'bg-rose-500' : 'bg-emerald-500'}`}
                                  style={{ width: `${Math.max(3, pctOfBudget)}%` }}
                                />
                              </div>
                            </div>
                          ) : (
                            <div className="text-xs text-slate-500">No monthly budget set · Click to configure</div>
                          )}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* ================= TAB 3: MERCHANTS ================= */}
          {activeSubTab === 'merchants' && (
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-lg sm:text-xl font-bold text-white">Merchant Spending</h2>
                  <p className="text-xs sm:text-sm text-slate-400 mt-0.5">{merchTab.excluded_note}</p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {MERCHANT_VIEWS.map((mv) => (
                    <button
                      key={mv.id}
                      type="button"
                      onClick={() => setMerchantSort(mv.id)}
                      className={`min-h-[36px] px-3 py-1.5 rounded-xl text-xs sm:text-sm font-semibold transition ${
                        merchantSort === mv.id
                          ? 'bg-blue-600 text-white'
                          : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
                      }`}
                    >
                      {mv.label}
                    </button>
                  ))}
                </div>
              </div>

              {merchTab.merchants.length === 0 ? (
                <p className="text-sm text-slate-400 py-10 text-center">
                  No eligible retail merchant purchases recorded for this period.
                </p>
              ) : (
                <>
                  <div className="space-y-2.5">
                    {(showAllMerchants ? merchTab.merchants : merchTab.merchants.slice(0, 10)).map((m, idx) => (
                      <button
                        key={`${m.merchant_key}-${idx}`}
                        type="button"
                        onClick={() =>
                          setMerchantHistoryTarget({ merchantPattern: m.merchant_key, merchantName: m.merchant })
                        }
                        className="w-full text-left rounded-2xl bg-slate-950/65 hover:bg-slate-800/75 border border-slate-800 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 transition"
                      >
                        <div className="flex items-start gap-3 min-w-0">
                          <span className="w-8 h-8 rounded-xl bg-slate-800 text-xs font-bold text-slate-200 flex items-center justify-center shrink-0 mt-0.5">
                            {idx + 1}
                          </span>
                          <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-base font-bold text-white truncate">{m.merchant}</span>
                              <span className="text-xs px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                                {m.category_name}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs sm:text-sm text-slate-400">
                              <span>
                                {m.count} {m.count === 1 ? 'transaction' : 'transactions'}
                              </span>
                              <span>Avg {formatAed(m.average_purchase, hideAmounts)}</span>
                              {merchantSort === 'largest_purchases' && (
                                <span>Largest {formatAed(m.largest_purchase, hideAmounts)}</span>
                              )}
                              {m.refund_amount > 0 && (
                                <span className="text-emerald-400">
                                  Refunds -{formatAed(m.refund_amount, hideAmounts)}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="text-left sm:text-right shrink-0 pl-11 sm:pl-0">
                          <div className="text-base sm:text-lg font-bold text-white">
                            {formatAed(m.total_spent, hideAmounts)}
                          </div>
                          <div className="text-xs text-slate-400">{m.percentage}% of retail purchases</div>
                        </div>
                      </button>
                    ))}
                  </div>

                  {merchTab.merchants.length > 10 && (
                    <button
                      type="button"
                      onClick={() => setShowAllMerchants((v) => !v)}
                      className="w-full min-h-[40px] rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-blue-300"
                    >
                      {showAllMerchants ? 'Show Top 10' : `Show All ${merchTab.merchants.length} Merchants`}
                    </button>
                  )}
                </>
              )}
            </div>
          )}

          {/* ================= TAB 4: BY CARD ================= */}
          {activeSubTab === 'by_card' && (
            <div className="space-y-5">
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg sm:text-xl font-bold text-white">Spending by Card</h2>
                    <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
                      Compare actual card spending during {period.label}. Cards without statements are marked unavailable rather than unused.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {CARD_SORT_OPTIONS.map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setCardSort(opt.id)}
                        className={`min-h-[34px] px-3 py-1 rounded-xl text-xs font-semibold transition ${
                          cardSort === opt.id
                            ? 'bg-blue-600 text-white'
                            : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>

                {cardTab.cards.length === 0 ? (
                  <p className="text-sm text-slate-400 py-8 text-center">No credit cards added yet.</p>
                ) : (
                  <div className="space-y-3.5">
                    {cardTab.cards.map((c) => (
                      <div
                        key={c.card_id}
                        className="rounded-2xl bg-slate-950/65 border border-slate-800 p-4 sm:p-5 space-y-3.5"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-base sm:text-lg font-bold text-white">
                                {c.bank} {c.card_name}
                              </span>
                              <span className="text-xs font-mono text-slate-400">•••• {c.last4}</span>
                              {!c.has_statement_coverage && (
                                <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30">
                                  No statement data
                                </span>
                              )}
                            </div>
                            <div className="text-xs sm:text-sm text-slate-400 mt-0.5">
                              {c.has_statement_coverage
                                ? `${c.transaction_count} ${c.transaction_count === 1 ? 'transaction' : 'transactions'} · ${c.percentage_of_total_charges}% of total charges`
                                : 'Import a statement for this period to see spending on this card.'}
                            </div>
                          </div>

                          <div className="text-right shrink-0">
                            <div className="text-xs uppercase font-semibold text-slate-400">Total Net Charges</div>
                            <div className="text-xl font-bold text-white">
                              {c.has_statement_coverage ? formatAed(c.total_net_charges, hideAmounts) : 'Unavailable'}
                            </div>
                          </div>
                        </div>

                        {c.has_statement_coverage && (
                          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-sm">
                            <div className="rounded-xl bg-slate-900/90 border border-slate-800 px-3.5 py-2.5">
                              <div className="text-xs text-slate-400">Purchases After Refunds</div>
                              <div className="font-bold text-white mt-0.5">
                                {formatAed(c.purchases_after_refunds, hideAmounts)}
                              </div>
                            </div>
                            <div className="rounded-xl bg-slate-900/90 border border-slate-800 px-3.5 py-2.5">
                              <div className="text-xs text-slate-400">Instalments</div>
                              <div className="font-bold text-purple-200 mt-0.5">
                                {formatAed(c.instalments, hideAmounts)}
                              </div>
                            </div>
                            <div className="rounded-xl bg-slate-900/90 border border-slate-800 px-3.5 py-2.5">
                              <div className="text-xs text-slate-400">Interest &amp; Fees</div>
                              <div className="font-bold text-rose-200 mt-0.5">
                                {formatAed(c.interest_and_fees, hideAmounts)}
                              </div>
                            </div>
                          </div>
                        )}

                        {/* Separate, clearly dated supplementary balance info */}
                        <div className="pt-2.5 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
                          <span>
                            Latest Reported Balance ({c.last_import_at ? c.last_import_at.slice(0, 10) : 'Statement'}):{' '}
                            <strong className="text-slate-200">
                              {formatAed(c.supplementary_outstanding_balance, hideAmounts)}
                            </strong>{' '}
                            of {formatAed(c.credit_limit, hideAmounts, { decimals: 0 })} limit ({c.utilization_percentage}%)
                          </span>
                          <div className="flex items-center gap-3">
                            {navigateAppTab && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => navigateAppTab('cards')}
                                  className="text-blue-400 hover:text-blue-300 font-semibold"
                                >
                                  My Cards
                                </button>
                                <button
                                  type="button"
                                  onClick={() => navigateAppTab('finance')}
                                  className="text-blue-400 hover:text-blue-300 font-semibold"
                                >
                                  Balances &amp; Bank Charges
                                </button>
                              </>
                            )}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <p className="text-xs text-slate-500">{cardTab.balance_note}</p>
              </div>
            </div>
          )}
        </div>
      ) : null}

      {/* Modals */}
      <CategoryDetailModal
        isOpen={Boolean(categoryDetailTarget)}
        onClose={() => setCategoryDetailTarget(null)}
        categoryId={categoryDetailTarget?.categoryId}
        categoryName={categoryDetailTarget?.categoryName}
        queryParams={buildParams()}
        hideAmounts={hideAmounts}
        onBudgetUpdated={() => {
          loadWorkspace();
          if (onCategoriesUpdated) onCategoriesUpdated();
        }}
        onInspectTransactions={onInspectTransactions}
      />

      <PeriodCompareModal
        isOpen={isCompareOpen}
        onClose={() => setIsCompareOpen(false)}
        selectedCardId={selectedCardId}
        spendingAttribute={spendingAttribute}
        hideAmounts={hideAmounts}
      />

      <MerchantHistoryModal
        isOpen={Boolean(merchantHistoryTarget)}
        onClose={() => setMerchantHistoryTarget(null)}
        merchantPattern={merchantHistoryTarget?.merchantPattern || ''}
        merchantName={merchantHistoryTarget?.merchantName || ''}
        cardId={selectedCardId}
        hideAmounts={hideAmounts}
      />
    </div>
  );
}
