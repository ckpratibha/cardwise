import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Wallet,
  Tags,
  BellRing,
  Sparkles,
  Plus,
  Edit2,
  Trash2,
  ChevronDown,
  ChevronUp,
  AlertTriangle,
  Copy,
  RotateCcw,
  Search,
  UploadCloud,
  RefreshCw,
  CheckCircle2,
  Layers,
  CalendarClock,
  PauseCircle,
  PlayCircle,
  X,
} from 'lucide-react';
import { api } from '../services/api';
import CategoryBadge from '../components/CategoryBadge';
import AddCategoryModal from '../components/AddCategoryModal';
import PaymentRemindersSection from '../components/PaymentRemindersSection';
import SuggestBudgetModal from '../components/SuggestBudgetModal';
import AnnualExpensePlanner from '../components/AnnualExpensePlanner';
import { formatAed } from '../utils/dateRange';

const MAIN_TABS = [
  { id: 'budgets', label: 'Monthly Budgets', icon: Wallet },
  { id: 'categories', label: 'Categories & Merchants', icon: Tags },
  { id: 'reminders', label: 'Payment Reminders', icon: BellRing },
];

function BudgetsSkeleton() {
  return (
    <div className="space-y-4 animate-pulse" aria-label="Loading monthly budgets">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="h-28 rounded-2xl bg-slate-900 border border-slate-800" />
        <div className="h-28 rounded-2xl bg-slate-900 border border-slate-800" />
        <div className="h-28 rounded-2xl bg-slate-900 border border-slate-800" />
      </div>
      <div className="h-56 rounded-2xl bg-slate-900 border border-slate-800" />
    </div>
  );
}

export default function RulesSettings({
  user,
  categories = [],
  selectedCardId = null,
  hideAmounts = false,
  onCategoriesUpdated,
  reminderDays = 7,
  onUpdateReminderDays,
  onPreferencesUpdated,
  onOpenAccountSettings,
  onInspectTransactions,
  setActiveTab: navigateAppTab,
}) {
  const [activeSubTab, setActiveSubTab] = useState(() => {
    if (typeof window !== 'undefined') {
      const deep = window.sessionStorage.getItem('cardwise_budgets_subtab');
      if (deep && ['budgets', 'categories', 'reminders'].includes(deep)) {
        window.sessionStorage.removeItem('cardwise_budgets_subtab');
        return deep;
      }
      if (window.location.hash === '#payment-reminders' || window.location.hash === '#reminders') {
        return 'reminders';
      }
    }
    return 'budgets';
  });

  // Monthly Budgets State
  const [selectedMonth, setSelectedMonth] = useState('');
  const [workspace, setWorkspace] = useState(null);
  const [isLoadingBudgets, setIsLoadingBudgets] = useState(true);
  const [budgetError, setBudgetError] = useState('');
  const [showAllBudgeted, setShowAllBudgeted] = useState(false);
  const [showUnbudgeted, setShowUnbudgeted] = useState(false);
  const [showAnnualPlanner, setShowAnnualPlanner] = useState(false);
  const [showAlertConfig, setShowAlertConfig] = useState(false);
  const [customAlertPct, setCustomAlertPct] = useState('');
  const [toastMsg, setToastMsg] = useState('');
  const [undoBudgetAction, setUndoBudgetAction] = useState(null);

  // Budget Edit Modal
  const [editingBudgetItem, setEditingBudgetItem] = useState(null);
  const [editBudgetAmt, setEditBudgetAmt] = useState('');
  const [editBudgetStatus, setEditBudgetStatus] = useState('active');
  const [editBudgetScope, setEditBudgetScope] = useState('this_and_future');
  const [editBudgetRepeat, setEditBudgetRepeat] = useState(true);
  const [isSavingBudget, setIsSavingBudget] = useState(false);

  // Overall Monthly Target Modal
  const [isOverallModalOpen, setIsOverallModalOpen] = useState(false);
  const [overallTargetInput, setOverallTargetInput] = useState('');
  const [overallScope, setOverallScope] = useState('this_and_future');

  // Suggest Budget Modal
  const [isSuggestOpen, setIsSuggestOpen] = useState(false);

  // Categories & Merchants State
  const [catSearch, setCatSearch] = useState('');
  const [merchSearch, setMerchSearch] = useState('');
  const [rememberedData, setRememberedData] = useState({
    merchants: [],
    overlap_groups: [],
    conflict_count: 0,
    suggested_merchants_to_remember: [],
  });
  const [isLoadingMerchants, setIsLoadingMerchants] = useState(false);
  const [isCatModalOpen, setIsCatModalOpen] = useState(false);
  const [editingCustomCat, setEditingCustomCat] = useState(null);
  const [deletingCategory, setDeletingCategory] = useState(null);
  const [reassignTargetId, setReassignTargetId] = useState('');

  // Add / Edit Remembered Merchant Form
  const [showAddMerchant, setShowAddMerchant] = useState(false);
  const [newMerchName, setNewMerchName] = useState('');
  const [newMerchPattern, setNewMerchPattern] = useState('');
  const [newMerchCategoryId, setNewMerchCategoryId] = useState('');
  const [editingRule, setEditingRule] = useState(null);

  const reqSeqRef = useRef(0);
  const abortRef = useRef(null);

  const flashToast = (msg) => {
    setToastMsg(msg);
    setTimeout(() => setToastMsg(''), 3500);
  };

  const loadBudgetsWorkspace = useCallback(async () => {
    const seq = ++reqSeqRef.current;
    if (abortRef.current) {
      try {
        abortRef.current.abort();
      } catch {
        // ignore
      }
    }
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setIsLoadingBudgets(true);
    setBudgetError('');
    try {
      const data = await api.getBudgetsWorkspace(
        { month: selectedMonth || '', card_id: selectedCardId || '' },
        ctrl.signal
      );
      if (seq !== reqSeqRef.current) return;
      setWorkspace(data);
      if (!selectedMonth && data.month_key) {
        setSelectedMonth(data.month_key);
      }
    } catch (err) {
      if (err?.name === 'AbortError' || seq !== reqSeqRef.current) return;
      setBudgetError(err?.message || 'Could not load monthly budgets.');
    } finally {
      if (seq === reqSeqRef.current) setIsLoadingBudgets(false);
    }
  }, [selectedMonth, selectedCardId]);

  const loadRememberedMerchants = useCallback(async () => {
    setIsLoadingMerchants(true);
    try {
      const data = await api.getRememberedMerchants();
      setRememberedData(data);
    } catch (err) {
      console.error(err);
    } finally {
      setIsLoadingMerchants(false);
    }
  }, []);

  useEffect(() => {
    loadBudgetsWorkspace();
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {
          // ignore
        }
      }
    };
  }, [loadBudgetsWorkspace]);

  useEffect(() => {
    if (activeSubTab === 'categories') {
      loadRememberedMerchants();
    }
  }, [activeSubTab, loadRememberedMerchants]);

  const openEditCategoryBudget = (item) => {
    setEditingBudgetItem(item);
    setEditBudgetAmt(item.monthly_budget ? String(item.monthly_budget) : '');
    setEditBudgetStatus(item.status || 'active');
    setEditBudgetScope('this_and_future');
    setEditBudgetRepeat(item.repeat_monthly ?? true);
  };

  const handleSaveCategoryBudget = async (e, overrideStatus = null) => {
    if (e) e.preventDefault();
    if (!editingBudgetItem) return;
    setIsSavingBudget(true);
    const st = overrideStatus || editBudgetStatus;
    const amt = st === 'removed' || st === 'intentional_zero' ? 0 : Math.max(0, parseFloat(editBudgetAmt || '0') || 0);
    try {
      const res = await api.saveCategoryBudget(editingBudgetItem.category_id, {
        month_key: workspace?.month_key || selectedMonth,
        monthly_budget: amt,
        status: st,
        scope: editBudgetScope,
        repeat_monthly: editBudgetRepeat,
      });
      if (res.previous_state) {
        setUndoBudgetAction({
          categoryId: editingBudgetItem.category_id,
          categoryName: editingBudgetItem.category_name,
          monthKey: workspace?.month_key || selectedMonth,
          scope: editBudgetScope,
          previous: res.previous_state,
        });
      }
      setEditingBudgetItem(null);
      await loadBudgetsWorkspace();
      if (onCategoriesUpdated) onCategoriesUpdated();
      flashToast(
        st === 'removed'
          ? `Removed budget for ${editingBudgetItem.category_name} (category & transactions preserved)`
          : `Saved budget for ${editingBudgetItem.category_name}`
      );
    } catch (err) {
      alert(err.message || 'Could not save category budget');
    } finally {
      setIsSavingBudget(false);
    }
  };

  const handleUndoBudgetChange = async () => {
    if (!undoBudgetAction) return;
    try {
      await api.saveCategoryBudget(undoBudgetAction.categoryId, {
        month_key: undoBudgetAction.monthKey,
        monthly_budget: undoBudgetAction.previous.monthly_budget,
        status: undoBudgetAction.previous.status,
        scope: undoBudgetAction.scope,
        repeat_monthly: undoBudgetAction.previous.repeat_monthly ?? true,
      });
      setUndoBudgetAction(null);
      await loadBudgetsWorkspace();
      if (onCategoriesUpdated) onCategoriesUpdated();
      flashToast(`Restored previous budget for ${undoBudgetAction.categoryName}`);
    } catch (err) {
      alert(err.message || 'Could not undo budget change');
    }
  };

  const handleSaveOverallTarget = async (e, remove = false) => {
    if (e) e.preventDefault();
    try {
      await api.saveOverallBudgetTarget({
        month_key: workspace?.month_key || selectedMonth,
        amount_aed: remove ? 0 : parseFloat(overallTargetInput || '0') || 0,
        status: remove ? 'removed' : 'active',
        scope: overallScope,
      });
      setIsOverallModalOpen(false);
      await loadBudgetsWorkspace();
      flashToast(remove ? 'Overall monthly target removed' : 'Overall monthly target saved');
    } catch (err) {
      alert(err.message || 'Could not save overall target');
    }
  };

  const handleCopyLastMonth = async () => {
    const mk = workspace?.month_key || selectedMonth;
    if (!mk) return;
    try {
      const res = await api.copyLastMonthBudgets(mk);
      await loadBudgetsWorkspace();
      flashToast(`Copied ${res.copied_count} category budgets from ${res.source_month}`);
    } catch (err) {
      alert(err.message || 'Could not copy last month budgets');
    }
  };

  const handleToggleAlertThreshold = async (pct) => {
    const cur = workspace?.alerts?.thresholds || [80, 100];
    const next = cur.includes(pct) ? cur.filter((x) => x !== pct) : [...cur, pct].sort((a, b) => a - b);
    if (!next.length) return;
    await api.updateBudgetPreferences({ alert_thresholds: next });
    await loadBudgetsWorkspace();
  };

  const handleAddCustomThreshold = async (e) => {
    e.preventDefault();
    const val = parseInt(customAlertPct, 10);
    if (!val || val < 10 || val > 250) return;
    const cur = workspace?.alerts?.thresholds || [80, 100];
    const next = Array.from(new Set([...cur, val])).sort((a, b) => a - b);
    await api.updateBudgetPreferences({ alert_thresholds: next });
    setCustomAlertPct('');
    await loadBudgetsWorkspace();
  };

  const handleConfirmDeleteCategory = async () => {
    if (!deletingCategory) return;
    try {
      await api.deleteCategory(deletingCategory.id, reassignTargetId ? Number(reassignTargetId) : null);
      setDeletingCategory(null);
      setReassignTargetId('');
      if (onCategoriesUpdated) onCategoriesUpdated();
      await loadBudgetsWorkspace();
      flashToast(`Deleted "${deletingCategory.name}" and moved its transactions safely`);
    } catch (err) {
      alert(err.message || 'Could not delete category');
    }
  };

  const handleSaveMerchantRule = async (e) => {
    e.preventDefault();
    const pat = (newMerchPattern || newMerchName).trim();
    if (!pat || !newMerchCategoryId) return;
    try {
      if (editingRule) {
        await api.updateRule(editingRule.id, {
          friendly_name: newMerchName.trim() || undefined,
          category_id: Number(newMerchCategoryId),
        });
      } else {
        await api.createRule({
          pattern: pat.toUpperCase(),
          match_type: 'contains',
          category_id: Number(newMerchCategoryId),
          friendly_name: newMerchName.trim() || pat,
          priority: 10,
          is_active: true,
        });
      }
      setShowAddMerchant(false);
      setEditingRule(null);
      setNewMerchName('');
      setNewMerchPattern('');
      await loadRememberedMerchants();
      flashToast('Remembered merchant saved');
    } catch (err) {
      alert(err.message || 'Could not save remembered merchant');
    }
  };

  const handleMergeOverlapGroup = async (grp, chosenCategoryId) => {
    try {
      await api.mergeRememberedMerchants({
        primary_rule_id: grp.primary_rule_id,
        merge_rule_ids: grp.merge_rule_ids,
        target_category_id: Number(chosenCategoryId || grp.rules[0].category_id),
        friendly_name: grp.suggested_friendly_name,
      });
      await loadRememberedMerchants();
      flashToast(`Grouped variations under "${grp.suggested_friendly_name}"`);
    } catch (err) {
      alert(err.message || 'Could not group merchant variations');
    }
  };

  const summary = workspace?.summary;
  const budgetedCats = workspace?.budgeted_categories || [];
  const unbudgetedCats = workspace?.categories_without_budgets || [];
  const visibleBudgeted = showAllBudgeted ? budgetedCats : budgetedCats.slice(0, 6);

  const assignableCategories = categories.filter(
    (c) => (c.name || '').trim().toLowerCase() !== 'payment & refund'
  );
  const filteredCategories = categories.filter((c) =>
    !catSearch.trim() ? true : c.name.toLowerCase().includes(catSearch.trim().toLowerCase())
  );
  const filteredMerchants = (rememberedData.merchants || []).filter((m) =>
    !merchSearch.trim()
      ? true
      : m.friendly_name.toLowerCase().includes(merchSearch.trim().toLowerCase()) ||
        m.category_name.toLowerCase().includes(merchSearch.trim().toLowerCase())
  );

  return (
    <div className="space-y-5 max-w-7xl mx-auto">
      {/* Clean Single Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <h1 className="text-[26px] sm:text-[30px] leading-tight font-bold text-white tracking-tight">
            Budgets &amp; Reminders
          </h1>
          <p className="text-sm sm:text-[15px] text-slate-400 mt-1">
            Plan your monthly spending, organise categories &amp; merchants, and stay ahead of card due dates.
          </p>
        </div>

        {toastMsg && (
          <div className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-sm text-emerald-200">
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>{toastMsg}</span>
            {undoBudgetAction && (
              <button
                type="button"
                onClick={handleUndoBudgetChange}
                className="ml-1 inline-flex items-center gap-1 underline font-semibold text-white"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Undo</span>
              </button>
            )}
          </div>
        )}
      </div>

      {/* Three Simple Tabs */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 pb-3" role="tablist">
        {MAIN_TABS.map((t) => {
          const Icon = t.icon;
          const active = activeSubTab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveSubTab(t.id)}
              className={`min-h-[42px] px-4 py-2 rounded-xl text-sm sm:text-[15px] font-semibold inline-flex items-center gap-2 transition ${
                active
                  ? 'bg-blue-600 text-white shadow-md shadow-blue-600/25'
                  : 'bg-slate-900 text-slate-300 hover:bg-slate-800 hover:text-white border border-slate-800'
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {/* ================= TAB 1: MONTHLY BUDGETS (DEFAULT) ================= */}
      {activeSubTab === 'budgets' && (
        <div className="space-y-5">
          {/* Month Selector & Action Bar */}
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <label htmlFor="budget-month-select" className="text-sm font-semibold text-slate-300">
                Month:
              </label>
              <select
                id="budget-month-select"
                value={selectedMonth || workspace?.month_key || ''}
                onChange={(e) => setSelectedMonth(e.target.value)}
                className="min-h-[40px] bg-slate-800 border border-slate-700 rounded-xl px-3 text-sm font-semibold text-white"
              >
                {(workspace?.available_months || []).map((m) => (
                  <option key={m.month_key} value={m.month_key}>
                    {m.label}{m.is_current ? ' (Current)' : ''}
                  </option>
                ))}
              </select>

              {workspace?.data_state && (
                <span
                  className={`text-xs font-semibold px-2.5 py-1 rounded-full border ${
                    workspace.data_state === 'complete'
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                      : workspace.data_state === 'partial'
                      ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                      : workspace.data_state === 'confirmed_zero'
                      ? 'bg-blue-500/15 text-blue-300 border-blue-500/30'
                      : 'bg-slate-800 text-slate-300 border-slate-700'
                  }`}
                >
                  {workspace.data_state === 'complete'
                    ? 'Complete Month'
                    : workspace.data_state === 'partial'
                    ? 'Partial Month'
                    : workspace.data_state === 'confirmed_zero'
                    ? 'Confirmed AED 0 Spend'
                    : 'No Imported Statement'}
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setIsSuggestOpen(true)}
                className="min-h-[40px] px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2 transition"
              >
                <Sparkles className="w-4 h-4" />
                <span>Suggest My Budget</span>
              </button>
              <button
                type="button"
                onClick={handleCopyLastMonth}
                className="min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-sm font-semibold inline-flex items-center gap-1.5"
              >
                <Copy className="w-4 h-4 text-slate-400" />
                <span>Copy Last Month</span>
              </button>
            </div>
          </div>

          {isLoadingBudgets && !workspace ? (
            <BudgetsSkeleton />
          ) : budgetError ? (
            <div className="bg-slate-900 border border-rose-500/40 rounded-2xl p-6 text-center space-y-3">
              <AlertTriangle className="w-8 h-8 text-rose-400 mx-auto" />
              <div className="text-lg font-bold text-white">Unable to load monthly budgets</div>
              <p className="text-sm text-slate-300">{budgetError}</p>
              <button
                type="button"
                onClick={loadBudgetsWorkspace}
                className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2"
              >
                <RefreshCw className="w-4 h-4" />
                <span>Retry</span>
              </button>
            </div>
          ) : workspace ? (
            <div className={`space-y-5 ${isLoadingBudgets ? 'opacity-60' : ''}`}>
              {/* Missing Statement Notice (NEVER shows missing statements as AED 0.00!) */}
              {workspace.data_state === 'no_statement' && (
                <div className="rounded-2xl bg-amber-500/10 border border-amber-500/30 p-4 sm:p-5 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-start gap-3 min-w-0">
                    <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
                    <div className="space-y-0.5">
                      <div className="text-sm sm:text-base font-bold text-amber-100">
                        No statements imported for {workspace.month_label}
                      </div>
                      <p className="text-xs sm:text-sm text-amber-200/80">
                        Spending for {workspace.month_label} is unavailable until you import a statement — it is not confirmed zero spending.
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {workspace.latest_available_month_key && workspace.latest_available_month_key !== workspace.month_key && (
                      <button
                        type="button"
                        onClick={() => setSelectedMonth(workspace.latest_available_month_key)}
                        className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold"
                      >
                        View {workspace.latest_available_month_label}
                      </button>
                    )}
                    {navigateAppTab && (
                      <button
                        type="button"
                        onClick={() => navigateAppTab('import')}
                        className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-white text-sm font-semibold inline-flex items-center gap-1.5"
                      >
                        <UploadCloud className="w-4 h-4" />
                        <span>Import Statement</span>
                      </button>
                    )}
                  </div>
                </div>
              )}

              {/* Card Filter Scope Explanation */}
              {workspace.card_scope_warning && (
                <div className="rounded-xl bg-blue-500/10 border border-blue-500/30 px-4 py-3 text-sm text-blue-100">
                  {workspace.card_scope_warning}
                </div>
              )}

              {/* 3 Primary Summary Cards + Progress Bar */}
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg sm:text-xl font-bold text-white">{summary.budget_label}</h2>
                    <p className="text-xs sm:text-sm text-slate-400 mt-0.5">{summary.scope_note}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setOverallTargetInput(summary.overall_target_aed ? String(summary.overall_target_aed) : '');
                      setOverallScope('this_and_future');
                      setIsOverallModalOpen(true);
                    }}
                    className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs sm:text-sm font-semibold text-white"
                  >
                    {summary.overall_target_aed ? 'Edit Overall Target' : 'Set Overall Target'}
                  </button>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="rounded-2xl bg-slate-950/75 border border-slate-800 p-4">
                    <div className="text-xs sm:text-sm font-semibold text-slate-400">Monthly Budget</div>
                    <div className="text-[24px] sm:text-[28px] font-bold text-white mt-1">
                      {summary.monthly_budget_aed > 0
                        ? formatAed(summary.monthly_budget_aed, hideAmounts)
                        : 'Not set'}
                    </div>
                    <div className="text-xs text-slate-400 mt-1">
                      {summary.mode === 'overall_target'
                        ? `Overall target (categories sum: ${formatAed(summary.category_budgets_sum_aed, hideAmounts, { decimals: 0 })})`
                        : `${summary.budgeted_count} budgeted ${summary.budgeted_count === 1 ? 'category' : 'categories'}`}
                    </div>
                  </div>

                  <div className="rounded-2xl bg-slate-950/75 border border-slate-800 p-4">
                    <div className="text-xs sm:text-sm font-semibold text-blue-300">Spent So Far</div>
                    <div className="text-[24px] sm:text-[28px] font-bold text-white mt-1">
                      {workspace.has_spending_coverage
                        ? formatAed(summary.spent_so_far_aed, hideAmounts)
                        : 'Unavailable'}
                    </div>
                    <div className="text-xs text-slate-400 mt-1">
                      {workspace.has_spending_coverage && summary.unbudgeted_spending_aed > 0
                        ? `Unbudgeted spending: ${formatAed(summary.unbudgeted_spending_aed, hideAmounts)}`
                        : workspace.month_label}
                    </div>
                  </div>

                  <div className="rounded-2xl bg-slate-950/75 border border-slate-800 p-4">
                    <div className="text-xs sm:text-sm font-semibold text-emerald-300">
                      {summary.over_by_aed > 0 ? 'Over Budget' : 'Remaining Budget'}
                    </div>
                    <div
                      className={`text-[24px] sm:text-[28px] font-bold mt-1 ${
                        !workspace.has_spending_coverage
                          ? 'text-slate-400'
                          : summary.over_by_aed > 0
                          ? 'text-rose-300'
                          : 'text-emerald-300'
                      }`}
                    >
                      {!workspace.has_spending_coverage
                        ? 'Unavailable'
                        : summary.monthly_budget_aed <= 0
                        ? '—'
                        : summary.over_by_aed > 0
                        ? formatAed(summary.over_by_aed, hideAmounts)
                        : formatAed(summary.remaining_budget_aed, hideAmounts)}
                    </div>
                    <div className="text-xs text-slate-400 mt-1">
                      {summary.exceeded_count > 0
                        ? `${summary.exceeded_count} ${summary.exceeded_count === 1 ? 'category' : 'categories'} over budget`
                        : 'Within configured budgets'}
                    </div>
                  </div>
                </div>

                {/* Overall Progress Bar (Capped visually at 100%) */}
                {summary.monthly_budget_aed > 0 && workspace.has_spending_coverage && (
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs sm:text-sm">
                      <span className="text-slate-300 font-medium">
                        {Math.round(summary.raw_used_pct)}% of {summary.budget_label.toLowerCase()} used
                      </span>
                      <span className={summary.over_by_aed > 0 ? 'text-rose-300 font-semibold' : 'text-emerald-300 font-semibold'}>
                        {summary.over_by_aed > 0
                          ? `${formatAed(summary.over_by_aed, hideAmounts)} over budget`
                          : `${formatAed(summary.remaining_budget_aed, hideAmounts)} remaining`}
                      </span>
                    </div>
                    <div className="w-full bg-slate-950 rounded-full h-3 overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all ${
                          summary.over_by_aed > 0
                            ? 'bg-rose-500'
                            : summary.raw_used_pct >= 80
                            ? 'bg-amber-400'
                            : 'bg-emerald-500'
                        }`}
                        style={{ width: `${Math.min(100, summary.bar_pct)}%` }}
                      />
                    </div>
                  </div>
                )}

                {/* Provisional Daily Spending Allowance & Budget Alerts */}
                <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800/80 text-xs sm:text-sm">
                  {workspace.daily_allowance ? (
                    <div className="text-slate-300">
                      {workspace.daily_allowance.available ? (
                        <>
                          <span className="px-2 py-0.5 rounded bg-slate-800 text-amber-300 font-semibold mr-2">
                            Provisional Daily Allowance
                          </span>
                          <strong className="text-white">
                            {formatAed(workspace.daily_allowance.amount_per_day_aed, hideAmounts)}/day
                          </strong>{' '}
                          <span className="text-slate-400">
                            ({workspace.daily_allowance.remaining_days} days left · based on imported statements)
                          </span>
                        </>
                      ) : (
                        <span className="text-slate-400">{workspace.daily_allowance.reason}</span>
                      )}
                    </div>
                  ) : (
                    <span className="text-slate-400">
                      Reporting period: {workspace.period_start} to {workspace.period_end}
                    </span>
                  )}

                  <button
                    type="button"
                    onClick={() => setShowAlertConfig((v) => !v)}
                    className="text-blue-400 hover:text-blue-300 font-semibold inline-flex items-center gap-1"
                  >
                    <span>Budget Alerts ({(workspace.alerts?.thresholds || []).map((t) => `${t}%`).join(', ')})</span>
                    {showAlertConfig ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                  </button>
                </div>

                {showAlertConfig && (
                  <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-3 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-slate-300 font-semibold">Alert thresholds:</span>
                      {[75, 80, 90, 100].map((pct) => {
                        const on = (workspace.alerts?.thresholds || []).includes(pct);
                        return (
                          <button
                            key={pct}
                            type="button"
                            onClick={() => handleToggleAlertThreshold(pct)}
                            className={`px-3 py-1 rounded-lg text-xs font-semibold border ${
                              on ? 'bg-blue-600 text-white border-blue-500' : 'bg-slate-800 text-slate-300 border-slate-700'
                            }`}
                          >
                            {pct}% used
                          </button>
                        );
                      })}
                      <form onSubmit={handleAddCustomThreshold} className="inline-flex items-center gap-1.5">
                        <input
                          type="number"
                          min="10"
                          max="250"
                          placeholder="Custom %"
                          value={customAlertPct}
                          onChange={(e) => setCustomAlertPct(e.target.value)}
                          className="w-24 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-white"
                        />
                        <button type="submit" className="px-2.5 py-1 rounded-lg bg-slate-800 text-xs font-semibold text-white">
                          Add
                        </button>
                      </form>
                    </div>
                    {workspace.alerts?.triggered?.length > 0 && (
                      <div className="space-y-1">
                        {workspace.alerts.triggered.map((a) => (
                          <div key={`${a.category_id}-${a.threshold_pct}`} className="text-xs text-amber-300">
                            • {hideAmounts ? `${a.category_name} crossed ${a.threshold_pct}% threshold.` : a.message}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Configured Category Budgets (Exceeded First, Max 6 + View All) */}
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-lg sm:text-xl font-bold text-white">Category Budgets</h2>
                    <p className="text-xs sm:text-sm text-slate-400">
                      Categories exceeding their budgets appear first. Click Edit to adjust amount, pause, or remove.
                    </p>
                  </div>
                  <span className="text-xs sm:text-sm text-slate-400">
                    {budgetedCats.length} configured
                  </span>
                </div>

                {budgetedCats.length === 0 ? (
                  <div className="p-6 rounded-xl bg-slate-950/60 border border-dashed border-slate-800 text-center space-y-3">
                    <p className="text-sm text-slate-300">No category budgets configured for {workspace.month_label} yet.</p>
                    <button
                      type="button"
                      onClick={() => setIsSuggestOpen(true)}
                      className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2"
                    >
                      <Sparkles className="w-4 h-4" />
                      <span>Suggest My Budget</span>
                    </button>
                  </div>
                ) : (
                  <>
                    <div className="space-y-3">
                      {visibleBudgeted.map((cat) => (
                        <div
                          key={cat.category_id}
                          className="rounded-2xl bg-slate-950/65 border border-slate-800 p-4 space-y-2.5"
                        >
                          <div className="flex flex-wrap items-start justify-between gap-3">
                            <div className="flex flex-wrap items-center gap-2 min-w-0">
                              <CategoryBadge name={cat.category_name} color={cat.color} icon={cat.icon} size="sm" />
                              {cat.status === 'paused' && (
                                <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                                  Paused
                                </span>
                              )}
                              {cat.status === 'intentional_zero' && (
                                <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-blue-500/15 text-blue-300">
                                  AED 0 Target
                                </span>
                              )}
                            </div>

                            <div className="flex items-center gap-3 shrink-0">
                              <div className="text-right">
                                <div className="text-sm sm:text-base font-bold text-white">
                                  {workspace.has_spending_coverage
                                    ? formatAed(cat.spent_aed, hideAmounts)
                                    : 'Unavailable'}{' '}
                                  <span className="text-slate-400 font-normal">
                                    of {formatAed(cat.monthly_budget, hideAmounts, { decimals: 0 })}
                                  </span>
                                </div>
                                <div
                                  className={`text-xs font-semibold ${
                                    cat.health === 'over'
                                      ? 'text-rose-300'
                                      : cat.health === 'paused'
                                      ? 'text-slate-400'
                                      : 'text-emerald-300'
                                  }`}
                                >
                                  {!workspace.has_spending_coverage
                                    ? 'Awaiting statement'
                                    : hideAmounts
                                    ? cat.health === 'over'
                                      ? 'Over budget'
                                      : cat.health === 'paused'
                                      ? 'Paused'
                                      : 'On track'
                                    : cat.status_label}
                                </div>
                              </div>

                              <button
                                type="button"
                                onClick={() => openEditCategoryBudget(cat)}
                                className="min-h-[36px] px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs sm:text-sm font-semibold text-white inline-flex items-center gap-1.5"
                              >
                                <Edit2 className="w-3.5 h-3.5" />
                                <span>Edit</span>
                              </button>
                            </div>
                          </div>

                          {cat.status !== 'paused' && workspace.has_spending_coverage && (
                            <div className="w-full bg-slate-900 rounded-full h-2.5 overflow-hidden">
                              <div
                                className={`h-full rounded-full ${
                                  cat.health === 'over'
                                    ? 'bg-rose-500'
                                    : cat.health === 'warning'
                                    ? 'bg-amber-400'
                                    : 'bg-emerald-500'
                                }`}
                                style={{ width: `${Math.min(100, Math.max(cat.spent_aed > 0 ? 3 : 0, cat.bar_pct))}%` }}
                              />
                            </div>
                          )}
                        </div>
                      ))}
                    </div>

                    {budgetedCats.length > 6 && (
                      <button
                        type="button"
                        onClick={() => setShowAllBudgeted((v) => !v)}
                        className="w-full min-h-[40px] rounded-xl bg-slate-800 hover:bg-slate-700 text-sm font-semibold text-blue-300"
                      >
                        {showAllBudgeted ? 'Show Top 6' : `View All ${budgetedCats.length} Category Budgets`}
                      </button>
                    )}
                  </>
                )}

                {/* Collapsible Categories Without Budgets ("Set Budget" instead of "AED 0/mo") */}
                {unbudgetedCats.length > 0 && (
                  <div className="pt-3 border-t border-slate-800">
                    <button
                      type="button"
                      onClick={() => setShowUnbudgeted((v) => !v)}
                      className="w-full flex items-center justify-between gap-2 py-1 text-left"
                    >
                      <span className="text-sm sm:text-[15px] font-semibold text-slate-200">
                        Categories Without Budgets ({unbudgetedCats.length})
                      </span>
                      <span className="inline-flex items-center gap-1 text-xs sm:text-sm font-semibold text-blue-400">
                        {showUnbudgeted ? 'Hide' : 'Show'}
                        {showUnbudgeted ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                      </span>
                    </button>

                    {showUnbudgeted && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-3">
                        {unbudgetedCats.map((cat) => (
                          <div
                            key={cat.category_id}
                            className="rounded-xl bg-slate-950/60 border border-slate-800 p-3.5 flex items-center justify-between gap-2"
                          >
                            <div className="min-w-0">
                              <CategoryBadge name={cat.category_name} color={cat.color} icon={cat.icon} size="sm" />
                              <div className="text-xs text-slate-400 mt-1">
                                {workspace.has_spending_coverage
                                  ? `Spent: ${formatAed(cat.spent_aed, hideAmounts)}`
                                  : 'No statement data'}
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() =>
                                openEditCategoryBudget({
                                  category_id: cat.category_id,
                                  category_name: cat.category_name,
                                  monthly_budget: 0,
                                  status: 'active',
                                  repeat_monthly: true,
                                })
                              }
                              className="min-h-[34px] px-3 py-1 rounded-lg bg-blue-600/20 hover:bg-blue-600/30 border border-blue-500/30 text-blue-300 text-xs font-semibold shrink-0"
                            >
                              Set Budget
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Separate Obligations Monitoring (EMIs, Interest & Fees, Annual Expenses, Cashback) */}
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-3">
                <div>
                  <h3 className="text-base sm:text-lg font-bold text-white">Separate Commitments &amp; Charges</h3>
                  <p className="text-xs sm:text-sm text-slate-400">
                    {workspace.obligations_monitoring.note}
                  </p>
                </div>
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                  <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                    <div className="text-xs text-slate-400">EMI Commitments</div>
                    <div className="text-base sm:text-lg font-bold text-purple-200 mt-0.5">
                      {workspace.has_spending_coverage
                        ? formatAed(workspace.obligations_monitoring.emi_commitments_aed, hideAmounts)
                        : 'Unavailable'}
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                    <div className="text-xs text-slate-400">Interest &amp; Bank Fees</div>
                    <div className="text-base sm:text-lg font-bold text-rose-200 mt-0.5">
                      {workspace.has_spending_coverage
                        ? formatAed(workspace.obligations_monitoring.interest_and_fees_aed, hideAmounts)
                        : 'Unavailable'}
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                    <div className="text-xs text-slate-400">Annual Expenses</div>
                    <div className="text-base sm:text-lg font-bold text-white mt-0.5">
                      {workspace.has_spending_coverage
                        ? formatAed(workspace.obligations_monitoring.annual_expenses_aed, hideAmounts)
                        : 'Unavailable'}
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5">
                    <div className="text-xs text-slate-400">Cashback Credits</div>
                    <div className="text-base sm:text-lg font-bold text-emerald-300 mt-0.5">
                      {workspace.has_spending_coverage
                        ? formatAed(workspace.obligations_monitoring.cashback_credits_aed, hideAmounts)
                        : 'Unavailable'}
                    </div>
                  </div>
                </div>
              </div>

              {/* Optional Annual Expense Planning Toggle */}
              <div className="space-y-3">
                <button
                  type="button"
                  onClick={() => setShowAnnualPlanner((v) => !v)}
                  className="min-h-[42px] px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-sm font-semibold text-slate-200 inline-flex items-center gap-2"
                >
                  <CalendarClock className="w-4 h-4 text-indigo-400" />
                  <span>
                    {showAnnualPlanner
                      ? 'Hide Annual Expense Planning'
                      : `Annual Expense Planning (${(workspace.annual_plans || []).length})`}
                  </span>
                  {showAnnualPlanner ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                </button>
                {showAnnualPlanner && (
                  <AnnualExpensePlanner
                    plans={workspace.annual_plans || []}
                    hideAmounts={hideAmounts}
                    onPlansChanged={loadBudgetsWorkspace}
                  />
                )}
              </div>
            </div>
          ) : null}
        </div>
      )}

      {/* ================= TAB 2: CATEGORIES & MERCHANTS ================= */}
      {activeSubTab === 'categories' && (
        <div className="space-y-6">
          {/* Section A: My Categories */}
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">My Categories</h2>
                <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
                  Create custom categories with icons and colours. System categories are protected so financial reports stay accurate.
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setEditingCustomCat(null);
                  setIsCatModalOpen(true);
                }}
                className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-1.5"
              >
                <Plus className="w-4 h-4" />
                <span>Add Category</span>
              </button>
            </div>

            <div className="relative max-w-md">
              <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search categories..."
                value={catSearch}
                onChange={(e) => setCatSearch(e.target.value)}
                className="w-full min-h-[40px] bg-slate-950 border border-slate-800 rounded-xl pl-10 pr-3 text-sm text-white"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {filteredCategories.map((cat) => {
                const isCustom = !cat.is_system;
                return (
                  <div
                    key={cat.id}
                    className="rounded-xl bg-slate-950/65 border border-slate-800 p-3.5 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0 flex items-center gap-2 flex-wrap">
                      <CategoryBadge name={cat.name} color={cat.color} icon={cat.icon} size="sm" />
                      {isCustom && (
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-blue-500/15 text-blue-300">
                          Custom
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      {isCustom ? (
                        <>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingCustomCat(cat);
                              setIsCatModalOpen(true);
                            }}
                            aria-label={`Edit ${cat.name}`}
                            className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
                          >
                            <Edit2 className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setDeletingCategory(cat);
                              const other = categories.find((x) => x.name === 'Other');
                              setReassignTargetId(other ? String(other.id) : '');
                            }}
                            aria-label={`Delete ${cat.name}`}
                            className="p-2 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/10"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </>
                      ) : (
                        <span className="text-xs text-slate-500 px-2">Built-in</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Section B: Remembered Merchants (Simplified — ZERO technical columns!) */}
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-white">Remembered Merchants</h2>
                <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
                  CardWise remembers how you categorise your purchases. Deleting a remembered merchant never deletes your transactions.
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setEditingRule(null);
                  setNewMerchName('');
                  setNewMerchPattern('');
                  setNewMerchCategoryId(assignableCategories[0]?.id ? String(assignableCategories[0].id) : '');
                  setShowAddMerchant((v) => !v);
                }}
                className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-1.5"
              >
                <Plus className="w-4 h-4" />
                <span>Remember a Merchant</span>
              </button>
            </div>

            {/* Overlap & Conflict Detection Banner */}
            {(rememberedData.overlap_groups || []).length > 0 && (
              <div className="space-y-3">
                {rememberedData.overlap_groups.map((grp) => (
                  <div
                    key={grp.primary_rule_id}
                    className={`rounded-2xl p-4 border space-y-3 ${
                      grp.has_category_conflict
                        ? 'bg-rose-500/10 border-rose-500/35'
                        : 'bg-amber-500/10 border-amber-500/30'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2 text-sm sm:text-base font-bold text-white">
                          <Layers className="w-4 h-4 text-amber-400 shrink-0" />
                          <span>
                            {grp.has_category_conflict
                              ? `Conflicting categories found for "${grp.suggested_friendly_name}"`
                              : `Similar merchant entries found for "${grp.suggested_friendly_name}"`}
                          </span>
                        </div>
                        <p className="text-xs sm:text-sm text-slate-300">
                          {grp.rules.length} entries ({grp.rules.map((r) => r.friendly_name).join(' · ')}) ·{' '}
                          {grp.affected_transactions_count}{' '}
                          {grp.affected_transactions_count === 1 ? 'transaction' : 'transactions'} affected.
                          {grp.has_category_conflict &&
                            ` Currently split across: ${grp.conflict_categories.join(', ')}.`}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleMergeOverlapGroup(grp, grp.rules[0].category_id)}
                        className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs sm:text-sm font-bold shrink-0"
                      >
                        Group Under One Merchant
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Simple Add / Edit Remembered Merchant Form */}
            {showAddMerchant && (
              <form
                onSubmit={handleSaveMerchantRule}
                className="rounded-2xl bg-slate-950/75 border border-slate-800 p-4 space-y-3"
              >
                <div className="text-sm font-bold text-white">
                  {editingRule ? `Edit "${editingRule.friendly_name}"` : 'Remember a Merchant'}
                </div>

                {!editingRule && (rememberedData.suggested_merchants_to_remember || []).length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-xs text-slate-400">Pick from your recent purchases:</div>
                    <div className="flex flex-wrap gap-1.5">
                      {rememberedData.suggested_merchants_to_remember.slice(0, 8).map((sm) => (
                        <button
                          key={sm.merchant_pattern}
                          type="button"
                          onClick={() => {
                            setNewMerchName(sm.friendly_name);
                            setNewMerchPattern(sm.merchant_pattern);
                            if (sm.current_category_id) setNewMerchCategoryId(String(sm.current_category_id));
                          }}
                          className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
                        >
                          {sm.friendly_name}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Merchant Name</label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. West Zone Supermarket"
                      value={newMerchName}
                      onChange={(e) => setNewMerchName(e.target.value)}
                      className="w-full min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-sm text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-400 mb-1">Always Categorise As</label>
                    <select
                      value={newMerchCategoryId}
                      onChange={(e) => setNewMerchCategoryId(e.target.value)}
                      className="w-full min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-sm text-white"
                    >
                      {assignableCategories.map((c) => (
                        <option key={c.id} value={c.id}>{c.name}</option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-end gap-2">
                    <button
                      type="submit"
                      className="min-h-[40px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold"
                    >
                      Save
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setShowAddMerchant(false);
                        setEditingRule(null);
                      }}
                      className="min-h-[40px] px-3 rounded-xl text-slate-400 hover:text-white text-sm"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              </form>
            )}

            <div className="relative max-w-md">
              <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search remembered merchants..."
                value={merchSearch}
                onChange={(e) => setMerchSearch(e.target.value)}
                className="w-full min-h-[40px] bg-slate-950 border border-slate-800 rounded-xl pl-10 pr-3 text-sm text-white"
              />
            </div>

            {isLoadingMerchants ? (
              <div className="h-32 rounded-xl bg-slate-800/60 animate-pulse" />
            ) : filteredMerchants.length === 0 ? (
              <div className="p-6 rounded-xl bg-slate-950/60 border border-dashed border-slate-800 text-center text-sm text-slate-400">
                No remembered merchants yet. When you change a category in Transactions and ask CardWise to remember it, it will appear here.
              </div>
            ) : (
              <div className="divide-y divide-slate-800 border border-slate-800 rounded-2xl overflow-hidden">
                {filteredMerchants.map((m) => (
                  <div
                    key={m.id}
                    className={`p-4 flex flex-wrap items-center justify-between gap-3 bg-slate-950/50 hover:bg-slate-800/40 transition ${
                      !m.is_active ? 'opacity-60' : ''
                    }`}
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-base font-semibold text-white">{m.friendly_name}</span>
                        <span className="text-slate-500">→</span>
                        <span
                          className="px-2.5 py-0.5 rounded-full text-xs font-semibold"
                          style={{
                            backgroundColor: `${m.category_color || '#6366f1'}25`,
                            color: m.category_color || '#a5b4fc',
                          }}
                        >
                          {m.category_name}
                        </span>
                        {!m.is_active && (
                          <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-400">Paused</span>
                        )}
                      </div>
                      <div className="text-xs text-slate-400">
                        Matches {m.matched_transactions_count}{' '}
                        {m.matched_transactions_count === 1 ? 'transaction' : 'transactions'}
                        {m.aliases?.length > 0 && ` · Includes ${m.aliases.length} grouped ${m.aliases.length === 1 ? 'variation' : 'variations'}`}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingRule(m);
                          setNewMerchName(m.friendly_name);
                          setNewMerchPattern(m.pattern);
                          setNewMerchCategoryId(String(m.category_id));
                          setShowAddMerchant(true);
                        }}
                        className="min-h-[36px] px-3 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white inline-flex items-center gap-1"
                      >
                        <Edit2 className="w-3.5 h-3.5" />
                        <span>Edit</span>
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.updateRule(m.id, { is_active: !m.is_active });
                          await loadRememberedMerchants();
                        }}
                        title={m.is_active ? 'Pause rule' : 'Resume rule'}
                        className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
                      >
                        {m.is_active ? <PauseCircle className="w-4 h-4" /> : <PlayCircle className="w-4 h-4 text-emerald-400" />}
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.deleteRule(m.id);
                          await loadRememberedMerchants();
                          flashToast(`Removed "${m.friendly_name}" (transactions preserved)`);
                        }}
                        aria-label={`Remove ${m.friendly_name}`}
                        className="p-2 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/10"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ================= TAB 3: PAYMENT REMINDERS ================= */}
      {activeSubTab === 'reminders' && (
        <PaymentRemindersSection
          user={user}
          reminderDays={reminderDays}
          onUpdateReminderDays={onUpdateReminderDays}
          onPreferencesUpdated={onPreferencesUpdated}
          onOpenAccountSettings={onOpenAccountSettings}
        />
      )}

      {/* Category Budget Edit Modal */}
      {editingBudgetItem && (
        <div
          className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-3"
          onClick={() => setEditingBudgetItem(null)}
        >
          <form
            onSubmit={handleSaveCategoryBudget}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-lg font-bold text-white">Budget: {editingBudgetItem.category_name}</h3>
              <button
                type="button"
                onClick={() => setEditingBudgetItem(null)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3">
              <div className="flex flex-wrap gap-2">
                {[
                  { id: 'active', label: 'Active Budget' },
                  { id: 'intentional_zero', label: 'AED 0 Target' },
                  { id: 'paused', label: 'Pause' },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setEditBudgetStatus(opt.id)}
                    className={`min-h-[36px] px-3 py-1 rounded-xl text-xs font-semibold border ${
                      editBudgetStatus === opt.id
                        ? 'bg-blue-600 text-white border-blue-500'
                        : 'bg-slate-800 text-slate-300 border-slate-700'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>

              {editBudgetStatus === 'active' && (
                <div>
                  <label className="block text-xs font-semibold text-slate-400 mb-1">Monthly Budget (AED)</label>
                  <input
                    type="number"
                    min="1"
                    step="10"
                    required
                    value={editBudgetAmt}
                    onChange={(e) => setEditBudgetAmt(e.target.value)}
                    placeholder="e.g. 600"
                    className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-base text-white"
                  />
                </div>
              )}

              <div className="space-y-2 pt-1 text-sm text-slate-300">
                <div className="text-xs font-semibold uppercase text-slate-400">Apply change to</div>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="edit-budget-scope"
                    checked={editBudgetScope === 'this_month_only'}
                    onChange={() => setEditBudgetScope('this_month_only')}
                  />
                  <span>Change this month only ({workspace?.month_label})</span>
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="edit-budget-scope"
                    checked={editBudgetScope === 'this_and_future'}
                    onChange={() => setEditBudgetScope('this_and_future')}
                  />
                  <span>Change this and future months (preserves past history)</span>
                </label>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
              {editingBudgetItem.monthly_budget > 0 || editingBudgetItem.status ? (
                <button
                  type="button"
                  disabled={isSavingBudget}
                  onClick={() => handleSaveCategoryBudget(null, 'removed')}
                  className="text-xs font-semibold text-rose-400 hover:text-rose-300"
                >
                  Remove Budget
                </button>
              ) : (
                <span />
              )}
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setEditingBudgetItem(null)}
                  className="min-h-[40px] px-3.5 rounded-xl text-sm text-slate-400 hover:text-white"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSavingBudget}
                  className="min-h-[40px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold disabled:opacity-50"
                >
                  {isSavingBudget ? 'Saving...' : 'Save Budget'}
                </button>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* Overall Monthly Spending Target Modal */}
      {isOverallModalOpen && (
        <div
          className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-3"
          onClick={() => setIsOverallModalOpen(false)}
        >
          <form
            onSubmit={handleSaveOverallTarget}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl p-5 space-y-4 shadow-2xl"
          >
            <h3 className="text-lg font-bold text-white">Overall Monthly Spending Target</h3>
            <p className="text-xs sm:text-sm text-slate-400">
              Tracked independently from your individual category budgets (the two are never added together).
            </p>
            <div>
              <label className="block text-xs font-semibold text-slate-400 mb-1">Target Amount (AED / month)</label>
              <input
                type="number"
                min="10"
                step="50"
                required
                value={overallTargetInput}
                onChange={(e) => setOverallTargetInput(e.target.value)}
                placeholder="e.g. 8000"
                className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-base text-white"
              />
            </div>
            <div className="space-y-1.5 text-sm text-slate-300">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="radio"
                  checked={overallScope === 'this_month_only'}
                  onChange={() => setOverallScope('this_month_only')}
                />
                <span>This month only</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="radio"
                  checked={overallScope === 'this_and_future'}
                  onChange={() => setOverallScope('this_and_future')}
                />
                <span>This and future months</span>
              </label>
            </div>
            <div className="flex items-center justify-between pt-2 border-t border-slate-800">
              {summary?.overall_target_aed ? (
                <button
                  type="button"
                  onClick={() => handleSaveOverallTarget(null, true)}
                  className="text-xs font-semibold text-rose-400 hover:text-rose-300"
                >
                  Remove Target
                </button>
              ) : (
                <span />
              )}
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setIsOverallModalOpen(false)}
                  className="min-h-[40px] px-3 rounded-xl text-sm text-slate-400"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="min-h-[40px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold"
                >
                  Save Target
                </button>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* Safe Custom Category Reassignment Delete Modal */}
      {deletingCategory && (
        <div
          className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-3"
          onClick={() => setDeletingCategory(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl p-5 space-y-4 shadow-2xl"
          >
            <h3 className="text-lg font-bold text-white">Remove &ldquo;{deletingCategory.name}&rdquo;?</h3>
            <p className="text-sm text-slate-300">
              Your transactions will never be deleted. Choose which category should receive any existing transactions from{' '}
              <strong>{deletingCategory.name}</strong>:
            </p>
            <select
              value={reassignTargetId}
              onChange={(e) => setReassignTargetId(e.target.value)}
              className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
            >
              {categories
                .filter((c) => c.id !== deletingCategory.id)
                .map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
            </select>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setDeletingCategory(null)}
                className="min-h-[40px] px-3.5 rounded-xl text-sm text-slate-400"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmDeleteCategory}
                className="min-h-[40px] px-4 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-sm font-semibold"
              >
                Reassign &amp; Delete
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Suggest My Budget Modal */}
      <SuggestBudgetModal
        isOpen={isSuggestOpen}
        onClose={() => setIsSuggestOpen(false)}
        monthKey={workspace?.month_key || selectedMonth}
        hideAmounts={hideAmounts}
        onApplied={() => {
          loadBudgetsWorkspace();
          if (onCategoriesUpdated) onCategoriesUpdated();
          flashToast('Suggested budgets saved');
        }}
      />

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
          loadBudgetsWorkspace();
        }}
      />
    </div>
  );
}
