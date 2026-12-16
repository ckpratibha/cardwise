import React, { useState, useMemo } from 'react';
import {
  CreditCard,
  ArrowLeft,
  ArrowRight,
  Sparkles,
  CalendarClock,
  Percent,
  Repeat,
  Lightbulb,
  Store,
  TrendingUp,
  CheckCircle2,
  Search,
  ShieldCheck,
  PieChart as PieChartIcon,
  BarChart3,
  Info,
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
  CartesianGrid,
} from 'recharts';
import {
  DEMO_CARDS,
  DEMO_MONTHLY_COMPARISON,
  DEMO_CATEGORY_COLORS,
  DEMO_MERCHANTS,
  DEMO_EMIS,
  DEMO_FINANCE_CHARGES,
  DEMO_SUBSCRIPTIONS,
  DEMO_SAVINGS_OPPORTUNITIES,
} from '../data/demoData';
import { formatCurrency } from '../utils/currency';
import { trackConversionEvent } from '../utils/analytics';

function formatShortDate(isoDate) {
  if (!isoDate) return '';
  const parts = String(isoDate).split('-');
  if (parts.length !== 3) return isoDate;
  const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  if (Number.isNaN(dt.getTime())) return isoDate;
  return dt.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload || !payload.length) return null;
  return (
    <div className="rounded-xl bg-slate-950/95 border border-slate-700 px-3 py-2 text-xs shadow-2xl">
      {label && <div className="font-bold text-white mb-1">{label}</div>}
      {payload.map((entry, idx) => (
        <div key={idx} className="flex items-center justify-between gap-4 text-slate-200">
          <span className="flex items-center gap-1.5">
            <span
              className="w-2 h-2 rounded-full shrink-0"
              style={{ backgroundColor: entry.color || entry.payload?.color || '#3b82f6' }}
            />
            <span className="truncate max-w-[140px]">{entry.name}</span>
          </span>
          <span className="font-mono font-bold text-white whitespace-nowrap">
            {formatCurrency(entry.value)}
          </span>
        </div>
      ))}
    </div>
  );
}

export default function DemoDashboard({ onBackToHome, onStartFree, onSignIn }) {
  const [selectedCardId, setSelectedCardId] = useState('all');
  const [paidCardIds, setPaidCardIds] = useState({});
  const [merchantSearch, setMerchantSearch] = useState('');
  const [merchantCategoryFilter, setMerchantCategoryFilter] = useState('All');

  const filteredCards = useMemo(
    () => (selectedCardId === 'all' ? DEMO_CARDS : DEMO_CARDS.filter((c) => c.id === selectedCardId)),
    [selectedCardId]
  );

  const filteredMerchants = useMemo(() => {
    const base =
      selectedCardId === 'all'
        ? DEMO_MERCHANTS
        : DEMO_MERCHANTS.filter((m) => m.cardId === selectedCardId);
    return base
      .filter((m) => {
        if (merchantCategoryFilter !== 'All' && m.category !== merchantCategoryFilter) return false;
        if (merchantSearch.trim()) {
          const q = merchantSearch.trim().toLowerCase();
          return (
            m.merchant.toLowerCase().includes(q) || m.category.toLowerCase().includes(q)
          );
        }
        return true;
      })
      .sort((a, b) => b.amount - a.amount);
  }, [selectedCardId, merchantSearch, merchantCategoryFilter]);

  const filteredEmis = useMemo(
    () => (selectedCardId === 'all' ? DEMO_EMIS : DEMO_EMIS.filter((e) => e.cardId === selectedCardId)),
    [selectedCardId]
  );

  const filteredFinanceCharges = useMemo(
    () =>
      selectedCardId === 'all'
        ? DEMO_FINANCE_CHARGES
        : DEMO_FINANCE_CHARGES.filter((f) => f.cardId === selectedCardId),
    [selectedCardId]
  );

  const filteredSubscriptions = useMemo(
    () =>
      selectedCardId === 'all'
        ? DEMO_SUBSCRIPTIONS
        : DEMO_SUBSCRIPTIONS.filter((s) => s.cardId === selectedCardId),
    [selectedCardId]
  );

  const filteredSavings = useMemo(
    () =>
      selectedCardId === 'all'
        ? DEMO_SAVINGS_OPPORTUNITIES
        : DEMO_SAVINGS_OPPORTUNITIES.filter((s) => s.cardIds.includes(selectedCardId)),
    [selectedCardId]
  );

  const categoryChartData = useMemo(() => {
    const map = {};
    const merchantsForScope =
      selectedCardId === 'all'
        ? DEMO_MERCHANTS
        : DEMO_MERCHANTS.filter((m) => m.cardId === selectedCardId);
    for (const m of merchantsForScope) {
      map[m.category] = (map[m.category] || 0) + m.amount;
    }
    const financeSum = filteredFinanceCharges.reduce((s, f) => s + f.amount, 0);
    if (financeSum > 0) {
      map['Finance & Fees'] = (map['Finance & Fees'] || 0) + financeSum;
    }
    const entries = Object.entries(map)
      .map(([name, value]) => ({
        name,
        value: Number(value.toFixed(2)),
        color: DEMO_CATEGORY_COLORS[name] || '#64748b',
      }))
      .sort((a, b) => b.value - a.value);
    const total = entries.reduce((sum, e) => sum + e.value, 0) || 1;
    return entries.map((e) => ({ ...e, pct: Math.round((e.value / total) * 100) }));
  }, [selectedCardId, filteredFinanceCharges]);

  const monthlyComparisonData = useMemo(() => {
    return DEMO_MONTHLY_COMPARISON.map((row) => {
      const total =
        selectedCardId === 'all'
          ? row['demo-adcb'] + row['demo-enbd'] + row['demo-hsbc']
          : row[selectedCardId] || 0;
      return {
        month: row.month,
        Spend: total,
      };
    });
  }, [selectedCardId]);

  const kpis = useMemo(() => {
    const monthlySpend = filteredCards.reduce((s, c) => s + c.monthly_spend, 0);
    const totalDue = filteredCards.reduce(
      (s, c) => s + (paidCardIds[c.id] ? 0 : c.statement_total_due),
      0
    );
    const totalOutstanding = filteredCards.reduce((s, c) => s + c.statement_current_balance, 0);
    const totalLimit = filteredCards.reduce((s, c) => s + c.credit_limit, 0);
    const utilPct = totalLimit > 0 ? Math.round((totalOutstanding / totalLimit) * 1000) / 10 : 0;
    const emiMonthly = filteredEmis.reduce((s, e) => s + e.monthlyAmount, 0);
    const financeTotal = filteredFinanceCharges.reduce((s, f) => s + f.amount, 0);
    const subMonthly = filteredSubscriptions.reduce((s, x) => s + x.amount, 0);
    const savingsMonthly = filteredSavings.reduce((s, x) => s + x.estimatedMonthlyAed, 0);

    const lastMonth = monthlyComparisonData[monthlyComparisonData.length - 1]?.Spend || 0;
    const prevMonth = monthlyComparisonData[monthlyComparisonData.length - 2]?.Spend || 1;
    const momDeltaPct = Math.round(((lastMonth - prevMonth) / prevMonth) * 1000) / 10;

    return {
      monthlySpend,
      totalDue,
      totalOutstanding,
      totalLimit,
      utilPct,
      emiMonthly,
      financeTotal,
      subMonthly,
      savingsMonthly,
      momDeltaPct,
    };
  }, [
    filteredCards,
    paidCardIds,
    filteredEmis,
    filteredFinanceCharges,
    filteredSubscriptions,
    filteredSavings,
    monthlyComparisonData,
  ]);

  const availableMerchantCategories = useMemo(() => {
    const set = new Set(DEMO_MERCHANTS.map((m) => m.category));
    return ['All', ...Array.from(set)];
  }, []);

  const togglePaid = (cardId) => {
    setPaidCardIds((prev) => ({ ...prev, [cardId]: !prev[cardId] }));
  };

  const handleStartFreeClick = (source) => {
    trackConversionEvent('registration_started', { source });
    onStartFree();
  };

  return (
    <div className="min-h-screen bg-[#0b0f19] text-slate-100 overflow-x-hidden selection:bg-blue-500/30">
      {/* Sticky Demo Top Navigation */}
      <header className="sticky top-0 z-40 bg-[#0b0f19]/92 backdrop-blur-md border-b border-slate-800/80">
        <div className="max-w-7xl mx-auto px-3 sm:px-6 h-16 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 sm:gap-3 min-w-0">
            <button
              type="button"
              onClick={onBackToHome}
              className="inline-flex items-center justify-center gap-1.5 min-h-[40px] px-2.5 sm:px-3 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-300 hover:text-white transition whitespace-nowrap shrink-0"
              aria-label="Back to homepage"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Back</span>
            </button>
            <div className="flex items-center gap-2 min-w-0 overflow-hidden">
              <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center text-white shadow-lg shadow-blue-500/30 shrink-0">
                <CreditCard className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="text-sm font-bold text-white tracking-tight whitespace-nowrap">
                    CardWise
                  </span>
                  <span className="hidden min-[360px]:inline-flex px-1.5 py-0.5 rounded-md bg-blue-500/20 border border-blue-500/35 text-blue-300 text-[10px] font-bold uppercase whitespace-nowrap">
                    Live Demo
                  </span>
                </div>
                <span className="text-[10px] text-slate-400 hidden sm:block truncate">
                  Interactive Sandbox • Sample UAE Data
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={onSignIn}
              className="hidden sm:inline-flex items-center min-h-[40px] px-3 py-2 rounded-xl text-xs font-semibold text-slate-300 hover:text-white hover:bg-slate-800/80 transition whitespace-nowrap"
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => handleStartFreeClick('demo_banner')}
              className="inline-flex items-center gap-1.5 min-h-[40px] px-3 sm:px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold shadow-lg shadow-blue-600/30 transition active:scale-95 whitespace-nowrap"
            >
              <span className="sm:hidden">Start Free</span>
              <span className="hidden sm:inline">Analyse My Statement Free</span>
              <ArrowRight className="w-3.5 h-3.5 shrink-0" />
            </button>
          </div>
        </div>
      </header>

      {/* Isolated Sandbox Notice Strip */}
      <div className="bg-blue-950/35 border-b border-blue-500/25 px-3 sm:px-6 py-2.5">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
          <div className="flex items-start sm:items-center gap-2 text-blue-200">
            <Info className="w-4 h-4 text-blue-400 shrink-0 mt-0.5 sm:mt-0" />
            <span>
              <strong className="text-white">Interactive Demo Mode:</strong> All balances, cards,
              EMIs, charges, and savings examples below use fictional UAE sample data — completely
              isolated from real customer accounts. No registration required.
            </span>
          </div>
          <span className="text-[11px] font-mono text-blue-300/90 whitespace-nowrap shrink-0">
            Currency: AED
          </span>
        </div>
      </div>

      {/* Main Demo Content */}
      <main className="max-w-7xl mx-auto px-3 sm:px-6 py-6 sm:py-8 space-y-6 sm:space-y-8">
        {/* Card Filter Bar */}
        <section className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <h1 className="text-xl sm:text-2xl font-extrabold text-white tracking-tight">
              UAE Credit Card Financial Overview
            </h1>
            <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
              Filter by sample card below to see how CardWise breaks down spending, EMIs, fees, and
              due dates.
            </p>
          </div>

          <div
            className="flex items-center gap-2 overflow-x-auto pb-1 -mx-1 px-1"
            role="tablist"
            aria-label="Filter demo by sample credit card"
          >
            <button
              type="button"
              role="tab"
              aria-selected={selectedCardId === 'all'}
              onClick={() => setSelectedCardId('all')}
              className={`min-h-[40px] px-3.5 py-2 rounded-xl text-xs font-semibold transition whitespace-nowrap shrink-0 border ${
                selectedCardId === 'all'
                  ? 'bg-blue-600 border-blue-500 text-white shadow-lg shadow-blue-600/25'
                  : 'bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700 hover:text-white'
              }`}
            >
              All Sample Cards ({DEMO_CARDS.length})
            </button>
            {DEMO_CARDS.map((card) => (
              <button
                key={card.id}
                type="button"
                role="tab"
                aria-selected={selectedCardId === card.id}
                onClick={() => setSelectedCardId(card.id)}
                className={`min-h-[40px] px-3.5 py-2 rounded-xl text-xs font-semibold transition whitespace-nowrap shrink-0 border ${
                  selectedCardId === card.id
                    ? 'bg-blue-600 border-blue-500 text-white shadow-lg shadow-blue-600/25'
                    : 'bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700 hover:text-white'
                }`}
              >
                {card.bank} (*{card.last4})
              </button>
            ))}
          </div>
        </section>

        {/* Top Financial Metric Cards */}
        <section
          aria-label="Key financial metrics"
          className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5 sm:gap-4"
        >
          {/* Monthly Spending */}
          <div className="p-4 sm:p-5 rounded-2xl bg-slate-900/90 border border-slate-800 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                Monthly Spending
              </span>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 text-[10px] font-bold whitespace-nowrap">
                <TrendingUp className="w-3 h-3" />
                {kpis.momDeltaPct > 0 ? `+${kpis.momDeltaPct}%` : `${kpis.momDeltaPct}%`} vs Nov
              </span>
            </div>
            <div className="text-xl sm:text-2xl font-mono font-black text-white tabular-nums whitespace-nowrap">
              {formatCurrency(kpis.monthlySpend)}
            </div>
            <div className="text-[11px] text-slate-400">
              Total Outstanding:{' '}
              <span className="font-mono text-slate-200 whitespace-nowrap">
                {formatCurrency(kpis.totalOutstanding)}
              </span>{' '}
              ({kpis.utilPct}% limit)
            </div>
          </div>

          {/* Total Payment Due */}
          <div className="p-4 sm:p-5 rounded-2xl bg-gradient-to-br from-blue-950/60 to-slate-900 border border-blue-500/35 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-blue-300">
                Total Payment Due
              </span>
              <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
            </div>
            <div className="text-xl sm:text-2xl font-mono font-black text-white tabular-nums whitespace-nowrap">
              {formatCurrency(kpis.totalDue)}
            </div>
            <div className="text-[11px] text-blue-200/80">
              {filteredCards.filter((c) => !paidCardIds[c.id]).length} unpaid sample statement
              {filteredCards.filter((c) => !paidCardIds[c.id]).length === 1 ? '' : 's'}
            </div>
          </div>

          {/* Active EMIs */}
          <div className="p-4 sm:p-5 rounded-2xl bg-purple-950/25 border border-purple-500/35 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-purple-300">
                EMI Commitments
              </span>
              <CalendarClock className="w-4 h-4 text-purple-400 shrink-0" />
            </div>
            <div className="text-xl sm:text-2xl font-mono font-black text-purple-100 tabular-nums whitespace-nowrap">
              {formatCurrency(kpis.emiMonthly)}
              <span className="text-xs font-normal text-purple-300/80"> /mo</span>
            </div>
            <div className="text-[11px] text-purple-200/75">
              {filteredEmis.length} active installment plan{filteredEmis.length === 1 ? '' : 's'}{' '}
              tracked separately
            </div>
          </div>

          {/* Finance & Bank Charges */}
          <div className="p-4 sm:p-5 rounded-2xl bg-rose-950/25 border border-rose-500/35 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-rose-300">
                Finance &amp; Charges
              </span>
              <Percent className="w-4 h-4 text-rose-400 shrink-0" />
            </div>
            <div className="text-xl sm:text-2xl font-mono font-black text-rose-200 tabular-nums whitespace-nowrap">
              {formatCurrency(kpis.financeTotal)}
            </div>
            <div className="text-[11px] text-rose-200/75">
              Interest, Credit Shield, FX fees &amp; 5% VAT
            </div>
          </div>
        </section>

        {/* Sample Credit Cards & Upcoming Payment Dates */}
        <section aria-label="Sample credit cards and upcoming payment dates" className="space-y-3.5">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
              <CreditCard className="w-4 h-4 text-blue-400" />
              <span>Sample UAE Credit Cards &amp; Upcoming Payment Dates</span>
            </h2>
            <span className="text-xs text-slate-400">
              Click &ldquo;Mark Paid&rdquo; to preview reminder tracking
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {filteredCards.map((card) => {
              const util = Math.min(
                100,
                Math.round((card.statement_current_balance / card.credit_limit) * 100)
              );
              const isPaid = Boolean(paidCardIds[card.id]);
              return (
                <div
                  key={card.id}
                  className="rounded-2xl bg-slate-900/90 border border-slate-800 overflow-hidden flex flex-col justify-between"
                >
                  {/* Visual Card Header */}
                  <div className={`p-4 bg-gradient-to-br ${card.gradient} border-b border-white/10`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-blue-200">
                        {card.bank}
                      </span>
                      <span className="px-2 py-0.5 rounded-md bg-black/30 text-[10px] font-mono font-bold text-slate-200">
                        {card.card_type} •••• {card.last4}
                      </span>
                    </div>
                    <div className="text-sm font-bold text-white mt-2 truncate">{card.name}</div>
                    <div className="mt-3 space-y-1.5">
                      <div className="flex items-center justify-between text-[11px] text-blue-100/85">
                        <span>Balance / Limit</span>
                        <span className="font-mono font-semibold whitespace-nowrap">
                          {formatCurrency(card.statement_current_balance, {
                            minimumFractionDigits: 0,
                            maximumFractionDigits: 0,
                          })}{' '}
                          / {formatCurrency(card.credit_limit, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}
                        </span>
                      </div>
                      <div className="h-1.5 rounded-full bg-black/35 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            util > 50 ? 'bg-amber-400' : 'bg-emerald-400'
                          }`}
                          style={{ width: `${util}%` }}
                        />
                      </div>
                    </div>
                  </div>

                  {/* Payment Due Box */}
                  <div className="p-4 space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block">
                          Payment Due Date
                        </span>
                        <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
                          <span className="text-xs font-mono font-bold text-white whitespace-nowrap">
                            {formatShortDate(card.statement_due_date)}
                          </span>
                          {isPaid ? (
                            <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/35 text-emerald-300 text-[10px] font-bold">
                              Marked Paid
                            </span>
                          ) : (
                            <span
                              className={`px-1.5 py-0.5 rounded text-[10px] font-bold border whitespace-nowrap ${
                                card.days_until_due <= 7
                                  ? 'bg-amber-500/20 border-amber-500/40 text-amber-300'
                                  : 'bg-blue-500/15 border-blue-500/35 text-blue-300'
                              }`}
                            >
                              In {card.days_until_due}d
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="text-right shrink-0">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-300 block">
                          Total Payment Due
                        </span>
                        <span
                          className={`text-sm font-mono font-black tabular-nums whitespace-nowrap block mt-0.5 ${
                            isPaid ? 'text-slate-500 line-through' : 'text-white'
                          }`}
                        >
                          {formatCurrency(card.statement_total_due)}
                        </span>
                        <span className="text-[10px] font-mono text-slate-400 whitespace-nowrap block">
                          Min: {formatCurrency(card.statement_min_due)}
                        </span>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => togglePaid(card.id)}
                      className={`w-full min-h-[40px] rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 border transition ${
                        isPaid
                          ? 'bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700'
                          : 'bg-emerald-600/15 hover:bg-emerald-600/25 border-emerald-500/35 text-emerald-300'
                      }`}
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      <span>{isPaid ? 'Undo Sample Paid' : 'Mark Sample Cycle Paid'}</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Charts Grid: Spending Category Chart + Monthly Comparison */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Spending by Category */}
          <div className="lg:col-span-6 p-4 sm:p-6 rounded-2xl bg-slate-900/90 border border-slate-800 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <PieChartIcon className="w-4 h-4 text-blue-400" />
                  <span>Spending by Category</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Auto-categorized UAE merchants and bank charges
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-12 gap-4 items-center">
              <div className="sm:col-span-6 h-56 w-full min-w-0">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={categoryChartData}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={52}
                      outerRadius={82}
                      paddingAngle={2}
                      stroke="#0b0f19"
                      strokeWidth={2}
                      isAnimationActive={false}
                    >
                      {categoryChartData.map((entry) => (
                        <Cell key={entry.name} fill={entry.color} />
                      ))}
                    </Pie>
                    <Tooltip content={<ChartTooltip />} />
                  </PieChart>
                </ResponsiveContainer>
              </div>

              <div className="sm:col-span-6 space-y-2 max-h-60 overflow-y-auto pr-1">
                {categoryChartData.map((cat) => (
                  <div
                    key={cat.name}
                    className="flex items-center justify-between gap-2 text-xs py-1 border-b border-slate-800/70 last:border-0"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className="w-2.5 h-2.5 rounded-full shrink-0"
                        style={{ backgroundColor: cat.color }}
                      />
                      <span className="text-slate-200 truncate">{cat.name}</span>
                    </div>
                    <div className="text-right shrink-0 flex items-center gap-2">
                      <span className="text-[10px] text-slate-400 font-mono">{cat.pct}%</span>
                      <span className="font-mono font-bold text-white whitespace-nowrap">
                        {formatCurrency(cat.value)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* 6-Month Spending Comparison */}
          <div className="lg:col-span-6 p-4 sm:p-6 rounded-2xl bg-slate-900/90 border border-slate-800 space-y-4">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <BarChart3 className="w-4 h-4 text-indigo-400" />
                  <span>6-Month Spending Comparison</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Monthly card expenditure trend in AED (Jul – Dec)
                </p>
              </div>
              <span className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-[11px] font-mono text-slate-300 whitespace-nowrap">
                Dec vs Nov: {kpis.momDeltaPct > 0 ? `+${kpis.momDeltaPct}%` : `${kpis.momDeltaPct}%`}
              </span>
            </div>

            <div className="h-56 w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={monthlyComparisonData}
                  margin={{ top: 8, right: 8, left: -12, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis
                    dataKey="month"
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v) => `${Math.round(v / 1000)}k`}
                  />
                  <Tooltip content={<ChartTooltip />} cursor={{ fill: 'rgba(59,130,246,0.08)' }} />
                  <Bar
                    dataKey="Spend"
                    fill="#3b82f6"
                    radius={[6, 6, 0, 0]}
                    maxBarSize={38}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </section>

        {/* EMI Commitments + Finance & Bank Charges */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* EMI Commitments (Purple CardWise Style) */}
          <div className="lg:col-span-6 p-4 sm:p-6 rounded-2xl bg-purple-950/15 border border-purple-500/30 space-y-4">
            <div className="flex items-start justify-between gap-2 flex-wrap">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <CalendarClock className="w-4 h-4 text-purple-400" />
                  <span>Installment Plans &amp; EMIs</span>
                </h2>
                <p className="text-xs text-purple-200/75 mt-0.5">
                  Separated from regular spend with automatic (X/Y) progress tracking
                </p>
              </div>
              <span className="px-2.5 py-1 rounded-lg bg-purple-500/20 border border-purple-500/35 text-xs font-mono font-bold text-purple-200 whitespace-nowrap">
                {formatCurrency(kpis.emiMonthly)}/mo
              </span>
            </div>

            {filteredEmis.length === 0 ? (
              <div className="p-6 rounded-xl bg-slate-950/60 border border-slate-800 text-center text-xs text-slate-400">
                No active installment plans on this selected sample card.
              </div>
            ) : (
              <div className="space-y-3">
                {filteredEmis.map((emi) => {
                  const pct = Math.round((emi.currentInstallment / emi.totalInstallments) * 100);
                  return (
                    <div
                      key={emi.id}
                      className="p-3.5 rounded-xl bg-slate-950/80 border border-purple-500/25 space-y-2.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="px-1.5 py-0.5 rounded bg-purple-500/20 border border-purple-500/35 text-purple-200 text-[10px] font-mono font-bold">
                              EMI {emi.currentInstallment}/{emi.totalInstallments}
                            </span>
                            <span className="text-[10px] text-slate-400 font-semibold">
                              {emi.bank} (*{emi.cardLast4}) • {emi.interestRate}
                            </span>
                          </div>
                          <div className="text-xs sm:text-sm font-bold text-white mt-1">
                            {emi.title}
                          </div>
                        </div>
                        <div className="text-right shrink-0">
                          <span className="text-sm font-mono font-black text-purple-200 whitespace-nowrap block">
                            {formatCurrency(emi.monthlyAmount)}
                          </span>
                          <span className="text-[10px] text-slate-400 whitespace-nowrap block">
                            Ends {emi.endsLabel}
                          </span>
                        </div>
                      </div>
                      <div className="space-y-1">
                        <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-purple-500 to-indigo-400"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <div className="flex items-center justify-between text-[10px] text-slate-400">
                          <span>{pct}% paid</span>
                          <span className="font-mono whitespace-nowrap">
                            Remaining: {formatCurrency(emi.remainingPrincipal)}
                          </span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Finance & Bank Charges Breakdown */}
          <div className="lg:col-span-6 p-4 sm:p-6 rounded-2xl bg-rose-950/15 border border-rose-500/30 space-y-4">
            <div className="flex items-start justify-between gap-2 flex-wrap">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <Percent className="w-4 h-4 text-rose-400" />
                  <span>Finance &amp; Bank Charges</span>
                </h2>
                <p className="text-xs text-rose-200/75 mt-0.5">
                  Interest, Credit Shield, FX fees, late charges &amp; 5% VAT surfaced clearly
                </p>
              </div>
              <span className="px-2.5 py-1 rounded-lg bg-rose-500/20 border border-rose-500/35 text-xs font-mono font-bold text-rose-200 whitespace-nowrap">
                {formatCurrency(kpis.financeTotal)}
              </span>
            </div>

            <div className="divide-y divide-rose-500/15 rounded-xl bg-slate-950/80 border border-rose-500/25">
              {filteredFinanceCharges.map((fc) => (
                <div
                  key={fc.id}
                  className="px-3.5 py-3 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-white">{fc.label}</div>
                    <div className="flex items-center gap-2 mt-0.5 text-[11px] text-slate-400 flex-wrap">
                      <span>{fc.bank}</span>
                      <span>•</span>
                      <span className="px-1.5 py-0.2 rounded bg-rose-500/15 text-rose-300 text-[10px] font-semibold">
                        {fc.chargeType}
                      </span>
                    </div>
                  </div>
                  <span className="font-mono font-bold text-rose-300 whitespace-nowrap shrink-0">
                    {formatCurrency(fc.amount)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Recurring Subscriptions + Example Savings Opportunities */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Recurring Subscriptions */}
          <div className="lg:col-span-6 p-4 sm:p-6 rounded-2xl bg-slate-900/90 border border-slate-800 space-y-4">
            <div className="flex items-start justify-between gap-2 flex-wrap">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <Repeat className="w-4 h-4 text-indigo-400" />
                  <span>Recurring Subscriptions</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Detected repeat monthly charges across your statements
                </p>
              </div>
              <div className="text-right">
                <span className="text-xs font-mono font-bold text-white whitespace-nowrap block">
                  {formatCurrency(kpis.subMonthly)}/mo
                </span>
                <span className="text-[10px] font-mono text-slate-400 whitespace-nowrap block">
                  ~{formatCurrency(kpis.subMonthly * 12)}/yr
                </span>
              </div>
            </div>

            <div className="divide-y divide-slate-800/80 rounded-xl bg-slate-950/70 border border-slate-800">
              {filteredSubscriptions.map((sub) => (
                <div
                  key={sub.id}
                  className="px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-100 truncate">{sub.merchant}</div>
                    <div className="text-[11px] text-slate-400">
                      {sub.category} • Next est. {formatShortDate(sub.nextBilling)}
                    </div>
                  </div>
                  <span className="font-mono font-bold text-indigo-300 whitespace-nowrap shrink-0">
                    {formatCurrency(sub.amount)}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Example Savings Opportunities */}
          <div className="lg:col-span-6 p-4 sm:p-6 rounded-2xl bg-emerald-950/15 border border-emerald-500/30 space-y-4">
            <div className="flex items-start justify-between gap-2 flex-wrap">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <Lightbulb className="w-4 h-4 text-emerald-400" />
                  <span>Example Savings Opportunities</span>
                </h2>
                <p className="text-xs text-emerald-200/75 mt-0.5">
                  Illustrative examples calculated from this fictional sample dataset
                </p>
              </div>
              <span className="px-2.5 py-1 rounded-lg bg-emerald-500/20 border border-emerald-500/35 text-xs font-mono font-bold text-emerald-200 whitespace-nowrap">
                Example: {formatCurrency(kpis.savingsMonthly)}/mo
              </span>
            </div>

            <div className="space-y-3">
              {filteredSavings.map((item) => (
                <div
                  key={item.id}
                  className="p-3.5 rounded-xl bg-slate-950/80 border border-emerald-500/25 space-y-1.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="space-y-0.5">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                        {item.category}
                      </span>
                      <h3 className="text-xs sm:text-sm font-bold text-white">{item.title}</h3>
                    </div>
                    <span className="px-2 py-0.5 rounded-md bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[11px] font-mono font-bold whitespace-nowrap shrink-0">
                      {formatCurrency(item.estimatedMonthlyAed)}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-300 leading-relaxed">{item.description}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Merchant-Level Spending Explorer */}
        <section className="p-4 sm:p-6 rounded-2xl bg-slate-900/90 border border-slate-800 space-y-4">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div>
              <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
                <Store className="w-4 h-4 text-blue-400" />
                <span>Merchant-Level Spending</span>
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Search and filter sample UAE merchants to see where every dirham goes
              </p>
            </div>

            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={merchantSearch}
                  onChange={(e) => setMerchantSearch(e.target.value)}
                  placeholder="Filter merchants..."
                  aria-label="Filter demo merchants"
                  className="w-full sm:w-48 min-h-[40px] pl-8 pr-3 py-1.5 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
                />
              </div>
              <select
                value={merchantCategoryFilter}
                onChange={(e) => setMerchantCategoryFilter(e.target.value)}
                aria-label="Filter merchants by category"
                className="min-h-[40px] px-3 py-1.5 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-200 focus:outline-none focus:border-blue-500"
              >
                {availableMerchantCategories.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat === 'All' ? 'All Categories' : cat}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {filteredMerchants.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-400 rounded-xl bg-slate-950/60 border border-slate-800">
              No sample merchants match your filter.
            </div>
          ) : (
            <div className="divide-y divide-slate-800/80 rounded-xl bg-slate-950/70 border border-slate-800">
              {filteredMerchants.map((m) => {
                const maxAmt = filteredMerchants[0]?.amount || 1;
                const barWidth = Math.max(6, Math.round((m.amount / maxAmt) * 100));
                const cardObj = DEMO_CARDS.find((c) => c.id === m.cardId);
                const dotColor = DEMO_CATEGORY_COLORS[m.category] || '#3b82f6';
                return (
                  <div
                    key={m.id}
                    className="p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 text-xs"
                  >
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex items-center justify-between sm:justify-start gap-2 flex-wrap">
                        <span className="font-bold text-white">{m.merchant}</span>
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-900 border border-slate-800 text-[10px] text-slate-300">
                          <span
                            className="w-1.5 h-1.5 rounded-full"
                            style={{ backgroundColor: dotColor }}
                          />
                          {m.category}
                        </span>
                        {cardObj && (
                          <span className="text-[10px] font-mono text-slate-400">
                            {cardObj.bank} (*{cardObj.last4})
                          </span>
                        )}
                      </div>
                      <div className="h-1.5 rounded-full bg-slate-900 overflow-hidden max-w-md">
                        <div
                          className="h-full rounded-full"
                          style={{ width: `${barWidth}%`, backgroundColor: dotColor }}
                        />
                      </div>
                    </div>

                    <div className="flex items-center justify-between sm:justify-end gap-4 shrink-0">
                      <span className="text-[11px] text-slate-400 whitespace-nowrap">
                        {m.txCount} {m.txCount === 1 ? 'tx' : 'txs'} • {formatShortDate(m.lastDate)}
                      </span>
                      <span className="text-sm font-mono font-black text-white tabular-nums whitespace-nowrap">
                        {formatCurrency(m.amount)}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Bottom Conversion CTA */}
        <section className="rounded-2xl bg-gradient-to-r from-blue-950/70 via-slate-900 to-indigo-950/70 border border-blue-500/35 p-6 sm:p-8 flex flex-col md:flex-row items-start md:items-center justify-between gap-5">
          <div className="space-y-1.5 max-w-xl">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-blue-300">
              <Sparkles className="w-3.5 h-3.5" /> Ready to see your own numbers?
            </span>
            <h2 className="text-xl sm:text-2xl font-extrabold text-white tracking-tight">
              Upload your first UAE statement in under a minute.
            </h2>
            <p className="text-xs sm:text-sm text-slate-300">
              Free for up to 5 cards forever. No bank login credentials required — uploaded PDFs are
              parsed in memory and never stored permanently.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3 shrink-0 w-full md:w-auto">
            <button
              type="button"
              onClick={() => handleStartFreeClick('demo_cta')}
              className="flex-1 md:flex-none inline-flex items-center justify-center gap-2 min-h-[44px] px-5 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold shadow-xl shadow-blue-600/30 transition active:scale-95 whitespace-nowrap"
            >
              <span>Analyse My Statement Free</span>
              <ArrowRight className="w-4 h-4 shrink-0" />
            </button>
          </div>
        </section>
      </main>
    </div>
  );
}
