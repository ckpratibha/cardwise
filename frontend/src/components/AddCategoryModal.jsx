import React, { useState, useEffect } from 'react';
import * as Icons from 'lucide-react';
import { X, Plus, Save, Sparkles } from 'lucide-react';
import { api } from '../services/api';
import CategoryBadge from './CategoryBadge';

const COLOR_PRESETS = [
  '#3b82f6', // Blue
  '#6366f1', // Indigo
  '#8b5cf6', // Violet
  '#ec4899', // Pink
  '#ef4444', // Red
  '#f97316', // Orange
  '#f59e0b', // Amber
  '#10b981', // Emerald
  '#14b8a6', // Teal
  '#06b6d4', // Cyan
  '#64748b', // Slate
];

const ICON_OPTIONS = [
  'Tag',
  'GraduationCap',
  'Car',
  'Home',
  'Utensils',
  'ShoppingBag',
  'HeartPulse',
  'Plane',
  'Fuel',
  'Zap',
  'Dumbbell',
  'PawPrint',
  'Baby',
  'Gift',
  'Gamepad2',
  'Wrench',
  'Briefcase',
  'Coffee',
  'Music',
  'Smartphone',
  'Building2',
  'Landmark',
  'Shield',
  'Repeat',
];

export default function AddCategoryModal({
  isOpen,
  onClose,
  onSaved,
  editCategory = null,
}) {
  const [name, setName] = useState('');
  const [color, setColor] = useState('#6366f1');
  const [icon, setIcon] = useState('Tag');
  const [monthlyBudget, setMonthlyBudget] = useState('0');
  const [error, setError] = useState('');
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setError('');
    if (editCategory) {
      setName(editCategory.name || '');
      setColor(editCategory.color || '#6366f1');
      setIcon(editCategory.icon || 'Tag');
      setMonthlyBudget(String(editCategory.monthly_budget ?? 0));
    } else {
      setName('');
      setColor('#6366f1');
      setIcon('Tag');
      setMonthlyBudget('0');
    }
  }, [isOpen, editCategory]);

  if (!isOpen) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    const cleaned = name.trim();
    if (!cleaned) {
      setError('Please enter a category name.');
      return;
    }

    setIsSaving(true);
    setError('');
    try {
      const payload = {
        name: cleaned,
        color,
        icon,
        monthly_budget: Math.max(0, parseFloat(monthlyBudget) || 0),
      };
      const saved = editCategory
        ? await api.updateCategory(editCategory.id, payload)
        : await api.createCategory(payload);
      if (onSaved) await onSaved(saved);
      onClose();
    } catch (err) {
      setError(err.message || 'Could not save category.');
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm">
      <div className="w-full max-w-md bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-5 py-4 bg-slate-800/60 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="p-1.5 rounded-lg bg-blue-500/15 text-blue-400">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white">
                {editCategory ? 'Edit Custom Category' : 'Create Custom Category'}
              </h3>
              <p className="text-[11px] text-slate-400">
                Available immediately across transactions, imports &amp; rules
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {error}
            </div>
          )}

          {/* Live Preview */}
          <div className="flex items-center justify-between p-3 rounded-xl bg-slate-950/70 border border-slate-800">
            <span className="text-[10px] uppercase font-bold tracking-wider text-slate-500">
              Badge Preview
            </span>
            <CategoryBadge
              name={name.trim() || 'Your Category'}
              color={color}
              icon={icon}
              size="md"
            />
          </div>

          {/* Name */}
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-1.5">
              Category Name
            </label>
            <input
              type="text"
              autoFocus
              maxLength={60}
              placeholder="e.g. Car Maintenance, Pet Care, Kids Activities"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full bg-slate-950 border border-slate-700 focus:border-blue-500 rounded-xl px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:outline-none"
              required
            />
          </div>

          {/* Monthly Budget (AED) */}
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-1.5">
              Monthly Budget Target (AED — Optional)
            </label>
            <div className="relative">
              <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-xs font-mono font-bold text-slate-400">
                AED
              </span>
              <input
                type="number"
                min="0"
                step="50"
                value={monthlyBudget}
                onChange={(e) => setMonthlyBudget(e.target.value)}
                className="w-full bg-slate-950 border border-slate-700 focus:border-blue-500 rounded-xl pl-12 pr-3.5 py-2 text-sm font-mono text-white focus:outline-none"
              />
            </div>
          </div>

          {/* Color Swatches */}
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-1.5">
              Color
            </label>
            <div className="flex items-center gap-2 flex-wrap">
              {COLOR_PRESETS.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setColor(c)}
                  className={`w-6 h-6 rounded-full transition transform ${
                    color.toLowerCase() === c.toLowerCase()
                      ? 'ring-2 ring-white ring-offset-2 ring-offset-slate-900 scale-110'
                      : 'hover:scale-105 opacity-80 hover:opacity-100'
                  }`}
                  style={{ backgroundColor: c }}
                  title={c}
                />
              ))}
              <label
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800 border border-slate-700 text-[10px] font-semibold text-slate-300 cursor-pointer hover:bg-slate-700"
                title="Pick custom hex color"
              >
                <input
                  type="color"
                  value={color}
                  onChange={(e) => setColor(e.target.value)}
                  className="w-4 h-4 bg-transparent border-0 p-0 cursor-pointer"
                />
                <span>Custom</span>
              </label>
            </div>
          </div>

          {/* Icon Picker */}
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-400 mb-1.5">
              Icon
            </label>
            <div className="grid grid-cols-8 gap-1.5 p-2 rounded-xl bg-slate-950/70 border border-slate-800">
              {ICON_OPTIONS.map((iconName) => {
                const IconComp = Icons[iconName] || Icons.Tag;
                const active = icon === iconName;
                return (
                  <button
                    key={iconName}
                    type="button"
                    onClick={() => setIcon(iconName)}
                    className={`p-2 rounded-lg flex items-center justify-center transition ${
                      active
                        ? 'bg-blue-600 text-white shadow'
                        : 'text-slate-400 hover:text-white hover:bg-slate-800'
                    }`}
                    title={iconName}
                  >
                    <IconComp className="w-3.5 h-3.5" />
                  </button>
                );
              })}
            </div>
          </div>

          {/* Actions */}
          <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-400 hover:text-white hover:bg-slate-800 transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving || !name.trim()}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-500/20 transition disabled:opacity-50"
            >
              {editCategory ? <Save className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
              <span>{isSaving ? 'Saving...' : editCategory ? 'Save Changes' : 'Create Category'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
