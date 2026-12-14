import React, { useState } from 'react';
import {
  CreditCard as CardIcon,
  Plus,
  Edit2,
  Trash2,
  Calendar,
  AlertCircle,
  Percent,
  CheckCircle2,
  Lock,
} from 'lucide-react';
import CreditCardVisual from '../components/CreditCardVisual';
import CardDueBanner from '../components/CardDueBanner';

function formatOrdinal(day) {
  const n = Number(day);
  if (!n) return '—';
  const mod100 = n % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${n}th`;
  switch (n % 10) {
    case 1:
      return `${n}st`;
    case 2:
      return `${n}nd`;
    case 3:
      return `${n}rd`;
    default:
      return `${n}th`;
  }
}

export default function Cards({
  cards = [],
  onOpenAddCard,
  onEditCard,
  onDeleteCard,
  onSelectCard,
}) {
  const totalLimit = cards.reduce((sum, c) => sum + (c.credit_limit || 0), 0);
  const totalBalance = cards.reduce((sum, c) => sum + (c.current_balance || 0), 0);
  const totalAvailable = Math.max(0, totalLimit - totalBalance);
  const avgUtilization = totalLimit > 0 ? ((totalBalance / totalLimit) * 100).toFixed(1) : 0;

  return (
    <div className="space-y-8 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Credit Cards Portfolio</h1>
          <p className="text-slate-400 text-sm mt-1">
            Manage your credit cards, monitor limits, utilization rates, and statement billing cycles.
          </p>
        </div>
        <button
          onClick={onOpenAddCard}
          className="flex items-center gap-2 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-xs shadow-lg shadow-blue-500/25 transition active:scale-95"
        >
          <Plus className="w-4 h-4" />
          <span>Add New Card</span>
        </button>
      </div>

      {/* Portfolio Summary Stats */}
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-xl">
          <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider block">
            Total Cards
          </span>
          <span className="text-2xl font-black text-white mt-1 block">{cards.length}</span>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-xl">
          <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider block">
            Combined Limit
          </span>
          <span className="text-2xl font-black text-white mt-1 block">
            AED {totalLimit.toLocaleString('en-US')}
          </span>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-xl">
          <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider block">
            Available Credit
          </span>
          <span className="text-2xl font-black text-emerald-400 mt-1 block">
            AED {totalAvailable.toLocaleString('en-US', { minimumFractionDigits: 2 })}
          </span>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-xl">
          <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider block">
            Total Utilization
          </span>
          <span
            className={`text-2xl font-black mt-1 block ${
              avgUtilization > 30 ? 'text-amber-400' : 'text-emerald-400'
            }`}
          >
            {avgUtilization}%
          </span>
        </div>
      </div>

      {/* Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        {cards.map((card) => {
          const available = Math.max(0, card.credit_limit - card.current_balance);
          return (
            <div
              key={card.id}
              className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl flex flex-col justify-between space-y-4 hover:border-slate-700 transition"
            >
              {/* Top Payment Due Date & Pay-in-Full Banner */}
              <CardDueBanner card={card} />

              {/* Visual Card */}
              <div className="flex justify-center">
                <CreditCardVisual card={card} />
              </div>

              {/* Card Meta Breakdown */}
              <div className="space-y-2.5 pt-2 border-t border-slate-800 text-xs">
                <div className="flex justify-between items-center text-slate-400">
                  <span>Available Credit:</span>
                  <span className="font-mono font-bold text-emerald-400">
                    AED {available.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                  </span>
                </div>
                <div className="flex justify-between items-center text-slate-400">
                  <span>Spend This Month:</span>
                  <span className="font-mono font-bold text-white">
                    AED {(card.total_spent_this_month || 0).toLocaleString('en-US', { minimumFractionDigits: 2 })}
                  </span>
                </div>
                <div className="flex justify-between items-center text-slate-400">
                  <span>Payment Due Day:</span>
                  <span className="font-semibold text-slate-200">
                    {formatOrdinal(card.payment_due_day)} of month
                  </span>
                </div>
                <div className="flex justify-between items-center text-slate-400">
                  <span>Billing Cycle Day:</span>
                  <span className="font-semibold text-slate-200">
                    {formatOrdinal(card.billing_cycle_day)} of month
                  </span>
                </div>
                <div className="flex justify-between items-center text-slate-400">
                  <span>Statement Password:</span>
                  {card.has_saved_password ? (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                      <Lock className="w-2.5 h-2.5" />
                      <span>Saved (Auto-unlock)</span>
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onEditCard(card)}
                      className="text-[11px] text-slate-400 hover:text-blue-400 underline transition"
                    >
                      Set password
                    </button>
                  )}
                </div>
              </div>

              {/* Action buttons */}
              <div className="flex items-center justify-between pt-3 border-t border-slate-800">
                <button
                  onClick={() => onSelectCard(card.id)}
                  className="text-xs text-blue-400 hover:text-blue-300 font-semibold"
                >
                  View Transactions ({card.transaction_count || 0})
                </button>
                <div className="flex items-center gap-1">
                  <button
                    onClick={() => onEditCard(card)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
                    title="Edit card details"
                  >
                    <Edit2 className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => onDeleteCard(card.id, card.name)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10 transition"
                    title="Delete card"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
