import React, { useState, useEffect, useCallback } from 'react';
import {
  ShieldCheck,
  Plus,
  Edit2,
  Trash2,
  ExternalLink,
  AlertCircle,
  X,
  Save,
} from 'lucide-react';
import { api } from '../services/api';
import { formatCurrency } from '../utils/currency';

const EMPTY_FORM = {
  slug: '',
  bank: '',
  product_name: '',
  reward_type: 'cashback',
  base_domestic_rate_pct: '0.5',
  base_international_rate_pct: '0.5',
  below_min_spend_rate_pct: '0',
  min_monthly_spend_aed: '0',
  monthly_cashback_cap_aed: '',
  annual_fee_aed: '0',
  annual_fee_waiver_note: '',
  merchant_exclusions_csv: 'Cash Advance, Balance Transfer',
  domestic_conditions: '',
  international_conditions: '',
  promo_valid_from: '',
  promo_valid_until: '',
  official_source_url: '',
  last_verified_date: '',
  verification_status: 'draft',
  is_active: false,
  is_referral_partner: false,
  referral_url: '',
  referral_disclosure: '',
  notes: '',
  category_rules: [],
};

const CATEGORY_OPTIONS = [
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

export default function AdminRewardRulesPanel({ onRulesChanged }) {
  const [products, setProducts] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const [editingId, setEditingId] = useState(null); // null | 'new' | number
  const [form, setForm] = useState(EMPTY_FORM);
  const [formError, setFormError] = useState('');
  const [isSaving, setIsSaving] = useState(false);

  const loadProducts = useCallback(async () => {
    setIsLoading(true);
    setError('');
    try {
      const res = await api.adminGetRewardProducts();
      setProducts(res.products || []);
    } catch (err) {
      setError(err.message || 'Could not load admin reward catalog.');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProducts();
  }, [loadProducts]);

  const startCreate = () => {
    setEditingId('new');
    setForm({
      ...EMPTY_FORM,
      last_verified_date: new Date().toISOString().slice(0, 10),
    });
    setFormError('');
  };

  const startEdit = (p) => {
    setEditingId(p.id);
    setForm({
      slug: p.slug || '',
      bank: p.bank || '',
      product_name: p.product_name || '',
      reward_type: p.reward_type || 'cashback',
      base_domestic_rate_pct: String(p.base_domestic_rate_pct ?? 0),
      base_international_rate_pct: String(p.base_international_rate_pct ?? 0),
      below_min_spend_rate_pct: String(p.below_min_spend_rate_pct ?? 0),
      min_monthly_spend_aed: String(p.min_monthly_spend_aed ?? 0),
      monthly_cashback_cap_aed:
        p.monthly_cashback_cap_aed !== null && p.monthly_cashback_cap_aed !== undefined
          ? String(p.monthly_cashback_cap_aed)
          : '',
      annual_fee_aed: String(p.annual_fee_aed ?? 0),
      annual_fee_waiver_note: p.annual_fee_waiver_note || '',
      merchant_exclusions_csv: (p.merchant_exclusions || []).join(', '),
      domestic_conditions: p.domestic_conditions || '',
      international_conditions: p.international_conditions || '',
      promo_valid_from: p.promo_valid_from || '',
      promo_valid_until: p.promo_valid_until || '',
      official_source_url: p.official_source_url || '',
      last_verified_date: p.last_verified_date || '',
      verification_status: p.verification_status || 'draft',
      is_active: Boolean(p.is_active),
      is_referral_partner: Boolean(p.commercial_info?.is_referral_partner),
      referral_url: p.commercial_info?.referral_url || '',
      referral_disclosure: p.commercial_info?.referral_disclosure || '',
      notes: p.notes || '',
      category_rules: (p.category_rules || []).map((r) => ({
        category_name: r.category_name,
        rate_pct: String(r.rate_pct ?? 0),
        monthly_cap_aed: r.monthly_cap_aed !== null && r.monthly_cap_aed !== undefined ? String(r.monthly_cap_aed) : '',
        spend_scope: r.spend_scope || 'both',
        mcc_codes_csv: (r.mcc_codes || []).join(', '),
        mcc_notes: r.mcc_notes || '',
        merchant_keywords_csv: (r.merchant_keywords || []).join(', '),
        promo_valid_from: r.promo_valid_from || '',
        promo_valid_until: r.promo_valid_until || '',
      })),
    });
    setFormError('');
  };

  const addCategoryRuleRow = () => {
    setForm((prev) => ({
      ...prev,
      category_rules: [
        ...prev.category_rules,
        {
          category_name: 'Food & Dining',
          rate_pct: '5',
          monthly_cap_aed: '',
          spend_scope: 'both',
          mcc_codes_csv: '',
          mcc_notes: '',
          merchant_keywords_csv: '',
          promo_valid_from: '',
          promo_valid_until: '',
        },
      ],
    }));
  };

  const updateRuleRow = (idx, field, value) => {
    setForm((prev) => {
      const next = [...prev.category_rules];
      next[idx] = { ...next[idx], [field]: value };
      return { ...prev, category_rules: next };
    });
  };

  const removeRuleRow = (idx) => {
    setForm((prev) => ({
      ...prev,
      category_rules: prev.category_rules.filter((_, i) => i !== idx),
    }));
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setFormError('');
    setIsSaving(true);
    try {
      const payload = {
        slug: form.slug.trim().toLowerCase(),
        bank: form.bank.trim(),
        product_name: form.product_name.trim(),
        reward_type: form.reward_type,
        base_domestic_rate_pct: Number(form.base_domestic_rate_pct || 0),
        base_international_rate_pct: Number(form.base_international_rate_pct || 0),
        below_min_spend_rate_pct: Number(form.below_min_spend_rate_pct || 0),
        min_monthly_spend_aed: Number(form.min_monthly_spend_aed || 0),
        monthly_cashback_cap_aed: form.monthly_cashback_cap_aed
          ? Number(form.monthly_cashback_cap_aed)
          : null,
        annual_fee_aed: Number(form.annual_fee_aed || 0),
        annual_fee_waiver_note: form.annual_fee_waiver_note || null,
        merchant_exclusions: form.merchant_exclusions_csv
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        domestic_conditions: form.domestic_conditions || null,
        international_conditions: form.international_conditions || null,
        promo_valid_from: form.promo_valid_from || null,
        promo_valid_until: form.promo_valid_until || null,
        official_source_url: form.official_source_url.trim() || null,
        last_verified_date: form.last_verified_date || null,
        verification_status: form.verification_status,
        is_active: Boolean(form.is_active),
        is_referral_partner: Boolean(form.is_referral_partner),
        referral_url: form.referral_url.trim() || null,
        referral_disclosure: form.referral_disclosure || null,
        notes: form.notes || null,
        category_rules: form.category_rules.map((r) => ({
          category_name: r.category_name,
          rate_pct: Number(r.rate_pct || 0),
          monthly_cap_aed: r.monthly_cap_aed ? Number(r.monthly_cap_aed) : null,
          spend_scope: r.spend_scope || 'both',
          mcc_codes: (r.mcc_codes_csv || '')
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
          mcc_notes: r.mcc_notes || null,
          merchant_keywords: (r.merchant_keywords_csv || '')
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
          promo_valid_from: r.promo_valid_from || null,
          promo_valid_until: r.promo_valid_until || null,
        })),
      };

      if (editingId === 'new') {
        await api.adminCreateRewardProduct(payload);
      } else {
        await api.adminUpdateRewardProduct(editingId, payload);
      }
      setEditingId(null);
      await loadProducts();
      if (onRulesChanged) onRulesChanged();
    } catch (err) {
      setFormError(err.message || 'Failed to save product rule.');
    } finally {
      setIsSaving(false);
    }
  };

  const handleDelete = async (p) => {
    if (!window.confirm(`Delete reward product "${p.bank} — ${p.product_name}"?`)) return;
    try {
      await api.adminDeleteRewardProduct(p.id);
      await loadProducts();
      if (onRulesChanged) onRulesChanged();
    } catch (err) {
      alert(err.message || 'Could not delete product.');
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-5 rounded-2xl bg-slate-900 border border-slate-800">
        <div>
          <h2 className="text-base font-bold text-white flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-400" />
            <span>Admin: UAE Credit Card Reward Rules Database</span>
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Strict verification guard enforced: products can only be activated when{' '}
            <code className="text-blue-300">verification_status = verified</code> with an official{' '}
            <code className="text-blue-300">https://</code> bank URL and verification date.
          </p>
        </div>
        <button
          type="button"
          onClick={startCreate}
          className="inline-flex items-center justify-center gap-1.5 min-h-[40px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold shadow-lg shadow-blue-600/25 transition whitespace-nowrap"
        >
          <Plus className="w-4 h-4" />
          <span>Add UAE Card Rule</span>
        </button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-950/35 border border-rose-500/35 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* Create / Edit Form */}
      {editingId !== null && (
        <form
          onSubmit={handleSave}
          className="p-5 sm:p-6 rounded-2xl bg-slate-900 border border-blue-500/40 space-y-5 text-xs"
        >
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <h3 className="text-sm font-bold text-white">
              {editingId === 'new' ? 'Create UAE Reward Product Rule' : 'Edit UAE Reward Product Rule'}
            </h3>
            <button
              type="button"
              onClick={() => setEditingId(null)}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {formError && (
            <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-500/40 text-rose-200 flex items-start gap-2">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <span>{formError}</span>
            </div>
          )}

          {/* Core Identity */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">Bank *</label>
              <input
                type="text"
                required
                value={form.bank}
                onChange={(e) => setForm((f) => ({ ...f, bank: e.target.value }))}
                placeholder="e.g. ADCB"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Product Name *
              </label>
              <input
                type="text"
                required
                value={form.product_name}
                onChange={(e) => setForm((f) => ({ ...f, product_name: e.target.value }))}
                placeholder="e.g. ADCB 365 Cashback"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Unique Slug * (lowercase-hyphen)
              </label>
              <input
                type="text"
                required
                value={form.slug}
                onChange={(e) => setForm((f) => ({ ...f, slug: e.target.value }))}
                placeholder="e.g. adcb-365-cashback"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Reward Type
              </label>
              <select
                value={form.reward_type}
                onChange={(e) => setForm((f) => ({ ...f, reward_type: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white"
              >
                <option value="cashback">Cashback</option>
                <option value="points">Points</option>
                <option value="miles">Miles</option>
              </select>
            </div>
          </div>

          {/* Rates, Minimum Spend, Caps & Fees */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Base Domestic %
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.base_domestic_rate_pct}
                onChange={(e) => setForm((f) => ({ ...f, base_domestic_rate_pct: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Base Intl %
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.base_international_rate_pct}
                onChange={(e) =>
                  setForm((f) => ({ ...f, base_international_rate_pct: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Below Min Spend %
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.below_min_spend_rate_pct}
                onChange={(e) =>
                  setForm((f) => ({ ...f, below_min_spend_rate_pct: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Min Spend (AED)
              </label>
              <input
                type="number"
                step="1"
                min="0"
                value={form.min_monthly_spend_aed}
                onChange={(e) => setForm((f) => ({ ...f, min_monthly_spend_aed: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Monthly Cap (AED)
              </label>
              <input
                type="number"
                step="1"
                min="1"
                value={form.monthly_cashback_cap_aed}
                onChange={(e) =>
                  setForm((f) => ({ ...f, monthly_cashback_cap_aed: e.target.value }))
                }
                placeholder="Uncapped"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Annual Fee (AED)
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={form.annual_fee_aed}
                onChange={(e) => setForm((f) => ({ ...f, annual_fee_aed: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
              />
            </div>
          </div>

          {/* Verification, Official Source & Promo Validity */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 p-3.5 rounded-xl bg-slate-950/75 border border-slate-800">
            <div className="lg:col-span-2">
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Official Issuer Source URL (https:// required to activate)
              </label>
              <input
                type="url"
                value={form.official_source_url}
                onChange={(e) => setForm((f) => ({ ...f, official_source_url: e.target.value }))}
                placeholder="https://www.bank.ae/credit-cards/..."
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Last Verified Date
              </label>
              <input
                type="date"
                value={form.last_verified_date}
                onChange={(e) => setForm((f) => ({ ...f, last_verified_date: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Verification Status
              </label>
              <select
                value={form.verification_status}
                onChange={(e) => setForm((f) => ({ ...f, verification_status: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-white"
              >
                <option value="draft">Draft (Unverified)</option>
                <option value="verified">Verified</option>
                <option value="archived">Archived</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Promo Valid From (Optional)
              </label>
              <input
                type="date"
                value={form.promo_valid_from}
                onChange={(e) => setForm((f) => ({ ...f, promo_valid_from: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Promo Valid Until (Optional)
              </label>
              <input
                type="date"
                value={form.promo_valid_until}
                onChange={(e) => setForm((f) => ({ ...f, promo_valid_until: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-white font-mono"
              />
            </div>
            <div className="lg:col-span-2 flex items-end">
              <label className="inline-flex items-center gap-2 cursor-pointer py-2">
                <input
                  type="checkbox"
                  checked={form.is_active}
                  onChange={(e) => setForm((f) => ({ ...f, is_active: e.target.checked }))}
                  className="rounded border-slate-600"
                />
                <span className="font-bold text-emerald-300">
                  Activate product rule for users (requires Verified + Source URL + Verified Date)
                </span>
              </label>
            </div>
          </div>

          {/* Conditions & Exclusions */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Merchant Exclusions (comma-separated)
              </label>
              <input
                type="text"
                value={form.merchant_exclusions_csv}
                onChange={(e) =>
                  setForm((f) => ({ ...f, merchant_exclusions_csv: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Annual Fee Waiver Note
              </label>
              <input
                type="text"
                value={form.annual_fee_waiver_note}
                onChange={(e) => setForm((f) => ({ ...f, annual_fee_waiver_note: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                Domestic Conditions
              </label>
              <textarea
                rows={2}
                value={form.domestic_conditions}
                onChange={(e) => setForm((f) => ({ ...f, domestic_conditions: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                International Conditions
              </label>
              <textarea
                rows={2}
                value={form.international_conditions}
                onChange={(e) =>
                  setForm((f) => ({ ...f, international_conditions: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-white"
              />
            </div>
          </div>

          {/* Category Rules List */}
          <div className="space-y-3 pt-2 border-t border-slate-800">
            <div className="flex items-center justify-between">
              <span className="font-bold text-white">Category Cashback Rules &amp; MCC Eligibility</span>
              <button
                type="button"
                onClick={addCategoryRuleRow}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-blue-300 font-semibold"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Add Category Rule</span>
              </button>
            </div>
            {form.category_rules.map((r, idx) => (
              <div
                key={idx}
                className="p-3 rounded-xl bg-slate-950 border border-slate-800 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 items-end"
              >
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">Category</label>
                  <select
                    value={r.category_name}
                    onChange={(e) => updateRuleRow(idx, 'category_name', e.target.value)}
                    className="w-full px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-white"
                  >
                    {CATEGORY_OPTIONS.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">Rate %</label>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={r.rate_pct}
                    onChange={(e) => updateRuleRow(idx, 'rate_pct', e.target.value)}
                    className="w-full px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">Cat Cap (AED)</label>
                  <input
                    type="number"
                    step="1"
                    min="1"
                    value={r.monthly_cap_aed}
                    onChange={(e) => updateRuleRow(idx, 'monthly_cap_aed', e.target.value)}
                    placeholder="None"
                    className="w-full px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">Scope</label>
                  <select
                    value={r.spend_scope}
                    onChange={(e) => updateRuleRow(idx, 'spend_scope', e.target.value)}
                    className="w-full px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-white"
                  >
                    <option value="both">Both</option>
                    <option value="domestic">Domestic Only</option>
                    <option value="international">Intl Only</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[10px] text-slate-400 mb-1">MCC Codes</label>
                  <input
                    type="text"
                    value={r.mcc_codes_csv}
                    onChange={(e) => updateRuleRow(idx, 'mcc_codes_csv', e.target.value)}
                    placeholder="5411, 5812"
                    className="w-full px-2 py-1.5 rounded bg-slate-900 border border-slate-700 text-white font-mono"
                  />
                </div>
                <div className="flex items-center justify-end">
                  <button
                    type="button"
                    onClick={() => removeRuleRow(idx)}
                    className="p-2 rounded-lg bg-rose-950/50 hover:bg-rose-900/60 text-rose-300"
                    title="Remove rule"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-slate-800">
            <button
              type="button"
              onClick={() => setEditingId(null)}
              className="px-4 py-2 rounded-xl bg-slate-800 text-slate-300 hover:text-white font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className="inline-flex items-center gap-1.5 px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-bold shadow-lg shadow-blue-600/25 transition"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{isSaving ? 'Saving...' : 'Save Product Rule'}</span>
            </button>
          </div>
        </form>
      )}

      {/* Existing Products Table/Cards */}
      {isLoading ? (
        <div className="p-8 text-center text-xs text-slate-400">Loading UAE reward rules...</div>
      ) : (
        <div className="space-y-3">
          {products.map((p) => (
            <div
              key={p.id}
              className="p-4 rounded-2xl bg-slate-900 border border-slate-800 flex flex-col md:flex-row md:items-center justify-between gap-4 text-xs"
            >
              <div className="space-y-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-bold text-white text-sm">
                    {p.bank} — {p.product_name}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                      p.is_active && p.verification_status === 'verified'
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : 'bg-amber-500/20 text-amber-300'
                    }`}
                  >
                    {p.verification_status} {p.is_active ? '• Active' : '• Inactive'}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px] uppercase">
                    {p.reward_type}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 flex flex-wrap gap-x-3 gap-y-0.5">
                  <span>Min spend: {formatCurrency(p.min_monthly_spend_aed)}</span>
                  <span>
                    Monthly cap:{' '}
                    {p.monthly_cashback_cap_aed ? formatCurrency(p.monthly_cashback_cap_aed) : 'Credit limit'}
                  </span>
                  <span>Annual fee: {formatCurrency(p.annual_fee_aed)}</span>
                  <span>Rules: {(p.category_rules || []).length}</span>
                  <span>Verified: {p.last_verified_date || 'Not verified'}</span>
                </div>
                {p.official_source_url && (
                  <a
                    href={p.official_source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-[11px] text-blue-400 hover:text-blue-300 underline"
                  >
                    <span>Official Issuer Source</span>
                    <ExternalLink className="w-3 h-3" />
                  </a>
                )}
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => startEdit(p)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold transition"
                >
                  <Edit2 className="w-3.5 h-3.5" />
                  <span>Edit</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleDelete(p)}
                  className="p-2 rounded-lg bg-slate-800 hover:bg-rose-950/60 hover:text-rose-300 text-slate-400 transition"
                  title="Delete product"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
