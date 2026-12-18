import React, { useState, useEffect } from 'react';
import { X, Sparkles, CheckCircle2, AlertCircle } from 'lucide-react';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

const MODES = [
  { id: 'maintain', label: 'Maintain Current' },
  { id: 'reduce_5', label: 'Reduce 5%' },
  { id: 'reduce_10', label: 'Reduce 10%' },
  { id: 'reduce_20', label: 'Reduce 20%' },
  { id: 'custom_target', label: 'Custom Savings Target' },
];

export default function SuggestBudgetModal({
  isOpen,
  onClose,
  monthKey,
  hideAmounts = false,
  onApplied,
}) {
  const [mode, setMode] = useState('reduce_10');
  const [customTarget, setCustomTarget] = useState('500');
  const [scope, setScope] = useState('this_and_future');
  const [data, setData] = useState(null);
  const [editedValues, setEditedValues] = useState({});
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!isOpen) return;
    let cancelled = false;
    setLoading(true);
    setError('');
    api
      .getSuggestedBudgets({
        mode,
        custom_savings_target_aed: mode === 'custom_target' ? customTarget || 0 : '',
      })
      .then((res) => {
        if (cancelled) return;
        setData(res);
        const init = {};
        (res.recommendations || []).forEach((r) => {
          init[r.category_id] = String(r.suggested_budget_aed);
        });
        setEditedValues(init);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Could not calculate budget suggestions');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen, mode, customTarget]);

  if (!isOpen) return null;

  const handleApply = async () => {
    if (!data?.recommendations?.length) return;
    setApplying(true);
    setError('');
    try {
      const items = data.recommendations.map((r) => ({
        category_id: r.category_id,
        monthly_budget: Math.max(0, parseFloat(editedValues[r.category_id] ?? r.suggested_budget_aed) || 0),
      }));
      await api.applySuggestedBudgets({ month_key: monthKey, scope, items });
      if (onApplied) onApplied();
      onClose();
    } catch (err) {
      setError(err.message || 'Could not apply budget suggestions');
    } finally {
      setApplying(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-2 sm:p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-3xl max-h-[92vh] bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5 min-w-0">
            <Sparkles className="w-5 h-5 text-blue-400 shrink-0" />
            <div className="min-w-0">
              <h2 className="text-lg sm:text-xl font-bold text-white truncate">Suggest My Budget</h2>
              <p className="text-xs sm:text-sm text-slate-400">
                Editable starting budgets from your complete past months — nothing changes until you confirm
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close budget suggestions"
            className="min-w-[40px] min-h-[40px] inline-flex items-center justify-center rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* Strategy Selector */}
          <div className="space-y-2.5">
            <div className="text-sm font-semibold text-slate-200">Choose your approach</div>
            <div className="flex flex-wrap gap-2">
              {MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setMode(m.id)}
                  className={`min-h-[38px] px-3.5 py-1.5 rounded-xl text-sm font-semibold transition ${
                    mode === m.id
                      ? 'bg-blue-600 text-white'
                      : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
            {mode === 'custom_target' && (
              <div className="flex items-center gap-2 pt-1">
                <label className="text-sm text-slate-300">Monthly reduction goal (AED):</label>
                <input
                  type="number"
                  min="50"
                  step="50"
                  value={customTarget}
                  onChange={(e) => setCustomTarget(e.target.value)}
                  className="w-32 min-h-[38px] bg-slate-800 border border-slate-700 rounded-xl px-3 text-sm text-white"
                />
              </div>
            )}
          </div>

          {error && (
            <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-200 flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <div className="space-y-2.5 animate-pulse">
              <div className="h-14 rounded-xl bg-slate-800" />
              <div className="h-44 rounded-xl bg-slate-800" />
            </div>
          ) : data && !data.has_sufficient_history ? (
            <div className="p-6 rounded-2xl bg-slate-950/70 border border-slate-800 text-center space-y-2">
              <div className="text-base font-bold text-white">More statement history needed</div>
              <p className="text-sm text-slate-400 max-w-md mx-auto">{data.message}</p>
            </div>
          ) : data ? (
            <>
              <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 flex flex-wrap items-center justify-between gap-3 text-sm">
                <div>
                  <span className="text-slate-400">Months analysed: </span>
                  <strong className="text-white">
                    {data.months_analysed.map((m) => m.label).join(', ')}
                  </strong>
                </div>
                <div className="text-emerald-300 font-semibold">
                  Suggested total: {formatAed(data.total_suggested_aed, hideAmounts)}
                </div>
              </div>

              {/* Editable Review Table */}
              <div className="rounded-xl border border-slate-800 overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="bg-slate-950/80 text-xs uppercase text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="py-3 px-4">Category</th>
                      <th className="py-3 px-4 text-right">Monthly Avg</th>
                      <th className="py-3 px-4 text-right">Suggested Budget</th>
                      <th className="py-3 px-4 text-right">Potential Reduction</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/80">
                    {data.recommendations.map((r) => {
                      const curVal = parseFloat(editedValues[r.category_id] ?? r.suggested_budget_aed) || 0;
                      const red = Math.max(0, r.historical_monthly_avg_aed - curVal);
                      return (
                        <tr key={r.category_id}>
                          <td className="py-3 px-4">
                            <div className="font-semibold text-white">{r.category_name}</div>
                            <div className="text-xs text-slate-400">{r.note}</div>
                          </td>
                          <td className="py-3 px-4 text-right text-slate-300">
                            {formatAed(r.historical_monthly_avg_aed, hideAmounts)}
                          </td>
                          <td className="py-3 px-4 text-right">
                            <input
                              type="number"
                              min="0"
                              step="10"
                              value={editedValues[r.category_id] ?? ''}
                              onChange={(e) =>
                                setEditedValues((prev) => ({ ...prev, [r.category_id]: e.target.value }))
                              }
                              className="w-28 min-h-[36px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 text-sm text-white text-right"
                            />
                          </td>
                          <td className="py-3 px-4 text-right text-emerald-300 font-medium">
                            {red > 0 ? formatAed(red, hideAmounts) : '—'}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* Apply Scope */}
              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <div className="flex flex-wrap items-center gap-3 text-sm text-slate-300">
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="radio"
                      name="suggest-scope"
                      checked={scope === 'this_and_future'}
                      onChange={() => setScope('this_and_future')}
                    />
                    <span>Apply to this and future months</span>
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="radio"
                      name="suggest-scope"
                      checked={scope === 'this_month_only'}
                      onChange={() => setScope('this_month_only')}
                    />
                    <span>This month only</span>
                  </label>
                </div>

                <button
                  type="button"
                  disabled={applying}
                  onClick={handleApply}
                  className="min-h-[42px] px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2 disabled:opacity-50"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  <span>{applying ? 'Applying...' : 'Confirm & Save Budgets'}</span>
                </button>
              </div>

              <p className="text-xs text-slate-400">{data.disclaimer}</p>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
