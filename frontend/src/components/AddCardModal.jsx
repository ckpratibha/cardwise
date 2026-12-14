import React, { useState, useEffect } from 'react';
import { X, Check, Lock, Eye, EyeOff } from 'lucide-react';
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

export default function AddCardModal({ isOpen, onClose, onSave, editCard = null }) {
  const [formData, setFormData] = useState({
    name: '',
    bank: 'Chase',
    last4: '',
    card_type: 'Visa',
    color: COLOR_PRESETS[0].value,
    credit_limit: 5000,
    billing_cycle_day: 1,
    payment_due_day: 25,
    currency: 'AED',
    statement_password: '',
    statement_due_date: '',
    statement_total_due: '',
    statement_current_balance: '',
  });

  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (editCard) {
      setFormData({
        name: editCard.name || '',
        bank: editCard.bank || 'Chase',
        last4: editCard.last4 || '',
        card_type: editCard.card_type || 'Visa',
        color: editCard.color || COLOR_PRESETS[0].value,
        credit_limit: editCard.credit_limit || 5000,
        billing_cycle_day: editCard.billing_cycle_day || 1,
        payment_due_day: editCard.payment_due_day || 25,
        currency: editCard.currency || 'AED',
        statement_password: editCard.statement_password || '',
        statement_due_date: editCard.statement_due_date || '',
        statement_total_due:
          editCard.statement_total_due !== null && editCard.statement_total_due !== undefined
            ? editCard.statement_total_due
            : '',
        statement_current_balance:
          editCard.statement_current_balance !== null && editCard.statement_current_balance !== undefined
            ? editCard.statement_current_balance
            : '',
      });
    } else {
      setFormData({
        name: '',
        bank: 'Chase',
        last4: '',
        card_type: 'Visa',
        color: COLOR_PRESETS[0].value,
        credit_limit: 5000,
        billing_cycle_day: 1,
        payment_due_day: 25,
        currency: 'AED',
        statement_password: '',
        statement_due_date: '',
        statement_total_due: '',
        statement_current_balance: '',
      });
    }
    setShowPassword(false);
    setError('');
  }, [editCard, isOpen]);

  if (!isOpen) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!formData.name.trim()) {
      setError('Please enter a card name');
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

    onSave({
      ...formData,
      statement_due_date: formData.statement_due_date || null,
      statement_total_due:
        formData.statement_total_due === '' || formData.statement_total_due === null
          ? null
          : parseFloat(formData.statement_total_due),
      statement_current_balance:
        formData.statement_current_balance === '' || formData.statement_current_balance === null
          ? null
          : parseFloat(formData.statement_current_balance),
    });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-2xl overflow-hidden shadow-2xl flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-slate-800">
          <h2 className="text-xl font-bold text-white">
            {editCard ? 'Edit Credit Card' : 'Add New Credit Card'}
          </h2>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-white p-1 rounded-lg hover:bg-slate-800 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto space-y-6">
          {error && (
            <div className="p-3 bg-red-500/10 border border-red-500/30 text-red-400 rounded-lg text-sm">
              {error}
            </div>
          )}

          {/* Live Preview */}
          <div className="flex flex-col items-center">
            <span className="text-xs font-semibold text-slate-400 mb-2 uppercase tracking-wider">
              Live Card Preview
            </span>
            <CreditCardVisual
              card={{
                name: formData.name || 'Card Nickname',
                bank: formData.bank || 'Bank Name',
                last4: formData.last4 || '1234',
                card_type: formData.card_type,
                color: formData.color,
                credit_limit: formData.credit_limit,
                current_balance: editCard ? editCard.current_balance : 0,
                utilization_percentage: editCard ? editCard.utilization_percentage : 0,
              }}
            />
          </div>

          <form id="card-form" onSubmit={handleSubmit} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Card Nickname
                </label>
                <input
                  type="text"
                  placeholder="e.g. Sapphire Preferred"
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 text-sm"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Bank / Issuer
                </label>
                <input
                  type="text"
                  placeholder="e.g. Chase, Amex, Citi"
                  value={formData.bank}
                  onChange={(e) => setFormData({ ...formData, bank: e.target.value })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 text-sm"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Last 4 Digits
                </label>
                <input
                  type="text"
                  maxLength={4}
                  placeholder="4821"
                  value={formData.last4}
                  onChange={(e) => setFormData({ ...formData, last4: e.target.value.replace(/\D/g, '') })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 font-mono text-sm"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Network
                </label>
                <select
                  value={formData.card_type}
                  onChange={(e) => setFormData({ ...formData, card_type: e.target.value })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white focus:outline-none focus:border-blue-500 text-sm"
                >
                  <option value="Visa">Visa</option>
                  <option value="Mastercard">Mastercard</option>
                  <option value="Amex">American Express</option>
                  <option value="Discover">Discover</option>
                  <option value="Other">Other</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Credit Limit (AED)
                </label>
                <input
                  type="number"
                  min="100"
                  step="100"
                  value={formData.credit_limit}
                  onChange={(e) => setFormData({ ...formData, credit_limit: parseFloat(e.target.value) || 0 })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white focus:outline-none focus:border-blue-500 text-sm"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Payment Due Day (of month)
                </label>
                <input
                  type="number"
                  min="1"
                  max="31"
                  value={formData.payment_due_day}
                  onChange={(e) => setFormData({ ...formData, payment_due_day: parseInt(e.target.value) || 1 })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white focus:outline-none focus:border-blue-500 text-sm"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Next Payment Due Date (Optional)
                </label>
                <input
                  type="date"
                  value={formData.statement_due_date}
                  onChange={(e) => setFormData({ ...formData, statement_due_date: e.target.value })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white font-mono focus:outline-none focus:border-blue-500 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Total Payment Due (AED)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="Auto from statement / balance"
                  value={formData.statement_total_due}
                  onChange={(e) => setFormData({ ...formData, statement_total_due: e.target.value })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white placeholder-slate-500 font-mono focus:outline-none focus:border-blue-500 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase mb-1">
                  Current Balance (AED, Optional)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="Auto from statement (incl. EMIs)"
                  value={formData.statement_current_balance}
                  onChange={(e) => setFormData({ ...formData, statement_current_balance: e.target.value })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white placeholder-slate-500 font-mono focus:outline-none focus:border-blue-500 text-sm"
                />
              </div>
            </div>

            {/* Statement PDF Password */}
            <div className="p-3.5 bg-slate-800/50 border border-slate-700/70 rounded-xl space-y-2">
              <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-300 uppercase">
                <Lock className="w-3.5 h-3.5 text-amber-400" />
                <span>Statement PDF Password (Optional)</span>
              </label>
              <div className="relative">
                <input
                  type={showPassword ? 'text' : 'password'}
                  placeholder="Enter password to auto-unlock future PDF statements"
                  value={formData.statement_password}
                  onChange={(e) => setFormData({ ...formData, statement_password: e.target.value })}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg pl-3 pr-10 py-2 text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 text-sm"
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
              <p className="text-[11px] text-slate-400">
                Stored locally in your private SQLite database. Future password-protected statements for this card will open automatically without prompting.
              </p>
            </div>

            {/* Color Presets */}
            <div>
              <label className="block text-xs font-semibold text-slate-300 uppercase mb-2">
                Card Theme
              </label>
              <div className="flex flex-wrap gap-2">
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
        <div className="flex items-center justify-end gap-3 p-6 border-t border-slate-800 bg-slate-900/60">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-lg text-slate-300 hover:text-white hover:bg-slate-800 transition text-sm font-medium"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="card-form"
            className="px-5 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold transition text-sm shadow-lg shadow-blue-500/25"
          >
            {editCard ? 'Save Changes' : 'Create Card'}
          </button>
        </div>
      </div>
    </div>
  );
}
