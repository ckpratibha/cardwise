import React, { useState, useEffect } from 'react';
import {
  X,
  Sparkles,
  CheckCircle2,
  Tag,
  Check,
  AlertCircle,
} from 'lucide-react';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

/**
 * Categorisation Review Assistant Modal:
 * Displays uncategorised / non-manual "Other" merchants grouped by normalised merchant name,
 * shows suggested UAE categories (e.g. ORIENT INSURANCE PJSC -> Insurance), lets customers
 * Confirm or Change category and apply to future matching transactions in one click
 * without silently overwriting manually categorised transactions.
 */
export default function CategorizationReviewModal({
  isOpen,
  onClose,
  categories = [],
  queryParams = {},
  hideAmounts = false,
  onUpdated,
}) {
  const [reviewData, setReviewData] = useState(null);
  const [selectedCats, setSelectedCats] = useState({});
  const [applyFutureMap, setApplyFutureMap] = useState({});
  const [savingKey, setSavingKey] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  const [successNote, setSuccessNote] = useState('');

  useEffect(() => {
    if (isOpen) {
      loadReview();
    }
  }, [isOpen, JSON.stringify(queryParams)]);

  const loadReview = async () => {
    setIsLoading(true);
    setError('');
    try {
      const data = await api.getCategorizationReview(queryParams);
      setReviewData(data);
      const nextCats = {};
      const nextFuture = {};
      (data.groups || []).forEach((g) => {
        nextCats[g.merchant_pattern] = g.suggested_category_id ? String(g.suggested_category_id) : '';
        nextFuture[g.merchant_pattern] = true;
      });
      setSelectedCats(nextCats);
      setApplyFutureMap(nextFuture);
    } catch (err) {
      setError(err.message || 'Could not load transactions needing categorisation.');
    } finally {
      setIsLoading(false);
    }
  };

  if (!isOpen) return null;

  const selectableCategories = categories.filter(
    (c) => String(c.name || '').toLowerCase() !== 'payment & refund'
  );

  const handleApplyGroup = async (group) => {
    const catId = Number(selectedCats[group.merchant_pattern]);
    if (!catId) {
      setError(`Please select a category for ${group.normalized_merchant}.`);
      return;
    }
    setSavingKey(group.merchant_pattern);
    setError('');
    setSuccessNote('');
    try {
      const res = await api.applyCategorizationReview({
        transaction_ids: group.transaction_ids,
        category_id: catId,
        apply_to_future: Boolean(applyFutureMap[group.merchant_pattern]),
        bulk_apply_matching: true,
        merchant_pattern: group.merchant_pattern,
      });
      setSuccessNote(
        `Categorised ${res.updated_count} ${res.updated_count === 1 ? 'transaction' : 'transactions'} under ${res.category_name}${res.rule_saved ? ' and saved rule for future imports' : ''}.`
      );
      await loadReview();
      if (onUpdated) onUpdated();
    } catch (err) {
      setError(err.message || 'Failed to apply category.');
    } finally {
      setSavingKey(null);
    }
  };

  const groups = reviewData?.groups || [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-4 bg-black/75 backdrop-blur-sm">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-3xl shadow-2xl flex flex-col max-h-[90vh] overflow-hidden">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 p-5 sm:p-6 border-b border-slate-800">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-blue-400 shrink-0" />
              <h2 className="text-lg sm:text-xl font-bold text-white">
                Categorisation Review Assistant
              </h2>
            </div>
            <p className="text-[14px] text-slate-400 mt-1">
              Review uncategorised merchants in bulk. Existing manually categorised transactions are never overwritten.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close categorisation review"
            className="text-slate-400 hover:text-white p-1.5 rounded-lg hover:bg-slate-800 transition shrink-0"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Summary Banner */}
        {reviewData && (
          <div className="px-5 sm:px-6 py-3.5 bg-slate-950/60 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-4 text-[14px]">
              <div>
                <span className="text-slate-400">Needs review: </span>
                <span className="font-bold text-white">
                  {reviewData.transactions_needing_review_count}{' '}
                  {reviewData.transactions_needing_review_count === 1 ? 'transaction' : 'transactions'}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Total value: </span>
                <span className="font-mono font-bold text-amber-300">
                  {formatAed(reviewData.total_value_needing_review_aed, hideAmounts)}
                </span>
              </div>
            </div>
            <span className="text-[13px] text-slate-400">
              {groups.length} {groups.length === 1 ? 'merchant group' : 'merchant groups'}
            </span>
          </div>
        )}

        {/* Body */}
        <div className="p-5 sm:p-6 overflow-y-auto space-y-4 flex-1">
          {error && (
            <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-[14px] flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {successNote && (
            <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-[14px] flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{successNote}</span>
            </div>
          )}

          {isLoading ? (
            <div className="py-12 text-center text-[15px] text-slate-400">
              Analysing uncategorised UAE merchants...
            </div>
          ) : groups.length === 0 ? (
            <div className="py-12 text-center space-y-2">
              <CheckCircle2 className="w-10 h-10 text-emerald-400 mx-auto" />
              <h3 className="text-lg font-bold text-white">All caught up</h3>
              <p className="text-[15px] text-slate-400">
                Every spending transaction in this period has a confirmed category.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {groups.map((g) => {
                const chosenId = selectedCats[g.merchant_pattern] || '';
                const isSaving = savingKey === g.merchant_pattern;
                return (
                  <div
                    key={g.merchant_pattern}
                    className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h4 className="text-[16px] font-bold text-white truncate">
                            {g.normalized_merchant}
                          </h4>
                          {g.suggested_category_name && (
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[12px] font-semibold bg-blue-500/15 text-blue-300 border border-blue-500/30">
                              <Tag className="w-3 h-3" />
                              Suggested: {g.suggested_category_name}
                            </span>
                          )}
                        </div>
                        <p className="text-[13px] text-slate-400 mt-1 truncate" title={g.sample_original_descriptions?.[0]}>
                          Statement text: <span className="text-slate-300">{g.sample_original_descriptions?.[0]}</span>
                        </p>
                      </div>
                      <div className="text-right shrink-0">
                        <div className="text-[16px] font-mono font-bold text-white">
                          {formatAed(g.total_amount_aed, hideAmounts)}
                        </div>
                        <div className="text-[13px] text-slate-400">
                          {g.transaction_count} {g.transaction_count === 1 ? 'charge' : 'charges'}
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-col sm:flex-row sm:items-center gap-3 pt-2 border-t border-slate-800/80">
                      <select
                        value={chosenId}
                        onChange={(e) =>
                          setSelectedCats((prev) => ({
                            ...prev,
                            [g.merchant_pattern]: e.target.value,
                          }))
                        }
                        aria-label={`Choose category for ${g.normalized_merchant}`}
                        className="flex-1 bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-[14px] text-white focus:outline-none focus:border-blue-500 min-h-[42px]"
                      >
                        <option value="">Choose category...</option>
                        {selectableCategories.map((cat) => (
                          <option key={cat.id} value={cat.id}>
                            {cat.name}
                          </option>
                        ))}
                      </select>

                      <label className="inline-flex items-center gap-2 text-[13px] text-slate-300 cursor-pointer shrink-0">
                        <input
                          type="checkbox"
                          checked={Boolean(applyFutureMap[g.merchant_pattern])}
                          onChange={(e) =>
                            setApplyFutureMap((prev) => ({
                              ...prev,
                              [g.merchant_pattern]: e.target.checked,
                            }))
                          }
                          className="rounded border-slate-600 bg-slate-800 text-blue-500 focus:ring-blue-500"
                        />
                        <span>Apply to future imports</span>
                      </label>

                      <button
                        type="button"
                        disabled={isSaving || !chosenId}
                        onClick={() => handleApplyGroup(g)}
                        className="inline-flex items-center justify-center gap-1.5 min-h-[42px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-[14px] font-semibold transition shrink-0"
                      >
                        <Check className="w-4 h-4" />
                        <span>{isSaving ? 'Saving...' : 'Confirm'}</span>
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-5 sm:px-6 py-3.5 bg-slate-950/50 border-t border-slate-800 flex items-center justify-end">
          <button
            type="button"
            onClick={onClose}
            className="min-h-[40px] px-5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-[14px] font-semibold transition"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
