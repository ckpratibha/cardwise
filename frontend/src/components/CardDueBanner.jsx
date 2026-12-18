import React from 'react';
import { CalendarClock, ShieldCheck, AlertTriangle } from 'lucide-react';
import { formatAed } from '../utils/dateRange';

function formatDueDateDisplay(isoDate) {
  if (!isoDate) return 'Not set';
  const parts = String(isoDate).split('-');
  if (parts.length !== 3) return isoDate;
  const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  if (Number.isNaN(dt.getTime())) return isoDate;
  return dt.toLocaleDateString('en-US', {
    month: 'short',
    day: '2-digit',
    year: 'numeric',
  });
}

function getDaysUntilDue(isoDate) {
  if (!isoDate) return null;
  const parts = String(isoDate).split('-');
  if (parts.length !== 3) return null;
  const today = new Date();
  const todayMidnight = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const dueMidnight = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  return Math.round((dueMidnight - todayMidnight) / (1000 * 60 * 60 * 24));
}

export default function CardDueBanner({ card, compact = false, hideAmounts = false }) {
  const dueDate = card?.next_due_date || card?.statement_due_date || null;
  const amountDue =
    card?.amount_due_to_avoid_interest !== undefined && card?.amount_due_to_avoid_interest !== null
      ? Number(card.amount_due_to_avoid_interest)
      : Number(card?.current_balance || 0);
  const minDue = card?.statement_min_due;
  const daysLeft = getDaysUntilDue(dueDate);

  let statusPill = null;
  let borderAccent = 'border-slate-700/70 bg-slate-800/70';

  if (amountDue <= 0) {
    statusPill = {
      text: 'No Balance Due',
      cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    };
    borderAccent = 'border-emerald-500/25 bg-emerald-950/20';
  } else if (daysLeft !== null && daysLeft < 0) {
    statusPill = {
      text: `${Math.abs(daysLeft)}d overdue`,
      cls: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
    };
    borderAccent = 'border-rose-500/40 bg-rose-950/25';
  } else if (daysLeft === 0) {
    statusPill = {
      text: 'Due Today',
      cls: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
    };
    borderAccent = 'border-rose-500/40 bg-rose-950/25';
  } else if (daysLeft !== null && daysLeft <= 7) {
    statusPill = {
      text: `In ${daysLeft}d`,
      cls: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
    };
    borderAccent = 'border-amber-500/35 bg-amber-950/20';
  } else if (daysLeft !== null) {
    statusPill = {
      text: `In ${daysLeft}d`,
      cls: 'bg-blue-500/15 text-blue-300 border-blue-500/30',
    };
  }

  return (
    <div
      className={`w-full rounded-xl border px-3 py-2.5 flex items-center justify-between gap-2 ${borderAccent} ${
        compact ? 'max-w-[320px]' : ''
      }`}
    >
      {/* Left: Payment Due Date */}
      <div className="min-w-0">
        <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400">
          {amountDue > 0 && daysLeft !== null && daysLeft <= 7 ? (
            <AlertTriangle className="w-3 h-3 text-amber-400 shrink-0" />
          ) : (
            <CalendarClock className="w-3 h-3 text-blue-400 shrink-0" />
          )}
          <span className="truncate">Payment Due</span>
        </div>
        <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
          <span className="text-xs font-bold text-white font-mono whitespace-nowrap">
            {formatDueDateDisplay(dueDate)}
          </span>
          {statusPill && (
            <span
              className={`px-1.5 py-0.5 rounded-md text-[9px] font-bold border whitespace-nowrap ${statusPill.cls}`}
            >
              {statusPill.text}
            </span>
          )}
        </div>
      </div>

      {/* Right: Total Payment Due */}
      <div className="text-right shrink-0">
        <span className="flex items-center justify-end gap-1 text-[10px] font-bold uppercase tracking-wider text-amber-300/90">
          <ShieldCheck className="w-3 h-3 text-emerald-400 shrink-0" />
          <span>Total Payment Due</span>
        </span>
        <span className="text-xs font-mono font-black text-white block mt-0.5">
          {formatAed(amountDue, hideAmounts)}
        </span>
        {minDue !== null && minDue !== undefined && minDue > 0 && (
          <span className="text-[9px] text-slate-400 font-mono block">
            Min: {formatAed(minDue, hideAmounts)}
          </span>
        )}
      </div>
    </div>
  );
}
