import React, { useState, useEffect } from 'react';
import {
  Landmark,
  DollarSign,
  Percent,
  AlertCircle,
  CreditCard as CardIcon,
  Calendar,
  Edit2,
  CheckCircle2,
  Filter,
  RotateCcw,
} from 'lucide-react';
import { api } from '../services/api';
import CategoryBadge from '../components/CategoryBadge';
import { isFinanceChargeTransaction, classifyFinanceChargeType } from '../utils/financeCharges';
import { formatShortDueDate } from '../utils/reminders';

export default function FinanceCharges({
  cards = [],
  selectedCardId,
  setSelectedCardId,
  onEditCard,
}) {
  const [transactions, setTransactions] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [chargeTypeFilter, setChargeTypeFilter] = useState('all');

  useEffect(() => {
    loadTransactions();
  }, [selectedCardId]);

  const loadTransactions = async () => {
    setIsLoading(true);
    try {
      const data = await api.getTransactions({
        card_id: selectedCardId || '',
        limit: 1000,
      });
      setTransactions(data);
    } catch (err) {
      console.error('Failed to load finance charges:', err);
    } finally {
      setIsLoading(false);
    }
  };

  // Cards visible under current navbar filter
  const visibleCards = selectedCardId
    ? cards.filter((c) => Number(c.id) === Number(selectedCardId))
    : cards;

  // All finance/fee/interest/credit-shield/VAT charge transactions
  const allFinanceTxs = transactions.filter(isFinanceChargeTransaction);

  // Filtered by date range & charge sub-type
  const filteredFinanceTxs = allFinanceTxs.filter((tx) => {
    if (startDate && tx.date < startDate) return false;
    if (endDate && tx.date > endDate) return false;
    if (chargeTypeFilter !== 'all') {
      const { label } = classifyFinanceChargeType(tx.description);
      if (label !== chargeTypeFilter) return false;
    }
    return true;
  });

  // Totals across visible cards
  const totalCurrentBalance = visibleCards.reduce((sum, c) => sum + Number(c.current_balance || 0), 0);
  const totalCreditLimit = visibleCards.reduce((sum, c) => sum + Number(c.credit_limit || 0), 0);
  const totalAvailableCredit = Math.max(0, totalCreditLimit - totalCurrentBalance);
  const overallUtilization =
    totalCreditLimit > 0 ? ((totalCurrentBalance / totalCreditLimit) * 100).toFixed(1) : '0.0';
  const totalPaymentDue = visibleCards.reduce(
    (sum, c) => sum + Number(c.amount_due_to_avoid_interest ?? c.current_balance ?? 0),
    0
  );
  const totalFinanceCharges = filteredFinanceTxs.reduce((sum, tx) => sum + Number(tx.amount || 0), 0);

  // Per-card finance charges map
  const chargesByCard = {};
  for (const tx of filteredFinanceTxs) {
    if (!chargesByCard[tx.card_id]) {
      chargesByCard[tx.card_id] = { total: 0, count: 0 };
    }
    chargesByCard[tx.card_id].total += Number(tx.amount || 0);
    chargesByCard[tx.card_id].count += 1;
  }

  // Breakdown by charge type
  const breakdownByType = {};
  for (const tx of allFinanceTxs) {
    if (startDate && tx.date < startDate) continue;
    if (endDate && tx.date > endDate) continue;
    const { label, badgeClass } = classifyFinanceChargeType(tx.description);
    if (!breakdownByType[label]) {
      breakdownByType[label] = { label, badgeClass, total: 0, count: 0 };
    }
    breakdownByType[label].total += Number(tx.amount || 0);
    breakdownByType[label].count += 1;
  }
  const typeBreakdownList = Object.values(breakdownByType).sort((a, b) => b.total - a.total);

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Finance, Charges &amp; Current Balances</h1>
          <p className="text-slate-400 text-sm mt-1">
            Track current outstanding balances alongside all interest, finance charges, credit shield, VAT, and bank fees per card.
          </p>
        </div>

        {(startDate || endDate || chargeTypeFilter !== 'all') && (
          <button
            type="button"
            onClick={() => {
              setStartDate('');
              setEndDate('');
              setChargeTypeFilter('all');
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 transition"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset Filters</span>
          </button>
        )}
      </div>

      {/* Top 4 KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* KPI 1: Total Current Balance */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl">
          <div className="flex items-center justify-between text-slate-400 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider">Current Balance</span>
            <div className="p-2 rounded-xl bg-blue-500/10 text-blue-400 border border-blue-500/20">
              <DollarSign className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-white tracking-tight font-mono">
            AED {totalCurrentBalance.toLocaleString('en-US', { minimumFractionDigits: 2 })}
          </div>
          <div className="flex items-center justify-between text-xs text-slate-400 mt-2">
            <span>Limit: AED {totalCreditLimit.toLocaleString('en-US')}</span>
            <span
              className={`font-bold ${
                Number(overallUtilization) > 70
                  ? 'text-rose-400'
                  : Number(overallUtilization) > 30
                  ? 'text-amber-400'
                  : 'text-emerald-400'
              }`}
            >
              {overallUtilization}% Utilized
            </span>
          </div>
        </div>

        {/* KPI 2: Total Payment Due */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl">
          <div className="flex items-center justify-between text-slate-400 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider">Total Payment Due</span>
            <div className="p-2 rounded-xl bg-amber-500/10 text-amber-400 border border-amber-500/20">
              <Calendar className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-amber-300 tracking-tight font-mono">
            AED {totalPaymentDue.toLocaleString('en-US', { minimumFractionDigits: 2 })}
          </div>
          <div className="text-xs text-slate-400 mt-2">
            Across {visibleCards.length} {visibleCards.length === 1 ? 'card' : 'cards'}
          </div>
        </div>

        {/* KPI 3: Total Finance & Charges */}
        <div className="bg-slate-900 border border-rose-500/30 rounded-2xl p-5 shadow-xl">
          <div className="flex items-center justify-between text-slate-400 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-rose-300">
              Finance &amp; Charges
            </span>
            <div className="p-2 rounded-xl bg-rose-500/15 text-rose-400 border border-rose-500/30">
              <Percent className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-rose-300 tracking-tight font-mono">
            AED {totalFinanceCharges.toLocaleString('en-US', { minimumFractionDigits: 2 })}
          </div>
          <div className="text-xs text-slate-400 mt-2">
            {filteredFinanceTxs.length} {filteredFinanceTxs.length === 1 ? 'charge' : 'charges'} recorded
          </div>
        </div>

        {/* KPI 4: Available Credit */}
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl">
          <div className="flex items-center justify-between text-slate-400 mb-2">
            <span className="text-xs font-semibold uppercase tracking-wider">Available Credit</span>
            <div className="p-2 rounded-xl bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              <Landmark className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-black text-emerald-400 tracking-tight font-mono">
            AED {totalAvailableCredit.toLocaleString('en-US', { minimumFractionDigits: 2 })}
          </div>
          <div className="text-xs text-slate-400 mt-2">Remaining credit headroom</div>
        </div>
      </div>

      {/* Section 1: Card-by-Card Current Balance & Finance Charges Overview */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl shadow-xl overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <CardIcon className="w-5 h-5 text-blue-400" />
            <div>
              <h2 className="text-base font-bold text-white">Current Balance &amp; Charges by Card</h2>
              <p className="text-xs text-slate-400">
                Compare each card&apos;s current balance, total payment due, and accumulated finance/fee charges
              </p>
            </div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-800/80 text-slate-400 font-semibold border-b border-slate-700 uppercase tracking-wider text-[10px]">
              <tr>
                <th className="px-5 py-3">Card</th>
                <th className="px-5 py-3 text-right">Current Balance</th>
                <th className="px-5 py-3">Utilization</th>
                <th className="px-5 py-3 text-right">Total Payment Due</th>
                <th className="px-5 py-3">Due Date</th>
                <th className="px-5 py-3 text-right">Finance &amp; Charges</th>
                <th className="px-5 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {visibleCards.map((card) => {
                const bal = Number(card.current_balance || 0);
                const limit = Number(card.credit_limit || 0);
                const util = Number(card.utilization_percentage || 0);
                const dueAmt = Number(card.amount_due_to_avoid_interest ?? bal);
                const cardCharges = chargesByCard[card.id] || { total: 0, count: 0 };

                return (
                  <tr key={card.id} className="hover:bg-slate-800/40 transition">
                    <td className="px-5 py-3.5 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() =>
                          setSelectedCardId(Number(selectedCardId) === Number(card.id) ? null : card.id)
                        }
                        className="text-left group"
                      >
                        <span className="font-bold text-white group-hover:text-blue-400 transition block">
                          {card.bank} - {card.name}
                        </span>
                        <span className="text-[10px] text-slate-500 font-mono">
                          •••• {card.last4} · Limit AED {limit.toLocaleString('en-US')}
                        </span>
                      </button>
                    </td>
                    <td className="px-5 py-3.5 text-right font-mono font-bold text-white whitespace-nowrap">
                      AED {bal.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                    </td>
                    <td className="px-5 py-3.5 min-w-[140px]">
                      <div className="flex items-center gap-2">
                        <div className="flex-1 bg-slate-950 rounded-full h-1.5 overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              util > 70 ? 'bg-rose-500' : util > 30 ? 'bg-amber-400' : 'bg-emerald-400'
                            }`}
                            style={{ width: `${Math.min(100, util)}%` }}
                          />
                        </div>
                        <span className="text-[11px] font-mono text-slate-300 w-10 text-right">
                          {util}%
                        </span>
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-right font-mono font-semibold text-amber-300 whitespace-nowrap">
                      AED {dueAmt.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                      {card.statement_min_due > 0 && (
                        <span className="block text-[10px] text-slate-500">
                          Min: AED {Number(card.statement_min_due).toFixed(2)}
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3.5 font-mono text-slate-300 whitespace-nowrap">
                      {formatShortDueDate(card.next_due_date || card.statement_due_date)}
                    </td>
                    <td className="px-5 py-3.5 text-right font-mono whitespace-nowrap">
                      {cardCharges.total > 0 ? (
                        <div>
                          <span className="font-bold text-rose-300">
                            AED {cardCharges.total.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                          </span>
                          <span className="block text-[10px] text-slate-500">
                            {cardCharges.count} {cardCharges.count === 1 ? 'entry' : 'entries'}
                          </span>
                        </div>
                      ) : (
                        <span className="text-emerald-400/80 font-medium">AED 0.00</span>
                      )}
                    </td>
                    <td className="px-5 py-3.5 text-right whitespace-nowrap">
                      {onEditCard && (
                        <button
                          type="button"
                          onClick={() => onEditCard(card)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-semibold text-slate-300 hover:text-white transition"
                          title="Edit card current balance or payment due"
                        >
                          <Edit2 className="w-3 h-3" />
                          <span>Edit</span>
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Section 2: Finance & Charges Ledger */}
      <div className="bg-slate-900 border border-rose-500/25 rounded-2xl shadow-xl overflow-hidden">
        <div className="px-6 py-4 bg-rose-950/15 border-b border-rose-500/20 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-300">
                <AlertCircle className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-base font-bold text-white">Finance Charges, Interest &amp; Bank Fees</h2>
                <p className="text-xs text-slate-400">
                  Interest on purchases/deals, Murabaha finance charges, Credit Shield, VAT, and late/annual fees
                </p>
              </div>
            </div>

            {/* Date Filter */}
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-1.5">
                <span className="text-[11px] text-slate-400 font-semibold">From</span>
                <input
                  type="date"
                  value={startDate}
                  max={endDate || undefined}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-white font-mono focus:outline-none focus:border-blue-500"
                />
              </div>
              <div className="flex items-center gap-1.5">
                <span className="text-[11px] text-slate-400 font-semibold">To</span>
                <input
                  type="date"
                  value={endDate}
                  min={startDate || undefined}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-white font-mono focus:outline-none focus:border-blue-500"
                />
              </div>
            </div>
          </div>

          {/* Charge Type Filter Pills */}
          {typeBreakdownList.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-slate-400 mr-1">
                <Filter className="w-3 h-3" />
                Type:
              </span>
              <button
                type="button"
                onClick={() => setChargeTypeFilter('all')}
                className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition ${
                  chargeTypeFilter === 'all'
                    ? 'bg-blue-600 text-white border-blue-500'
                    : 'bg-slate-800/70 text-slate-300 border-slate-700 hover:bg-slate-700'
                }`}
              >
                All ({allFinanceTxs.filter((tx) => (!startDate || tx.date >= startDate) && (!endDate || tx.date <= endDate)).length})
              </button>
              {typeBreakdownList.map((t) => (
                <button
                  key={t.label}
                  type="button"
                  onClick={() => setChargeTypeFilter(chargeTypeFilter === t.label ? 'all' : t.label)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition ${
                    chargeTypeFilter === t.label
                      ? 'bg-rose-600 text-white border-rose-500'
                      : `${t.badgeClass} hover:opacity-90`
                  }`}
                >
                  {t.label}: AED {t.total.toLocaleString('en-US', { minimumFractionDigits: 2 })} ({t.count})
                </button>
              ))}
            </div>
          )}
        </div>

        {isLoading ? (
          <div className="p-12 text-center text-xs text-slate-500">Loading finance &amp; charges...</div>
        ) : filteredFinanceTxs.length === 0 ? (
          <div className="p-12 text-center space-y-2">
            <CheckCircle2 className="w-7 h-7 text-emerald-400 mx-auto" />
            <p className="text-sm font-semibold text-slate-200">
              No finance charges or fees recorded for this selection
            </p>
            <p className="text-xs text-slate-400">
              Any interest, finance charges, credit shield, VAT, or bank fees imported from statements will appear here automatically.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-800/80 text-slate-400 font-semibold border-b border-slate-700 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="px-5 py-3">Date</th>
                  <th className="px-5 py-3">Card</th>
                  <th className="px-5 py-3">Charge Description</th>
                  <th className="px-5 py-3">Charge Type</th>
                  <th className="px-5 py-3">Category</th>
                  <th className="px-5 py-3 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {filteredFinanceTxs.map((tx) => {
                  const chargeInfo = classifyFinanceChargeType(tx.description);
                  return (
                    <tr key={tx.id} className="hover:bg-rose-950/15 transition">
                      <td className="px-5 py-3 text-slate-400 font-mono whitespace-nowrap">
                        {tx.date}
                      </td>
                      <td className="px-5 py-3 whitespace-nowrap text-slate-300 font-medium">
                        {tx.card_name}{' '}
                        <span className="text-slate-500 font-mono">(*{tx.card_last4})</span>
                      </td>
                      <td className="px-5 py-3 text-white font-medium max-w-md truncate">
                        {tx.description}
                      </td>
                      <td className="px-5 py-3 whitespace-nowrap">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${chargeInfo.badgeClass}`}
                        >
                          {chargeInfo.label}
                        </span>
                      </td>
                      <td className="px-5 py-3 whitespace-nowrap">
                        <CategoryBadge
                          name={tx.category_name}
                          color={tx.category_color}
                          icon={tx.category_icon}
                        />
                      </td>
                      <td className="px-5 py-3 text-right font-mono font-bold text-rose-300 whitespace-nowrap">
                        +AED {Number(tx.amount).toLocaleString('en-US', { minimumFractionDigits: 2 })}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
