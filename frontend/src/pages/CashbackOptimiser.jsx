import React, { useState, useEffect, useCallback } from 'react';
import {
  Award,
  Crown,
  Calculator,
  CreditCard,
  TrendingUp,
  Gauge,
  Target,
  AlertTriangle,
  Info,
  ExternalLink,
  ShieldCheck,
  Sparkles,
  ArrowRight,
  Sliders,
  BookOpen,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import { api } from '../services/api';
import { formatCurrency } from '../utils/currency';
import AdminRewardRulesPanel from '../components/AdminRewardRulesPanel';

const PURCHASE_CATEGORIES = [
  'Food & Dining',
  'Groceries',
  'Fuel',
  'Shopping & Retail',
  'Travel & Lodging',
  'Bills & Utilities',
  'Subscriptions & Tech',
  'Entertainment & Leisure',
  'Transportation & Gas',
  'School Fees',
  'Health & Medical',
  'Other',
];

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload || !payload.length) return null;
  return (
    <div className="rounded-xl bg-slate-950/95 border border-slate-700 px-3 py-2 text-xs shadow-2xl space-y-1">
      {label && <div className="font-bold text-white border-b border-slate-800 pb-1">{label}</div>}
      {payload.map((entry, idx) => (
        <div key={idx} className="flex items-center justify-between gap-4 text-slate-200">
          <span>{entry.name}</span>
          <span className="font-mono font-bold text-white whitespace-nowrap">
            {formatCurrency(entry.value)}
          </span>
        </div>
      ))}
    </div>
  );
}

export default function CashbackOptimiser({ user = null, onOpenPricing, onCardsUpdated }) {
  const [activeSubTab, setActiveSubTab] = useState('optimiser'); // 'optimiser' | 'catalog' | 'admin'
  const [catalog, setCatalog] = useState([]);
  const [overview, setOverview] = useState(null);
  const [selectedMonth, setSelectedMonth] = useState('');
  const [requiresProUpgrade, setRequiresProUpgrade] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [linkingCardId, setLinkingCardId] = useState(null);

  // "Which card should I use?" state
  const [calcForm, setCalcForm] = useState({
    category_name: 'Food & Dining',
    amount_aed: '400',
    spend_scope: 'domestic',
    merchant_name: '',
    explicit_mcc: '',
    consider_current_month_usage: true,
  });
  const [calcResult, setCalcResult] = useState(null);
  const [isCalculating, setIsCalculating] = useState(false);

  const loadData = useCallback(async () => {
    setIsLoading(true);
    setError('');
    setRequiresProUpgrade(false);
    try {
      const catRes = await api.getCashbackCatalog();
      setCatalog(catRes.products || []);

      try {
        const ovRes = await api.getCashbackOverview(selectedMonth || null);
        setOverview(ovRes);
      } catch (ovErr) {
        if (ovErr.status === 402) {
          setRequiresProUpgrade(true);
          setOverview(null);
        } else {
          throw ovErr;
        }
      }
    } catch (err) {
      setError(err.message || 'Could not load Cashback Optimiser.');
    } finally {
      setIsLoading(false);
    }
  }, [selectedMonth]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleLinkCard = async (cardId, productId) => {
    setLinkingCardId(cardId);
    try {
      await api.linkCardRewardProduct(cardId, productId || null);
      await loadData();
      if (onCardsUpdated) onCardsUpdated();
      setCalcResult(null);
    } catch (err) {
      alert(err.message || 'Could not update card product link');
    } finally {
      setLinkingCardId(null);
    }
  };

  const handleCalculate = async (e) => {
    e.preventDefault();
    setIsCalculating(true);
    try {
      const payload = {
        category_name: calcForm.category_name,
        amount_aed: Number(calcForm.amount_aed || 0),
        spend_scope: calcForm.spend_scope,
        merchant_name: calcForm.merchant_name.trim() || null,
        explicit_mcc: calcForm.explicit_mcc.trim() || null,
        consider_current_month_usage: calcForm.consider_current_month_usage,
        month: selectedMonth || null,
      };
      const res = await api.recommendCardForPurchase(payload);
      setCalcResult(res);
    } catch (err) {
      if (err.status === 402 && onOpenPricing) {
        onOpenPricing();
      } else {
        alert(err.message || 'Could not calculate card recommendation');
      }
    } finally {
      setIsCalculating(false);
    }
  };

  const isAdmin = Boolean(user?.is_admin);

  return (
    <div className="max-w-7xl mx-auto space-y-6 pb-10">
      {/* Page Header + Sub-Tabs */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-2xl font-bold text-white tracking-tight flex items-center gap-2">
              <Award className="w-5 h-5 text-amber-400 shrink-0" />
              <span>Cashback Optimiser</span>
            </h1>
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/35 text-amber-300 text-[10px] font-bold uppercase">
              <Crown className="w-3 h-3" /> Pro Feature
            </span>
          </div>
          <p className="text-xs sm:text-sm text-slate-400">
            Match your exact UAE credit card products against verified issuer rules to maximise
            cashback across minimum spend thresholds, category caps, and monthly limits.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 max-w-full">
          <div className="inline-flex flex-wrap items-center gap-1 max-w-full p-1 rounded-xl bg-slate-900 border border-slate-800">
            <button
              type="button"
              onClick={() => setActiveSubTab('optimiser')}
              className={`min-h-[36px] px-2.5 sm:px-3.5 rounded-lg text-xs font-bold transition whitespace-nowrap ${
                activeSubTab === 'optimiser'
                  ? 'bg-blue-600 text-white shadow'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              Optimiser
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('catalog')}
              className={`min-h-[36px] px-2.5 sm:px-3.5 rounded-lg text-xs font-bold transition inline-flex items-center gap-1.5 whitespace-nowrap ${
                activeSubTab === 'catalog'
                  ? 'bg-blue-600 text-white shadow'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              <BookOpen className="w-3.5 h-3.5 shrink-0" />
              <span>Verified UAE Cards ({catalog.length})</span>
            </button>
            {isAdmin && (
              <button
                type="button"
                onClick={() => setActiveSubTab('admin')}
                className={`min-h-[36px] px-2.5 sm:px-3.5 rounded-lg text-xs font-bold transition inline-flex items-center gap-1.5 whitespace-nowrap ${
                  activeSubTab === 'admin'
                    ? 'bg-emerald-600 text-white shadow'
                    : 'text-emerald-300/80 hover:text-emerald-200'
                }`}
              >
                <Sliders className="w-3.5 h-3.5 shrink-0" />
                <span>Admin Rules</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Admin Sub-Tab */}
      {activeSubTab === 'admin' && isAdmin ? (
        <AdminRewardRulesPanel onRulesChanged={loadData} />
      ) : activeSubTab === 'catalog' ? (
        /* Verified UAE Card Catalog Tab */
        <div className="space-y-4">
          <div className="p-4 rounded-2xl bg-slate-900 border border-slate-800 text-xs text-slate-300 flex items-start gap-2.5">
            <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
            <span>
              Only <strong className="text-white">verified UAE credit card reward products</strong>{' '}
              with published official bank source URLs and verification dates are active here.
              Commercial referral relationships never affect CardWise recommendation rankings.
            </span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {catalog.map((p) => (
              <div
                key={p.id}
                className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-3.5 text-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <span className="text-[10px] font-bold uppercase tracking-wider text-blue-400">
                      {p.bank} • {p.reward_type}
                    </span>
                    <h3 className="text-base font-bold text-white mt-0.5">{p.product_name}</h3>
                  </div>
                  <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[10px] font-bold whitespace-nowrap">
                    Verified {p.last_verified_date}
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-2 text-[11px]">
                  <div className="p-2.5 rounded-xl bg-slate-950/80 border border-slate-800">
                    <span className="text-slate-500 block">Min Monthly Spend</span>
                    <span className="font-mono font-bold text-white">
                      {p.min_monthly_spend_aed > 0
                        ? formatCurrency(p.min_monthly_spend_aed, { minimumFractionDigits: 0, maximumFractionDigits: 0 })
                        : 'None'}
                    </span>
                  </div>
                  <div className="p-2.5 rounded-xl bg-slate-950/80 border border-slate-800">
                    <span className="text-slate-500 block">Total Monthly Cap</span>
                    <span className="font-mono font-bold text-white">
                      {p.monthly_cashback_cap_aed
                        ? formatCurrency(p.monthly_cashback_cap_aed, { minimumFractionDigits: 0, maximumFractionDigits: 0 })
                        : 'Credit limit'}
                    </span>
                  </div>
                  <div className="p-2.5 rounded-xl bg-slate-950/80 border border-slate-800">
                    <span className="text-slate-500 block">Annual Fee</span>
                    <span className="font-mono font-bold text-white">
                      {formatCurrency(p.annual_fee_aed)}
                    </span>
                  </div>
                </div>

                <div className="space-y-1.5">
                  <span className="text-[10px] uppercase font-bold text-slate-400">
                    Category Rates &amp; Monthly Caps
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {(p.category_rules || []).map((r) => (
                      <span
                        key={r.id}
                        className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-200"
                      >
                        <strong className="text-emerald-300 font-mono">{r.rate_pct}%</strong>{' '}
                        {r.category_name}
                        {r.monthly_cap_aed ? ` (cap AED ${r.monthly_cap_aed})` : ''}
                      </span>
                    ))}
                    <span className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-400">
                      Base: {p.base_domestic_rate_pct}% domestic / {p.base_international_rate_pct}%
                      intl
                    </span>
                  </div>
                </div>

                {p.domestic_conditions && (
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    <strong className="text-slate-300">Domestic:</strong> {p.domestic_conditions}
                  </p>
                )}
                {p.international_conditions && (
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    <strong className="text-slate-300">International:</strong>{' '}
                    {p.international_conditions}
                  </p>
                )}

                <div className="flex items-center justify-between pt-2 border-t border-slate-800/80 text-[11px]">
                  <span className="text-slate-500 truncate max-w-[65%]">
                    {p.annual_fee_waiver_note || ''}
                  </span>
                  {p.official_source_url && (
                    <a
                      href={p.official_source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-blue-400 hover:text-blue-300 font-semibold whitespace-nowrap"
                    >
                      <span>Official Terms</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : isLoading ? (
        <div className="py-16 flex flex-col items-center justify-center gap-3 text-slate-400">
          <div className="w-8 h-8 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-xs">Simulating cashback caps, minimum spend &amp; rewards...</p>
        </div>
      ) : requiresProUpgrade ? (
        /* Clean CardWise Pro Entitlement Gate (when BILLING_ENFORCE_LIMITS=true for Free users) */
        <div className="p-8 rounded-3xl bg-gradient-to-br from-slate-900 via-blue-950/35 to-slate-900 border border-blue-500/40 text-center space-y-5 max-w-2xl mx-auto">
          <div className="w-12 h-12 rounded-2xl bg-amber-500/15 border border-amber-500/35 text-amber-300 flex items-center justify-center mx-auto">
            <Crown className="w-6 h-6" />
          </div>
          <div className="space-y-2">
            <h2 className="text-xl font-extrabold text-white">
              Unlock Cashback Optimiser with CardWise Pro
            </h2>
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              Match your exact UAE credit cards against {catalog.length} verified UAE bank reward
              products, track monthly cashback caps and minimum spend thresholds, and find estimated
              missed cashback across your statements.
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              onClick={onOpenPricing}
              className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold shadow-xl shadow-blue-600/30 transition"
            >
              <span>Upgrade to Pro — AED 15/mo or AED 100/yr</span>
              <ArrowRight className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('catalog')}
              className="px-5 py-3 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm font-semibold transition"
            >
              Browse Verified UAE Catalog
            </button>
          </div>
        </div>
      ) : error ? (
        <div className="p-6 rounded-2xl bg-rose-950/30 border border-rose-500/35 text-rose-200 text-xs space-y-2">
          <div className="font-bold">Could not load Cashback Optimiser</div>
          <p>{error}</p>
        </div>
      ) : (
        overview && (
          <>
            {/* Step 1: Select Exact UAE Credit Card Products You Own */}
            <section className="p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h2 className="text-base font-bold text-white flex items-center gap-2">
                    <CreditCard className="w-4 h-4 text-blue-400" />
                    <span>Select the Exact UAE Credit Card Products You Own</span>
                  </h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Link each of your cards to its verified issuer rule set. Recommendations always
                    prioritise cards you already own.
                  </p>
                </div>
                {(overview.available_months || []).length > 0 && (
                  <select
                    value={selectedMonth}
                    onChange={(e) => setSelectedMonth(e.target.value)}
                    aria-label="Select cashback reporting month"
                    className="min-h-[38px] bg-slate-950 border border-slate-700 rounded-xl px-3 py-1.5 text-xs font-semibold text-slate-200 focus:outline-none focus:border-blue-500"
                  >
                    <option value="">Latest Active Month ({overview.reporting_label || 'Auto'})</option>
                    {overview.available_months.map((m) => (
                      <option key={m.month} value={m.month}>
                        {m.label} {m.is_complete ? '' : '(Incomplete)'}
                      </option>
                    ))}
                  </select>
                )}
              </div>

              {(overview.user_cards || []).length === 0 ? (
                <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 text-xs text-slate-400">
                  Add your credit cards under <strong>My Cards</strong> first, then select each
                  card&apos;s exact UAE product here.
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {overview.user_cards.map((uc) => (
                    <div
                      key={uc.card_id}
                      className={`p-3.5 rounded-xl border space-y-2 text-xs ${
                        uc.is_linked
                          ? 'bg-slate-950/85 border-blue-500/35'
                          : 'bg-slate-950/60 border-slate-800'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-white truncate">
                          {uc.bank} — {uc.name}
                        </span>
                        <span className="font-mono text-[10px] text-slate-400 shrink-0">
                          *{uc.last4}
                        </span>
                      </div>
                      <select
                        value={uc.reward_product_id || ''}
                        disabled={linkingCardId === uc.card_id}
                        onChange={(e) => handleLinkCard(uc.card_id, e.target.value)}
                        aria-label={`Select verified UAE product for ${uc.name}`}
                        className="w-full min-h-[38px] px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-blue-500"
                      >
                        <option value="">— Select verified UAE card product —</option>
                        {catalog.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.bank} — {p.product_name}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* 1. "Which Card Should I Use?" Interactive Calculator */}
            <section className="p-5 sm:p-6 rounded-2xl bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950/30 border border-blue-500/35 space-y-5">
              <div>
                <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
                  <Calculator className="w-4 h-4 text-blue-400" />
                  <span>1. Which Card Should I Use?</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Accounts for live remaining category caps, total monthly caps, and minimum spend
                  unlock interactions across your owned cards.
                </p>
              </div>

              <form
                onSubmit={handleCalculate}
                className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 text-xs items-end"
              >
                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Category
                  </label>
                  <select
                    value={calcForm.category_name}
                    onChange={(e) => setCalcForm((f) => ({ ...f, category_name: e.target.value }))}
                    className="w-full min-h-[40px] px-3 rounded-xl bg-slate-950 border border-slate-700 text-white"
                  >
                    {PURCHASE_CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Amount (AED)
                  </label>
                  <input
                    type="number"
                    min="1"
                    step="0.01"
                    required
                    value={calcForm.amount_aed}
                    onChange={(e) => setCalcForm((f) => ({ ...f, amount_aed: e.target.value }))}
                    className="w-full min-h-[40px] px-3 rounded-xl bg-slate-950 border border-slate-700 text-white font-mono"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Spend Scope
                  </label>
                  <select
                    value={calcForm.spend_scope}
                    onChange={(e) => setCalcForm((f) => ({ ...f, spend_scope: e.target.value }))}
                    className="w-full min-h-[40px] px-3 rounded-xl bg-slate-950 border border-slate-700 text-white"
                  >
                    <option value="domestic">Domestic (AED / UAE)</option>
                    <option value="international">International (Non-AED)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Merchant (Optional)
                  </label>
                  <input
                    type="text"
                    value={calcForm.merchant_name}
                    onChange={(e) => setCalcForm((f) => ({ ...f, merchant_name: e.target.value }))}
                    placeholder="e.g. Carrefour, Salik"
                    className="w-full min-h-[40px] px-3 rounded-xl bg-slate-950 border border-slate-700 text-white"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    MCC Code (Optional)
                  </label>
                  <input
                    type="text"
                    maxLength={4}
                    pattern="\d{4}"
                    value={calcForm.explicit_mcc}
                    onChange={(e) => setCalcForm((f) => ({ ...f, explicit_mcc: e.target.value }))}
                    placeholder="e.g. 5812"
                    className="w-full min-h-[40px] px-3 rounded-xl bg-slate-950 border border-slate-700 text-white font-mono"
                  />
                </div>

                <button
                  type="submit"
                  disabled={isCalculating || overview.linked_cards_count === 0}
                  className="min-h-[40px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white font-bold shadow-lg shadow-blue-600/25 transition whitespace-nowrap"
                >
                  {isCalculating ? 'Calculating...' : 'Find Best Card'}
                </button>
              </form>

              <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={calcForm.consider_current_month_usage}
                  onChange={(e) =>
                    setCalcForm((f) => ({ ...f, consider_current_month_usage: e.target.checked }))
                  }
                />
                <span>
                  Include my {overview.reporting_label || 'current month'} spend, remaining caps &amp;
                  minimum spend progress
                </span>
              </label>

              {calcResult && (
                <div className="space-y-3 pt-2 border-t border-slate-800">
                  {calcResult.recommended_card ? (
                    <div className="p-4 rounded-2xl bg-emerald-950/25 border border-emerald-500/40 space-y-2.5 text-xs">
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                        <div>
                          <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-400">
                            Best Owned Card for This Purchase
                          </span>
                          <h3 className="text-base font-extrabold text-white mt-0.5">
                            {calcResult.recommended_card.card_label}
                          </h3>
                          <p className="text-[11px] text-slate-300">
                            {calcResult.recommended_card.product_name}
                          </p>
                        </div>
                        <div className="sm:text-right">
                          <span className="text-xl font-mono font-black text-emerald-300 whitespace-nowrap block">
                            +{formatCurrency(calcResult.recommended_card.marginal_cashback_aed)}
                          </span>
                          <span className="text-[11px] font-mono text-emerald-200/80">
                            {calcResult.recommended_card.effective_rate_pct}% effective return
                          </span>
                        </div>
                      </div>

                      <div className="p-2.5 rounded-xl bg-slate-950/80 border border-slate-800 font-mono text-[11px] text-slate-200">
                        {calcResult.recommended_card.calculation}
                      </div>

                      {(calcResult.recommended_card.interaction_notes || []).length > 0 && (
                        <ul className="list-disc list-inside text-[11px] text-amber-200 space-y-0.5">
                          {calcResult.recommended_card.interaction_notes.map((n, idx) => (
                            <li key={idx}>{n}</li>
                          ))}
                        </ul>
                      )}

                      {calcResult.recommended_card.mcc_uncertain && (
                        <div className="flex items-start gap-2 text-[11px] text-amber-300/90 bg-amber-950/30 border border-amber-500/30 rounded-xl p-2.5">
                          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                          <span>{calcResult.recommended_card.mcc_note}</span>
                        </div>
                      )}
                    </div>
                  ) : (
                    <p className="text-xs text-amber-300">
                      Link at least one of your cards above to calculate recommendations.
                    </p>
                  )}

                  {(calcResult.owned_card_rankings || []).length > 1 && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                      {calcResult.owned_card_rankings.slice(1).map((alt, idx) => (
                        <div
                          key={alt.card_id}
                          className="p-3 rounded-xl bg-slate-950/75 border border-slate-800 flex items-center justify-between gap-2 text-xs"
                        >
                          <div className="min-w-0">
                            <span className="text-[10px] text-slate-500 font-bold">
                              Option #{idx + 2} (Owned)
                            </span>
                            <div className="font-bold text-slate-200 truncate">{alt.card_label}</div>
                            <div className="text-[10px] text-slate-400 truncate">
                              {alt.calculation}
                            </div>
                          </div>
                          <span className="font-mono font-bold text-slate-200 whitespace-nowrap shrink-0">
                            +{formatCurrency(alt.marginal_cashback_aed)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* 2 & 3. Estimated Missed Cashback & Monthly Cashback Opportunity */}
            <section className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-1.5">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Actual Est. Cashback ({overview.reporting_label || 'Month'})
                  </span>
                  <div className="text-2xl font-mono font-black text-white tabular-nums whitespace-nowrap">
                    {formatCurrency(overview.monthly_opportunity?.actual_estimated_cashback_aed || 0)}
                  </div>
                  <span className="text-[11px] text-slate-400 block">
                    Across {overview.linked_cards_count} linked owned card(s)
                  </span>
                </div>

                <div className="p-5 rounded-2xl bg-blue-950/25 border border-blue-500/30 space-y-1.5">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-blue-300">
                    Optimal Owned-Card Cashback
                  </span>
                  <div className="text-2xl font-mono font-black text-blue-100 tabular-nums whitespace-nowrap">
                    {formatCurrency(overview.monthly_opportunity?.optimal_owned_cashback_aed || 0)}
                  </div>
                  <span className="text-[11px] text-blue-200/75 block">
                    Best routing strictly within your wallet
                  </span>
                </div>

                <div className="p-5 rounded-2xl bg-amber-950/25 border border-amber-500/35 space-y-1.5">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-amber-300">
                    Estimated Missed Cashback
                  </span>
                  <div className="text-2xl font-mono font-black text-amber-200 tabular-nums whitespace-nowrap">
                    {formatCurrency(overview.monthly_opportunity?.estimated_missed_cashback_aed || 0)}
                  </div>
                  <span className="text-[11px] text-amber-200/75 block">
                    {formatCurrency(
                      overview.monthly_opportunity?.annualized_missed_opportunity_aed || 0
                    )}
                    /yr annualised pace
                  </span>
                </div>

                <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-1.5">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Transactions Evaluated
                  </span>
                  <div className="text-2xl font-mono font-black text-white tabular-nums">
                    {overview.monthly_opportunity?.eligible_transactions_count || 0}
                  </div>
                  <span className="text-[11px] text-slate-400 block">
                    Purchases only (excludes repayments &amp; EMIs)
                  </span>
                </div>
              </div>

              {/* Itemized Missed Cashback Switches */}
              {(overview.monthly_opportunity?.missed_switches || []).length > 0 && (
                <div className="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-3">
                  <h2 className="text-base font-bold text-white flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-amber-400" />
                    <span>2 &amp; 3. Monthly Cashback Opportunity — Card Routing Switches</span>
                  </h2>
                  <p className="text-xs text-slate-400">{overview.monthly_opportunity.note}</p>
                  <div className="divide-y divide-slate-800/80 rounded-xl bg-slate-950/75 border border-slate-800">
                    {overview.monthly_opportunity.missed_switches.map((sw) => (
                      <div key={sw.tx_id} className="p-3.5 space-y-1.5 text-xs">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                          <div className="min-w-0">
                            <span className="font-bold text-white">{sw.description}</span>
                            <span className="ml-2 text-[11px] text-slate-400 font-mono">
                              {sw.date} • {formatCurrency(sw.amount_aed)} • {sw.category_name}
                            </span>
                          </div>
                          <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-200 font-mono font-bold whitespace-nowrap self-start sm:self-auto">
                            Missed +{formatCurrency(sw.missed_cashback_aed)}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-300 flex flex-wrap gap-x-4 gap-y-1">
                          <span>
                            Used <strong className="text-slate-200">{sw.actual_card_label}</strong>:{' '}
                            <span className="font-mono text-slate-400">{sw.actual_calculation}</span>
                          </span>
                          <span>
                            Optimal{' '}
                            <strong className="text-emerald-300">{sw.recommended_card_label}</strong>
                            :{' '}
                            <span className="font-mono text-emerald-200/90">
                              {sw.optimal_calculation}
                            </span>
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>

            {/* 6 & 7. Cashback Cap Tracking + Minimum Spending Progress */}
            {overview.linked_cards_count > 0 && (
              <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                {/* 7. Minimum Spending Progress */}
                <div className="lg:col-span-6 p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
                  <div>
                    <h2 className="text-base font-bold text-white flex items-center gap-2">
                      <Target className="w-4 h-4 text-blue-400" />
                      <span>7. Minimum Spending Progress</span>
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Track monthly retail thresholds required to unlock boosted cashback tiers
                    </p>
                  </div>

                  <div className="space-y-3">
                    {(overview.min_spend_progress || []).map((ms) => (
                      <div
                        key={ms.card_id}
                        className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2.5 text-xs"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="font-bold text-white">{ms.card_label}</div>
                            <div className="text-[11px] text-slate-400">{ms.product_name}</div>
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold border whitespace-nowrap ${
                              ms.is_met
                                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35'
                                : 'bg-amber-500/15 text-amber-300 border-amber-500/35'
                            }`}
                          >
                            {ms.min_monthly_spend_aed <= 0
                              ? 'No Min Spend'
                              : ms.is_met
                              ? 'Threshold Met'
                              : `${formatCurrency(ms.remaining_to_unlock_aed)} to unlock`}
                          </span>
                        </div>

                        {ms.min_monthly_spend_aed > 0 && (
                          <div className="space-y-1">
                            <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                              <div
                                className={`h-full rounded-full ${
                                  ms.is_met ? 'bg-emerald-400' : 'bg-amber-400'
                                }`}
                                style={{ width: `${Math.min(100, ms.progress_pct)}%` }}
                              />
                            </div>
                            <div className="flex justify-between text-[11px] font-mono text-slate-400">
                              <span>Qualified: {formatCurrency(ms.qualified_spend_aed)}</span>
                              <span>Required: {formatCurrency(ms.min_monthly_spend_aed)}</span>
                            </div>
                          </div>
                        )}

                        {!ms.is_met && ms.locked_cashback_at_risk_aed > 0 && (
                          <div className="p-2.5 rounded-lg bg-amber-950/30 border border-amber-500/30 text-[11px] text-amber-200">
                            Currently earning fallback {ms.below_min_spend_rate_pct}% (
                            {formatCurrency(ms.current_estimated_cashback_aed)}). Crossing min spend
                            unlocks an extra{' '}
                            <strong className="font-mono">
                              {formatCurrency(ms.locked_cashback_at_risk_aed)}
                            </strong>{' '}
                            this cycle.
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>

                {/* 6. Cashback Cap Tracking */}
                <div className="lg:col-span-6 p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
                  <div>
                    <h2 className="text-base font-bold text-white flex items-center gap-2">
                      <Gauge className="w-4 h-4 text-purple-400" />
                      <span>6. Cashback Cap Tracking</span>
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Monitor monthly total caps and per-category caps so you switch cards before
                      hitting AED 0 marginal earn
                    </p>
                  </div>

                  <div className="space-y-3">
                    {(overview.cap_tracking || []).map((ct) => (
                      <div
                        key={ct.card_id}
                        className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-3 text-xs"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="font-bold text-white">{ct.card_label}</div>
                            <div className="text-[11px] text-slate-400">{ct.product_name}</div>
                          </div>
                          <div className="text-right font-mono">
                            <span className="font-bold text-white whitespace-nowrap block">
                              {formatCurrency(ct.earned_aed)}
                            </span>
                            <span className="text-[10px] text-slate-400 whitespace-nowrap block">
                              {ct.total_cap_aed
                                ? `of ${formatCurrency(ct.total_cap_aed)} cap`
                                : 'No total monthly cap'}
                            </span>
                          </div>
                        </div>

                        {ct.total_cap_aed && (
                          <div className="space-y-1">
                            <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                              <div
                                className={`h-full rounded-full ${
                                  ct.is_total_capped
                                    ? 'bg-rose-500'
                                    : ct.total_cap_pct_used >= 80
                                    ? 'bg-amber-400'
                                    : 'bg-blue-500'
                                }`}
                                style={{ width: `${Math.min(100, ct.total_cap_pct_used || 0)}%` }}
                              />
                            </div>
                            <div className="flex justify-between text-[10px] text-slate-400 font-mono">
                              <span>{ct.total_cap_pct_used}% used</span>
                              <span>
                                {ct.is_total_capped
                                  ? 'Total Cap Reached — switch card!'
                                  : `${formatCurrency(ct.total_cap_remaining_aed)} remaining`}
                              </span>
                            </div>
                          </div>
                        )}

                        {(ct.category_caps || []).length > 0 && (
                          <div className="space-y-2 pt-2 border-t border-slate-800/80">
                            {ct.category_caps.map((cc) => (
                              <div key={cc.rule_id} className="space-y-1">
                                <div className="flex justify-between text-[11px]">
                                  <span className="text-slate-300">
                                    {cc.category_name} ({cc.rate_pct}%)
                                  </span>
                                  <span
                                    className={`font-mono ${
                                      cc.is_capped ? 'text-rose-300 font-bold' : 'text-slate-300'
                                    }`}
                                  >
                                    {formatCurrency(cc.earned_aed)} / {formatCurrency(cc.cap_aed)}
                                  </span>
                                </div>
                                <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                                  <div
                                    className={`h-full rounded-full ${
                                      cc.is_capped ? 'bg-rose-500' : 'bg-purple-400'
                                    }`}
                                    style={{ width: `${Math.min(100, cc.pct_used)}%` }}
                                  />
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </section>
            )}

            {/* 4. Category-Based Card Recommendations (Owned Cards Cheat-Sheet) */}
            {(overview.category_recommendations || []).length > 0 && (
              <section className="p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-4">
                <div>
                  <h2 className="text-base font-bold text-white">
                    4. Category-Based Card Recommendations (Your Owned Cards)
                  </h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Quick domestic cheat-sheet showing your highest-earning owned card per spending
                    category
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {overview.category_recommendations.map((row) => (
                    <div
                      key={row.category_name}
                      className="p-3.5 rounded-xl bg-slate-950/80 border border-slate-800 space-y-1.5 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-white">{row.category_name}</span>
                        <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 font-mono font-bold">
                          {row.best_owned_card.rate_pct}%
                        </span>
                      </div>
                      <div className="text-slate-200 font-semibold truncate">
                        {row.best_owned_card.card_label}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {row.best_owned_card.monthly_cap_aed
                          ? `Cap: AED ${row.best_owned_card.monthly_cap_aed}/mo`
                          : 'No category cap'}
                        {row.best_owned_card.min_monthly_spend_aed > 0
                          ? ` • Min AED ${row.best_owned_card.min_monthly_spend_aed.toLocaleString()}/mo`
                          : ''}
                      </div>
                      {row.runner_up_owned_card && (
                        <div className="text-[10px] text-slate-500 pt-1 border-t border-slate-800/70 truncate">
                          Backup: {row.runner_up_owned_card.card_label} (
                          {row.runner_up_owned_card.rate_pct}%)
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            )}

            {/* 5. Annual Estimated Reward Comparison (Owned Cards First, Commercial Separation Guaranteed) */}
            <section className="p-5 sm:p-6 rounded-2xl bg-slate-900 border border-slate-800 space-y-5">
              <div>
                <h2 className="text-base sm:text-lg font-bold text-white flex items-center gap-2">
                  <TrendingUp className="w-4 h-4 text-emerald-400" />
                  <span>5. Annual Estimated Reward Comparison (Net of Annual Fees)</span>
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  {overview.annual_reward_comparison?.ranking_methodology}
                </p>
              </div>

              {(overview.annual_reward_comparison?.owned_cards || []).length > 0 && (
                <div className="space-y-3">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-blue-300">
                    Your Owned Cards (Prioritised)
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {overview.annual_reward_comparison.owned_cards.map((r) => (
                      <div
                        key={r.product_id}
                        className="p-4 rounded-xl bg-blue-950/20 border border-blue-500/35 space-y-2 text-xs"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <span className="px-1.5 py-0.5 rounded bg-blue-500/20 text-blue-300 text-[10px] font-bold uppercase">
                              Owned Card
                            </span>
                            <div className="font-bold text-white text-sm mt-1">
                              {r.bank} — {r.product_name}
                            </div>
                          </div>
                          <div className="text-right font-mono shrink-0">
                            <span
                              className={`text-base font-black whitespace-nowrap block ${
                                r.estimated_annual_net_aed >= 0
                                  ? 'text-emerald-300'
                                  : 'text-rose-300'
                              }`}
                            >
                              {formatCurrency(r.estimated_annual_net_aed)}/yr
                            </span>
                            <span className="text-[10px] text-slate-400">Net of annual fee</span>
                          </div>
                        </div>
                        <div className="text-[11px] font-mono text-slate-300 bg-slate-950/70 p-2 rounded-lg border border-slate-800">
                          {r.calculation}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Catalog Benchmark (strictly separate from owned cards) */}
              {(overview.annual_reward_comparison?.catalog_benchmark || []).length > 0 && (
                <div className="space-y-3 pt-2 border-t border-slate-800">
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                      Other Verified UAE Catalog Cards (Benchmark — Ranked Strictly by Net AED
                      Value)
                    </h3>
                  </div>

                  <div className="h-52 w-full min-w-0">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart
                        data={[
                          ...(overview.annual_reward_comparison.owned_cards || []),
                          ...(overview.annual_reward_comparison.catalog_benchmark || []),
                        ].map((r) => ({
                          name: `${r.bank} ${r.product_name.split(' ').slice(0, 2).join(' ')}`,
                          'Net Annual Value': r.estimated_annual_net_aed,
                        }))}
                        margin={{ top: 8, right: 8, left: -8, bottom: 0 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                        <XAxis
                          dataKey="name"
                          tick={{ fill: '#94a3b8', fontSize: 10 }}
                          axisLine={false}
                          tickLine={false}
                        />
                        <YAxis
                          tick={{ fill: '#94a3b8', fontSize: 10 }}
                          axisLine={false}
                          tickLine={false}
                        />
                        <Tooltip content={<ChartTooltip />} />
                        <Bar
                          dataKey="Net Annual Value"
                          fill="#10b981"
                          radius={[6, 6, 0, 0]}
                          maxBarSize={36}
                          isAnimationActive={false}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>

                  <div className="divide-y divide-slate-800/80 rounded-xl bg-slate-950/70 border border-slate-800">
                    {overview.annual_reward_comparison.catalog_benchmark.map((r) => (
                      <div
                        key={r.product_id}
                        className="p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <div className="font-bold text-slate-200">
                            {r.bank} — {r.product_name}
                          </div>
                          <div className="text-[11px] font-mono text-slate-400">
                            {r.calculation}
                          </div>
                          {r.official_source_url && (
                            <a
                              href={r.official_source_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 text-[10px] text-blue-400 hover:text-blue-300 underline"
                            >
                              <span>Official issuer terms (verified {r.last_verified_date})</span>
                              <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                        </div>
                        <div className="sm:text-right font-mono shrink-0">
                          <span
                            className={`font-bold whitespace-nowrap block ${
                              r.estimated_annual_net_aed >= 0
                                ? 'text-emerald-300'
                                : 'text-rose-300'
                            }`}
                          >
                            {formatCurrency(r.estimated_annual_net_aed)}/yr net
                          </span>
                          <span className="text-[10px] text-slate-500">
                            Fee: {formatCurrency(r.annual_fee_aed)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>

            {/* MCC Uncertainty & Official Issuer Disclaimer */}
            <section className="p-4 sm:p-5 rounded-2xl bg-slate-900/80 border border-slate-800 space-y-2.5 text-[11px] text-slate-400 leading-relaxed">
              <div className="flex items-start gap-2 text-amber-200/90">
                <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <span>
                  <strong className="text-amber-200">MCC Classification Uncertainty:</strong>{' '}
                  {overview.mcc_uncertainty_notice}
                </span>
              </div>
              <div className="flex items-start gap-2">
                <Info className="w-4 h-4 text-blue-400 shrink-0 mt-0.5" />
                <span>
                  <strong className="text-slate-200">Disclaimer:</strong> {overview.disclaimer}
                </span>
              </div>
            </section>
          </>
        )
      )}
    </div>
  );
}
