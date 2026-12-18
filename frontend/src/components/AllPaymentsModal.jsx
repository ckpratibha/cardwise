import React, { useState } from 'react';
import {
  X,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  CalendarClock,
  Info,
} from 'lucide-react';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

export const PAYMENT_STATUS_STYLE = {
  confirmed_overdue: {
    badge: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
    dot: 'bg-rose-400',
  },
  past_due_unconfirmed: {
    badge: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
    dot: 'bg-amber-400',
  },
  due_today: {
    badge: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
    dot: 'bg-rose-400',
  },
  due_within_7_days: {
    badge: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
    dot: 'bg-amber-400',
  },
  partially_paid: {
    badge: 'bg-amber-500/15 text-amber-200 border-amber-500/35',
    dot: 'bg-amber-400',
  },
  minimum_paid: {
    badge: 'bg-blue-500/15 text-blue-300 border-blue-500/35',
    dot: 'bg-blue-400',
  },
  upcoming: {
    badge: 'bg-blue-500/15 text-blue-300 border-blue-500/35',
    dot: 'bg-blue-400',
  },
  fully_paid: {
    badge: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
    dot: 'bg-emerald-400',
  },
  no_balance_due: {
    badge: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
    dot: 'bg-emerald-400',
  },
};

export function formatDueDateShort(iso) {
  if (!iso) return '—';
  const [y, m, d] = String(iso).split('-').map(Number);
  if (!y || !m || !d) return iso;
  return new Date(y, m - 1, d).toLocaleDateString('en-AE', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

/**
 * Full Payment Obligations Modal ("View All Payments"):
 * Shows every card's original statement due, reconciled repayments, remaining due,
 * remaining minimum due, exact 9-state payment status, and manual Confirm / Undo actions
 * without creating duplicate financial transactions.
 */
export default function AllPaymentsModal({
  isOpen,
  onClose,
  paymentData,
  hideAmounts = false,
  onRefresh,
}) {
  const [busyKey, setBusyKey] = useState(null);
  const [error, setError] = useState('');

  if (!isOpen) return null;

  const obligations = paymentData?.obligations || [];
  const totals = paymentData?.totals || {};

  const handleConfirm = async (item, status, amount = null) => {
    const key = `${item.card_id}:${item.statement_due_date}:${status}`;
    setBusyKey(key);
    setError('');
    try {
      await api.confirmCardPayment(item.card_id, {
        statement_due_date: item.statement_due_date,
        status,
        confirmed_amount_aed: amount,
      });
      if (onRefresh) await onRefresh();
    } catch (err) {
      setError(err.message || 'Could not update payment status.');
    } finally {
      setBusyKey(null);
    }
  };

  const handleUndo = async (item) => {
    const key = `${item.card_id}:${item.statement_due_date}:undo`;
    setBusyKey(key);
    setError('');
    try {
      await api.undoCardPaymentConfirmation(item.card_id, item.statement_due_date);
      if (onRefresh) await onRefresh();
    } catch (err) {
      setError(err.message || 'Could not undo payment confirmation.');
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-4 bg-black/75 backdrop-blur-sm">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-4xl shadow-2xl flex flex-col max-h-[90vh] overflow-hidden">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 p-5 sm:p-6 border-b border-slate-800">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <CalendarClock className="w-5 h-5 text-blue-400 shrink-0" />
              <h2 className="text-lg sm:text-xl font-bold text-white">All Card Payment Obligations</h2>
            </div>
            <p className="text-[14px] text-slate-400 mt-1">
              As of {formatDueDateShort(paymentData?.as_of_date)} · Tracked independently from historical spending filters.
              Manual confirmations never create duplicate ledger transactions.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close all payments"
            className="text-slate-400 hover:text-white p-1.5 rounded-lg hover:bg-slate-800 transition shrink-0"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Totals strip */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 px-5 sm:px-6 py-4 bg-slate-950/60 border-b border-slate-800">
          <div>
            <div className="text-[12px] font-semibold uppercase tracking-wider text-slate-400">
              Original Statement Due
            </div>
            <div className="text-lg font-mono font-bold text-slate-200 mt-0.5">
              {formatAed(totals.original_statement_due_aed, hideAmounts)}
            </div>
          </div>
          <div>
            <div className="text-[12px] font-semibold uppercase tracking-wider text-slate-400">
              Remaining Statement Due
            </div>
            <div className="text-lg font-mono font-bold text-white mt-0.5">
              {formatAed(totals.remaining_statement_due_aed, hideAmounts)}
            </div>
          </div>
          <div>
            <div className="text-[12px] font-semibold uppercase tracking-wider text-slate-400">
              Remaining Minimum Due
            </div>
            <div className="text-lg font-mono font-bold text-amber-300 mt-0.5">
              {formatAed(totals.remaining_min_due_aed, hideAmounts)}
            </div>
          </div>
        </div>

        {/* Body */}
        <div className="p-5 sm:p-6 overflow-y-auto space-y-3 flex-1">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-[14px]">
              {error}
            </div>
          )}

          {obligations.some(
            (o) =>
              (o.status === 'minimum_paid' || o.status === 'partially_paid') &&
              Number(o.remaining_statement_due_aed || 0) > 0.01
          ) && (
            <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-100 text-[13px] flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <span>
                Paying only the minimum covers the minimum obligation but leaves a remaining statement balance, which may result in additional financing charges.
              </span>
            </div>
          )}

          {obligations.length === 0 ? (
            <div className="py-10 text-center text-[15px] text-slate-400">
              No active cards found.
            </div>
          ) : (
            obligations.map((item) => {
              const stStyle = PAYMENT_STATUS_STYLE[item.status] || PAYMENT_STATUS_STYLE.upcoming;
              const hasManual = Boolean(item.manual_confirmation);
              return (
                <div
                  key={`${item.card_id}-${item.statement_due_date}`}
                  className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[16px] font-bold text-white">
                          {item.bank} — {item.card_name}{' '}
                          <span className="font-mono text-slate-400">(*{item.last4})</span>
                        </span>
                        <span
                          className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[12px] font-semibold border ${stStyle.badge}`}
                        >
                          <span className={`w-1.5 h-1.5 rounded-full ${stStyle.dot}`} />
                          {item.status_label}
                        </span>
                      </div>
                      <div className="text-[13px] text-slate-400 mt-1">
                        Statement due date:{' '}
                        <span className="text-slate-200 font-medium">
                          {formatDueDateShort(item.statement_due_date)}
                        </span>
                        {item.days_until_due < 0 && item.remaining_statement_due_aed > 0 && (
                          <span className="text-amber-300 ml-2">
                            ({Math.abs(item.days_until_due)} days past statement due date)
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="text-right shrink-0">
                      <div className="text-[12px] uppercase tracking-wider text-slate-400 font-semibold">
                        Remaining Due
                      </div>
                      <div className="text-lg font-mono font-bold text-white">
                        {formatAed(item.remaining_statement_due_aed, hideAmounts)}
                      </div>
                    </div>
                  </div>

                  {/* Numbers grid */}
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 border-t border-slate-800/80 text-[13px]">
                    <div>
                      <span className="text-slate-400 block">Original Statement Due</span>
                      <span className="font-mono font-semibold text-slate-200">
                        {formatAed(item.original_statement_due_aed, hideAmounts)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400 block">Payments Confirmed</span>
                      <span className="font-mono font-semibold text-emerald-400">
                        {formatAed(item.confirmed_payments_aed, hideAmounts)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400 block">Remaining Statement Due</span>
                      <span className="font-mono font-semibold text-white">
                        {formatAed(item.remaining_statement_due_aed, hideAmounts)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400 block">Remaining Minimum Due</span>
                      <span className="font-mono font-semibold text-amber-300">
                        {formatAed(item.remaining_min_due_aed, hideAmounts)}
                      </span>
                    </div>
                  </div>

                  {item.has_ambiguous_payments && (
                    <div className="flex items-start gap-2 text-[13px] text-amber-200 bg-amber-500/10 border border-amber-500/25 rounded-lg px-3 py-2">
                      <Info className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                      <span>
                        A repayment of {formatAed(item.ambiguous_payments_aed, hideAmounts)} fell near a prior statement cycle and was not auto-matched to avoid misallocation. Confirm manually if it settled this statement.
                      </span>
                    </div>
                  )}

                  {item.reversed_payments_aed > 0 && (
                    <div className="flex items-start gap-2 text-[13px] text-rose-200 bg-rose-500/10 border border-rose-500/25 rounded-lg px-3 py-2">
                      <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
                      <span>
                        Reversed payment detected ({formatAed(item.reversed_payments_aed, hideAmounts)}) — excluded from confirmed payments.
                      </span>
                    </div>
                  )}

                  {/* Actions */}
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
                    <div className="text-[12px] text-slate-400">
                      {item.matched_payments?.length > 0
                        ? `Matched ${item.matched_payments.length} ledger repayment(s)`
                        : hasManual
                        ? 'Manually confirmed by you'
                        : 'No repayment imported yet for this due date'}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {item.status !== 'fully_paid' && item.status !== 'no_balance_due' && (
                        <>
                          <button
                            type="button"
                            disabled={Boolean(busyKey)}
                            onClick={() => handleConfirm(item, 'fully_paid', item.original_statement_due_aed)}
                            className="inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1.5 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/35 text-emerald-300 text-[13px] font-semibold transition"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>Mark Fully Paid</span>
                          </button>
                          {item.original_min_due_aed > 0 && item.status !== 'minimum_paid' && (
                            <button
                              type="button"
                              disabled={Boolean(busyKey)}
                              onClick={() => handleConfirm(item, 'minimum_paid', item.original_min_due_aed)}
                              className="inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1.5 rounded-lg bg-blue-500/15 hover:bg-blue-500/25 border border-blue-500/35 text-blue-300 text-[13px] font-semibold transition"
                            >
                              <span>Mark Min Paid</span>
                            </button>
                          )}
                          {item.status === 'past_due_unconfirmed' && (
                            <button
                              type="button"
                              disabled={Boolean(busyKey)}
                              onClick={() => handleConfirm(item, 'confirmed_overdue', 0)}
                              className="inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-rose-300 text-[13px] font-semibold transition"
                            >
                              <AlertTriangle className="w-3.5 h-3.5" />
                              <span>Confirm Overdue</span>
                            </button>
                          )}
                        </>
                      )}

                      {hasManual && (
                        <button
                          type="button"
                          disabled={Boolean(busyKey)}
                          onClick={() => handleUndo(item)}
                          className="inline-flex items-center gap-1.5 min-h-[36px] px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[13px] font-semibold transition"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          <span>Undo Confirmation</span>
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Footer */}
        <div className="px-5 sm:px-6 py-3.5 bg-slate-950/50 border-t border-slate-800 flex items-center justify-end">
          <button
            type="button"
            onClick={onClose}
            className="min-h-[40px] px-5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-[14px] font-semibold transition"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
