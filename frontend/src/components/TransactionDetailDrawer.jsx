import React, { useEffect, useState } from 'react';
import {
  X,
  RotateCcw,
  Split,
  Plus,
  Trash2,
  History,
  Store,
  Info,
  CheckCircle2,
  AlertCircle,
  CalendarClock,
  EyeOff,
  Save,
} from 'lucide-react';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

function formatReadableDate(iso) {
  if (!iso) return '—';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

const ATTRIBUTE_OPTIONS = [
  { id: 'regular', label: 'Regular' },
  { id: 'one_time', label: 'One-time' },
  { id: 'recurring', label: 'Recurring' },
  { id: 'business', label: 'Business' },
  { id: 'reimbursable', label: 'Reimbursable' },
];

export default function TransactionDetailDrawer({
  txId,
  initialMode = 'details', // 'details' | 'split'
  categories = [],
  hideAmounts = false,
  onClose,
  onUpdated,
  onOpenMerchantHistory,
  onRequestDelete,
}) {
  const [detail, setDetail] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');

  // Category & scope editor
  const [catId, setCatId] = useState('');
  const [applyScope, setApplyScope] = useState('this_only'); // 'this_only' | 'matching_past' | 'matching_past_and_future'
  const [previewInfo, setPreviewInfo] = useState(null);
  const [notes, setNotes] = useState('');
  const [attribute, setAttribute] = useState('regular');
  const [excludeAnalysis, setExcludeAnalysis] = useState(false);
  const [excludeForecasts, setExcludeForecasts] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  // Split editor state
  const [showSplitEditor, setShowSplitEditor] = useState(initialMode === 'split');
  const [splitRows, setSplitRows] = useState([]);
  const [splitError, setSplitError] = useState('');
  const [isSavingSplits, setIsSavingSplits] = useState(false);

  const loadDetail = async () => {
    if (!txId) return;
    setIsLoading(true);
    setError('');
    try {
      const data = await api.getTransactionDetail(txId);
      setDetail(data);
      setCatId(data.category_id ? String(data.category_id) : '');
      setNotes(data.notes || '');
      setAttribute(data.spending_attribute || 'regular');
      setExcludeAnalysis(Boolean(data.exclude_from_analysis));
      setExcludeForecasts(Boolean(data.exclude_from_forecasts));
      if (data.splits && data.splits.length >= 2) {
        setSplitRows(
          data.splits.map((s) => ({
            category_id: String(s.category_id || ''),
            amount: String(s.amount_aed),
            notes: s.notes || '',
          }))
        );
      } else {
        const half = (Number(data.amount || 0) / 2).toFixed(2);
        const rem = (Number(data.amount || 0) - Number(half)).toFixed(2);
        const firstCat = data.category_id ? String(data.category_id) : String(categories[0]?.id || '');
        const secondCat = String(categories.find((c) => String(c.id) !== firstCat)?.id || firstCat);
        setSplitRows([
          { category_id: firstCat, amount: half, notes: '' },
          { category_id: secondCat, amount: rem, notes: '' },
        ]);
      }
    } catch (err) {
      setError(err.message || 'Could not load transaction details.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    setShowSplitEditor(initialMode === 'split');
    loadDetail();
  }, [txId, initialMode]);

  // Preview exact affected count when user picks matching_past or matching_past_and_future
  useEffect(() => {
    if (!detail || !catId || applyScope === 'this_only') {
      setPreviewInfo(null);
      return;
    }
    let active = true;
    api
      .previewRecategorize({
        transaction_ids: [detail.id],
        merchant_pattern: detail.merchant_pattern,
        category_id: Number(catId),
        scope: applyScope,
      })
      .then((res) => {
        if (active) setPreviewInfo(res);
      })
      .catch(() => {
        if (active) setPreviewInfo(null);
      });
    return () => {
      active = false;
    };
  }, [detail?.id, catId, applyScope]);

  if (!txId) return null;

  const handleSaveDetails = async (e) => {
    e.preventDefault();
    if (!detail) return;
    setIsSaving(true);
    setError('');
    setToast('');
    try {
      const payload = {
        notes,
        spending_attribute: attribute,
        exclude_from_analysis: excludeAnalysis,
        exclude_from_forecasts: excludeForecasts,
      };
      if (catId && Number(catId) !== Number(detail.category_id)) {
        payload.category_id = Number(catId);
        payload.apply_scope = applyScope;
      }
      await api.updateTransaction(detail.id, payload);
      await loadDetail();
      setApplyScope('this_only');
      setToast('Saved changes.');
      if (onUpdated) onUpdated();
    } catch (err) {
      setError(err.message || 'Could not save changes.');
    } finally {
      setIsSaving(false);
    }
  };

  const handleUndoLast = async () => {
    if (!detail) return;
    setError('');
    try {
      const restored = await api.undoTransactionChange(detail.id);
      setDetail(restored);
      setCatId(restored.category_id ? String(restored.category_id) : '');
      setNotes(restored.notes || '');
      setAttribute(restored.spending_attribute || 'regular');
      setExcludeAnalysis(Boolean(restored.exclude_from_analysis));
      setExcludeForecasts(Boolean(restored.exclude_from_forecasts));
      setToast('Undid last change.');
      if (onUpdated) onUpdated();
    } catch (err) {
      setError(err.message || 'Could not undo last change.');
    }
  };

  const splitTotal = splitRows.reduce((s, r) => s + (parseFloat(r.amount) || 0), 0);
  const txAmt = Number(detail?.amount || 0);
  const splitRemaining = Number((txAmt - splitTotal).toFixed(2));

  const handleSaveSplits = async () => {
    if (!detail) return;
    setSplitError('');
    if (Math.abs(splitRemaining) > 0.005) {
      setSplitError(
        `Allocated total (${formatAed(splitTotal)}) must equal ${formatAed(txAmt)} exactly.`
      );
      return;
    }
    const clean = splitRows
      .filter((r) => r.category_id && parseFloat(r.amount) > 0)
      .map((r) => ({
        category_id: Number(r.category_id),
        amount: parseFloat(r.amount),
        notes: r.notes || null,
      }));
    if (clean.length < 2) {
      setSplitError('Add at least 2 category allocations.');
      return;
    }
    setIsSavingSplits(true);
    try {
      const updated = await api.saveTransactionSplits(detail.id, clean);
      setDetail(updated);
      setShowSplitEditor(false);
      setToast('Transaction split saved.');
      if (onUpdated) onUpdated();
    } catch (err) {
      setSplitError(err.message || 'Could not save split.');
    } finally {
      setIsSavingSplits(false);
    }
  };

  const handleRemoveSplits = async () => {
    if (!detail) return;
    setIsSavingSplits(true);
    try {
      const updated = await api.removeTransactionSplits(detail.id);
      setDetail(updated);
      setShowSplitEditor(false);
      setToast('Removed category split.');
      if (onUpdated) onUpdated();
    } catch (err) {
      setSplitError(err.message || 'Could not remove split.');
    } finally {
      setIsSavingSplits(false);
    }
  };

  const canSplit = detail && detail.transaction_type === 'debit' && detail.financial_type === 'purchase';

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-sm">
      <div
        className="w-full sm:max-w-xl bg-slate-900 border-l border-slate-800 h-full flex flex-col shadow-2xl overflow-hidden"
        role="dialog"
        aria-label="Transaction Details"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-slate-800 bg-slate-950/50">
          <div className="min-w-0">
            <h2 className="text-[19px] font-bold text-white truncate">
              {detail ? detail.display_merchant : 'Transaction Details'}
            </h2>
            {detail && (
              <p className="text-[13px] text-slate-400 mt-0.5">
                {formatReadableDate(detail.date)} · {detail.card_bank} {detail.card_name} (•••• {detail.card_last4})
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close transaction details"
            className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 shrink-0"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {error && (
            <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-[14px] flex items-start gap-2">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}
          {toast && (
            <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-200 text-[13px] flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>{toast}</span>
            </div>
          )}

          {isLoading || !detail ? (
            <div className="py-12 text-center text-[15px] text-slate-400">Loading details...</div>
          ) : (
            <>
              {/* Hero Amount & Financial Type */}
              <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <span className="text-[12px] font-semibold text-slate-400 block">
                    {detail.financial_type_label}
                  </span>
                  <span
                    className={`text-[28px] font-bold tabular-nums block mt-0.5 ${
                      detail.display_sign === '+' ? 'text-emerald-400' : 'text-white'
                    }`}
                  >
                    {hideAmounts ? 'AED •••••' : `${detail.display_sign}${formatAed(detail.amount)}`}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {onOpenMerchantHistory && (
                    <button
                      type="button"
                      onClick={() => onOpenMerchantHistory(detail.merchant_pattern)}
                      className="inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold"
                    >
                      <Store className="w-4 h-4 text-blue-400" />
                      <span>Merchant History</span>
                    </button>
                  )}
                </div>
              </div>

              {/* Original Bank Evidence & Statement Info */}
              <div className="rounded-2xl bg-slate-950/50 border border-slate-800 p-4 space-y-2.5 text-[13px]">
                <div>
                  <span className="text-slate-500 block text-[12px]">Original Bank Description</span>
                  <span className="text-slate-200 font-medium break-words">
                    {detail.original_description}
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-3 pt-1">
                  <div>
                    <span className="text-slate-500 block text-[12px]">Transaction Date</span>
                    <span className="text-slate-200">{formatReadableDate(detail.date)}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block text-[12px]">Statement Period</span>
                    <span className="text-slate-200">
                      {detail.statement_period_start && detail.statement_period_end
                        ? `${formatReadableDate(detail.statement_period_start)} – ${formatReadableDate(detail.statement_period_end)}`
                        : 'Imported transaction'}
                    </span>
                  </div>
                </div>
              </div>

              {/* Why This Category? */}
              <div className="rounded-2xl bg-blue-500/10 border border-blue-500/25 p-4 flex items-start gap-2.5 text-[14px] text-blue-100">
                <Info className="w-4 h-4 text-blue-400 shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold text-white block text-[13px]">Why this category?</span>
                  <p className="text-[13px] text-blue-100/90 mt-0.5">{detail.why_this_category}</p>
                </div>
              </div>

              {/* Verified Instalment Schedule (ONLY when verified schedule info exists) */}
              {detail.instalment_info && (
                <div className="rounded-2xl bg-purple-500/10 border border-purple-500/30 p-4 space-y-2 text-[13px]">
                  <div className="flex items-center gap-2 text-purple-200 font-bold text-[14px]">
                    <CalendarClock className="w-4 h-4 text-purple-300" />
                    <span>{detail.instalment_info.readable_title}</span>
                  </div>
                  <div className="grid grid-cols-2 gap-2.5 text-slate-300">
                    <div>
                      <span className="text-slate-400 block text-[12px]">Monthly Instalment</span>
                      <span className="font-mono font-bold text-white">{formatAed(detail.amount, hideAmounts)}</span>
                    </div>
                    {detail.instalment_info.remaining_instalments !== null && (
                      <div>
                        <span className="text-slate-400 block text-[12px]">Remaining Instalments</span>
                        <span className="font-bold text-white">
                          {detail.instalment_info.remaining_instalments} of {detail.instalment_info.total_instalments}
                        </span>
                      </div>
                    )}
                    {detail.instalment_info.expected_completion_month && (
                      <div>
                        <span className="text-slate-400 block text-[12px]">Expected Completion</span>
                        <span className="font-semibold text-purple-200">
                          {detail.instalment_info.expected_completion_month}
                        </span>
                      </div>
                    )}
                    {detail.instalment_info.remaining_scheduled_amount_aed !== undefined && (
                      <div>
                        <span className="text-slate-400 block text-[12px]">Remaining Scheduled Payments</span>
                        <span className="font-mono font-semibold text-white">
                          {formatAed(detail.instalment_info.remaining_scheduled_amount_aed, hideAmounts)}
                        </span>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Linked Refund or Reversal */}
              {detail.linked_refund_or_reversal && (
                <div className="rounded-2xl bg-emerald-500/10 border border-emerald-500/25 p-3.5 text-[13px] text-emerald-100">
                  <span className="font-bold block">Linked {detail.linked_refund_or_reversal.financial_type_label}</span>
                  <span>
                    {detail.linked_refund_or_reversal.display_merchant} on{' '}
                    {formatReadableDate(detail.linked_refund_or_reversal.date)} ·{' '}
                    <strong>{formatAed(detail.linked_refund_or_reversal.amount_aed, hideAmounts)}</strong>
                  </span>
                </div>
              )}

              {/* Editable Category, Notes, Attributes & Exclusions Form */}
              <form onSubmit={handleSaveDetails} className="space-y-4">
                <div>
                  <label className="block text-[13px] font-semibold text-slate-300 mb-1.5">
                    Spending Category
                  </label>
                  <select
                    value={catId}
                    onChange={(e) => setCatId(e.target.value)}
                    disabled={detail.splits?.length >= 2}
                    className="w-full min-h-[44px] bg-slate-950 border border-slate-700 rounded-xl px-3.5 py-2 text-[14px] text-white disabled:opacity-50"
                  >
                    <option value="">Uncategorised</option>
                    {categories.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  {detail.splits?.length >= 2 && (
                    <p className="text-[12px] text-indigo-300 mt-1">
                      This transaction is split across {detail.splits.length} categories below.
                    </p>
                  )}
                </div>

                {/* Scope selector when user changes category */}
                {catId && Number(catId) !== Number(detail.category_id) && (
                  <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5 space-y-2 text-[13px]">
                    <span className="font-semibold text-slate-200 block">Apply this category change to:</span>
                    {[
                      { id: 'this_only', label: 'This transaction only' },
                      { id: 'matching_past', label: `All matching past "${detail.display_merchant}" transactions` },
                      { id: 'matching_past_and_future', label: `All matching past & future "${detail.display_merchant}" transactions` },
                    ].map((opt) => (
                      <label key={opt.id} className="flex items-center gap-2 text-slate-300 cursor-pointer">
                        <input
                          type="radio"
                          name="applyScope"
                          checked={applyScope === opt.id}
                          onChange={() => setApplyScope(opt.id)}
                          className="accent-blue-500"
                        />
                        <span>{opt.label}</span>
                      </label>
                    ))}
                    {previewInfo && (
                      <p className="text-[12px] text-blue-300 pt-1">
                        Will update <strong>{previewInfo.total_affected_count}</strong>{' '}
                        {previewInfo.total_affected_count === 1 ? 'transaction' : 'transactions'}
                        {previewInfo.protected_manual_count > 0
                          ? ` (${previewInfo.protected_manual_count} manually confirmed untouched)`
                          : ''}
                        .
                      </p>
                    )}
                  </div>
                )}

                {/* Spending Attributes */}
                <div>
                  <span className="block text-[13px] font-semibold text-slate-300 mb-1.5">
                    Spending Attribute
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {ATTRIBUTE_OPTIONS.map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => setAttribute(opt.id)}
                        className={`min-h-[36px] px-3 py-1.5 rounded-xl text-[13px] font-semibold border transition ${
                          attribute === opt.id
                            ? 'bg-blue-600 text-white border-blue-500'
                            : 'bg-slate-950 text-slate-300 border-slate-700 hover:border-slate-600'
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Personal Note */}
                <div>
                  <label className="block text-[13px] font-semibold text-slate-300 mb-1.5">
                    Personal Note
                  </label>
                  <textarea
                    rows={2}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Add a reminder or receipt note..."
                    className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3.5 py-2.5 text-[14px] text-white"
                  />
                </div>

                {/* Safe Analysis & Forecast Exclusions */}
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-3.5 space-y-2.5 text-[13px]">
                  <label className="flex items-start gap-2.5 text-slate-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={excludeAnalysis}
                      onChange={(e) => setExcludeAnalysis(e.target.checked)}
                      className="mt-0.5 accent-amber-500"
                    />
                    <span>
                      <strong>Exclude from spending analysis</strong>
                      <span className="block text-[12px] text-slate-400">
                        Hides this purchase from spending totals without changing your card balance or bank statement record.
                      </span>
                    </span>
                  </label>
                  <label className="flex items-start gap-2.5 text-slate-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={excludeForecasts}
                      onChange={(e) => setExcludeForecasts(e.target.checked)}
                      className="mt-0.5 accent-blue-500"
                    />
                    <span>
                      <strong>Exclude from recurring forecasts</strong>
                      <span className="block text-[12px] text-slate-400">
                        Keeps it in historical spend but excludes it from monthly savings averages.
                      </span>
                    </span>
                  </label>
                </div>

                <button
                  type="submit"
                  disabled={isSaving}
                  className="w-full inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-bold transition disabled:opacity-50"
                >
                  <Save className="w-4 h-4" />
                  <span>{isSaving ? 'Saving...' : 'Save Changes'}</span>
                </button>
              </form>

              {/* Split Transaction Section */}
              {canSplit && (
                <div className="rounded-2xl bg-slate-950/60 border border-slate-800 p-4 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Split className="w-4 h-4 text-indigo-400" />
                      <h3 className="text-[15px] font-bold text-white">Split Across Categories</h3>
                    </div>
                    <button
                      type="button"
                      onClick={() => setShowSplitEditor((v) => !v)}
                      className="text-[13px] font-semibold text-blue-400 hover:text-blue-300"
                    >
                      {showSplitEditor ? 'Close Editor' : detail.splits?.length ? 'Edit Split' : 'Split Transaction'}
                    </button>
                  </div>

                  {detail.splits?.length >= 2 && !showSplitEditor && (
                    <div className="space-y-1.5 text-[13px]">
                      {detail.splits.map((sp) => (
                        <div key={sp.id} className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-900">
                          <span className="text-slate-200 font-medium">{sp.category_name}</span>
                          <span className="font-mono font-bold text-white">
                            {formatAed(sp.amount_aed, hideAmounts)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}

                  {showSplitEditor && (
                    <div className="space-y-3">
                      <p className="text-[12px] text-slate-400">
                        Allocate the full <strong>{formatAed(txAmt, hideAmounts)}</strong> across categories. Your original bank record stays preserved and issuer cashback rules are unaffected.
                      </p>
                      {splitError && (
                        <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-200 text-[12px]">
                          {splitError}
                        </div>
                      )}
                      {splitRows.map((row, idx) => (
                        <div key={idx} className="flex items-center gap-2">
                          <select
                            value={row.category_id}
                            onChange={(e) =>
                              setSplitRows((prev) =>
                                prev.map((r, i) => (i === idx ? { ...r, category_id: e.target.value } : r))
                              )
                            }
                            className="flex-1 min-h-[38px] bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-[13px] text-white"
                          >
                            {categories.map((c) => (
                              <option key={c.id} value={c.id}>
                                {c.name}
                              </option>
                            ))}
                          </select>
                          <input
                            type="number"
                            step="0.01"
                            min="0.01"
                            value={row.amount}
                            onChange={(e) =>
                              setSplitRows((prev) =>
                                prev.map((r, i) => (i === idx ? { ...r, amount: e.target.value } : r))
                              )
                            }
                            className="w-28 min-h-[38px] bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-[13px] font-mono text-white text-right"
                          />
                          {splitRows.length > 2 && (
                            <button
                              type="button"
                              onClick={() => setSplitRows((prev) => prev.filter((_, i) => i !== idx))}
                              className="p-1.5 text-slate-500 hover:text-rose-400"
                              aria-label="Remove split row"
                            >
                              <X className="w-4 h-4" />
                            </button>
                          )}
                        </div>
                      ))}

                      <div className="flex items-center justify-between text-[13px] pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            setSplitRows((prev) => [
                              ...prev,
                              { category_id: String(categories[0]?.id || ''), amount: Math.max(0, splitRemaining).toFixed(2), notes: '' },
                            ])
                          }
                          className="inline-flex items-center gap-1 text-blue-400 hover:text-blue-300 font-semibold"
                        >
                          <Plus className="w-3.5 h-3.5" />
                          <span>Add category</span>
                        </button>
                        <span className={Math.abs(splitRemaining) <= 0.005 ? 'text-emerald-400 font-semibold' : 'text-amber-300 font-semibold'}>
                          {Math.abs(splitRemaining) <= 0.005
                            ? 'Reconciles exactly'
                            : `Remaining: ${formatAed(splitRemaining)}`}
                        </span>
                      </div>

                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={isSavingSplits}
                          onClick={handleSaveSplits}
                          className="flex-1 min-h-[40px] px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-[13px] font-semibold disabled:opacity-50"
                        >
                          {isSavingSplits ? 'Saving...' : 'Save Split'}
                        </button>
                        {detail.splits?.length >= 2 && (
                          <button
                            type="button"
                            disabled={isSavingSplits}
                            onClick={handleRemoveSplits}
                            className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 text-[13px] font-semibold"
                          >
                            Remove Split
                          </button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Audit History & 1-Click Undo */}
              {detail.audit_history?.length > 0 && (
                <div className="rounded-2xl bg-slate-950/50 border border-slate-800 p-4 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-[14px] font-bold text-white">
                      <History className="w-4 h-4 text-slate-400" />
                      <span>Recent Changes ({detail.audit_history.length})</span>
                    </div>
                    <button
                      type="button"
                      onClick={handleUndoLast}
                      className="inline-flex items-center gap-1 text-[13px] font-semibold text-amber-300 hover:text-amber-200"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      <span>Undo Last Change</span>
                    </button>
                  </div>
                  <div className="space-y-1.5 text-[12px] text-slate-400">
                    {detail.audit_history.slice(0, 4).map((h) => (
                      <div key={h.id} className="flex items-center justify-between">
                        <span className="capitalize">{String(h.action || '').replace(/_/g, ' ')}</span>
                        <span>{formatReadableDate(h.created_at)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Protected Permanent Deletion Footer */}
              {onRequestDelete && (
                <div className="pt-3 border-t border-slate-800 flex items-center justify-between">
                  <span className="text-[12px] text-slate-500 flex items-center gap-1.5">
                    <EyeOff className="w-3.5 h-3.5" />
                    Prefer &quot;Exclude from analysis&quot; over deleting bank records.
                  </span>
                  <button
                    type="button"
                    onClick={() => onRequestDelete(detail)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-rose-400 hover:bg-rose-500/10 text-[13px] font-semibold"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Delete</span>
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
