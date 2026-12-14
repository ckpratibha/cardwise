import React, { useState, useEffect } from 'react';
import {
  PieChart as PieIcon,
  BarChart3,
  TrendingUp,
  Store,
  Layers,
  Calendar,
  RotateCcw,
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

const formatISODate = (d) => {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
};

const DATE_PRESETS = [
  { id: 'all', label: 'All Time (Till Date)' },
  { id: 'this_month', label: 'This Month' },
  { id: 'last_month', label: 'Last Month' },
  { id: 'last_3m', label: 'Last 3 Months' },
  { id: 'last_6m', label: 'Last 6 Months' },
  { id: 'ytd', label: 'This Year (YTD)' },
];

export default function Analytics({ cards = [], selectedCardId, setSelectedCardId }) {
  const [categoryBreakdown, setCategoryBreakdown] = useState([]);
  const [monthlyTrends, setMonthlyTrends] = useState([]);
  const [cardsComparison, setCardsComparison] = useState([]);
  const [topMerchants, setTopMerchants] = useState([]);
  const [dateBounds, setDateBounds] = useState({ min_date: null, max_date: null, total_transactions: 0 });
  const [isLoading, setIsLoading] = useState(true);

  // Date range filter state — defaults to All Time (complete record till date)
  const [activePreset, setActivePreset] = useState('all');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  useEffect(() => {
    loadAnalytics();
  }, [selectedCardId, startDate, endDate]);

  const applyPreset = (presetId) => {
    setActivePreset(presetId);
    const today = new Date();
    const todayStr = formatISODate(today);

    if (presetId === 'all') {
      setStartDate('');
      setEndDate('');
      return;
    }

    if (presetId === 'this_month') {
      const start = new Date(today.getFullYear(), today.getMonth(), 1);
      setStartDate(formatISODate(start));
      setEndDate(todayStr);
    } else if (presetId === 'last_month') {
      const start = new Date(today.getFullYear(), today.getMonth() - 1, 1);
      const end = new Date(today.getFullYear(), today.getMonth(), 0);
      setStartDate(formatISODate(start));
      setEndDate(formatISODate(end));
    } else if (presetId === 'last_3m') {
      const start = new Date(today.getFullYear(), today.getMonth() - 2, 1);
      setStartDate(formatISODate(start));
      setEndDate(todayStr);
    } else if (presetId === 'last_6m') {
      const start = new Date(today.getFullYear(), today.getMonth() - 5, 1);
      setStartDate(formatISODate(start));
      setEndDate(todayStr);
    } else if (presetId === 'ytd') {
      const start = new Date(today.getFullYear(), 0, 1);
      setStartDate(formatISODate(start));
      setEndDate(todayStr);
    }
  };

  const handleCustomStartChange = (val) => {
    setStartDate(val);
    setActivePreset(val || endDate ? 'custom' : 'all');
  };

  const handleCustomEndChange = (val) => {
    setEndDate(val);
    setActivePreset(startDate || val ? 'custom' : 'all');
  };

  const loadAnalytics = async () => {
    setIsLoading(true);
    try {
      const [catData, trendsData, cardsData, merchantsData, boundsData] = await Promise.all([
        api.getCategoryBreakdown({
          card_id: selectedCardId || '',
          start_date: startDate || '',
          end_date: endDate || '',
        }),
        api.getMonthlyTrends(selectedCardId || null, null, startDate || null, endDate || null),
        api.getCardsComparison(startDate || null, endDate || null),
        api.getTopMerchants(selectedCardId || null, 10, startDate || null, endDate || null),
        api.getDateBounds(selectedCardId || null),
      ]);
      setCategoryBreakdown(catData);
      setMonthlyTrends(trendsData);
      setCardsComparison(cardsData);
      setTopMerchants(merchantsData);
      setDateBounds(boundsData);
    } catch (err) {
      console.error(err);
    } finally {
      setIsLoading(false);
    }
  };

  const totalSpent = categoryBreakdown.reduce((sum, c) => sum + (c.total_amount || 0), 0);
  const totalCredits = monthlyTrends.reduce((sum, m) => sum + (m.total_credits || 0), 0);
  const totalDebits = monthlyTrends.reduce((sum, m) => sum + (m.total_debits || 0), 0);
  const isAllTime = !startDate && !endDate;

  const activeRangeLabel = isAllTime
    ? dateBounds.min_date && dateBounds.max_date
      ? `Complete Record Till Date (${dateBounds.min_date} to ${dateBounds.max_date})`
      : 'Complete Record Till Date'
    : `${startDate || 'Beginning'} to ${endDate || 'Today'}`;

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Spending Analytics &amp; Insights</h1>
          <p className="text-slate-400 text-sm mt-1">
            Deep-dive into your financial habits, category distributions, monthly trajectories, and merchant rankings.
          </p>
        </div>
        <div className="text-xs font-mono text-slate-400 bg-slate-900 border border-slate-800 px-3 py-1.5 rounded-xl">
          {activeRangeLabel}
        </div>
      </div>

      {/* Date Range Filter Bar */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-xl space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Quick Presets */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400 mr-1">
              <Calendar className="w-3.5 h-3.5 text-blue-400" />
              <span>Date Range:</span>
            </span>
            {DATE_PRESETS.map((preset) => (
              <button
                key={preset.id}
                type="button"
                onClick={() => applyPreset(preset.id)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  activePreset === preset.id
                    ? 'bg-blue-600 text-white shadow-md shadow-blue-600/25'
                    : 'bg-slate-800 text-slate-300 hover:bg-slate-700 hover:text-white border border-slate-700/70'
                }`}
              >
                {preset.label}
              </button>
            ))}
          </div>

          {/* Custom Start / End Date Inputs */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5">
              <label className="text-[11px] font-semibold text-slate-400">From</label>
              <input
                type="date"
                value={startDate}
                max={endDate || undefined}
                onChange={(e) => handleCustomStartChange(e.target.value)}
                className="bg-slate-800 border border-slate-700 focus:border-blue-500 rounded-lg px-2.5 py-1.5 text-xs text-white font-mono focus:outline-none"
              />
            </div>
            <div className="flex items-center gap-1.5">
              <label className="text-[11px] font-semibold text-slate-400">To</label>
              <input
                type="date"
                value={endDate}
                min={startDate || undefined}
                onChange={(e) => handleCustomEndChange(e.target.value)}
                className="bg-slate-800 border border-slate-700 focus:border-blue-500 rounded-lg px-2.5 py-1.5 text-xs text-white font-mono focus:outline-none"
              />
            </div>
            {!isAllTime && (
              <button
                type="button"
                onClick={() => applyPreset('all')}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white text-xs font-semibold border border-slate-700 transition"
                title="Reset to All Time"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Reset</span>
              </button>
            )}
          </div>
        </div>

        {/* Period Summary Strip */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-slate-800/80">
          <div className="bg-slate-800/40 border border-slate-800 rounded-xl px-4 py-2.5 flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Period Debits (Spend)
            </span>
            <span className="text-sm font-mono font-bold text-white">
              AED {totalDebits.toLocaleString('en-US', { minimumFractionDigits: 2 })}
            </span>
          </div>
          <div className="bg-slate-800/40 border border-slate-800 rounded-xl px-4 py-2.5 flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
              Period Credits (Payments)
            </span>
            <span className="text-sm font-mono font-bold text-emerald-400">
              AED {totalCredits.toLocaleString('en-US', { minimumFractionDigits: 2 })}
            </span>
          </div>
          <div className="bg-slate-800/40 border border-slate-800 rounded-xl px-4 py-2.5 flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-blue-400">
              Net Period Spend
            </span>
            <span className="text-sm font-mono font-bold text-blue-300">
              AED {(totalDebits - totalCredits).toLocaleString('en-US', { minimumFractionDigits: 2 })}
            </span>
          </div>
        </div>
      </div>

      {/* Row 1: Category Distribution & Budgets */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Category Pie Chart */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <PieIcon className="w-5 h-5 text-indigo-400" />
              <h3 className="text-base font-bold text-white">Expense Distribution</h3>
            </div>
            <p className="text-xs text-slate-400 mb-4">
              Total: AED {totalSpent.toLocaleString('en-US', { minimumFractionDigits: 2 })}
            </p>
          </div>

          <div className="h-64 w-full flex items-center justify-center">
            {isLoading ? (
              <p className="text-xs text-slate-500">Loading analytics...</p>
            ) : categoryBreakdown.length === 0 ? (
              <p className="text-xs text-slate-500">No expenses recorded for this period</p>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={categoryBreakdown}
                    dataKey="total_amount"
                    nameKey="category_name"
                    cx="50%"
                    cy="50%"
                    innerRadius={50}
                    outerRadius={85}
                    paddingAngle={3}
                  >
                    {categoryBreakdown.map((entry, idx) => (
                      <Cell key={`cell-${idx}`} fill={entry.color || '#6366f1'} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '12px',
                      fontSize: '12px',
                    }}
                    formatter={(val, name) => [`AED ${Number(val).toFixed(2)}`, name]}
                  />
                </PieChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        {/* Category Budgets & Breakdown List */}
        <div className="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BarChart3 className="w-5 h-5 text-blue-400" />
              <h3 className="text-base font-bold text-white">Categories vs Monthly Budgets</h3>
            </div>
            <span className="text-xs text-slate-400">{categoryBreakdown.length} Categories</span>
          </div>

          {categoryBreakdown.length === 0 ? (
            <div className="h-64 flex items-center justify-center text-xs text-slate-500">
              No category spend recorded for the selected date range.
            </div>
          ) : (
            <div className="space-y-3 max-h-80 overflow-y-auto pr-2">
              {categoryBreakdown.map((cat) => {
                const hasBudget = cat.monthly_budget > 0;
                const budgetPct = hasBudget ? (cat.total_amount / cat.monthly_budget) * 100 : 0;
                const isOverBudget = hasBudget && cat.total_amount > cat.monthly_budget;

                return (
                  <div
                    key={cat.category_name}
                    className="bg-slate-800/40 border border-slate-800 rounded-xl p-3 space-y-2"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2">
                        <CategoryBadge
                          name={cat.category_name}
                          color={cat.color}
                          icon={cat.icon}
                          size="sm"
                        />
                        <span className="text-slate-400">({cat.transaction_count} txs)</span>
                      </div>
                      <div className="text-right font-mono">
                        <span className="font-bold text-white">
                          AED {cat.total_amount.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                        </span>
                        {hasBudget && (
                          <span className="text-slate-400 text-[11px]"> / AED {cat.monthly_budget.toFixed(0)}</span>
                        )}
                        <span className="text-slate-500 ml-2">({cat.percentage}%)</span>
                      </div>
                    </div>

                    {/* Budget progress bar if set */}
                    {hasBudget && (
                      <div className="w-full bg-slate-950 rounded-full h-1.5 overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all ${
                            isOverBudget ? 'bg-red-500' : 'bg-emerald-500'
                          }`}
                          style={{ width: `${Math.min(100, budgetPct)}%` }}
                        />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Row 2: Monthly Cash Flow Trajectory */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <TrendingUp className="w-5 h-5 text-emerald-400" />
            <div>
              <h3 className="text-base font-bold text-white">Monthly Cash Flow Trajectory</h3>
              <p className="text-xs text-slate-400">
                Comparison of debits (spending) and payments made — {isAllTime ? 'complete record till date' : activeRangeLabel}
              </p>
            </div>
          </div>
          <span className="text-xs text-slate-400 font-mono">
            {monthlyTrends.length} {monthlyTrends.length === 1 ? 'Month' : 'Months'}
          </span>
        </div>

        <div className="h-72 w-full">
          {monthlyTrends.length === 0 ? (
            <div className="h-full flex items-center justify-center text-xs text-slate-500">
              No monthly trend data found for this date range.
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={monthlyTrends} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <XAxis dataKey="month_label" stroke="#64748b" fontSize={11} tickLine={false} />
                <YAxis
                  stroke="#64748b"
                  fontSize={11}
                  tickLine={false}
                  tickFormatter={(v) => `AED ${v}`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '12px',
                    color: '#fff',
                    fontSize: '12px',
                  }}
                  formatter={(val) => [`AED ${Number(val).toFixed(2)}`, '']}
                />
                <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '10px' }} />
                <Bar dataKey="total_debits" name="Debits (Expenses)" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                <Bar dataKey="total_credits" name="Credits (Payments)" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>

      {/* Row 3: Cards Comparison & Top Merchants */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Cards Comparison */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-4">
          <div className="flex items-center gap-2">
            <Layers className="w-5 h-5 text-blue-400" />
            <h3 className="text-base font-bold text-white">Card-by-Card Utilization</h3>
          </div>

          <div className="space-y-4">
            {cardsComparison.map((card) => (
              <div key={card.card_id} className="bg-slate-800/40 border border-slate-700/50 rounded-xl p-4 space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <div>
                    <span className="font-bold text-white block">
                      {card.bank} - {card.card_name}
                    </span>
                    <span className="text-[10px] text-slate-400">•••• {card.last4}</span>
                  </div>
                  <div className="text-right">
                    <span className="font-mono font-bold text-white block">
                      AED {card.current_balance.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                    </span>
                    <span className="text-[10px] text-slate-400">
                      Limit: AED {card.credit_limit.toLocaleString('en-US')}
                    </span>
                  </div>
                </div>

                <div className="w-full bg-slate-950 rounded-full h-2 overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${
                      card.utilization_percentage > 70
                        ? 'bg-red-500'
                        : card.utilization_percentage > 30
                        ? 'bg-amber-400'
                        : 'bg-emerald-400'
                    }`}
                    style={{ width: `${Math.min(100, card.utilization_percentage)}%` }}
                  />
                </div>
                <div className="flex justify-between text-[11px] text-slate-400">
                  <span>
                    {isAllTime ? 'Total spend till date:' : 'Spend in selected range:'} AED{' '}
                    {card.total_spent_current_month.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                  </span>
                  <span className="font-semibold text-slate-200">{card.utilization_percentage}% utilized</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Top 10 Merchants */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-4">
          <div className="flex items-center gap-2">
            <Store className="w-5 h-5 text-amber-400" />
            <h3 className="text-base font-bold text-white">Top 10 Merchants by Spend</h3>
          </div>

          {topMerchants.length === 0 ? (
            <div className="h-48 flex items-center justify-center text-xs text-slate-500">
              No merchant spend recorded for the selected date range.
            </div>
          ) : (
            <div className="space-y-2">
              {topMerchants.map((m, idx) => (
                <div
                  key={m.merchant}
                  className="flex items-center justify-between p-2.5 rounded-xl bg-slate-800/30 hover:bg-slate-800/60 border border-slate-800 text-xs transition"
                >
                  <div className="flex items-center gap-2.5 truncate">
                    <span className="w-5 h-5 rounded-md bg-slate-800 text-slate-400 font-bold flex items-center justify-center text-[10px] shrink-0">
                      {idx + 1}
                    </span>
                    <span className="font-medium text-white truncate">{m.merchant}</span>
                  </div>
                  <div className="text-right shrink-0 font-mono">
                    <span className="font-bold text-white block">
                      AED {m.total_spent.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                    </span>
                    <span className="text-[10px] text-slate-500">{m.count} txs</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
