import React, { useState } from 'react';
import { CalendarClock, Plus, Trash2, Info } from 'lucide-react';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

const PLAN_CATEGORIES = [
  'Car Insurance',
  'School Fees',
  'Vehicle Registration',
  'Annual Card Fees',
  'Rent Payments',
  'Travel',
  'Other Annual Expense',
];

export default function AnnualExpensePlanner({
  plans = [],
  hideAmounts = false,
  onPlansChanged,
}) {
  const [showAdd, setShowAdd] = useState(false);
  const [title, setTitle] = useState('');
  const [categoryName, setCategoryName] = useState(PLAN_CATEGORIES[0]);
  const [expectedAmount, setExpectedAmount] = useState('');
  const [expectedDate, setExpectedDate] = useState('');
  const [setAside, setSetAside] = useState('0');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!title.trim() || !expectedAmount || !expectedDate) return;
    setSaving(true);
    setError('');
    try {
      await api.createAnnualPlan({
        title: title.trim(),
        category_name: categoryName,
        expected_amount_aed: parseFloat(expectedAmount),
        expected_date: expectedDate,
        amount_set_aside_aed: parseFloat(setAside || '0') || 0,
      });
      setTitle('');
      setExpectedAmount('');
      setExpectedDate('');
      setSetAside('0');
      setShowAdd(false);
      if (onPlansChanged) onPlansChanged();
    } catch (err) {
      setError(err.message || 'Could not save annual expense plan');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id) => {
    try {
      await api.deleteAnnualPlan(id);
      if (onPlansChanged) onPlansChanged();
    } catch (err) {
      setError(err.message || 'Could not remove plan');
    }
  };

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <CalendarClock className="w-5 h-5 text-indigo-400 shrink-0" />
          <div>
            <h3 className="text-lg font-bold text-white">Annual &amp; Irregular Expense Planning</h3>
            <p className="text-xs sm:text-sm text-slate-400">
              Plan ahead for car insurance, school fees, registration, annual card fees, rent, or travel.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setShowAdd((v) => !v)}
          className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-sm font-semibold text-white inline-flex items-center gap-1.5"
        >
          <Plus className="w-4 h-4" />
          <span>Add Annual Expense</span>
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-200">
          {error}
        </div>
      )}

      {showAdd && (
        <form onSubmit={handleCreate} className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-semibold text-slate-400 mb-1">Expense Name</label>
            <input
              type="text"
              required
              placeholder="e.g. Comprehensive Car Insurance"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-400 mb-1">Type</label>
            <select
              value={categoryName}
              onChange={(e) => setCategoryName(e.target.value)}
              className="w-full min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-sm text-white"
            >
              {PLAN_CATEGORIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-400 mb-1">Expected Amount (AED)</label>
            <input
              type="number"
              required
              min="1"
              step="10"
              placeholder="e.g. 3600"
              value={expectedAmount}
              onChange={(e) => setExpectedAmount(e.target.value)}
              className="w-full min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-400 mb-1">Expected Date</label>
            <input
              type="date"
              required
              value={expectedDate}
              onChange={(e) => setExpectedDate(e.target.value)}
              className="w-full min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-400 mb-1">Already Set Aside (AED)</label>
            <input
              type="number"
              min="0"
              step="10"
              value={setAside}
              onChange={(e) => setSetAside(e.target.value)}
              className="w-full min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-sm text-white"
            />
          </div>
          <div className="flex items-end gap-2">
            <button
              type="submit"
              disabled={saving}
              className="min-h-[40px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold disabled:opacity-50"
            >
              {saving ? 'Saving...' : 'Save Plan'}
            </button>
            <button
              type="button"
              onClick={() => setShowAdd(false)}
              className="min-h-[40px] px-3 rounded-xl text-slate-400 hover:text-white text-sm"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {plans.length === 0 ? (
        <p className="text-sm text-slate-400 py-3">
          No annual expenses added yet. Add upcoming yearly costs to see how much to set aside each month.
        </p>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {plans.map((p) => (
            <div key={p.id} className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-base font-bold text-white truncate">{p.title}</div>
                  <div className="text-xs text-slate-400">
                    {p.category_name} · Due {p.expected_date} ({p.months_remaining}{' '}
                    {p.months_remaining === 1 ? 'month' : 'months'} away)
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => handleDelete(p.id)}
                  aria-label={`Delete ${p.title}`}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-500/10"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="text-slate-300">
                  Set aside: <strong className="text-white">{formatAed(p.amount_set_aside_aed, hideAmounts)}</strong> of{' '}
                  {formatAed(p.expected_amount_aed, hideAmounts)}
                </span>
                <span className="text-indigo-300 font-semibold">
                  Reserve {formatAed(p.suggested_monthly_reserve_aed, hideAmounts)}/mo
                </span>
              </div>
              <div className="w-full bg-slate-900 rounded-full h-2 overflow-hidden">
                <div className="h-full rounded-full bg-indigo-500" style={{ width: `${Math.min(100, p.progress_pct)}%` }} />
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="flex items-start gap-2 text-xs text-slate-400 pt-1">
        <Info className="w-4 h-4 text-slate-500 shrink-0 mt-0.5" />
        <span>
          Planning guide only: CardWise does not transfer or reserve money from your bank account, and amounts tracked here are never counted twice alongside your card transactions.
        </span>
      </div>
    </div>
  );
}
