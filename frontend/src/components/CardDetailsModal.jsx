import React, { useState, useEffect, useCallback } from 'react';
import {
  X,
  Lock,
  UploadCloud,
  CheckCircle2,
  RotateCcw,
  Calculator,
  Calendar,
  Award,
  Archive,
  Trash2,
  AlertTriangle,
  Search,
  Info,
  ExternalLink,
} from 'lucide-react';
import { api } from '../services/api';
import CreditCardVisual from './CreditCardVisual';
import CategoryBadge from './CategoryBadge';
import { PAYMENT_STATUS_STYLE } from './AllPaymentsModal';
import { formatAed } from '../utils/dateRange';

function formatReadableDate(iso) {
  if (!iso) return 'Not available';
  const parts = String(iso).slice(0, 10).split('-').map(Number);
  if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) return String(iso);
  return new Date(parts[0], parts[1] - 1, parts[2]).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

/**
 * 5-Tab Card Details Drawer / Modal:
 *   1. Overview (balances, payment status, verified cycle dates, Repayment Utilisation Simulator, Purchase Timing)
 *   2. Transactions (searchable, filterable by date & category)
 *   3. Statements (statement import history & coverage)
 *   4. Benefits (verified Cashback Optimiser rates, eligibility, remaining caps & annual fee terms)
 *   5. Settings (edit card, protected PDF password removal, archive/close/restore, safe 2-step permanent deletion)
 */
export default function CardDetailsModal({
  cardId,
  initialTab = 'overview',
  isOpen,
  onClose,
  categories = [],
  hideAmounts = false,
  onEditCard,
  onOpenImportForCard,
  onOpenCashback,
  onRefreshPortfolio,
  fullCardRecord = null,
}) {
  const [activeSubTab, setActiveSubTab] = useState(initialTab);
  const [details, setDetails] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');

  // Transactions tab state
  const [txs, setTxs] = useState([]);
  const [txSearch, setTxSearch] = useState('');
  const [txCategoryId, setTxCategoryId] = useState('');
  const [txStart, setTxStart] = useState('');
  const [txEnd, setTxEnd] = useState('');

  // Repayment Utilisation Simulator (read-only)
  const [simPayment, setSimPayment] = useState('2500');
  const [simResult, setSimResult] = useState(null);
  const [isSimulating, setIsSimulating] = useState(false);

  // Purchase Timing
  const [purchaseDate, setPurchaseDate] = useState('');
  const [timingResult, setTimingResult] = useState(null);

  // Settings / Archive / Delete safety
  const [busyAction, setBusyAction] = useState(false);
  const [deleteStep, setDeleteStep] = useState(0); // 0 = idle, 1 = confirm impact, 2 = type DELETE
  const [deleteConfirmText, setDeleteConfirmText] = useState('');

  const loadDetails = useCallback(async () => {
    if (!cardId || !isOpen) return;
    setIsLoading(true);
    setError('');
    try {
      const [det, txRows] = await Promise.all([
        api.getCardDetails(cardId),
        api.getTransactions({ card_id: cardId, limit: 300 }).catch(() => []),
      ]);
      setDetails(det);
      setTxs(txRows || []);
      setTimingResult(det?.purchase_timing || null);
      setSimResult(null);
    } catch (err) {
      setError(err.message || 'Could not load card details.');
    } finally {
      setIsLoading(false);
    }
  }, [cardId, isOpen]);

  useEffect(() => {
    if (isOpen) {
      setActiveSubTab(initialTab || 'overview');
      setDeleteStep(0);
      setDeleteConfirmText('');
      loadDetails();
    }
  }, [isOpen, initialTab, loadDetails]);

  if (!isOpen || !cardId) return null;

  const card = details?.card;
  const statements = details?.statements || [];
  const currentEmis = details?.current_instalments || [];
  const benefits = details?.benefits || {};
  const delImpact = details?.deletion_impact || {};

  const handleSimulateRepayment = async () => {
    setIsSimulating(true);
    try {
      const res = await api.simulateCardRepayment(cardId, Number(simPayment || 0));
      setSimResult(res);
    } catch (err) {
      setError(err.message || 'Failed to run simulation');
    } finally {
      setIsSimulating(false);
    }
  };

  const handleEstimateTiming = async (dStr) => {
    setPurchaseDate(dStr);
    try {
      const res = await api.getCardPurchaseTiming(cardId, dStr || null);
      setTimingResult(res);
    } catch {
      // ignore
    }
  };

  const handleConfirmPayment = async (status) => {
    if (!card?.dates?.payment_due_date) return;
    setBusyAction(true);
    try {
      await api.confirmCardPayment(card.id, {
        statement_due_date: card.dates.payment_due_date,
        status,
        confirmed_amount_aed:
          status === 'fully_paid' ? card.original_statement_due_aed : card.min_due_aed,
      });
      await loadDetails();
      if (onRefreshPortfolio) await onRefreshPortfolio();
    } catch (err) {
      setError(err.message || 'Could not confirm payment.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleUndoPayment = async () => {
    if (!card?.dates?.payment_due_date) return;
    setBusyAction(true);
    try {
      await api.undoCardPaymentConfirmation(card.id, card.dates.payment_due_date);
      await loadDetails();
      if (onRefreshPortfolio) await onRefreshPortfolio();
    } catch (err) {
      setError(err.message || 'Could not undo confirmation.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleRemoveSavedPassword = async () => {
    setBusyAction(true);
    try {
      await api.clearCardSavedPassword(card.id);
      await loadDetails();
      if (onRefreshPortfolio) await onRefreshPortfolio();
    } catch (err) {
      setError(err.message || 'Failed to remove saved password.');
    } finally {
      setBusyAction(false);
    }
  };

  const handleStatusChange = async (nextStatus) => {
    setBusyAction(true);
    try {
      await api.updateCardStatus(card.id, nextStatus);
      await loadDetails();
      if (onRefreshPortfolio) await onRefreshPortfolio();
    } catch (err) {
      setError(err.message || 'Failed to update card status.');
    } finally {
      setBusyAction(false);
    }
  };

  const handlePermanentDelete = async () => {
    if (deleteConfirmText.trim().toUpperCase() !== 'DELETE') return;
    setBusyAction(true);
    try {
      await api.deleteCard(card.id);
      if (onRefreshPortfolio) await onRefreshPortfolio();
      onClose();
    } catch (err) {
      setError(err.message || 'Failed to delete card.');
    } finally {
      setBusyAction(false);
    }
  };

  const filteredTxs = txs.filter((t) => {
    if (txSearch && !`${t.normalized_merchant || ''} ${t.description || ''}`.toLowerCase().includes(txSearch.toLowerCase())) {
      return false;
    }
    if (txCategoryId && Number(t.category_id) !== Number(txCategoryId)) return false;
    if (txStart && t.date < txStart) return false;
    if (txEnd && t.date > txEnd) return false;
    return true;
  });

  const stStyle = PAYMENT_STATUS_STYLE[card?.payment_status] || PAYMENT_STATUS_STYLE.upcoming;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-2.5 sm:p-4 bg-black/75 backdrop-blur-sm">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-4xl shadow-2xl flex flex-col max-h-[92vh] overflow-hidden">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 p-5 border-b border-slate-800">
          <div className="min-w-0">
            <h2 className="text-lg sm:text-xl font-bold text-white truncate">
              {card ? `${card.display_title} ending ${card.last4}` : 'Card Details'}
            </h2>
            {card && (
              <div className="flex flex-wrap items-center gap-2 mt-1 text-[13px] text-slate-400">
                <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[12px] font-semibold border ${stStyle.badge}`}>
                  <span className={`w-1.5 h-1.5 rounded-full ${stStyle.dot}`} />
                  {card.payment_status_label}
                </span>
                <span>•</span>
                <span>{card.balance_state_label}</span>
                {card.shared_limit_group && (
                  <>
                    <span>•</span>
                    <span className="text-blue-300">Shared: {card.shared_limit_group}</span>
                  </>
                )}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close card details"
            className="text-slate-400 hover:text-white p-1.5 rounded-lg hover:bg-slate-800 transition shrink-0"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* 5 Tabs */}
        <div className="px-5 pt-3 border-b border-slate-800 flex items-center gap-1.5 overflow-x-auto bg-slate-950/40">
          {[
            { id: 'overview', label: 'Overview' },
            { id: 'transactions', label: `Transactions (${txs.length})` },
            { id: 'statements', label: `Statements (${statements.length})` },
            { id: 'benefits', label: 'Benefits' },
            { id: 'settings', label: 'Settings' },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveSubTab(tab.id)}
              className={`px-4 py-2.5 text-[14px] font-semibold border-b-2 whitespace-nowrap transition ${
                activeSubTab === tab.id
                  ? 'border-blue-500 text-white'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="p-5 overflow-y-auto flex-1 space-y-5">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-[14px]">
              {error}
            </div>
          )}

          {isLoading || !card ? (
            <div className="py-12 text-center text-[15px] text-slate-400">Loading card details...</div>
          ) : (
            <>
              {/* TAB 1: OVERVIEW */}
              {activeSubTab === 'overview' && (
                <div className="space-y-5">
                  <div className="grid grid-cols-1 md:grid-cols-12 gap-5 items-start">
                    <div className="md:col-span-5">
                      <CreditCardVisual card={card} hideAmounts={hideAmounts} />
                    </div>
                    <div className="md:col-span-7 grid grid-cols-2 gap-3 text-[13px]">
                      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                        <span className="text-slate-400 block">Outstanding Balance</span>
                        <span className="text-[18px] font-mono font-bold text-white block mt-0.5">
                          {card.balance_known ? formatAed(card.outstanding_balance_aed, hideAmounts) : 'Unknown'}
                        </span>
                        <span className="text-[12px] text-slate-400">{card.balance_state_label}</span>
                      </div>
                      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                        <span className="text-slate-400 block">Available Credit</span>
                        <span className="text-[18px] font-mono font-bold text-emerald-400 block mt-0.5">
                          {card.balance_known ? formatAed(card.available_credit_aed, hideAmounts) : 'Awaiting statement'}
                        </span>
                        <span className="text-[12px] text-slate-400">
                          Limit {formatAed(card.credit_limit_aed, hideAmounts, { decimals: 0 })}
                        </span>
                      </div>
                      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                        <span className="text-slate-400 block">Remaining Payment Due</span>
                        <span className="text-[18px] font-mono font-bold text-amber-300 block mt-0.5">
                          {card.balance_known && card.remaining_statement_due_aed !== null
                            ? formatAed(card.remaining_statement_due_aed, hideAmounts)
                            : 'Awaiting statement'}
                        </span>
                        <span className="text-[12px] text-slate-400">
                          Min: {card.min_due_aed !== null ? formatAed(card.min_due_aed, hideAmounts) : '—'}
                        </span>
                      </div>
                      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                        <span className="text-slate-400 block">Recorded Interest &amp; Fees</span>
                        <span className="text-[18px] font-mono font-bold text-rose-300 block mt-0.5">
                          {formatAed(card.finance_charges_aed, hideAmounts)}
                        </span>
                        <span className="text-[12px] text-slate-400">
                          {currentEmis.length} active EMI {currentEmis.length === 1 ? 'plan' : 'plans'}
                        </span>
                      </div>
                    </div>
                  </div>

                  {card.available_credit_diff_note && (
                    <div className="rounded-xl bg-blue-500/10 border border-blue-500/25 p-3.5 text-[13px] text-blue-200 flex items-start gap-2">
                      <Info className="w-4 h-4 shrink-0 mt-0.5 text-blue-400" />
                      <span>{card.available_credit_diff_note}</span>
                    </div>
                  )}

                  {/* Statement & Payment Dates */}
                  <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-[15px] font-bold text-white flex items-center gap-2">
                        <Calendar className="w-4 h-4 text-blue-400" />
                        <span>Statement &amp; Payment Schedule</span>
                      </h3>
                      {card.balance_known && card.dates?.payment_due_date && (
                        <div className="flex items-center gap-2">
                          {card.manual_confirmation ? (
                            <button
                              type="button"
                              disabled={busyAction}
                              onClick={handleUndoPayment}
                              className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[12px] font-semibold"
                            >
                              <RotateCcw className="w-3.5 h-3.5" />
                              Undo Confirmation
                            </button>
                          ) : card.payment_status !== 'fully_paid' && card.payment_status !== 'no_balance_due' ? (
                            <button
                              type="button"
                              disabled={busyAction}
                              onClick={() => handleConfirmPayment('fully_paid')}
                              className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/35 text-emerald-300 text-[12px] font-semibold"
                            >
                              <CheckCircle2 className="w-3.5 h-3.5" />
                              Confirm Payment
                            </button>
                          ) : null}
                        </div>
                      )}
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-[13px]">
                      <div>
                        <span className="text-slate-400 block">Statement Period</span>
                        <span className="text-slate-200 font-medium">
                          {card.dates?.statement_period_start && card.dates?.statement_period_end
                            ? `${formatReadableDate(card.dates.statement_period_start)} – ${formatReadableDate(card.dates.statement_period_end)}`
                            : 'Not yet verified'}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Payment Due Date</span>
                        <span className="text-slate-200 font-medium">
                          {card.dates?.payment_due_date
                            ? formatReadableDate(card.dates.payment_due_date)
                            : 'Awaiting statement'}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Expected Next Statement (Est.)</span>
                        <span className="text-slate-200 font-medium">
                          {card.dates?.expected_next_statement_date
                            ? formatReadableDate(card.dates.expected_next_statement_date)
                            : 'Import statement to verify'}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Repayment Utilisation Simulator (Read-Only) */}
                  <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="text-[15px] font-bold text-white flex items-center gap-2">
                          <Calculator className="w-4 h-4 text-blue-400" />
                          <span>Repayment Utilisation Simulator</span>
                        </h3>
                        <p className="text-[12px] text-slate-400">
                          Simulation only — test how a hypothetical payment changes your balance and utilisation without altering records.
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <input
                        type="number"
                        min="0"
                        step="100"
                        value={simPayment}
                        onChange={(e) => setSimPayment(e.target.value)}
                        aria-label="Hypothetical payment amount in AED"
                        className="w-40 bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-[14px] text-white font-mono"
                      />
                      <button
                        type="button"
                        disabled={isSimulating}
                        onClick={handleSimulateRepayment}
                        className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[13px] font-semibold transition"
                      >
                        {isSimulating ? 'Simulating...' : 'Simulate Payment'}
                      </button>
                    </div>
                    {simResult && (
                      simResult.balance_known ? (
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-slate-800 text-[13px]">
                          <div className="rounded-lg bg-slate-900 p-3">
                            <span className="text-slate-400 block">Balance After Payment</span>
                            <span className="font-mono font-bold text-white">
                              {formatAed(simResult.estimated_balance_after_payment_aed, hideAmounts)}
                            </span>
                            <span className="text-[11px] text-slate-500 block">
                              Current: {formatAed(simResult.current_outstanding_balance_aed, hideAmounts)}
                            </span>
                          </div>
                          <div className="rounded-lg bg-slate-900 p-3">
                            <span className="text-slate-400 block">Available Credit After</span>
                            <span className="font-mono font-bold text-emerald-400">
                              {formatAed(simResult.estimated_available_credit_after_payment_aed, hideAmounts)}
                            </span>
                            <span className="text-[11px] text-slate-500 block">
                              Current: {formatAed(simResult.current_available_credit_aed, hideAmounts)}
                            </span>
                          </div>
                          <div className="rounded-lg bg-slate-900 p-3">
                            <span className="text-slate-400 block">Card Utilisation After</span>
                            <span className="font-mono font-bold text-blue-300">
                              {hideAmounts ? '••%' : `${simResult.estimated_utilization_after_payment_pct}%`}
                            </span>
                            <span className="text-[11px] text-slate-500 block">
                              Current: {hideAmounts ? '••%' : `${simResult.current_utilization_pct}%`}
                            </span>
                          </div>
                        </div>
                      ) : (
                        <p className="text-[13px] text-amber-300">{simResult.message}</p>
                      )
                    )}
                  </div>

                  {/* Optional Purchase Timing Helper */}
                  <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-2.5 text-[13px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-[15px] font-bold text-white">Purchase Timing Estimate</h3>
                      <input
                        type="date"
                        value={purchaseDate}
                        onChange={(e) => handleEstimateTiming(e.target.value)}
                        aria-label="Hypothetical purchase date"
                        className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1 text-[12px] text-white font-mono"
                      />
                    </div>
                    {timingResult?.available ? (
                      <div className="space-y-1.5 text-slate-300">
                        <p>
                          A purchase on <strong className="text-white">{formatReadableDate(timingResult.purchase_date)}</strong> is estimated to appear on the statement closing around{' '}
                          <strong className="text-white">{formatReadableDate(timingResult.estimated_statement_date)}</strong>, with estimated payment due around{' '}
                          <strong className="text-amber-300">{formatReadableDate(timingResult.estimated_payment_due_date)}</strong>.
                        </p>
                        <p className="text-[12px] text-slate-400">{timingResult.posting_cutoff_warning}</p>
                        <p className="text-[12px] text-amber-200/80">{timingResult.interest_free_disclaimer}</p>
                      </div>
                    ) : (
                      <p className="text-slate-400">{timingResult?.reason || 'Import a statement to verify cycle dates first.'}</p>
                    )}
                  </div>
                </div>
              )}

              {/* TAB 2: TRANSACTIONS */}
              {activeSubTab === 'transactions' && (
                <div className="space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
                    <div className="relative sm:col-span-2">
                      <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        placeholder="Search merchant..."
                        value={txSearch}
                        onChange={(e) => setTxSearch(e.target.value)}
                        className="w-full bg-slate-950 border border-slate-700 rounded-xl pl-9 pr-3 py-2 text-[14px] text-white"
                      />
                    </div>
                    <select
                      value={txCategoryId}
                      onChange={(e) => setTxCategoryId(e.target.value)}
                      className="bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-[14px] text-white"
                    >
                      <option value="">All Categories</option>
                      {categories.map((cat) => (
                        <option key={cat.id} value={cat.id}>
                          {cat.name}
                        </option>
                      ))}
                    </select>
                    <div className="flex items-center gap-1.5">
                      <input
                        type="date"
                        value={txStart}
                        onChange={(e) => setTxStart(e.target.value)}
                        className="w-full bg-slate-950 border border-slate-700 rounded-xl px-2 py-2 text-[12px] text-white font-mono"
                      />
                      <input
                        type="date"
                        value={txEnd}
                        onChange={(e) => setTxEnd(e.target.value)}
                        className="w-full bg-slate-950 border border-slate-700 rounded-xl px-2 py-2 text-[12px] text-white font-mono"
                      />
                    </div>
                  </div>

                  {filteredTxs.length === 0 ? (
                    <div className="py-10 text-center text-[15px] text-slate-400">
                      No transactions match your filters for this card.
                    </div>
                  ) : (
                    <div className="divide-y divide-slate-800 border border-slate-800 rounded-xl overflow-hidden bg-slate-950/40">
                      {filteredTxs.slice(0, 60).map((t) => (
                        <div key={t.id} className="p-3.5 flex items-center justify-between gap-3 text-[14px]">
                          <div className="min-w-0">
                            <div className="font-semibold text-white truncate">
                              {t.normalized_merchant || t.description}
                            </div>
                            <div className="flex flex-wrap items-center gap-2 text-[12px] text-slate-400 mt-0.5">
                              <span>{formatReadableDate(t.date)}</span>
                              {t.category_name && (
                                <CategoryBadge
                                  name={t.category_name}
                                  color={t.category_color}
                                  icon={t.category_icon}
                                  size="sm"
                                />
                              )}
                            </div>
                          </div>
                          <span
                            className={`font-mono font-bold shrink-0 ${
                              t.transaction_type === 'credit' ? 'text-emerald-400' : 'text-white'
                            }`}
                          >
                            {t.transaction_type === 'credit' ? '+' : ''}
                            {formatAed(t.amount, hideAmounts)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* TAB 3: STATEMENTS */}
              {activeSubTab === 'statements' && (
                <div className="space-y-4">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-[16px] font-bold text-white">Imported Statement History</h3>
                    {onOpenImportForCard && (
                      <button
                        type="button"
                        onClick={() => {
                          onClose();
                          onOpenImportForCard(card.id);
                        }}
                        className="inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[13px] font-semibold transition"
                      >
                        <UploadCloud className="w-4 h-4" />
                        <span>Import Statement</span>
                      </button>
                    )}
                  </div>

                  {statements.length === 0 ? (
                    <div className="py-10 text-center space-y-3 bg-slate-950/50 rounded-xl border border-dashed border-slate-800">
                      <p className="text-[15px] text-slate-300 font-semibold">No statements imported for this card yet.</p>
                      <p className="text-[13px] text-slate-400">
                        Import your first PDF or CSV statement to verify balance, billing cycle dates, and spending.
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {statements.map((s) => (
                        <div
                          key={s.id}
                          className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 flex flex-wrap items-center justify-between gap-3 text-[13px]"
                        >
                          <div className="space-y-1">
                            <div className="font-bold text-white text-[14px]">{s.filename}</div>
                            <div className="text-slate-400">
                              Period:{' '}
                              <strong className="text-slate-200">
                                {formatReadableDate(s.statement_period_start)} – {formatReadableDate(s.statement_period_end)}
                              </strong>{' '}
                              · Imported {formatReadableDate(s.import_date)}
                            </div>
                          </div>
                          <div className="flex flex-wrap items-center gap-4">
                            <div>
                              <span className="text-slate-400 block">Debits</span>
                              <span className="font-mono font-bold text-white">{formatAed(s.total_debits_aed, hideAmounts)}</span>
                            </div>
                            <div>
                              <span className="text-slate-400 block">Credits</span>
                              <span className="font-mono font-bold text-emerald-400">{formatAed(s.total_credits_aed, hideAmounts)}</span>
                            </div>
                            <span
                              className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold uppercase ${
                                s.coverage_status === 'complete'
                                  ? 'bg-emerald-500/15 text-emerald-300'
                                  : 'bg-amber-500/15 text-amber-300'
                              }`}
                            >
                              {s.coverage_status}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* TAB 4: BENEFITS */}
              {activeSubTab === 'benefits' && (
                <div className="space-y-4">
                  {benefits.is_linked ? (
                    <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-5 space-y-4">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2">
                            <Award className="w-5 h-5 text-blue-400" />
                            <h3 className="text-[17px] font-bold text-white">{benefits.product_name}</h3>
                          </div>
                          <p className="text-[13px] text-slate-400 mt-0.5">
                            Verified issuer rules (last verified {formatReadableDate(benefits.last_verified_date)})
                          </p>
                        </div>
                        {benefits.official_source_url && (
                          <a
                            href={benefits.official_source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-[13px] font-semibold text-blue-400 hover:text-blue-300"
                          >
                            <span>Official Terms</span>
                            <ExternalLink className="w-3.5 h-3.5" />
                          </a>
                        )}
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-[13px]">
                        <div className="rounded-lg bg-slate-900 p-3">
                          <span className="text-slate-400 block">Min Monthly Spend</span>
                          <span className="font-mono font-bold text-white">
                            {formatAed(benefits.min_monthly_spend_aed, hideAmounts, { decimals: 0 })}
                          </span>
                        </div>
                        <div className="rounded-lg bg-slate-900 p-3">
                          <span className="text-slate-400 block">Monthly Cashback Cap</span>
                          <span className="font-mono font-bold text-white">
                            {benefits.monthly_cashback_cap_aed !== null
                              ? formatAed(benefits.monthly_cashback_cap_aed, hideAmounts, { decimals: 0 })
                              : 'No fixed cap'}
                          </span>
                        </div>
                        <div className="rounded-lg bg-slate-900 p-3">
                          <span className="text-slate-400 block">Annual Fee</span>
                          <span className="font-mono font-bold text-white">
                            {formatAed(benefits.annual_fee_aed, hideAmounts, { decimals: 0 })}
                          </span>
                        </div>
                      </div>

                      {benefits.category_rates?.length > 0 && (
                        <div className="space-y-2">
                          <h4 className="text-[14px] font-bold text-white">Verified Category Cashback Rates</h4>
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                            {benefits.category_rates.map((r, i) => (
                              <div
                                key={i}
                                className="flex items-center justify-between px-3.5 py-2 rounded-lg bg-slate-900 text-[13px]"
                              >
                                <span className="text-slate-200">{r.category_name}</span>
                                <span className="font-mono font-bold text-emerald-400">
                                  {r.rate_pct}%
                                  {r.monthly_cap_aed ? ` (cap ${formatAed(r.monthly_cap_aed, hideAmounts, { decimals: 0 })})` : ''}
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {benefits.annual_fee_waiver_note && (
                        <p className="text-[13px] text-slate-300 pt-2 border-t border-slate-800">
                          <strong className="text-white">Annual fee waiver:</strong> {benefits.annual_fee_waiver_note}
                        </p>
                      )}
                      {benefits.annual_fee_renewal_date && (
                        <p className="text-[13px] text-amber-300">
                          Recorded annual fee renewal date: {formatReadableDate(benefits.annual_fee_renewal_date)}
                        </p>
                      )}
                    </div>
                  ) : (
                    <div className="py-10 text-center space-y-3 bg-slate-950/60 rounded-xl border border-slate-800 p-6">
                      <Award className="w-8 h-8 text-blue-400 mx-auto" />
                      <h3 className="text-[16px] font-bold text-white">No verified reward product linked yet</h3>
                      <p className="text-[14px] text-slate-400 max-w-md mx-auto">
                        CardWise never guesses cashback terms from nicknames. Confirm your official UAE credit card product inside Cashback Optimiser to view verified rates and caps here.
                      </p>
                      {onOpenCashback && (
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onOpenCashback();
                          }}
                          className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold"
                        >
                          Link in Cashback Optimiser
                        </button>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* TAB 5: SETTINGS (Protected Password, Archive/Restore, Safe 2-Step Deletion) */}
              {activeSubTab === 'settings' && (
                <div className="space-y-4">
                  {/* Card Configuration */}
                  <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h3 className="text-[15px] font-bold text-white">Card Identity, Colour &amp; Shared Limits</h3>
                      <p className="text-[13px] text-slate-400">
                        Update nickname, official product name, credit limit, shared facility, or card colour.
                      </p>
                    </div>
                    {onEditCard && (
                      <button
                        type="button"
                        onClick={() => {
                          onClose();
                          onEditCard(fullCardRecord || card);
                        }}
                        className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-[13px] font-semibold"
                      >
                        Edit Card Details
                      </button>
                    )}
                  </div>

                  {/* Protected Statement PDF Password */}
                  <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h3 className="text-[15px] font-bold text-white flex items-center gap-2">
                        <Lock className="w-4 h-4 text-amber-400" />
                        <span>Statement PDF Password</span>
                      </h3>
                      <p className="text-[13px] text-slate-400 mt-0.5">
                        {card.has_saved_password
                          ? 'An encrypted PDF password is stored for this card. Passwords are never shown in plain text.'
                          : 'No PDF password saved. Saving a password is always optional.'}
                      </p>
                    </div>
                    {card.has_saved_password && (
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={handleRemoveSavedPassword}
                        className="min-h-[40px] px-4 py-2 rounded-xl bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-rose-300 text-[13px] font-semibold"
                      >
                        Remove Saved Password
                      </button>
                    )}
                  </div>

                  {/* Archive / Close / Restore */}
                  <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-3">
                    <div>
                      <h3 className="text-[15px] font-bold text-white flex items-center gap-2">
                        <Archive className="w-4 h-4 text-blue-400" />
                        <span>Card Status ({card.card_status})</span>
                      </h3>
                      <p className="text-[13px] text-slate-400 mt-0.5">
                        Archiving or closing preserves all historical transactions and outstanding obligations (archiving does not mark balances as paid). Closed credit facilities are excluded from active credit limits.
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {card.card_status !== 'active' && (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => handleStatusChange('active')}
                          className="min-h-[38px] px-4 py-1.5 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/35 text-emerald-300 text-[13px] font-semibold"
                        >
                          Restore to Active
                        </button>
                      )}
                      {card.card_status !== 'archived' && (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => handleStatusChange('archived')}
                          className="min-h-[38px] px-4 py-1.5 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-300 text-[13px] font-semibold"
                        >
                          Archive Card
                        </button>
                      )}
                      {card.card_status !== 'closed' && (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => handleStatusChange('closed')}
                          className="min-h-[38px] px-4 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold"
                        >
                          Mark Facility Closed
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Protected Permanent Deletion (2-Step Confirmation) */}
                  <div className="rounded-xl bg-rose-950/20 border border-rose-500/35 p-4 space-y-3">
                    <div className="flex items-start gap-2.5">
                      <AlertTriangle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
                      <div>
                        <h3 className="text-[15px] font-bold text-rose-200">Delete Card Permanently</h3>
                        <p className="text-[13px] text-rose-200/80 mt-0.5">{delImpact.warning}</p>
                      </div>
                    </div>
                    {deleteStep === 0 && (
                      <button
                        type="button"
                        onClick={() => setDeleteStep(1)}
                        className="inline-flex items-center gap-1.5 min-h-[38px] px-4 py-1.5 rounded-xl bg-rose-600/25 hover:bg-rose-600/40 border border-rose-500/40 text-rose-200 text-[13px] font-semibold"
                      >
                        <Trash2 className="w-4 h-4" />
                        <span>Delete Permanently</span>
                      </button>
                    )}
                    {deleteStep === 1 && (
                      <div className="space-y-2.5 pt-2 border-t border-rose-500/25">
                        <p className="text-[13px] text-rose-200 font-semibold">
                          Type <code className="px-1.5 py-0.5 bg-rose-950 rounded">DELETE</code> to permanently delete {card.display_title} (*{card.last4}) and its {delImpact.transaction_count} transactions:
                        </p>
                        <div className="flex flex-wrap items-center gap-2">
                          <input
                            type="text"
                            value={deleteConfirmText}
                            onChange={(e) => setDeleteConfirmText(e.target.value)}
                            placeholder="Type DELETE"
                            className="bg-slate-950 border border-rose-500/40 rounded-xl px-3 py-2 text-[14px] text-white font-mono"
                          />
                          <button
                            type="button"
                            disabled={busyAction || deleteConfirmText.trim().toUpperCase() !== 'DELETE'}
                            onClick={handlePermanentDelete}
                            className="min-h-[40px] px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 disabled:opacity-40 text-white text-[13px] font-bold"
                          >
                            Confirm Permanent Delete
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setDeleteStep(0);
                              setDeleteConfirmText('');
                            }}
                            className="min-h-[40px] px-3 py-2 rounded-xl bg-slate-800 text-slate-300 text-[13px]"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
