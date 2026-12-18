import React, { useState, useEffect } from 'react';
import { X, Check, Lock, Eye, EyeOff, ShieldCheck } from 'lucide-react';
import CreditCardVisual from './CreditCardVisual';

const COLOR_PRESETS = [
  { name: 'Sapphire Blue', value: 'linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%)' },
  { name: 'Amex Gold', value: 'linear-gradient(135deg, #b45309 0%, #f59e0b 100%)' },
  { name: 'Dark Titanium', value: 'linear-gradient(135deg, #0f172a 0%, #334155 100%)' },
  { name: 'Emerald Velvet', value: 'linear-gradient(135deg, #064e3b 0%, #10b981 100%)' },
  { name: 'Royal Violet', value: 'linear-gradient(135deg, #581c87 0%, #8b5cf6 100%)' },
  { name: 'Ruby Sunset', value: 'linear-gradient(135deg, #881337 0%, #e11d48 100%)' },
  { name: 'Cyber Neon', value: 'linear-gradient(135deg, #0f172a 0%, #06b6d4 100%)' },
];

export default function AddCardModal({
  isOpen,
  onClose,
  onSave,
  editCard = null,
  existingCards = [],
}) {
  const [formData, setFormData] = useState({
    bank: 'ADCB',
    official_product_name: '',
    name: '',
    cardholder_display_name: '',
    last4: '',
    card_type: 'Visa',
    color: COLOR_PRESETS[0].value,
    credit_limit: 20000,
    credit_facility_type: 'individual',
    shared_limit_group: '',
    is_supplementary: false,
    primary_card_id: '',
    payment_due_day: 25,
    card_status: 'active',
    currency: 'AED',
    statement_password: '',
    statement_due_date: '',
    statement_total_due: '',
    statement_current_balance: '',
    bank_available_credit: '',
    annual_fee_renewal_date: '',
  });

  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');

  const existingSharedFacilities = Array.from(
    new Set(
      existingCards
        .map((c) => (c.shared_limit_group || '').trim())
        .filter(Boolean)
    )
  ).sort();

  const primaryCardCandidates = existingCards.filter(
    (c) => !c.is_supplementary && (!editCard || Number(c.id) !== Number(editCard.id))
  );

  useEffect(() => {
    if (editCard) {
      const hasShared = Boolean(editCard.shared_limit_group || editCard.credit_facility_type === 'shared');
      setFormData({
        bank: editCard.bank || 'ADCB',
        official_product_name: editCard.official_product_name || '',
        name: editCard.name || '',
        cardholder_display_name: editCard.cardholder_display_name || '',
        last4: editCard.last4 || '',
        card_type: editCard.card_type || 'Visa',
        color: editCard.color || COLOR_PRESETS[0].value,
        credit_limit: editCard.credit_limit || 20000,
        credit_facility_type: hasShared ? 'shared' : 'individual',
        shared_limit_group: editCard.shared_limit_group || '',
        is_supplementary: Boolean(editCard.is_supplementary),
        primary_card_id: editCard.primary_card_id ? String(editCard.primary_card_id) : '',
        payment_due_day: editCard.payment_due_day || 25,
        card_status: editCard.card_status || (editCard.is_active === false ? 'archived' : 'active'),
        currency: editCard.currency || 'AED',
        statement_password: '', // Never prefill saved encrypted password in plain text
        statement_due_date: editCard.statement_due_date || '',
        statement_total_due:
          editCard.statement_total_due !== null && editCard.statement_total_due !== undefined
            ? editCard.statement_total_due
            : '',
        statement_current_balance:
          editCard.statement_current_balance !== null && editCard.statement_current_balance !== undefined
            ? editCard.statement_current_balance
            : '',
        bank_available_credit:
          editCard.bank_available_credit !== null && editCard.bank_available_credit !== undefined
            ? editCard.bank_available_credit
            : '',
        annual_fee_renewal_date: editCard.annual_fee_renewal_date || '',
      });
    } else {
      setFormData({
        bank: 'ADCB',
        official_product_name: '',
        name: '',
        cardholder_display_name: '',
        last4: '',
        card_type: 'Visa',
        color: COLOR_PRESETS[0].value,
        credit_limit: 20000,
        credit_facility_type: 'individual',
        shared_limit_group: '',
        is_supplementary: false,
        primary_card_id: '',
        payment_due_day: 25,
        card_status: 'active',
        currency: 'AED',
        statement_password: '',
        statement_due_date: '',
        statement_total_due: '',
        statement_current_balance: '',
        bank_available_credit: '',
        annual_fee_renewal_date: '',
      });
    }
    setShowPassword(false);
    setError('');
  }, [editCard, isOpen]);

  if (!isOpen) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    const resolvedNickname = (formData.name || formData.official_product_name).trim();
    if (!resolvedNickname) {
      setError('Please enter the official card product or a nickname');
      return;
    }
    if (!/^\d{4}$/.test(formData.last4)) {
      setError('Last 4 digits must be exactly 4 numbers');
      return;
    }
    if (formData.credit_limit <= 0) {
      setError('Credit limit must be greater than zero');
      return;
    }
    if (formData.credit_facility_type === 'shared' && !formData.shared_limit_group.trim()) {
      setError('Please select or enter a shared credit facility name');
      return;
    }

    const payload = {
      bank: formData.bank.trim(),
      official_product_name: formData.official_product_name.trim() || null,
      name: resolvedNickname,
      cardholder_display_name: formData.cardholder_display_name.trim() || null,
      last4: formData.last4,
      card_type: formData.card_type,
      color: formData.color,
      credit_limit: Number(formData.credit_limit),
      credit_facility_type: formData.credit_facility_type,
      shared_limit_group:
        formData.credit_facility_type === 'shared'
          ? formData.shared_limit_group.trim()
          : null,
      is_supplementary: Boolean(formData.is_supplementary),
      primary_card_id:
        formData.is_supplementary && formData.primary_card_id
          ? Number(formData.primary_card_id)
          : null,
      payment_due_day: Number(formData.payment_due_day || 25),
      card_status: formData.card_status,
      is_active: formData.card_status === 'active',
      currency: 'AED',
      statement_due_date: formData.statement_due_date || null,
      statement_total_due:
        formData.statement_total_due === '' || formData.statement_total_due === null
          ? null
          : parseFloat(formData.statement_total_due),
      statement_current_balance:
        formData.statement_current_balance === '' || formData.statement_current_balance === null
          ? null
          : parseFloat(formData.statement_current_balance),
      bank_available_credit:
        formData.bank_available_credit === '' || formData.bank_available_credit === null
          ? null
          : parseFloat(formData.bank_available_credit),
      annual_fee_renewal_date: formData.annual_fee_renewal_date || null,
    };

    // Only include statement_password if user explicitly typed a new one
    if (formData.statement_password) {
      payload.statement_password = formData.statement_password;
    }

    onSave(payload);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-4 bg-black/75 backdrop-blur-sm">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-2xl overflow-hidden shadow-2xl flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between p-5 sm:p-6 border-b border-slate-800">
          <div>
            <h2 className="text-xl font-bold text-white">
              {editCard ? 'Edit Credit Card' : 'Add New Credit Card'}
            </h2>
            <p className="text-[13px] text-slate-400 mt-0.5 flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              <span>Never enter full card numbers, CVV, PIN, or bank login credentials.</span>
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close card modal"
            className="text-slate-400 hover:text-white p-1.5 rounded-lg hover:bg-slate-800 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-5 sm:p-6 overflow-y-auto space-y-6">
          {error && (
            <div className="p-3 bg-rose-500/10 border border-rose-500/30 text-rose-300 rounded-xl text-[14px]">
              {error}
            </div>
          )}

          {/* Live Preview */}
          <div className="flex flex-col items-center">
            <div className="w-full max-w-[320px]">
              <CreditCardVisual
                card={{
                  bank: formData.bank || 'UAE Bank',
                  official_product_name: formData.official_product_name || formData.name || 'Card Product',
                  name: formData.name || formData.official_product_name || 'Card Product',
                  nickname: formData.name,
                  last4: formData.last4 || '1234',
                  card_type: formData.card_type,
                  color: formData.color,
                  is_supplementary: formData.is_supplementary,
                  card_status: formData.card_status,
                  balance_known:
                    formData.statement_current_balance !== '' ||
                    Boolean(editCard?.balance_known),
                  outstanding_balance_aed:
                    formData.statement_current_balance !== ''
                      ? Number(formData.statement_current_balance)
                      : editCard?.outstanding_balance_aed ?? editCard?.current_balance,
                }}
              />
            </div>
          </div>

          <form id="card-form" onSubmit={handleSubmit} className="space-y-5">
            {/* Standardised Card Identity */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Bank / Issuer
                </label>
                <input
                  type="text"
                  placeholder="e.g. HSBC, ADCB, Emirates Islamic"
                  value={formData.bank}
                  onChange={(e) => setFormData({ ...formData, bank: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 text-[14px]"
                  required
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Official Credit Card Product
                </label>
                <input
                  type="text"
                  placeholder="e.g. Live+, Essential, RTA, ULTRACASH"
                  value={formData.official_product_name}
                  onChange={(e) => setFormData({ ...formData, official_product_name: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 text-[14px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Customer Nickname
                </label>
                <input
                  type="text"
                  placeholder="Optional secondary label (e.g. Family Groceries)"
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 text-[14px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Cardholder Name (Optional)
                </label>
                <input
                  type="text"
                  placeholder="e.g. Primary or Spouse"
                  value={formData.cardholder_display_name}
                  onChange={(e) => setFormData({ ...formData, cardholder_display_name: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 text-[14px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Last 4 Digits Only
                </label>
                <input
                  type="text"
                  maxLength={4}
                  placeholder="4392"
                  value={formData.last4}
                  onChange={(e) => setFormData({ ...formData, last4: e.target.value.replace(/\D/g, '') })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 font-mono text-[14px]"
                  required
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Card Network
                </label>
                <select
                  value={formData.card_type}
                  onChange={(e) => setFormData({ ...formData, card_type: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-white focus:outline-none focus:border-blue-500 text-[14px]"
                >
                  <option value="Visa">Visa</option>
                  <option value="Mastercard">Mastercard</option>
                  <option value="Amex">American Express</option>
                  <option value="Other">Other / Unverified</option>
                </select>
              </div>
            </div>

            {/* Credit Facility & Shared Limit Configuration */}
            <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-3">
              <div className="text-[13px] font-bold text-white uppercase tracking-wider">
                Credit Facility &amp; Limit
              </div>

              <div className="inline-flex rounded-xl bg-slate-900 border border-slate-700 p-1">
                <button
                  type="button"
                  onClick={() =>
                    setFormData({ ...formData, credit_facility_type: 'individual', shared_limit_group: '' })
                  }
                  className={`px-3.5 py-1.5 rounded-lg text-[13px] font-semibold transition ${
                    formData.credit_facility_type === 'individual'
                      ? 'bg-blue-600 text-white'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  Individual Credit Limit
                </button>
                <button
                  type="button"
                  onClick={() => setFormData({ ...formData, credit_facility_type: 'shared' })}
                  className={`px-3.5 py-1.5 rounded-lg text-[13px] font-semibold transition ${
                    formData.credit_facility_type === 'shared'
                      ? 'bg-blue-600 text-white'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  Shared Credit Limit
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                    Credit Limit (AED)
                  </label>
                  <input
                    type="number"
                    min="100"
                    step="100"
                    value={formData.credit_limit}
                    onChange={(e) => setFormData({ ...formData, credit_limit: parseFloat(e.target.value) || 0 })}
                    className="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-white font-mono text-[14px]"
                    required
                  />
                </div>

                {formData.credit_facility_type === 'shared' && (
                  <div>
                    <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                      Shared Facility Name
                    </label>
                    {existingSharedFacilities.length > 0 && (
                      <select
                        value={
                          existingSharedFacilities.includes(formData.shared_limit_group)
                            ? formData.shared_limit_group
                            : '__new__'
                        }
                        onChange={(e) => {
                          if (e.target.value !== '__new__') {
                            setFormData({ ...formData, shared_limit_group: e.target.value });
                          }
                        }}
                        className="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-white text-[13px] mb-2"
                      >
                        <option value="__new__">Create new shared facility...</option>
                        {existingSharedFacilities.map((f) => (
                          <option key={f} value={f}>
                            Existing: {f}
                          </option>
                        ))}
                      </select>
                    )}
                    <input
                      type="text"
                      maxLength={80}
                      placeholder="e.g. ADCB Shared Facility"
                      value={formData.shared_limit_group}
                      onChange={(e) => setFormData({ ...formData, shared_limit_group: e.target.value })}
                      className="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-white text-[14px]"
                    />
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-4 pt-1">
                <label className="inline-flex items-center gap-2 text-[13px] text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={formData.is_supplementary}
                    onChange={(e) =>
                      setFormData({
                        ...formData,
                        is_supplementary: e.target.checked,
                        primary_card_id: e.target.checked ? formData.primary_card_id : '',
                      })
                    }
                    className="rounded border-slate-600 bg-slate-800 text-blue-500"
                  />
                  <span>This is a supplementary card</span>
                </label>

                {formData.is_supplementary && primaryCardCandidates.length > 0 && (
                  <select
                    value={formData.primary_card_id}
                    onChange={(e) => setFormData({ ...formData, primary_card_id: e.target.value })}
                    className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-[13px] text-white"
                  >
                    <option value="">Link to primary card...</option>
                    {primaryCardCandidates.map((pc) => (
                      <option key={pc.id} value={pc.id}>
                        {pc.bank} {pc.official_product_name || pc.name} (*{pc.last4})
                      </option>
                    ))}
                  </select>
                )}
              </div>
            </div>

            {/* Optional Manual Statement / Balance Overrides */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Manual Outstanding Balance (AED, Optional)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="Leave blank if awaiting statement"
                  value={formData.statement_current_balance}
                  onChange={(e) => setFormData({ ...formData, statement_current_balance: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white placeholder-slate-500 font-mono text-[14px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Total Payment Due (AED, Optional)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="Auto from statement"
                  value={formData.statement_total_due}
                  onChange={(e) => setFormData({ ...formData, statement_total_due: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white placeholder-slate-500 font-mono text-[14px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Statement Due Date (Optional)
                </label>
                <input
                  type="date"
                  value={formData.statement_due_date}
                  onChange={(e) => setFormData({ ...formData, statement_due_date: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white font-mono text-[14px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Bank-Reported Available Credit (Optional)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="Optional if differs due to holds"
                  value={formData.bank_available_credit}
                  onChange={(e) => setFormData({ ...formData, bank_available_credit: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white placeholder-slate-500 font-mono text-[14px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                  Annual Fee Renewal Date (Optional)
                </label>
                <input
                  type="date"
                  value={formData.annual_fee_renewal_date}
                  onChange={(e) => setFormData({ ...formData, annual_fee_renewal_date: e.target.value })}
                  className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white font-mono text-[14px]"
                />
              </div>

              {editCard && (
                <div>
                  <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-1">
                    Card Status
                  </label>
                  <select
                    value={formData.card_status}
                    onChange={(e) => setFormData({ ...formData, card_status: e.target.value })}
                    className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-white text-[14px]"
                  >
                    <option value="active">Active</option>
                    <option value="archived">Archived (preserve history)</option>
                    <option value="closed">Closed credit facility</option>
                  </select>
                </div>
              )}
            </div>

            {/* Optional Opt-in Encrypted Statement PDF Password */}
            <div className="p-3.5 bg-slate-950/60 border border-slate-800 rounded-xl space-y-2">
              <label className="flex items-center gap-1.5 text-[12px] font-semibold text-slate-300 uppercase">
                <Lock className="w-3.5 h-3.5 text-amber-400" />
                <span>
                  {editCard?.has_saved_password
                    ? 'Replace Saved Statement PDF Password (Optional)'
                    : 'Statement PDF Password (Optional Opt-In)'}
                </span>
              </label>
              <div className="relative">
                <input
                  type={showPassword ? 'text' : 'password'}
                  placeholder={
                    editCard?.has_saved_password
                      ? 'Password is encrypted and saved — leave blank to keep'
                      : 'Optional: enter password only if you want auto-unlock'
                  }
                  value={formData.statement_password}
                  onChange={(e) => setFormData({ ...formData, statement_password: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-xl pl-3 pr-10 py-2 text-white placeholder-slate-500 text-[14px]"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white p-1"
                  title={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              <p className="text-[12px] text-slate-400">
                Encrypted at rest (Fernet AES) and never returned in API responses or logs. You can remove a saved password anytime inside Card Details → Settings.
              </p>
            </div>

            {/* Card Theme Colour */}
            <div>
              <label className="block text-[12px] font-semibold text-slate-300 uppercase mb-2">
                Card Colour
              </label>
              <div className="flex flex-wrap gap-2.5">
                {COLOR_PRESETS.map((preset) => (
                  <button
                    key={preset.name}
                    type="button"
                    onClick={() => setFormData({ ...formData, color: preset.value })}
                    className={`w-9 h-9 rounded-full border-2 transition-transform flex items-center justify-center ${
                      formData.color === preset.value
                        ? 'border-white scale-110 shadow-lg'
                        : 'border-transparent hover:scale-105'
                    }`}
                    style={{ background: preset.value }}
                    title={preset.name}
                  >
                    {formData.color === preset.value && (
                      <Check className="w-4 h-4 text-white drop-shadow" />
                    )}
                  </button>
                ))}
              </div>
            </div>
          </form>
        </div>

        {/* Footer */}
        <div className="p-5 sm:p-6 border-t border-slate-800 flex items-center justify-end gap-3 bg-slate-950/40">
          <button
            type="button"
            onClick={onClose}
            className="min-h-[42px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[14px] font-semibold transition"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="card-form"
            className="min-h-[42px] px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold shadow-lg shadow-blue-600/25 transition"
          >
            {editCard ? 'Save Changes' : 'Add Credit Card'}
          </button>
        </div>
      </div>
    </div>
  );
}
