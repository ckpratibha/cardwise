import React, { useState, useEffect } from 'react';
import {
  CreditCard as CardIcon,
  TrendingUp,
  TrendingDown,
  DollarSign,
  ArrowUpRight,
  ArrowDownRight,
  PieChart as PieIcon,
  AlertTriangle,
  CheckCircle,
  Plus,
  UploadCloud,
  ChevronRight,
  CalendarClock,
  BellRing,
  CalendarPlus,
  Percent,
} from 'lucide-react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  PieChart,
  Pie,
  Cell,
  Legend,
} from 'recharts';
import { api } from '../services/api';
import CreditCardVisual from '../components/CreditCardVisual';
import CardDueBanner from '../components/CardDueBanner';
import CategoryBadge from '../components/CategoryBadge';
import { isInstallmentTransaction, extractInstallmentProgress } from '../utils/installments';
import { downloadPaymentReminderICS } from '../utils/reminders';

export default function Dashboard({
  cards = [],
  categories = [],
  selectedCardId,
  setSelectedCardId,
  onOpenImport,
  onOpenAddCard,
  setActiveTab,
  reminders = [],
  reminderDays = 7,
  onMarkReminderPaid,
  notificationPermission = 'default',
  onRequestNotificationPermission,
}) {
  const [summary, setSummary] = useState(null);
  const [categoryBreakdown, setCategoryBreakdown] = useState([]);
  const [monthlyTrends, setMonthlyTrends] = useState([]);
  const [recentTransactions, setRecentTransactions] = useState([]);
  const [installmentTransactions, setInstallmentTransactions] = useState([]);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    loadDashboardData();
  }, [selectedCardId]);

  const loadDashboardData = async () => {
    setIsLoading(true);
    try {
      const [sum, catBreak, trends, txs] = await Promise.all([
        api.getSummary(selectedCardId),
        api.getCategoryBreakdown({ card_id: selectedCardId || '' }),
        api.getMonthlyTrends(selectedCardId, 6),
        api.getTransactions({ card_id: selectedCardId || '', limit: 1000 }),
      ]);
      setSummary(sum);
      setCategoryBreakdown(catBreak);
      setMonthlyTrends(trends);
      const isInst = (tx) =>
        isInstallmentTransaction(tx.description) ||
        String(tx.category_name || '').toLowerCase() === 'installments';
      setInstallmentTransactions(txs.filter(isInst));
      setRecentTransactions(txs.filter((tx) => !isInst(tx)).slice(0, 8));
    } catch (err) {
      console.error('Failed to load dashboard:', err);
    } finally {
      setIsLoading(false);
    }
  };

  const pieColors = categoryBreakdown.map((c) => c.color || '#6366f1');

  return (
    <div className="space-y-8 max-w-7xl mx-auto">
      {/* Welcome Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Credit Card Overview</h1>
          <p className="text-slate-400 text-sm mt-1">
            Track multi-card limits, balances, and AI/rule-categorized spending across all statements.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={onOpenImport}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-xs shadow-lg shadow-blue-500/25 transition active:scale-95"
          >
            <UploadCloud className="w-4 h-4" />
            <span>Import Statement</span>
          </button>
        </div>
      </div>

      {/* Customizable Payment Due Reminder Alert Banner */}
      {reminders.length > 0 && (
        <div className="bg-amber-950/25 border border-amber-500/35 rounded-2xl p-4 sm:p-5 shadow-xl space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-300">
                <BellRing className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-white">
                  Upcoming Payment Reminders ({reminders.length}{' '}
                  {reminders.length === 1 ? 'card' : 'cards'} due within {reminderDays}{' '}
                  {reminderDays === 1 ? 'day' : 'days'})
                </h3>
                <p className="text-[11px] text-amber-200/75">
                  Triggered automatically {reminderDays} {reminderDays === 1 ? 'day' : 'days'} before each card&apos;s payment due date (customizable via the bell icon or Rules &amp; Budgets)
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {typeof window !== 'undefined' &&
                'Notification' in window &&
                notificationPermission === 'default' && (
                  <button
                    type="button"
                    onClick={onRequestNotificationPermission}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 text-xs font-semibold transition"
                  >
                    <BellRing className="w-3.5 h-3.5" />
                    <span>Enable Desktop Alerts</span>
                  </button>
                )}
              <button
                type="button"
                onClick={() => downloadPaymentReminderICS(reminders, reminderDays)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition"
                title={`Download .ics calendar file with ${reminderDays}-day advance reminder alarms`}
              >
                <CalendarPlus className="w-3.5 h-3.5 text-blue-400" />
                <span>Add to Calendar (.ics)</span>
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {reminders.map((r) => {
              const countdownText =
                r.daysLeft < 0
                  ? `${Math.abs(r.daysLeft)}d overdue`
                  : r.daysLeft === 0
                  ? 'Due Today'
                  : r.daysLeft === 1
                  ? 'Due Tomorrow'
                  : `In ${r.daysLeft} days`;

              return (
                <div
                  key={r.cycleKey}
                  className={`rounded-xl border p-3.5 flex flex-col justify-between gap-2.5 ${
                    r.daysLeft <= 0
                      ? 'bg-rose-950/35 border-rose-500/40'
                      : 'bg-slate-900/80 border-amber-500/25'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex-1 min-w-0">
                      <button
                        type="button"
                        onClick={() => setSelectedCardId(r.cardId)}
                        title={`${r.bank} - ${r.cardName} (*${r.last4})`}
                        className="w-full text-xs font-bold text-white hover:text-blue-400 transition truncate block text-left"
                      >
                        {r.bank} - {r.cardName} <span className="text-slate-400 font-mono">(*{r.last4})</span>
                      </button>
                      <div className="flex items-center gap-1.5 mt-1 flex-wrap">
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold border whitespace-nowrap ${
                            r.daysLeft <= 0
                              ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                              : 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                          }`}
                        >
                          {countdownText}
                        </span>
                        <span className="text-[11px] font-mono text-slate-300 whitespace-nowrap">{r.dueDateFormatted}</span>
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <span className="text-[9px] font-bold uppercase text-slate-400 block whitespace-nowrap">
                        Total Payment Due
                      </span>
                      <span className="text-sm font-mono font-black text-white whitespace-nowrap">
                        AED {r.amountDue.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center justify-between pt-2 border-t border-slate-800/80 text-[11px]">
                    <span className="text-slate-400 font-mono">
                      {r.minDue ? `Min: AED ${Number(r.minDue).toFixed(2)}` : 'Check statement'}
                    </span>
                    <button
                      type="button"
                      onClick={() => onMarkReminderPaid && onMarkReminderPaid(r.cardId, r.dueDate)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/30 text-emerald-300 font-semibold transition"
                    >
                      <CheckCircle className="w-3 h-3" />
                      <span>Mark Paid</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Top 5 KPI Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        {/* Metric 1: Total Balance & Limit */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl relative overflow-hidden">
          <div className="flex items-center justify-between text-slate-400 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider">Current Balance</span>
            <div className="p-2 rounded-xl bg-blue-500/10 text-blue-400 border border-blue-500/20">
              <DollarSign className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-white tracking-tight">
            {summary ? `AED ${summary.total_current_balance.toLocaleString('en-US', { minimumFractionDigits: 2 })}` : 'AED 0.00'}
          </div>
          <div className="flex items-center justify-between text-xs text-slate-400 mt-2">
            <span>Limit: {summary ? `AED ${summary.total_credit_limit.toLocaleString('en-US')}` : 'AED 0'}</span>
            <span
              className={`font-bold ${
                (summary?.overall_utilization || 0) > 30 ? 'text-amber-400' : 'text-emerald-400'
              }`}
            >
              {summary ? summary.overall_utilization : 0}% Utilized
            </span>
          </div>
        </div>

        {/* Metric 2: Spent this Month */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl relative overflow-hidden">
          <div className="flex items-center justify-between text-slate-400 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider">Spent This Month</span>
            <div className="p-2 rounded-xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
              <TrendingUp className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-white tracking-tight">
            {summary ? `AED ${summary.total_spent_this_month.toLocaleString('en-US', { minimumFractionDigits: 2 })}` : 'AED 0.00'}
          </div>
          <div className="flex items-center gap-1.5 text-xs mt-2">
            {summary && summary.month_over_month_change_pct >= 0 ? (
              <span className="text-amber-400 flex items-center font-bold">
                <ArrowUpRight className="w-3.5 h-3.5" />
                +{summary.month_over_month_change_pct}%
              </span>
            ) : (
              <span className="text-emerald-400 flex items-center font-bold">
                <ArrowDownRight className="w-3.5 h-3.5" />
                {summary?.month_over_month_change_pct}%
              </span>
            )}
            <span className="text-slate-500">vs last month</span>
          </div>
        </div>

        {/* Metric 3: Payments Made */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl relative overflow-hidden">
          <div className="flex items-center justify-between text-slate-400 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider">Payments / Credits</span>
            <div className="p-2 rounded-xl bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <CheckCircle className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-emerald-400 tracking-tight">
            {summary ? `AED ${summary.total_payments_this_month.toLocaleString('en-US', { minimumFractionDigits: 2 })}` : 'AED 0.00'}
          </div>
          <div className="text-xs text-slate-400 mt-2">
            <span>Credited towards balances</span>
          </div>
        </div>

        {/* Metric 4: Finance & Charges */}
        <button
          type="button"
          onClick={() => setActiveTab('finance')}
          className="text-left bg-slate-900 hover:bg-slate-800/80 border border-rose-500/30 hover:border-rose-500/50 rounded-2xl p-5 shadow-xl relative overflow-hidden transition group"
          title="Click to inspect detailed Finance & Charges breakdown"
        >
          <div className="flex items-center justify-between text-rose-300/90 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider">Finance &amp; Charges</span>
            <div className="p-2 rounded-xl bg-rose-500/15 text-rose-400 border border-rose-500/30">
              <Percent className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-rose-300 tracking-tight">
            {summary ? `AED ${(summary.total_finance_charges || 0).toLocaleString('en-US', { minimumFractionDigits: 2 })}` : 'AED 0.00'}
          </div>
          <div className="flex items-center justify-between text-xs text-slate-400 mt-2">
            <span>
              {summary?.finance_charges_count || 0}{' '}
              {(summary?.finance_charges_count || 0) === 1 ? 'charge' : 'charges'}
            </span>
            <span className="text-rose-300/80 group-hover:text-rose-300 font-semibold flex items-center gap-0.5">
              Details <ChevronRight className="w-3 h-3" />
            </span>
          </div>
        </button>

        {/* Metric 5: Top Spending Category */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl relative overflow-hidden">
          <div className="flex items-center justify-between text-slate-400 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider">Top Spend Category</span>
            <div className="p-2 rounded-xl bg-purple-500/10 text-purple-400 border border-purple-500/20">
              <PieIcon className="w-4 h-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-white tracking-tight truncate">
            {summary?.top_category || 'None yet'}
          </div>
          <div className="text-xs text-slate-400 mt-2 flex items-center gap-1.5">
            <span>Active Cards: </span>
            <strong className="text-white">{summary?.total_cards || cards.length}</strong>
          </div>
        </div>
      </div>

      {/* Credit Cards Horizontal Showcase */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <CardIcon className="w-4 h-4 text-blue-400" />
            <h2 className="text-base font-bold text-white">Your Cards Portfolio</h2>
          </div>
          <button
            onClick={() => setActiveTab('cards')}
            className="text-xs text-blue-400 hover:text-blue-300 font-semibold flex items-center gap-1 transition"
          >
            <span>Manage Cards</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="flex gap-5 overflow-x-auto pb-4 pt-1 snap-x scrollbar-thin items-start">
          {cards.map((card) => (
            <div key={card.id} className="snap-start shrink-0 space-y-2">
              <CardDueBanner card={card} compact />
              <CreditCardVisual
                card={card}
                isSelected={selectedCardId === card.id}
                onClick={() => setSelectedCardId(selectedCardId === card.id ? null : card.id)}
              />
            </div>
          ))}

          {/* Add Card Card Slot */}
          <button
            onClick={onOpenAddCard}
            className="w-80 h-48 mt-[62px] rounded-2xl border-2 border-dashed border-slate-800 hover:border-slate-700 bg-slate-900/40 hover:bg-slate-900/80 transition flex flex-col items-center justify-center gap-2 shrink-0 group text-slate-400 hover:text-white"
          >
            <div className="w-10 h-10 rounded-full bg-slate-800 group-hover:bg-blue-600/20 group-hover:text-blue-400 transition flex items-center justify-center">
              <Plus className="w-5 h-5" />
            </div>
            <span className="text-xs font-semibold">Add Another Card</span>
          </button>
        </div>
      </div>

      {/* Charts Grid: Monthly Trends + Category Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Monthly Trend Area Chart */}
        <div className="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl flex flex-col justify-between">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-base font-bold text-white">Monthly Spending Trend</h3>
              <p className="text-xs text-slate-400">Total debits across recent billing statements</p>
            </div>
            <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
              Last 6 Months
            </span>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={monthlyTrends} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="spendGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.4} />
                    <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.0} />
                  </linearGradient>
                  <linearGradient id="paymentGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <XAxis dataKey="month_label" stroke="#64748b" fontSize={11} tickLine={false} />
                <YAxis
                  stroke="#64748b"
                  fontSize={11}
                  tickLine={false}
                  tickFormatter={(val) => `AED ${val}`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '12px',
                    color: '#fff',
                    fontSize: '12px',
                  }}
                  formatter={(value) => [`AED ${Number(value).toFixed(2)}`, '']}
                />
                <Area
                  type="monotone"
                  dataKey="total_debits"
                  name="Debits (Expenses)"
                  stroke="#3b82f6"
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#spendGradient)"
                />
                <Area
                  type="monotone"
                  dataKey="total_credits"
                  name="Credits (Payments)"
                  stroke="#10b981"
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#paymentGradient)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Category Breakdown Donut Chart */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl flex flex-col justify-between">
          <div className="flex items-center justify-between mb-2">
            <div>
              <h3 className="text-base font-bold text-white">Spend by Category</h3>
              <p className="text-xs text-slate-400">Current month distribution</p>
            </div>
          </div>

          {categoryBreakdown.length === 0 ? (
            <div className="h-64 flex items-center justify-center text-xs text-slate-500">
              No expenses recorded this month
            </div>
          ) : (
            <>
              <div className="h-48 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={categoryBreakdown}
                      dataKey="total_amount"
                      nameKey="category_name"
                      cx="50%"
                      cy="50%"
                      innerRadius={45}
                      outerRadius={75}
                      paddingAngle={3}
                    >
                      {categoryBreakdown.map((entry, index) => (
                        <Cell
                          key={`cell-${index}`}
                          fill={entry.color || pieColors[index % pieColors.length]}
                        />
                      ))}
                    </Pie>
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        borderColor: '#334155',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                      formatter={(value, name) => [`AED ${Number(value).toFixed(2)}`, name]}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>

              {/* Category Mini Legend */}
              <div className="space-y-1.5 max-h-32 overflow-y-auto pr-1">
                {categoryBreakdown.slice(0, 5).map((cat) => (
                  <div key={cat.category_name} className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2 truncate">
                      <span
                        className="w-2.5 h-2.5 rounded-full shrink-0"
                        style={{ backgroundColor: cat.color }}
                      />
                      <span className="text-slate-300 truncate">{cat.category_name}</span>
                    </div>
                    <span className="font-mono font-bold text-white shrink-0">
                      AED {cat.total_amount.toFixed(2)}
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>

      {/* Recent Transactions List */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-base font-bold text-white">Recent Transactions</h3>
            <p className="text-xs text-slate-400">Latest activity categorized across your cards</p>
          </div>
          <button
            onClick={() => setActiveTab('transactions')}
            className="text-xs text-blue-400 hover:text-blue-300 font-semibold flex items-center gap-1 transition"
          >
            <span>View All Transactions</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {recentTransactions.length === 0 ? (
          <div className="p-8 text-center text-slate-500 text-xs">
            No transactions found. Import a statement to see data here.
          </div>
        ) : (
          <div className="border border-slate-800 rounded-xl overflow-hidden">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-800/80 text-slate-400 font-semibold border-b border-slate-700 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Card</th>
                  <th className="px-4 py-3">Merchant</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {recentTransactions.map((tx) => (
                  <tr key={tx.id} className="hover:bg-slate-800/30 transition">
                    <td className="px-4 py-3 text-slate-400 font-mono whitespace-nowrap">
                      {tx.date}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-slate-300 font-medium">
                      {tx.card_name} <span className="text-slate-500 font-mono">(*{tx.card_last4})</span>
                    </td>
                    <td className="px-4 py-3 text-white font-medium max-w-xs truncate">
                      {tx.description}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <CategoryBadge
                        name={tx.category_name}
                        color={tx.category_color}
                        icon={tx.category_icon}
                      />
                    </td>
                    <td
                      className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap ${
                        tx.transaction_type === 'credit' ? 'text-emerald-400' : 'text-white'
                      }`}
                    >
                      {tx.transaction_type === 'credit' ? '-' : '+'}AED {tx.amount.toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Dedicated Installment Plans & EMIs Section (Displayed separately when present) */}
      {installmentTransactions.length > 0 && (
        <div className="bg-slate-900 border border-purple-500/30 rounded-2xl p-6 shadow-xl space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-xl bg-purple-500/15 text-purple-300 border border-purple-500/30">
                <CalendarClock className="w-4 h-4" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-base font-bold text-white">Installment Plans &amp; EMIs</h3>
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-500/20 text-purple-300 border border-purple-500/30">
                    {installmentTransactions.length}{' '}
                    {installmentTransactions.length === 1 ? 'plan' : 'plans'}
                  </span>
                </div>
                <p className="text-xs text-slate-400">
                  Recurring EMI &amp; installment charges tracked separately from regular spend
                </p>
              </div>
            </div>
            <div className="text-right">
              <span className="block text-[10px] font-semibold uppercase tracking-wider text-purple-300">
                Total Installments
              </span>
              <span className="text-base font-mono font-black text-white">
                AED{' '}
                {installmentTransactions
                  .reduce((sum, tx) => sum + (Number(tx.amount) || 0), 0)
                  .toLocaleString('en-US', { minimumFractionDigits: 2 })}
              </span>
            </div>
          </div>

          <div className="border border-purple-500/20 rounded-xl overflow-hidden">
            <table className="w-full text-left text-xs">
              <thead className="bg-purple-950/30 text-slate-300 font-semibold border-b border-purple-500/20 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Card</th>
                  <th className="px-4 py-3">Installment Plan</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {installmentTransactions.map((tx) => {
                  const progress = extractInstallmentProgress(tx.description);
                  return (
                    <tr key={tx.id} className="hover:bg-purple-900/15 transition">
                      <td className="px-4 py-3 text-slate-400 font-mono whitespace-nowrap">
                        {tx.date}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-slate-300 font-medium">
                        {tx.card_name}{' '}
                        <span className="text-slate-500 font-mono">(*{tx.card_last4})</span>
                      </td>
                      <td className="px-4 py-3 text-white font-medium max-w-xs">
                        <div className="flex items-center gap-2">
                          <span className="truncate">{tx.description}</span>
                          {progress && (
                            <span className="shrink-0 px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-500/20 text-purple-300 border border-purple-500/30 font-mono">
                              EMI {progress.label}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        <CategoryBadge
                          name={tx.category_name}
                          color={tx.category_color}
                          icon={tx.category_icon}
                        />
                      </td>
                      <td className="px-4 py-3 text-right font-mono font-bold whitespace-nowrap text-purple-300">
                        +AED {tx.amount.toFixed(2)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
