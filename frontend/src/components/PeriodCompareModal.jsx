import React, { useState, useEffect } from 'react';
import { X, ArrowLeftRight, AlertTriangle, CheckSquare, Square } from 'lucide-react';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

function monthBoundsIso(year, monthIndexZeroBased) {
  const start = new Date(Date.UTC(year, monthIndexZeroBased, 1));
  const end = new Date(Date.UTC(year, monthIndexZeroBased + 1, 0));
  return {
    start: start.toISOString().slice(0, 10),
    end: end.toISOString().slice(0, 10),
  };
}

export default function PeriodCompareModal({
  isOpen,
  onClose,
  selectedCardId,
  spendingAttribute = 'all',
  hideAmounts = false,
  defaultPeriodA,
  defaultPeriodB,
}) {
  const now = new Date();
  const fallbackB = monthBoundsIso(now.getUTCFullYear(), now.getUTCMonth() - 1);
  const fallbackA = monthBoundsIso(now.getUTCFullYear(), now.getUTCMonth() - 2);

  const [periodAStart, setPeriodAStart] = useState(defaultPeriodA?.start || fallbackA.start);
  const [periodAEnd, setPeriodAEnd] = useState(defaultPeriodA?.end || fallbackA.end);
  const [periodBStart, setPeriodBStart] = useState(defaultPeriodB?.start || fallbackB.start);
  const [periodBEnd, setPeriodBEnd] = useState(defaultPeriodB?.end || fallbackB.end);
  const [likeForLike, setLikeForLike] = useState(false);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!isOpen) return;
    if (defaultPeriodA?.start && defaultPeriodA?.end) {
      setPeriodAStart(defaultPeriodA.start);
      setPeriodAEnd(defaultPeriodA.end);
    }
    if (defaultPeriodB?.start && defaultPeriodB?.end) {
      setPeriodBStart(defaultPeriodB.start);
      setPeriodBEnd(defaultPeriodB.end);
    }
  }, [isOpen, defaultPeriodA?.start, defaultPeriodA?.end, defaultPeriodB?.start, defaultPeriodB?.end]);

  useEffect(() => {
    if (!isOpen || !periodAStart || !periodAEnd || !periodBStart || !periodBEnd) return;
    let cancelled = false;
    setLoading(true);
    setError('');
    api
      .compareAnalyticsPeriods({
        period_a_start: periodAStart,
        period_a_end: periodAEnd,
        period_b_start: periodBStart,
        period_b_end: periodBEnd,
        card_id: selectedCardId || '',
        like_for_like: likeForLike ? 'true' : 'false',
        spending_attribute: spendingAttribute,
      })
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Could not compare periods');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen, periodAStart, periodAEnd, periodBStart, periodBEnd, selectedCardId, likeForLike, spendingAttribute]);

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-2 sm:p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-4xl max-h-[92vh] bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5 min-w-0">
            <ArrowLeftRight className="w-5 h-5 text-blue-400 shrink-0" />
            <div className="min-w-0">
              <h2 className="text-lg sm:text-xl font-bold text-white truncate">Compare Two Periods</h2>
              <p className="text-xs sm:text-sm text-slate-400">
                Side-by-side spending, categories, and merchants with fair coverage checks
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close period comparison"
            className="min-w-[40px] min-h-[40px] inline-flex items-center justify-center rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* Period Selectors */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5 space-y-2">
              <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                Period A (Earlier / Baseline)
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="date"
                  value={periodAStart}
                  onChange={(e) => setPeriodAStart(e.target.value)}
                  className="min-h-[38px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 text-sm text-white"
                />
                <input
                  type="date"
                  value={periodAEnd}
                  onChange={(e) => setPeriodAEnd(e.target.value)}
                  className="min-h-[38px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 text-sm text-white"
                />
              </div>
            </div>
            <div className="rounded-xl bg-slate-950/70 border border-blue-500/30 p-3.5 space-y-2">
              <div className="text-xs font-bold uppercase tracking-wider text-blue-300">
                Period B (Current / Comparison)
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="date"
                  value={periodBStart}
                  onChange={(e) => setPeriodBStart(e.target.value)}
                  className="min-h-[38px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 text-sm text-white"
                />
                <input
                  type="date"
                  value={periodBEnd}
                  onChange={(e) => setPeriodBEnd(e.target.value)}
                  className="min-h-[38px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 text-sm text-white"
                />
              </div>
            </div>
          </div>

          {/* Like-for-like toggle */}
          {data?.coverage_differs && (
            <button
              type="button"
              onClick={() => setLikeForLike((v) => !v)}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-sm font-medium text-slate-100"
            >
              {likeForLike ? (
                <CheckSquare className="w-4 h-4 text-blue-400" />
              ) : (
                <Square className="w-4 h-4 text-slate-400" />
              )}
              <span>
                Like-for-like comparison ({data.common_cards_count} cards with data in both periods)
              </span>
            </button>
          )}

          {/* Warnings */}
          {data?.warnings?.length > 0 && (
            <div className="space-y-2">
              {data.warnings.map((w, idx) => (
                <div
                  key={idx}
                  className="flex items-start gap-2.5 p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-sm text-amber-200"
                >
                  <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          {loading ? (
            <div className="space-y-3 animate-pulse">
              <div className="h-40 rounded-xl bg-slate-800" />
              <div className="h-40 rounded-xl bg-slate-800" />
            </div>
          ) : error ? (
            <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-200">
              {error}
            </div>
          ) : data ? (
            <>
              {/* Biggest Contributors */}
              {data.biggest_contributors?.length > 0 && (
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-2">
                  <div className="text-sm font-bold text-white">Biggest Contributors to Changes</div>
                  <div className="space-y-1.5">
                    {data.biggest_contributors.map((c) => (
                      <div key={c.category_name} className="text-sm text-slate-300">
                        •{' '}
                        {hideAmounts
                          ? `${c.category_name} (${c.change_label})`
                          : c.summary}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Metrics Side-by-Side */}
              <div className="rounded-xl bg-slate-950/60 border border-slate-800 overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-800 text-xs uppercase text-slate-400">
                      <th className="py-3 px-4">Metric</th>
                      <th className="py-3 px-4 text-right">Period A</th>
                      <th className="py-3 px-4 text-right">Period B</th>
                      <th className="py-3 px-4 text-right">Difference</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {data.metrics.map((m) => (
                      <tr key={m.key}>
                        <td className="py-3 px-4 font-semibold text-white">{m.label}</td>
                        <td className="py-3 px-4 text-right text-slate-300">
                          {formatAed(m.period_a_aed, hideAmounts)}
                        </td>
                        <td className="py-3 px-4 text-right font-semibold text-white">
                          {formatAed(m.period_b_aed, hideAmounts)}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <span className="font-semibold text-slate-100 block">
                            {formatAed(m.aed_diff, hideAmounts, { signed: true })}
                          </span>
                          <span className="text-xs text-blue-300">{m.change_label}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Categories & Merchants side-by-side */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-2.5">
                  <div className="text-sm font-bold text-white">Category Changes</div>
                  <div className="divide-y divide-slate-800/70">
                    {data.categories.slice(0, 8).map((c) => (
                      <div key={c.category_name} className="py-2 flex items-center justify-between gap-2 text-sm">
                        <div className="min-w-0">
                          <div className="font-medium text-white truncate">{c.category_name}</div>
                          <div className="text-xs text-slate-400">
                            {formatAed(c.period_a_aed, hideAmounts)} → {formatAed(c.period_b_aed, hideAmounts)}
                          </div>
                        </div>
                        <div className="text-right shrink-0">
                          <div className="font-semibold text-slate-100">
                            {formatAed(c.aed_diff, hideAmounts, { signed: true })}
                          </div>
                          <div className="text-xs text-blue-300">{c.change_label}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-2.5">
                  <div className="text-sm font-bold text-white">Merchant Changes</div>
                  <div className="divide-y divide-slate-800/70">
                    {data.merchants.slice(0, 8).map((m) => (
                      <div key={m.merchant} className="py-2 flex items-center justify-between gap-2 text-sm">
                        <div className="min-w-0">
                          <div className="font-medium text-white truncate">{m.merchant}</div>
                          <div className="text-xs text-slate-400">
                            {formatAed(m.period_a_aed, hideAmounts)} → {formatAed(m.period_b_aed, hideAmounts)}
                          </div>
                        </div>
                        <div className="text-right shrink-0">
                          <div className="font-semibold text-slate-100">
                            {formatAed(m.aed_diff, hideAmounts, { signed: true })}
                          </div>
                          <div className="text-xs text-blue-300">{m.change_label}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
