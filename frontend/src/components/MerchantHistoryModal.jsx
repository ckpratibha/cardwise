import React, { useEffect, useState } from 'react';
import { X, Store, CreditCard, TrendingUp, Filter } from 'lucide-react';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

function formatReadableDate(iso) {
  if (!iso) return '—';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

export default function MerchantHistoryModal({
  merchantPattern,
  categories = [],
  hideAmounts = false,
  onClose,
  onFilterByMerchant,
  onUpdated,
}) {
  const [data, setData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [newCatId, setNewCatId] = useState('');
  const [saveRule, setSaveRule] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState('');

  useEffect(() => {
    if (!merchantPattern) return;
    setIsLoading(true);
    setSavedMsg('');
    api
      .getMerchantHistory(merchantPattern)
      .then((res) => {
        setData(res);
      })
      .catch(() => setData(null))
      .finally(() => setIsLoading(false));
  }, [merchantPattern]);

  if (!merchantPattern) return null;

  const handleApplyMerchantCategory = async () => {
    if (!newCatId || !data) return;
    setIsSaving(true);
    try {
      await api.applyCategorizationReview({
        transaction_ids: data.transactions.map((t) => t.id),
        category_id: Number(newCatId),
        merchant_pattern: data.merchant_pattern,
        apply_to_future: saveRule,
        bulk_apply_matching: true,
      });
      const fresh = await api.getMerchantHistory(merchantPattern);
      setData(fresh);
      setSavedMsg(saveRule ? 'Updated merchant category & saved rule for future statements.' : 'Updated merchant category.');
      if (onUpdated) onUpdated();
    } catch (err) {
      alert(err.message || 'Could not update merchant category.');
    } finally {
      setIsSaving(false);
    }
  };

  const maxMonthly = Math.max(...(data?.monthly_trend || []).map((m) => m.net_spend_aed), 1);

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4">
      <div className="w-full max-w-2xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl max-h-[90vh] flex flex-col overflow-hidden">
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="p-2 rounded-xl bg-blue-500/15 border border-blue-500/30 text-blue-400 shrink-0">
              <Store className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <h2 className="text-[19px] font-bold text-white truncate">
                {data ? data.display_merchant : merchantPattern}
              </h2>
              <p className="text-[13px] text-slate-400">
                {data ? `Category: ${data.primary_category}` : 'Loading merchant history...'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close merchant history"
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto flex-1 space-y-5">
          {isLoading || !data ? (
            <div className="py-10 text-center text-[15px] text-slate-400">Loading merchant history...</div>
          ) : (
            <>
              {/* Key KPIs */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                  <span className="text-[12px] text-slate-400 block">Total Net Spend</span>
                  <span className="text-[18px] font-bold text-white tabular-nums block mt-0.5">
                    {formatAed(data.total_net_expenditure_aed, hideAmounts)}
                  </span>
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                  <span className="text-[12px] text-slate-400 block">Purchases</span>
                  <span className="text-[18px] font-bold text-white tabular-nums block mt-0.5">
                    {data.purchase_count}
                  </span>
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                  <span className="text-[12px] text-slate-400 block">Avg. Purchase</span>
                  <span className="text-[18px] font-bold text-white tabular-nums block mt-0.5">
                    {formatAed(data.average_purchase_aed, hideAmounts)}
                  </span>
                </div>
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                  <span className="text-[12px] text-slate-400 block">Refunds</span>
                  <span className="text-[18px] font-bold text-emerald-400 tabular-nums block mt-0.5">
                    {formatAed(data.refunds_total_aed, hideAmounts)}
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-slate-400">
                <span>
                  First: <strong className="text-slate-200">{formatReadableDate(data.first_transaction_date)}</strong> ·
                  Latest: <strong className="text-slate-200">{formatReadableDate(data.latest_transaction_date)}</strong>
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {data.cards_used.map((c) => (
                    <span
                      key={c.card_id}
                      className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-200 text-[12px]"
                    >
                      <CreditCard className="w-3 h-3 text-blue-400" />
                      {c.card_bank} •••• {c.card_last4}
                    </span>
                  ))}
                </div>
              </div>

              {/* Monthly Spending Trend */}
              {data.monthly_trend.length > 0 && (
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-2.5">
                  <div className="flex items-center gap-2 text-[14px] font-bold text-white">
                    <TrendingUp className="w-4 h-4 text-blue-400" />
                    <span>Monthly Spending Trend</span>
                  </div>
                  <div className="space-y-2">
                    {data.monthly_trend.map((m) => (
                      <div key={m.month} className="flex items-center gap-3 text-[13px]">
                        <span className="w-20 text-slate-400 shrink-0">{m.label}</span>
                        <div className="flex-1 h-2.5 rounded-full bg-slate-900 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-blue-500"
                            style={{ width: `${Math.max(4, (m.net_spend_aed / maxMonthly) * 100)}%` }}
                          />
                        </div>
                        <span className="w-28 text-right font-mono font-semibold text-white shrink-0">
                          {formatAed(m.net_spend_aed, hideAmounts)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Change Merchant Category & Create Rule */}
              <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-3">
                <span className="text-[14px] font-bold text-white block">Update Category for {data.display_merchant}</span>
                <div className="flex flex-wrap items-center gap-2.5">
                  <select
                    value={newCatId}
                    onChange={(e) => setNewCatId(e.target.value)}
                    className="flex-1 min-w-[180px] min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-[14px] text-white"
                  >
                    <option value="">Choose category...</option>
                    {categories.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={!newCatId || isSaving}
                    onClick={handleApplyMerchantCategory}
                    className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[13px] font-semibold disabled:opacity-45"
                  >
                    {isSaving ? 'Updating...' : 'Apply'}
                  </button>
                </div>
                <label className="flex items-center gap-2 text-[13px] text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={saveRule}
                    onChange={(e) => setSaveRule(e.target.checked)}
                    className="accent-blue-500"
                  />
                  <span>Also remember this rule for future statements</span>
                </label>
                {savedMsg && <p className="text-[13px] text-emerald-400">{savedMsg}</p>}
              </div>

              {/* Recent Transactions List */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-[14px] font-bold text-white">
                    Transactions ({data.transactions.length})
                  </span>
                  {onFilterByMerchant && (
                    <button
                      type="button"
                      onClick={() => {
                        onFilterByMerchant(data.merchant_pattern);
                        onClose();
                      }}
                      className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-blue-400 hover:text-blue-300"
                    >
                      <Filter className="w-3.5 h-3.5" />
                      <span>View all in Transactions</span>
                    </button>
                  )}
                </div>
                <div className="divide-y divide-slate-800 border border-slate-800 rounded-xl overflow-hidden">
                  {data.transactions.slice(0, 12).map((tx) => (
                    <div key={tx.id} className="px-3.5 py-2.5 bg-slate-950/50 flex items-center justify-between gap-2 text-[13px]">
                      <div className="min-w-0">
                        <span className="text-white font-medium block truncate">{formatReadableDate(tx.date)}</span>
                        <span className="text-[12px] text-slate-400">
                          {tx.card_bank} •••• {tx.card_last4} · {tx.category_name}
                        </span>
                      </div>
                      <span className={`font-mono font-bold shrink-0 ${tx.display_sign === '+' ? 'text-emerald-400' : 'text-white'}`}>
                        {hideAmounts ? 'AED •••••' : `${tx.display_sign}${formatAed(tx.amount)}`}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
