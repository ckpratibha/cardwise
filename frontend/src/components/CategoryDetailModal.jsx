import React, { useState, useEffect } from 'react';
import { X, TrendingUp, Store, CreditCard, Save, ExternalLink } from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
} from 'recharts';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

export default function CategoryDetailModal({
  isOpen,
  onClose,
  categoryId,
  categoryName,
  queryParams,
  hideAmounts = false,
  onBudgetUpdated,
  onInspectTransactions,
}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [budgetInput, setBudgetInput] = useState('');
  const [savingBudget, setSavingBudget] = useState(false);
  const [budgetSavedMsg, setBudgetSavedMsg] = useState('');

  useEffect(() => {
    if (!isOpen) return;
    let cancelled = false;
    setLoading(true);
    setError('');
    setBudgetSavedMsg('');

    api
      .getAnalyticsCategoryDetail({
        ...queryParams,
        category_id: categoryId ?? '',
        category_name: categoryName || '',
      })
      .then((res) => {
        if (cancelled) return;
        setData(res);
        setBudgetInput(res.monthly_budget ? String(res.monthly_budget) : '');
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err.message || 'Could not load category details');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [isOpen, categoryId, categoryName, JSON.stringify(queryParams)]);

  if (!isOpen) return null;

  const handleSaveBudget = async (e) => {
    e.preventDefault();
    if (!data?.category_id) return;
    setSavingBudget(true);
    setBudgetSavedMsg('');
    try {
      const val = Math.max(0, parseFloat(budgetInput || '0') || 0);
      await api.updateCategory(data.category_id, { monthly_budget: val });
      setData((prev) => (prev ? { ...prev, monthly_budget: val } : prev));
      setBudgetSavedMsg('Monthly budget updated.');
      if (onBudgetUpdated) onBudgetUpdated();
    } catch (err) {
      setError(err.message || 'Failed to update monthly budget');
    } finally {
      setSavingBudget(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-2 sm:p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-3xl max-h-[90vh] bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-5 py-4 border-b border-slate-800">
          <div className="min-w-0">
            <h2 className="text-lg sm:text-xl font-bold text-white truncate">
              {data?.category_name || categoryName || 'Category Details'}
            </h2>
            <p className="text-xs sm:text-sm text-slate-400">
              Monthly trend, top merchants, cards used, and individual transactions
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close category details"
            className="min-w-[40px] min-h-[40px] inline-flex items-center justify-center rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {loading ? (
            <div className="space-y-3 animate-pulse">
              <div className="grid grid-cols-3 gap-3">
                <div className="h-20 rounded-xl bg-slate-800" />
                <div className="h-20 rounded-xl bg-slate-800" />
                <div className="h-20 rounded-xl bg-slate-800" />
              </div>
              <div className="h-44 rounded-xl bg-slate-800" />
            </div>
          ) : error ? (
            <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-200">
              {error}
            </div>
          ) : data ? (
            <>
              {/* Summary Strip */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4">
                  <div className="text-xs font-semibold text-slate-400">Net Spend</div>
                  <div className="text-xl font-bold text-white mt-1">
                    {formatAed(data.net_amount, hideAmounts)}
                  </div>
                  <div className="text-xs text-slate-400 mt-1">
                    {data.transaction_count} {data.transaction_count === 1 ? 'transaction' : 'transactions'}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4">
                  <div className="text-xs font-semibold text-slate-400">Gross &amp; Refunds</div>
                  <div className="text-base font-bold text-slate-100 mt-1">
                    {formatAed(data.gross_amount, hideAmounts)}
                  </div>
                  <div className="text-xs text-emerald-400 mt-1">
                    Refunds: {formatAed(data.refund_amount, hideAmounts)}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4">
                  <div className="text-xs font-semibold text-slate-400">Monthly Budget</div>
                  {data.category_id ? (
                    <form onSubmit={handleSaveBudget} className="mt-1.5 flex items-center gap-2">
                      <input
                        type="number"
                        step="10"
                        min="0"
                        placeholder="AED / mo"
                        value={budgetInput}
                        onChange={(e) => setBudgetInput(e.target.value)}
                        className="w-full min-w-0 min-h-[36px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 text-sm text-white focus:outline-none focus:border-blue-500"
                      />
                      <button
                        type="submit"
                        disabled={savingBudget}
                        className="min-h-[36px] px-3 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold inline-flex items-center gap-1 shrink-0 disabled:opacity-50"
                      >
                        <Save className="w-3.5 h-3.5" />
                        <span>Save</span>
                      </button>
                    </form>
                  ) : (
                    <div className="text-xs text-slate-400 mt-2">
                      Assign a category first to configure a budget.
                    </div>
                  )}
                  {budgetSavedMsg && (
                    <div className="text-xs text-emerald-400 mt-1">{budgetSavedMsg}</div>
                  )}
                </div>
              </div>

              {/* Monthly Trend */}
              {data.monthly_trend?.length > 1 && (
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-2">
                  <div className="flex items-center gap-2 text-sm font-bold text-white">
                    <TrendingUp className="w-4 h-4 text-blue-400" />
                    <span>Monthly Trend</span>
                  </div>
                  <div className="h-44 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data.monthly_trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                        <XAxis dataKey="month_label" stroke="#94a3b8" fontSize={12} tickLine={false} />
                        <YAxis
                          stroke="#94a3b8"
                          fontSize={12}
                          tickLine={false}
                          width={64}
                          tickFormatter={(v) => (hideAmounts ? '•••' : `${Math.round(v)}`)}
                        />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#0f172a',
                            borderColor: '#334155',
                            borderRadius: '10px',
                            fontSize: '13px',
                          }}
                          formatter={(val) => [formatAed(val, hideAmounts), data.category_name]}
                        />
                        <Bar dataKey="amount" fill={data.color || '#3b82f6'} radius={[6, 6, 0, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {/* Top Merchants & Card Breakdown */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-2.5">
                  <div className="flex items-center gap-2 text-sm font-bold text-white">
                    <Store className="w-4 h-4 text-purple-400" />
                    <span>Top Merchants</span>
                  </div>
                  {data.top_merchants?.length ? (
                    <div className="space-y-2">
                      {data.top_merchants.slice(0, 6).map((m, idx) => (
                        <div key={`${m.merchant}-${idx}`} className="flex items-center justify-between gap-2 text-sm">
                          <div className="min-w-0">
                            <span className="text-slate-100 font-medium block truncate">{m.merchant}</span>
                            <span className="text-xs text-slate-400">
                              {m.count} {m.count === 1 ? 'transaction' : 'transactions'}
                            </span>
                          </div>
                          <span className="font-semibold text-white shrink-0">
                            {formatAed(m.amount, hideAmounts)}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-400">No merchants recorded.</p>
                  )}
                </div>

                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-2.5">
                  <div className="flex items-center gap-2 text-sm font-bold text-white">
                    <CreditCard className="w-4 h-4 text-blue-400" />
                    <span>Card Breakdown</span>
                  </div>
                  {data.card_breakdown?.length ? (
                    <div className="space-y-2">
                      {data.card_breakdown.map((c) => (
                        <div key={c.card_id} className="flex items-center justify-between gap-2 text-sm">
                          <span className="text-slate-200 truncate">{c.card_label}</span>
                          <span className="font-semibold text-white shrink-0">
                            {formatAed(c.amount, hideAmounts)}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-400">No card activity recorded.</p>
                  )}
                </div>
              </div>

              {/* Transactions list */}
              <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-bold text-white">
                    Transactions ({data.transactions?.length || 0})
                  </span>
                  {onInspectTransactions && (
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        onInspectTransactions({
                          categoryId: data.category_id || '',
                          startDate: queryParams?.start_date || '',
                          endDate: queryParams?.end_date || '',
                          label: data.category_name,
                        });
                      }}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-blue-400 hover:text-blue-300"
                    >
                      <span>Open in Transactions</span>
                      <ExternalLink className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
                <div className="divide-y divide-slate-800/80">
                  {(data.transactions || []).slice(0, 20).map((tx, idx) => (
                    <div key={`${tx.id}-${idx}`} className="py-2.5 flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-white truncate">
                          {tx.merchant}
                          {tx.is_split_part && (
                            <span className="ml-2 text-[11px] px-1.5 py-0.5 rounded bg-blue-500/20 text-blue-300">
                              Split
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-slate-400 truncate">
                          {tx.date} · {tx.card_label}
                        </div>
                      </div>
                      <span
                        className={`text-sm font-semibold shrink-0 ${
                          tx.amount < 0 ? 'text-emerald-400' : 'text-white'
                        }`}
                      >
                        {tx.amount < 0
                          ? `+${formatAed(Math.abs(tx.amount), hideAmounts)}`
                          : `-${formatAed(tx.amount, hideAmounts)}`}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
