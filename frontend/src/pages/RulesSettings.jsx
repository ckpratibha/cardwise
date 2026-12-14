import React, { useState, useEffect } from 'react';
import {
  Plus,
  Trash2,
  Edit2,
  Check,
  X,
  Sparkles,
  BellRing,
  CheckCircle2,
} from 'lucide-react';
import { api } from '../services/api';
import CategoryBadge from '../components/CategoryBadge';
import AddCategoryModal from '../components/AddCategoryModal';

export default function RulesSettings({
  categories = [],
  onCategoriesUpdated,
  reminderDays = 7,
  onUpdateReminderDays,
}) {
  const [rules, setRules] = useState([]);
  const [isLoading, setIsLoading] = useState(true);

  // New Rule Form State
  const [newPattern, setNewPattern] = useState('');
  const [newMatchType, setNewMatchType] = useState('contains');
  const [newCategoryId, setNewCategoryId] = useState(categories[0]?.id || '');
  const [newPriority, setNewPriority] = useState(10);
  const [showAddRule, setShowAddRule] = useState(false);

  // Category Modal State (Create or Edit Custom Category)
  const [isCatModalOpen, setIsCatModalOpen] = useState(false);
  const [editingCustomCat, setEditingCustomCat] = useState(null);

  // Editing Category Monthly Budget Inline
  const [editingCatId, setEditingCatId] = useState(null);
  const [editBudgetVal, setEditBudgetVal] = useState(0);

  // Customizable Payment Reminder Lead Days
  const [customReminderInput, setCustomReminderInput] = useState(String(reminderDays));
  const [isSavingReminder, setIsSavingReminder] = useState(false);
  const [reminderSavedToast, setReminderSavedToast] = useState(false);

  useEffect(() => {
    setCustomReminderInput(String(reminderDays));
  }, [reminderDays]);

  useEffect(() => {
    loadRules();
  }, []);

  useEffect(() => {
    if (categories.length > 0 && !newCategoryId) {
      setNewCategoryId(categories[0].id);
    }
  }, [categories]);

  const loadRules = async () => {
    setIsLoading(true);
    try {
      const data = await api.getRules();
      setRules(data);
    } catch (err) {
      console.error(err);
    } finally {
      setIsLoading(false);
    }
  };

  const handleSaveReminderDays = async (daysValue) => {
    if (!onUpdateReminderDays) return;
    const clamped = Math.max(1, Math.min(30, parseInt(daysValue, 10) || 7));
    setIsSavingReminder(true);
    setReminderSavedToast(false);
    try {
      await onUpdateReminderDays(clamped);
      setCustomReminderInput(String(clamped));
      setReminderSavedToast(true);
      setTimeout(() => setReminderSavedToast(false), 2500);
    } catch (err) {
      alert(err.message || 'Failed to save reminder setting');
    } finally {
      setIsSavingReminder(false);
    }
  };

  const handleCreateRule = async (e) => {
    e.preventDefault();
    if (!newPattern.trim()) return;
    try {
      await api.createRule({
        pattern: newPattern,
        match_type: newMatchType,
        category_id: Number(newCategoryId),
        priority: Number(newPriority),
        is_active: true,
      });
      setNewPattern('');
      setShowAddRule(false);
      loadRules();
    } catch (err) {
      alert(err.message || 'Failed to create rule');
    }
  };

  const handleDeleteRule = async (id) => {
    if (!window.confirm('Delete this rule?')) return;
    try {
      await api.deleteRule(id);
      loadRules();
    } catch (err) {
      alert(err.message || 'Failed to delete rule');
    }
  };

  const handleSaveBudget = async (catId) => {
    try {
      await api.updateCategory(catId, { monthly_budget: Number(editBudgetVal) });
      setEditingCatId(null);
      if (onCategoriesUpdated) onCategoriesUpdated();
    } catch (err) {
      alert(err.message || 'Failed to update category budget');
    }
  };

  const handleDeleteCustomCategory = async (cat) => {
    if (
      !window.confirm(
        `Delete custom category "${cat.name}"? Any transactions in this category will be moved to "Other".`
      )
    ) {
      return;
    }
    try {
      await api.deleteCategory(cat.id);
      if (onCategoriesUpdated) onCategoriesUpdated();
    } catch (err) {
      alert(err.message || 'Failed to delete category');
    }
  };

  return (
    <div className="space-y-8 max-w-7xl mx-auto">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-white tracking-tight">
          Rules, Categories &amp; Reminders
        </h1>
        <p className="text-slate-400 text-sm mt-1">
          Create custom categories, set AED monthly budgets, configure payment due reminders, and manage merchant rules.
        </p>
      </div>

      {/* Payment Due Reminder Preferences Card */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-300 shrink-0">
              <BellRing className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-base font-bold text-white">Payment Due Reminder Timing</h3>
                {reminderSavedToast && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[10px] font-bold">
                    <CheckCircle2 className="w-3 h-3" /> Saved
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                Choose how many days before each card&apos;s payment due date you want alerts in CardWise,
                desktop notifications, and your private `.ics` calendar feed (1–30 days).
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {[1, 3, 5, 7, 10, 14].map((d) => (
              <button
                key={d}
                type="button"
                disabled={isSavingReminder}
                onClick={() => handleSaveReminderDays(d)}
                className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition ${
                  reminderDays === d
                    ? 'bg-amber-500 text-slate-950 border-amber-400 shadow-lg shadow-amber-500/20'
                    : 'bg-slate-800 hover:bg-slate-700 text-slate-200 border-slate-700'
                }`}
              >
                {d} {d === 1 ? 'Day' : 'Days'}
              </button>
            ))}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSaveReminderDays(customReminderInput);
              }}
              className="flex items-center gap-1.5 ml-1"
            >
              <input
                type="number"
                min={1}
                max={30}
                value={customReminderInput}
                onChange={(e) => setCustomReminderInput(e.target.value)}
                className="w-16 bg-slate-950 border border-slate-700 focus:border-amber-400 rounded-xl px-2.5 py-1.5 text-xs font-mono text-white text-center focus:outline-none"
                title="Custom days before due date (1–30)"
              />
              <button
                type="submit"
                disabled={isSavingReminder || Number(customReminderInput) === reminderDays}
                className="px-3 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition disabled:opacity-40"
              >
                Save
              </button>
            </form>
          </div>
        </div>
      </div>

      {/* Categories & Budgets Section */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h3 className="text-base font-bold text-white">Categories &amp; Monthly Budgets (AED)</h3>
            <p className="text-xs text-slate-400">
              Add your own custom categories (with custom icon &amp; color) or adjust monthly AED budget targets
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              setEditingCustomCat(null);
              setIsCatModalOpen(true);
            }}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-500/20 transition"
          >
            <Plus className="w-4 h-4" />
            <span>Add Category</span>
          </button>
        </div>

        {/* Categories Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {categories.map((cat) => {
            const isEditing = editingCatId === cat.id;
            const isCustom = !cat.is_system;

            return (
              <div
                key={cat.id}
                className="p-3.5 bg-slate-800/40 border border-slate-800 hover:border-slate-700/80 rounded-xl flex items-center justify-between gap-2 text-xs transition"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <CategoryBadge name={cat.name} color={cat.color} icon={cat.icon} size="sm" />
                    {isCustom && (
                      <span className="px-1.5 py-0.5 rounded bg-blue-500/15 border border-blue-500/30 text-[9px] font-bold uppercase tracking-wider text-blue-300">
                        Custom
                      </span>
                    )}
                  </div>
                  <span className="text-[10px] text-slate-400 block pl-0.5">
                    Spent this month: AED {Number(cat.spent_this_month || 0).toFixed(2)}
                  </span>
                </div>

                <div className="text-right shrink-0">
                  {isEditing ? (
                    <div className="flex items-center gap-1">
                      <span className="text-[10px] font-mono text-slate-400">AED</span>
                      <input
                        type="number"
                        min="0"
                        value={editBudgetVal}
                        onChange={(e) => setEditBudgetVal(e.target.value)}
                        className="w-16 bg-slate-900 border border-slate-700 rounded px-1.5 py-0.5 text-xs text-white font-mono"
                      />
                      <button
                        type="button"
                        onClick={() => handleSaveBudget(cat.id)}
                        className="p-1 rounded bg-blue-600 text-white"
                        title="Save budget"
                      >
                        <Check className="w-3 h-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingCatId(null)}
                        className="p-1 rounded bg-slate-800 text-slate-400"
                        title="Cancel"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-center gap-1">
                      <span className="font-mono font-bold text-slate-200 mr-0.5">
                        AED {cat.monthly_budget ? Number(cat.monthly_budget).toFixed(0) : '0'}/mo
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          if (isCustom) {
                            setEditingCustomCat(cat);
                            setIsCatModalOpen(true);
                          } else {
                            setEditingCatId(cat.id);
                            setEditBudgetVal(cat.monthly_budget || 0);
                          }
                        }}
                        className="text-slate-500 hover:text-slate-200 p-1 rounded hover:bg-slate-800 transition"
                        title={isCustom ? 'Edit category name, icon, color & budget' : 'Edit monthly AED budget'}
                      >
                        <Edit2 className="w-3 h-3" />
                      </button>
                      {isCustom && (
                        <button
                          type="button"
                          onClick={() => handleDeleteCustomCategory(cat)}
                          className="text-slate-500 hover:text-rose-400 p-1 rounded hover:bg-rose-500/10 transition"
                          title="Delete custom category"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Custom Rules Section */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-amber-400" />
              <h3 className="text-base font-bold text-white">Custom Merchant Matching Rules</h3>
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              Rules automatically categorize transactions when imported or synced
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowAddRule(!showAddRule)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow transition"
          >
            <Plus className="w-4 h-4" />
            <span>Add Merchant Rule</span>
          </button>
        </div>

        {/* Add Rule Form */}
        {showAddRule && (
          <form
            onSubmit={handleCreateRule}
            className="p-4 bg-slate-800/60 border border-slate-700/60 rounded-xl grid grid-cols-1 sm:grid-cols-4 gap-3 items-end"
          >
            <div>
              <label className="block text-[10px] uppercase font-bold text-slate-400 mb-1">
                Merchant / Pattern
              </label>
              <input
                type="text"
                placeholder="e.g. STARBUCKS, GEMS, ENOC"
                value={newPattern}
                onChange={(e) => setNewPattern(e.target.value)}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-white uppercase"
                required
              />
            </div>
            <div>
              <label className="block text-[10px] uppercase font-bold text-slate-400 mb-1">
                Match Condition
              </label>
              <select
                value={newMatchType}
                onChange={(e) => setNewMatchType(e.target.value)}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-white"
              >
                <option value="contains">Contains Pattern</option>
                <option value="starts_with">Starts With</option>
                <option value="exact">Exact Match</option>
                <option value="regex">Regular Expression</option>
              </select>
            </div>
            <div>
              <label className="block text-[10px] uppercase font-bold text-slate-400 mb-1">
                Target Category
              </label>
              <select
                value={newCategoryId}
                onChange={(e) => setNewCategoryId(e.target.value)}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-white"
              >
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex gap-2">
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold text-xs shadow"
              >
                Save Rule
              </button>
              <button
                type="button"
                onClick={() => setShowAddRule(false)}
                className="px-3 py-2 rounded-lg text-slate-400 hover:text-white text-xs"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        {/* Rules Table */}
        {rules.length === 0 ? (
          <div className="p-8 text-center text-slate-500 text-xs border border-dashed border-slate-800 rounded-xl">
            No custom rules created yet. Custom rules are created automatically when you check &quot;Remember
            merchant&quot; during transaction recategorization, or click &quot;Add Merchant Rule&quot; above!
          </div>
        ) : (
          <div className="border border-slate-800 rounded-xl overflow-hidden">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-800/80 text-slate-400 font-semibold border-b border-slate-700 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="px-4 py-3">Pattern</th>
                  <th className="px-4 py-3">Match Type</th>
                  <th className="px-4 py-3">Assigned Category</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {rules.map((rule) => (
                  <tr key={rule.id} className="hover:bg-slate-800/30 transition">
                    <td className="px-4 py-3 font-mono font-semibold text-white">
                      {rule.pattern}
                    </td>
                    <td className="px-4 py-3 text-slate-400 capitalize">
                      {rule.match_type.replace('_', ' ')}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className="px-2.5 py-0.5 rounded-full text-xs font-semibold"
                        style={{
                          backgroundColor: `${rule.category_color || '#6366f1'}20`,
                          color: rule.category_color || '#818cf8',
                        }}
                      >
                        {rule.category_name}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => handleDeleteRule(rule.id)}
                        className="p-1.5 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition"
                        title="Delete rule"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Add / Edit Custom Category Modal */}
      <AddCategoryModal
        isOpen={isCatModalOpen}
        editCategory={editingCustomCat}
        onClose={() => {
          setIsCatModalOpen(false);
          setEditingCustomCat(null);
        }}
        onSaved={() => {
          if (onCategoriesUpdated) onCategoriesUpdated();
        }}
      />
    </div>
  );
}
