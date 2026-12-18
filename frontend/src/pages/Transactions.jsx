import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Search,
  SlidersHorizontal,
  Download,
  MoreVertical,
  Sparkles,
  CheckSquare,
  Square,
  X,
  Plus,
  RotateCcw,
  ChevronLeft,
  ChevronRight,
  Store,
  Split,
  EyeOff,
  Trash2,
  Flag,
  Edit2,
  CalendarClock,
  Tag,
  AlertTriangle,
} from 'lucide-react';
import { api } from '../services/api';
import CategoryBadge from '../components/CategoryBadge';
import DoubleConfirmModal from '../components/DoubleConfirmModal';
import AddCategoryModal from '../components/AddCategoryModal';
import CategorizationReviewModal from '../components/CategorizationReviewModal';
import TransactionDetailDrawer from '../components/TransactionDetailDrawer';
import MerchantHistoryModal from '../components/MerchantHistoryModal';
import { formatAed } from '../utils/dateRange';

const DATE_PRESETS = [
  { id: 'this_month', label: 'This Month' },
  { id: 'last_month', label: 'Last Month' },
  { id: 'last_3_months', label: 'Last 3 Months' },
  { id: 'last_6_months', label: 'Last 6 Months' },
  { id: 'this_year', label: 'This Year' },
  { id: 'all_time', label: 'All Time' },
  { id: 'custom', label: 'Custom Range' },
];

const QUICK_FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'purchases', label: 'Purchases' },
  { id: 'instalments', label: 'Instalments' },
  { id: 'card_payments', label: 'Card Payments' },
  { id: 'merchant_refunds', label: 'Merchant Refunds' },
  { id: 'bank_fees', label: 'Bank Fees' },
  { id: 'needs_review', label: 'Needs Review' },
];

function formatReadableDate(iso) {
  if (!iso) return '—';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

export default function Transactions({
  cards = [],
  categories = [],
  selectedCardId,
  initialFilter = null,
  onClearInitialFilter,
  hideAmounts = false,
  onOpenAccountDataManagement,
  onDataChanged,
}) {
  // Date & filter state
  const [preset, setPreset] = useState('all_time');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [quickFilter, setQuickFilter] = useState('all');
  const [searchInput, setSearchInput] = useState('');
  const [appliedSearch, setAppliedSearch] = useState('');
  const [bankFilter, setBankFilter] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [merchantFilter, setMerchantFilter] = useState('');
  const [minAmount, setMinAmount] = useState('');
  const [maxAmount, setMaxAmount] = useState('');
  const [attributeFilter, setAttributeFilter] = useState('');
  const [onlyUncategorised, setOnlyUncategorised] = useState(false);
  const [onlyPossibleDuplicates, setOnlyPossibleDuplicates] = useState(false);
  const [sortBy, setSortBy] = useState('date_desc');
  const [page, setPage] = useState(1);

  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false);
  const [drilldownLabel, setDrilldownLabel] = useState('');

  // Ledger API payload
  const [ledger, setLedger] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');

  // Selection & bulk recategorisation + confirmation + undo toast
  const [selectMode, setSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [bulkCatId, setBulkCatId] = useState('');
  const [bulkCreateRule, setBulkCreateRule] = useState(true);
  const [showBulkConfirm, setShowBulkConfirm] = useState(false);
  const [isApplyingBulk, setIsApplyingBulk] = useState(false);
  const [undoBanner, setUndoBanner] = useState(null); // { message, batchId }

  // Latest-request-only & AbortController refs (prevents stale financial results)
  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);
  const prevCardIdRef = useRef(selectedCardId);

  // Row menus, detail drawer, merchant history, smart review modal, delete modal
  const [openMenuTxId, setOpenMenuTxId] = useState(null);
  const [detailState, setDetailState] = useState({ txId: null, mode: 'details' });
  const [merchantModalPattern, setMerchantModalPattern] = useState(null);
  const [showReviewModal, setShowReviewModal] = useState(false);
  const [showAddCategoryModal, setShowAddCategoryModal] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);

  // Preserve scroll position when returning from mobile transaction details
  const savedScrollTopRef = useRef(0);

  // Apply drilldown filter from Dashboard / Analytics / Finance
  useEffect(() => {
    if (!initialFilter) return;
    if (initialFilter.categoryId) setCategoryId(String(initialFilter.categoryId));
    if (initialFilter.startDate || initialFilter.endDate) {
      setPreset('custom');
      setStartDate(initialFilter.startDate || '');
      setEndDate(initialFilter.endDate || '');
    }
    if (initialFilter.search) {
      setSearchInput(initialFilter.search);
      setAppliedSearch(initialFilter.search);
    }
    if (initialFilter.transactionType === 'credit') {
      setQuickFilter('card_payments');
    }
    setDrilldownLabel(initialFilter.label || '');
    setPage(1);
  }, [initialFilter]);

  const buildQueryParams = useCallback(
    (overrides = {}) => ({
      preset: overrides.preset ?? preset,
      start_date: (overrides.preset ?? preset) === 'custom' ? (overrides.startDate ?? startDate) : '',
      end_date: (overrides.preset ?? preset) === 'custom' ? (overrides.endDate ?? endDate) : '',
      card_id: selectedCardId || '',
      bank: bankFilter || '',
      category_id: categoryId || '',
      quick_filter: quickFilter || 'all',
      search: appliedSearch || '',
      merchant: merchantFilter || '',
      min_amount: minAmount || '',
      max_amount: maxAmount || '',
      only_uncategorised: onlyUncategorised ? 'true' : '',
      only_possible_duplicates: onlyPossibleDuplicates ? 'true' : '',
      spending_attribute: attributeFilter || '',
      sort_by: sortBy,
      page: overrides.page ?? page,
      page_size: 50,
    }),
    [
      preset,
      startDate,
      endDate,
      selectedCardId,
      bankFilter,
      categoryId,
      quickFilter,
      appliedSearch,
      merchantFilter,
      minAmount,
      maxAmount,
      onlyUncategorised,
      onlyPossibleDuplicates,
      attributeFilter,
      sortBy,
      page,
    ]
  );

  // Clear selected transaction IDs whenever any filter, card, sort, or page changes
  // so hidden transactions can NEVER be silently included in a bulk update.
  useEffect(() => {
    setSelectedIds((prev) => (prev.size > 0 ? new Set() : prev));
    setShowBulkConfirm(false);
  }, [
    selectedCardId,
    preset,
    startDate,
    endDate,
    quickFilter,
    appliedSearch,
    bankFilter,
    categoryId,
    merchantFilter,
    minAmount,
    maxAmount,
    attributeFilter,
    onlyUncategorised,
    onlyPossibleDuplicates,
    sortBy,
    page,
  ]);

  // Clear previously rendered card's ledger immediately when selected card changes
  useEffect(() => {
    if (prevCardIdRef.current !== selectedCardId) {
      prevCardIdRef.current = selectedCardId;
      setLedger(null);
    }
  }, [selectedCardId]);

  const loadLedger = useCallback(
    async (overrides = {}) => {
      const seq = ++requestSeqRef.current;
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {
          // ignore
        }
      }
      const controller = new AbortController();
      abortRef.current = controller;

      setIsLoading(true);
      setError('');
      try {
        const data = await api.getTransactionsLedger(
          buildQueryParams(overrides),
          controller.signal
        );
        if (seq !== requestSeqRef.current) return; // Discard outdated response
        setLedger(data);
        // Prune any selection IDs not present in the currently rendered page
        const visibleSet = new Set((data?.transactions || []).map((t) => t.id));
        setSelectedIds((prev) => {
          if (prev.size === 0) return prev;
          const next = new Set([...prev].filter((id) => visibleSet.has(id)));
          return next.size === prev.size ? prev : next;
        });
      } catch (err) {
        if (err?.name === 'AbortError' || seq !== requestSeqRef.current) return;
        setError(err.message || 'Could not load transactions.');
      } finally {
        if (seq === requestSeqRef.current) {
          setIsLoading(false);
        }
      }
    },
    [buildQueryParams]
  );

  useEffect(() => {
    loadLedger();
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {
          // ignore
        }
      }
    };
  }, [loadLedger]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    setPage(1);
    setAppliedSearch(searchInput.trim());
  };

  const resetAllFilters = () => {
    setPreset('all_time');
    setStartDate('');
    setEndDate('');
    setQuickFilter('all');
    setSearchInput('');
    setAppliedSearch('');
    setBankFilter('');
    setCategoryId('');
    setMerchantFilter('');
    setMinAmount('');
    setMaxAmount('');
    setAttributeFilter('');
    setOnlyUncategorised(false);
    setOnlyPossibleDuplicates(false);
    setSortBy('date_desc');
    setDrilldownLabel('');
    setPage(1);
    if (onClearInitialFilter) onClearInitialFilter();
  };

  const openDetail = (txId, mode = 'details') => {
    const mainEl = document.querySelector('main');
    savedScrollTopRef.current = mainEl ? mainEl.scrollTop : window.scrollY;
    setOpenMenuTxId(null);
    setDetailState({ txId, mode });
  };

  const closeDetail = () => {
    setDetailState({ txId: null, mode: 'details' });
    requestAnimationFrame(() => {
      const mainEl = document.querySelector('main');
      if (mainEl) mainEl.scrollTop = savedScrollTopRef.current;
      else window.scrollTo(0, savedScrollTopRef.current);
    });
  };

  const handleQuickAction = async (tx, action) => {
    setOpenMenuTxId(null);
    if (action === 'details') return openDetail(tx.id, 'details');
    if (action === 'split') return openDetail(tx.id, 'split');
    if (action === 'merchant') return setMerchantModalPattern(tx.merchant_pattern);
    if (action === 'delete') return setDeleteTarget(tx);

    try {
      if (action === 'one_time') {
        await api.updateTransaction(tx.id, {
          spending_attribute: tx.spending_attribute === 'one_time' ? 'regular' : 'one_time',
        });
      } else if (action === 'exclude') {
        await api.updateTransaction(tx.id, {
          exclude_from_analysis: !tx.exclude_from_analysis,
        });
      } else if (action === 'report_dup') {
        await api.updateTransaction(tx.id, {
          exclude_from_analysis: true,
          notes: tx.notes ? `${tx.notes} | Flagged as possible duplicate` : 'Flagged as possible duplicate',
        });
      }
      await loadLedger();
      if (onDataChanged) onDataChanged();
    } catch (err) {
      setError(err.message || 'Could not update transaction.');
    }
  };

  const visibleTxIdSet = new Set((ledger?.transactions || []).map((t) => t.id));
  const visibleSelectedIds = Array.from(selectedIds).filter((id) => visibleTxIdSet.has(id));
  const targetBulkCategory = categories.find((c) => Number(c.id) === Number(bulkCatId)) || null;

  const handleRequestBulkRecategorize = () => {
    if (!bulkCatId || visibleSelectedIds.length === 0) return;
    setShowBulkConfirm(true);
  };

  const handleConfirmBulkRecategorize = async () => {
    if (!bulkCatId || visibleSelectedIds.length === 0) {
      setShowBulkConfirm(false);
      return;
    }
    setIsApplyingBulk(true);
    try {
      const res = await api.bulkUpdateTransactions({
        transaction_ids: visibleSelectedIds,
        category_id: Number(bulkCatId),
        create_rule: bulkCreateRule,
      });
      setShowBulkConfirm(false);
      setSelectedIds(new Set());
      setSelectMode(false);
      setBulkCatId('');
      if (res.batch_id) {
        setUndoBanner({
          message: `Updated ${res.updated_count} ${res.updated_count === 1 ? 'transaction' : 'transactions'}.`,
          batchId: res.batch_id,
        });
      }
      await loadLedger();
      if (onDataChanged) onDataChanged();
    } catch (err) {
      setShowBulkConfirm(false);
      setError(err.message || 'Could not update selected transactions.');
    } finally {
      setIsApplyingBulk(false);
    }
  };

  const handleUndoBatch = async () => {
    if (!undoBanner?.batchId) return;
    try {
      await api.undoAuditBatch(undoBanner.batchId);
      setUndoBanner(null);
      await loadLedger();
      if (onDataChanged) onDataChanged();
    } catch (err) {
      setError(err.message || 'Could not undo last bulk update.');
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    try {
      await api.deleteTransaction(deleteTarget.id);
      setDeleteTarget(null);
      if (detailState.txId === deleteTarget.id) closeDetail();
      await loadLedger();
      if (onDataChanged) onDataChanged();
    } catch (err) {
      setError(err.message || 'Could not delete transaction.');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleExportCsv = () => {
    const params = buildQueryParams();
    delete params.page;
    delete params.page_size;
    delete params.sort_by;
    const cleaned = {};
    Object.entries(params).forEach(([k, v]) => {
      if (v !== '' && v !== null && v !== undefined) cleaned[k] = v;
    });
    window.location.href = api.exportCsvUrl(cleaned);
  };

  const toggleSelect = (id) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const txs = ledger?.transactions || [];
  const summary = ledger?.summary || {};
  const period = ledger?.period || {};
  const quickCounts = ledger?.quick_counts || {};
  const pagination = ledger?.pagination || { page: 1, total_pages: 1, total_count: 0 };
  const parsedChips = ledger?.search?.parsed_chips || [];
  const availableBanks = ledger?.available_banks || [];
  const latestAvail = period.latest_available_month;

  // Group mobile transactions cleanly by date
  const mobileGroups = [];
  const groupMap = new Map();
  txs.forEach((tx) => {
    if (!groupMap.has(tx.date)) {
      const grp = { date: tx.date, items: [] };
      groupMap.set(tx.date, grp);
      mobileGroups.push(grp);
    }
    groupMap.get(tx.date).items.push(tx);
  });

  const hasActiveFilters = Boolean(
    preset !== 'all_time' ||
      quickFilter !== 'all' ||
      appliedSearch ||
      bankFilter ||
      categoryId ||
      merchantFilter ||
      minAmount ||
      maxAmount ||
      attributeFilter ||
      onlyUncategorised ||
      onlyPossibleDuplicates
  );

  return (
    <div className="space-y-5 max-w-7xl mx-auto">
      {/* Header (No duplicated card selector — Navbar owns the global card picker) */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[26px] sm:text-[28px] font-bold text-white tracking-tight">
            Transactions
          </h1>
          <p className="text-[14px] text-slate-400 mt-0.5">
            {isLoading && !ledger ? (
              <span className="inline-block h-4 w-56 rounded bg-slate-800 animate-pulse align-middle" aria-label="Loading transaction count" />
            ) : (
              <>
                {period.label || 'All Time'}
                {period.actual_data_start && period.actual_data_end
                  ? ` · ${formatReadableDate(period.actual_data_start)} – ${formatReadableDate(period.actual_data_end)}`
                  : ''}
                {ledger
                  ? ` · ${summary.transaction_count ?? 0} ${(summary.transaction_count ?? 0) === 1 ? 'transaction' : 'transactions'}`
                  : ''}
              </>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {(quickCounts.needs_review || 0) > 0 && (
            <button
              type="button"
              onClick={() => setShowReviewModal(true)}
              className="inline-flex items-center gap-1.5 min-h-[40px] px-3.5 py-2 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-200 text-[13px] font-semibold transition"
            >
              <Sparkles className="w-4 h-4 text-amber-400" />
              <span>Needs Review ({quickCounts.needs_review})</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setShowAddCategoryModal(true)}
            className="inline-flex items-center gap-1.5 min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold transition"
          >
            <Plus className="w-4 h-4 text-blue-400" />
            <span>New Category</span>
          </button>
          <button
            type="button"
            onClick={handleExportCsv}
            className="inline-flex items-center gap-1.5 min-h-[40px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold transition"
          >
            <Download className="w-4 h-4 text-emerald-400" />
            <span>Export CSV</span>
          </button>
        </div>
      </div>

      {/* Date Filter Presets */}
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {DATE_PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => {
                setPreset(p.id);
                setPage(1);
              }}
              className={`min-h-[36px] px-3.5 py-1.5 rounded-xl text-[13px] font-semibold border transition ${
                preset === p.id
                  ? 'bg-blue-600 text-white border-blue-500'
                  : 'bg-slate-900 text-slate-300 border-slate-800 hover:border-slate-700'
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>

        {preset === 'custom' && (
          <div className="flex flex-wrap items-center gap-2.5 bg-slate-900 border border-slate-800 rounded-xl p-3 text-[13px]">
            <label className="flex items-center gap-2 text-slate-300">
              <span>From</span>
              <input
                type="date"
                value={startDate}
                onChange={(e) => {
                  setStartDate(e.target.value);
                  setPage(1);
                }}
                className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </label>
            <label className="flex items-center gap-2 text-slate-300">
              <span>To</span>
              <input
                type="date"
                value={endDate}
                onChange={(e) => {
                  setEndDate(e.target.value);
                  setPage(1);
                }}
                className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </label>
          </div>
        )}
      </div>

      {/* Dynamic Financial Summary (Skeleton while loading — never flashes AED 0.00) */}
      {isLoading && !ledger ? (
        <section
          className="grid grid-cols-2 lg:grid-cols-4 gap-3.5"
          aria-busy="true"
          aria-label="Loading transaction summary"
        >
          {[0, 1, 2, 3].map((idx) => (
            <div
              key={idx}
              className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-lg space-y-2.5 animate-pulse"
            >
              <div className="h-3.5 w-32 rounded bg-slate-800" />
              <div className="h-7 w-36 rounded bg-slate-800" />
            </div>
          ))}
        </section>
      ) : (
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-lg">
          <span className="text-[13px] font-semibold text-slate-400 block">Purchases After Refunds</span>
          <span className="text-[22px] sm:text-[24px] font-bold text-white tabular-nums block mt-1">
            {formatAed(summary.purchases_after_refunds_aed, hideAmounts)}
          </span>
          {(summary.merchant_refunds_aed || 0) > 0 && (
            <span className="text-[12px] text-emerald-400 block mt-0.5">
              Includes {formatAed(summary.merchant_refunds_aed, hideAmounts)} refunds
            </span>
          )}
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-lg">
          <span className="text-[13px] font-semibold text-slate-400 block">Instalment Charges</span>
          <span className="text-[22px] sm:text-[24px] font-bold text-purple-300 tabular-nums block mt-1">
            {formatAed(summary.instalment_charges_aed, hideAmounts)}
          </span>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-lg">
          <span className="text-[13px] font-semibold text-slate-400 block">Interest &amp; Fees</span>
          <span className="text-[22px] sm:text-[24px] font-bold text-rose-300 tabular-nums block mt-1">
            {formatAed(summary.interest_and_fees_aed, hideAmounts)}
          </span>
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-lg">
          <span className="text-[13px] font-semibold text-slate-400 block">Card Repayments</span>
          <span className="text-[22px] sm:text-[24px] font-bold text-emerald-400 tabular-nums block mt-1">
            {formatAed(summary.card_repayments_aed, hideAmounts)}
          </span>
          <span className="text-[12px] text-slate-500 block mt-0.5">Bill payments (not income)</span>
        </div>
      </section>
      )}

      {/* Undo Banner after bulk recategorisation */}
      {undoBanner && (
        <div className="rounded-2xl bg-emerald-500/10 border border-emerald-500/30 px-4 py-3 flex items-center justify-between gap-3 text-[14px] text-emerald-100">
          <span>{undoBanner.message}</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleUndoBatch}
              className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-amber-300 text-[13px] font-semibold"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Undo</span>
            </button>
            <button
              type="button"
              onClick={() => setUndoBanner(null)}
              className="p-1 text-slate-400 hover:text-white"
              aria-label="Dismiss message"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-2xl bg-rose-500/10 border border-rose-500/30 p-4 text-rose-200 text-[14px] flex flex-wrap items-center justify-between gap-3"
        >
          <span className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
            <span>{error}</span>
          </span>
          <button
            type="button"
            onClick={() => loadLedger()}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-100 text-[13px] font-semibold transition"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {/* Search Bar, Smart Filter Chips & Collapsible Advanced Filters */}
      <section className="space-y-3">
        <form onSubmit={handleSearchSubmit} className="flex flex-col sm:flex-row gap-2.5">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder='Search merchants, notes, or try "Amazon November", "Above 1000", "HSBC dining"...'
              className="w-full min-h-[44px] bg-slate-900 border border-slate-800 focus:border-blue-500 rounded-xl pl-10 pr-10 py-2 text-[14px] text-white placeholder-slate-500 focus:outline-none"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput('');
                  setAppliedSearch('');
                  setPage(1);
                }}
                aria-label="Clear search"
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="submit"
              className="min-h-[44px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold transition"
            >
              Search
            </button>
            <button
              type="button"
              onClick={() => setShowAdvancedFilters((v) => !v)}
              className={`inline-flex items-center gap-1.5 min-h-[44px] px-4 py-2 rounded-xl border text-[14px] font-semibold transition ${
                showAdvancedFilters
                  ? 'bg-slate-800 border-blue-500/50 text-white'
                  : 'bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700'
              }`}
            >
              <SlidersHorizontal className="w-4 h-4" />
              <span>Filters</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setSelectMode((v) => !v);
                setSelectedIds(new Set());
              }}
              className={`inline-flex items-center gap-1.5 min-h-[44px] px-3.5 py-2 rounded-xl border text-[13px] font-semibold transition ${
                selectMode
                  ? 'bg-blue-600/20 border-blue-500 text-blue-200'
                  : 'bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-700'
              }`}
            >
              <CheckSquare className="w-4 h-4" />
              <span>Select</span>
            </button>
          </div>
        </form>

        {/* Visible Smart Search Chips & Active Filter Chips */}
        {(parsedChips.length > 0 || merchantFilter || drilldownLabel || hasActiveFilters) && (
          <div className="flex flex-wrap items-center gap-2 text-[12px]">
            {drilldownLabel && (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-blue-500/15 border border-blue-500/35 text-blue-200 font-semibold">
                {drilldownLabel}
              </span>
            )}
            {parsedChips.map((chip, i) => (
              <span
                key={`${chip.key}-${i}`}
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-indigo-500/15 border border-indigo-500/35 text-indigo-200 font-semibold"
              >
                {chip.label}
                <button
                  type="button"
                  onClick={() => {
                    setSearchInput('');
                    setAppliedSearch('');
                    setPage(1);
                  }}
                  aria-label={`Remove ${chip.label}`}
                  className="hover:text-white"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))}
            {merchantFilter && (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-blue-500/15 border border-blue-500/35 text-blue-200 font-semibold">
                Merchant: {merchantFilter}
                <button type="button" onClick={() => setMerchantFilter('')} aria-label="Remove merchant filter">
                  <X className="w-3 h-3" />
                </button>
              </span>
            )}
            {hasActiveFilters && (
              <button
                type="button"
                onClick={resetAllFilters}
                className="text-slate-400 hover:text-white font-semibold underline underline-offset-2 ml-1"
              >
                Reset filters
              </button>
            )}
          </div>
        )}

        {/* Collapsible Advanced Filters Panel */}
        {showAdvancedFilters && (
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-[13px]">
            <div>
              <label className="block text-slate-400 mb-1">Bank</label>
              <select
                value={bankFilter}
                onChange={(e) => {
                  setBankFilter(e.target.value);
                  setPage(1);
                }}
                className="w-full min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-3 py-1.5 text-white"
              >
                <option value="">All Banks</option>
                {availableBanks.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Category</label>
              <select
                value={categoryId}
                onChange={(e) => {
                  setCategoryId(e.target.value);
                  setPage(1);
                }}
                className="w-full min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-3 py-1.5 text-white"
              >
                <option value="">All Categories</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Min / Max Amount (AED)</label>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  placeholder="Min"
                  value={minAmount}
                  onChange={(e) => {
                    setMinAmount(e.target.value);
                    setPage(1);
                  }}
                  className="w-1/2 min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-2.5 py-1.5 text-white"
                />
                <input
                  type="number"
                  placeholder="Max"
                  value={maxAmount}
                  onChange={(e) => {
                    setMaxAmount(e.target.value);
                    setPage(1);
                  }}
                  className="w-1/2 min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-2.5 py-1.5 text-white"
                />
              </div>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Spending Attribute</label>
              <select
                value={attributeFilter}
                onChange={(e) => {
                  setAttributeFilter(e.target.value);
                  setPage(1);
                }}
                className="w-full min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-3 py-1.5 text-white"
              >
                <option value="">Any Attribute</option>
                <option value="one_time">One-time expenses</option>
                <option value="recurring">Recurring expenses</option>
                <option value="business">Business expenses</option>
                <option value="reimbursable">Reimbursable</option>
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Sort Order</label>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="w-full min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-3 py-1.5 text-white"
              >
                <option value="date_desc">Newest first</option>
                <option value="date_asc">Oldest first</option>
                <option value="amount_desc">Highest amount</option>
                <option value="amount_asc">Lowest amount</option>
                <option value="merchant_asc">Merchant (A–Z)</option>
              </select>
            </div>
            <div className="sm:col-span-2 lg:col-span-3 flex flex-wrap items-end gap-4 pb-1">
              <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={onlyUncategorised}
                  onChange={(e) => {
                    setOnlyUncategorised(e.target.checked);
                    setPage(1);
                  }}
                  className="accent-blue-500"
                />
                <span>Uncategorised only</span>
              </label>
              <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={onlyPossibleDuplicates}
                  onChange={(e) => {
                    setOnlyPossibleDuplicates(e.target.checked);
                    setPage(1);
                  }}
                  className="accent-amber-500"
                />
                <span>Possible duplicates only</span>
              </label>
              {onOpenAccountDataManagement && (
                <button
                  type="button"
                  onClick={onOpenAccountDataManagement}
                  className="ml-auto text-[12px] font-semibold text-slate-400 hover:text-slate-200 underline underline-offset-2"
                >
                  Data Management (Bulk Clear)
                </button>
              )}
            </div>
          </div>
        )}

        {/* Quick Transaction Type Filter Pills */}
        <div className="flex flex-wrap items-center gap-2">
          {QUICK_FILTERS.map((qf) => {
            const hasCount = Boolean(ledger);
            const count = quickCounts[qf.id] ?? 0;
            const active = quickFilter === qf.id;
            return (
              <button
                key={qf.id}
                type="button"
                onClick={() => {
                  setQuickFilter(qf.id);
                  setPage(1);
                }}
                className={`min-h-[38px] px-3.5 py-1.5 rounded-full text-[13px] font-semibold border transition ${
                  active
                    ? 'bg-blue-600 text-white border-blue-500'
                    : 'bg-slate-900 text-slate-300 border-slate-800 hover:border-slate-700'
                }`}
              >
                {hasCount ? `${qf.label} (${count})` : qf.label}
              </button>
            );
          })}
        </div>
      </section>

      {/* Bulk Recategorisation Bar (when Select Mode is active — visible rows only!) */}
      {selectMode && visibleSelectedIds.length > 0 && (
        <div className="bg-blue-950/50 border border-blue-500/35 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3 text-[13px]">
          <span className="font-bold text-white">
            {visibleSelectedIds.length}{' '}
            {visibleSelectedIds.length === 1 ? 'transaction' : 'transactions'} selected on this page
          </span>
          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={bulkCatId}
              onChange={(e) => setBulkCatId(e.target.value)}
              aria-label="Choose category for selected transactions"
              className="min-h-[38px] bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-white"
            >
              <option value="">Choose category...</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={bulkCreateRule}
                onChange={(e) => setBulkCreateRule(e.target.checked)}
                className="accent-blue-500"
              />
              <span>Remember rule for future</span>
            </label>
            <button
              type="button"
              disabled={!bulkCatId}
              onClick={handleRequestBulkRecategorize}
              className="min-h-[38px] px-4 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold disabled:opacity-45"
            >
              Apply Category
            </button>
          </div>
        </div>
      )}

      {/* Main Content: Empty State vs Desktop Sticky Table + Mobile Activity List */}
      {isLoading ? (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-12 text-center text-[15px] text-slate-400">
          Loading transactions...
        </div>
      ) : txs.length === 0 ? (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-8 sm:p-10 text-center space-y-4">
          <p className="text-[17px] font-bold text-white">No transactions match your current filters</p>
          <p className="text-[14px] text-slate-400 max-w-md mx-auto">
            {preset === 'this_month' && latestAvail
              ? `No current-month transactions have been imported yet. Your latest statement data is from ${latestAvail.label}.`
              : 'Try broadening your date range, clearing a filter chip, or searching for another merchant.'}
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2.5">
            {preset === 'this_month' && latestAvail && (
              <button
                type="button"
                onClick={() => {
                  setPreset('custom');
                  setStartDate(latestAvail.start_date);
                  setEndDate(latestAvail.end_date);
                  setPage(1);
                }}
                className="min-h-[42px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold"
              >
                View Latest Available Month ({latestAvail.label})
              </button>
            )}
            <button
              type="button"
              onClick={resetAllFilters}
              className="min-h-[42px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[14px] font-semibold"
            >
              Reset All Filters
            </button>
          </div>
        </div>
      ) : (
        <>
          {/* DESKTOP STICKY TABLE (>= md) — Clean 6 Columns, Zero Technical Clutter, Zero Exposed Trash Icons */}
          <div className="hidden md:block bg-slate-900 border border-slate-800 rounded-2xl shadow-xl overflow-hidden">
            <div className="max-h-[680px] overflow-auto">
              <table className="w-full text-left text-[14px]">
                <thead className="bg-slate-950/95 sticky top-0 z-10 text-slate-400 text-[12px] uppercase tracking-wider border-b border-slate-800 backdrop-blur-sm">
                  <tr>
                    {selectMode && <th className="px-3 py-3.5 w-10 text-center">Sel</th>}
                    <th className="px-4 py-3.5 whitespace-nowrap">Date</th>
                    <th className="px-4 py-3.5">Merchant</th>
                    <th className="px-4 py-3.5 whitespace-nowrap">Card</th>
                    <th className="px-4 py-3.5 whitespace-nowrap">Category</th>
                    <th className="px-4 py-3.5 text-right whitespace-nowrap">Amount</th>
                    <th className="px-3 py-3.5 w-12 text-right">More</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {txs.map((tx) => {
                    const isCredit = tx.display_sign === '+';
                    const isSelected = selectedIds.has(tx.id);
                    return (
                      <tr
                        key={tx.id}
                        onClick={() => (selectMode ? toggleSelect(tx.id) : openDetail(tx.id, 'details'))}
                        className={`cursor-pointer transition ${
                          isSelected
                            ? 'bg-blue-900/20'
                            : tx.exclude_from_analysis
                            ? 'opacity-55 hover:bg-slate-800/40'
                            : 'hover:bg-slate-800/40'
                        }`}
                      >
                        {selectMode && (
                          <td
                            className="px-3 py-3.5 text-center"
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleSelect(tx.id);
                            }}
                          >
                            {isSelected ? (
                              <CheckSquare className="w-4 h-4 text-blue-400 mx-auto" />
                            ) : (
                              <Square className="w-4 h-4 text-slate-600 mx-auto" />
                            )}
                          </td>
                        )}
                        <td className="px-4 py-3.5 whitespace-nowrap text-slate-300 text-[13px]">
                          {formatReadableDate(tx.date)}
                        </td>
                        <td className="px-4 py-3.5 max-w-[340px]">
                          <div className="flex items-center gap-2 min-w-0">
                            <span className="font-semibold text-white text-[15px] truncate">
                              {tx.display_merchant}
                            </span>
                            {tx.instalment_info && (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-purple-500/15 text-purple-300 border border-purple-500/30 shrink-0">
                                <CalendarClock className="w-3 h-3" />
                                EMI
                              </span>
                            )}
                            {tx.splits?.length >= 2 && (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 shrink-0">
                                <Split className="w-3 h-3" />
                                Split
                              </span>
                            )}
                            {tx.is_possible_duplicate && (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30 shrink-0">
                                <AlertTriangle className="w-3 h-3" />
                                Duplicate?
                              </span>
                            )}
                            {tx.exclude_from_analysis && (
                              <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-800 text-slate-400 shrink-0">
                                Excluded
                              </span>
                            )}
                          </div>
                          {tx.notes && (
                            <p className="text-[12px] text-slate-400 truncate mt-0.5">{tx.notes}</p>
                          )}
                        </td>
                        <td className="px-4 py-3.5 whitespace-nowrap text-[13px] text-slate-300">
                          {tx.card_bank || tx.card_name}{' '}
                          <span className="font-mono text-slate-400">•••• {tx.card_last4}</span>
                        </td>
                        <td className="px-4 py-3.5 whitespace-nowrap">
                          <CategoryBadge
                            name={tx.category_name}
                            color={tx.category_color}
                            icon={tx.category_icon}
                          />
                        </td>
                        <td className="px-4 py-3.5 whitespace-nowrap text-right">
                          <div
                            className={`font-mono font-bold text-[15px] tabular-nums ${
                              isCredit ? 'text-emerald-400' : 'text-white'
                            }`}
                          >
                            {hideAmounts ? 'AED •••••' : `${tx.display_sign}${formatAed(tx.amount)}`}
                          </div>
                          {isCredit && (
                            <span className="text-[11px] font-medium text-emerald-300/80 block">
                              {tx.financial_type_label}
                            </span>
                          )}
                        </td>
                        <td
                          className="px-3 py-3.5 text-right relative"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <button
                            type="button"
                            aria-label={`More options for ${tx.display_merchant}`}
                            onClick={() =>
                              setOpenMenuTxId(openMenuTxId === tx.id ? null : tx.id)
                            }
                            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
                          >
                            <MoreVertical className="w-4 h-4" />
                          </button>

                          {openMenuTxId === tx.id && (
                            <div className="absolute right-3 mt-1 w-52 bg-slate-950 border border-slate-700 rounded-xl shadow-2xl py-1.5 z-30 text-[13px] text-left">
                              <button
                                type="button"
                                onClick={() => handleQuickAction(tx, 'details')}
                                className="w-full px-3.5 py-2 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                              >
                                <Edit2 className="w-3.5 h-3.5 text-blue-400" />
                                <span>View Details &amp; Edit</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => handleQuickAction(tx, 'merchant')}
                                className="w-full px-3.5 py-2 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                              >
                                <Store className="w-3.5 h-3.5 text-emerald-400" />
                                <span>Merchant History</span>
                              </button>
                              {tx.transaction_type === 'debit' && tx.financial_type === 'purchase' && (
                                <button
                                  type="button"
                                  onClick={() => handleQuickAction(tx, 'split')}
                                  className="w-full px-3.5 py-2 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                                >
                                  <Split className="w-3.5 h-3.5 text-indigo-400" />
                                  <span>Split Transaction</span>
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => handleQuickAction(tx, 'one_time')}
                                className="w-full px-3.5 py-2 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                              >
                                <Tag className="w-3.5 h-3.5 text-amber-400" />
                                <span>
                                  {tx.spending_attribute === 'one_time' ? 'Mark as Regular' : 'Mark as One-Time'}
                                </span>
                              </button>
                              <button
                                type="button"
                                onClick={() => handleQuickAction(tx, 'exclude')}
                                className="w-full px-3.5 py-2 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                              >
                                <EyeOff className="w-3.5 h-3.5 text-slate-400" />
                                <span>
                                  {tx.exclude_from_analysis ? 'Include in Analysis' : 'Exclude from Analysis'}
                                </span>
                              </button>
                              <button
                                type="button"
                                onClick={() => handleQuickAction(tx, 'report_dup')}
                                className="w-full px-3.5 py-2 text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                              >
                                <Flag className="w-3.5 h-3.5 text-amber-300" />
                                <span>Report Duplicate</span>
                              </button>
                              <div className="my-1 border-t border-slate-800" />
                              <button
                                type="button"
                                onClick={() => handleQuickAction(tx, 'delete')}
                                className="w-full px-3.5 py-2 text-rose-400 hover:bg-rose-500/10 flex items-center gap-2"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                                <span>Delete Transaction</span>
                              </button>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* MOBILE BANKING-STYLE DATE-GROUPED ACTIVITY LIST (< md) */}
          <div className="md:hidden space-y-4">
            {mobileGroups.map((grp) => (
              <div key={grp.date} className="space-y-2">
                <h3 className="text-[13px] font-bold text-slate-400 px-1">
                  {formatReadableDate(grp.date)}
                </h3>
                <div className="bg-slate-900 border border-slate-800 rounded-2xl divide-y divide-slate-800 overflow-hidden">
                  {grp.items.map((tx) => {
                    const isCredit = tx.display_sign === '+';
                    const isSelected = selectedIds.has(tx.id);
                    return (
                      <button
                        key={tx.id}
                        type="button"
                        onClick={() => (selectMode ? toggleSelect(tx.id) : openDetail(tx.id, 'details'))}
                        className={`w-full text-left px-4 py-3.5 flex items-center justify-between gap-3 transition ${
                          isSelected ? 'bg-blue-900/20' : 'active:bg-slate-800/60'
                        }`}
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          {selectMode ? (
                            isSelected ? (
                              <CheckSquare className="w-5 h-5 text-blue-400 shrink-0" />
                            ) : (
                              <Square className="w-5 h-5 text-slate-600 shrink-0" />
                            )
                          ) : (
                            <span
                              className="w-9 h-9 rounded-xl flex items-center justify-center text-[13px] font-bold text-white shrink-0"
                              style={{ backgroundColor: `${tx.category_color || '#3b82f6'}28`, border: `1px solid ${tx.category_color || '#3b82f6'}55` }}
                            >
                              {(tx.display_merchant || '?').slice(0, 1).toUpperCase()}
                            </span>
                          )}
                          <div className="min-w-0">
                            <span className="text-[15px] font-semibold text-white block truncate">
                              {tx.display_merchant}
                            </span>
                            <span className="text-[12px] text-slate-400 block truncate">
                              {tx.category_name} · •••• {tx.card_last4}
                            </span>
                          </div>
                        </div>
                        <div className="text-right shrink-0">
                          <span
                            className={`font-mono font-bold text-[15px] tabular-nums block ${
                              isCredit ? 'text-emerald-400' : 'text-white'
                            }`}
                          >
                            {hideAmounts ? 'AED •••••' : `${tx.display_sign}${formatAed(tx.amount)}`}
                          </span>
                          {isCredit && (
                            <span className="text-[11px] text-emerald-300/80 block">
                              {tx.financial_type_label}
                            </span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>

          {/* Pagination */}
          {pagination.total_pages > 1 && (
            <div className="flex items-center justify-between gap-3 pt-1 text-[13px] text-slate-400">
              <span>
                Page <strong className="text-white">{pagination.page}</strong> of{' '}
                <strong className="text-white">{pagination.total_pages}</strong> ({pagination.total_count} total)
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={pagination.page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="inline-flex items-center gap-1 min-h-[38px] px-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-slate-200 disabled:opacity-40"
                >
                  <ChevronLeft className="w-4 h-4" />
                  <span>Previous</span>
                </button>
                <button
                  type="button"
                  disabled={pagination.page >= pagination.total_pages}
                  onClick={() => setPage((p) => Math.min(pagination.total_pages, p + 1))}
                  className="inline-flex items-center gap-1 min-h-[38px] px-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-slate-200 disabled:opacity-40"
                >
                  <span>Next</span>
                  <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          )}
        </>
      )}

      {/* Transaction Details Drawer (Desktop Side Panel / Mobile Full Screen) */}
      <TransactionDetailDrawer
        txId={detailState.txId}
        initialMode={detailState.mode}
        categories={categories}
        hideAmounts={hideAmounts}
        onClose={closeDetail}
        onUpdated={() => {
          loadLedger();
          if (onDataChanged) onDataChanged();
        }}
        onOpenMerchantHistory={(pat) => {
          closeDetail();
          setMerchantModalPattern(pat);
        }}
        onRequestDelete={(tx) => setDeleteTarget(tx)}
      />

      {/* Merchant History Modal */}
      <MerchantHistoryModal
        merchantPattern={merchantModalPattern}
        categories={categories}
        hideAmounts={hideAmounts}
        onClose={() => setMerchantModalPattern(null)}
        onFilterByMerchant={(pat) => {
          setMerchantFilter(pat);
          setPage(1);
        }}
        onUpdated={() => {
          loadLedger();
          if (onDataChanged) onDataChanged();
        }}
      />

      {/* Smart Categorisation Assistant (Needs Review) */}
      <CategorizationReviewModal
        isOpen={showReviewModal}
        onClose={() => setShowReviewModal(false)}
        categories={categories}
        cardId={selectedCardId}
        dateRange={{ preset, startDate, endDate }}
        hideAmounts={hideAmounts}
        onApplied={() => {
          loadLedger();
          if (onDataChanged) onDataChanged();
        }}
      />

      {/* Quick Add Custom Category Modal */}
      <AddCategoryModal
        isOpen={showAddCategoryModal}
        onClose={() => setShowAddCategoryModal(false)}
        onSaved={() => {
          if (onDataChanged) onDataChanged();
        }}
      />

      {/* Bulk Category Change Confirmation Modal */}
      {showBulkConfirm && targetBulkCategory && visibleSelectedIds.length > 0 && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="bulk-confirm-title"
        >
          <div className="w-full max-w-md bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl p-5 space-y-4">
            <h2 id="bulk-confirm-title" className="text-base sm:text-lg font-bold text-white">
              Update {visibleSelectedIds.length} selected{' '}
              {visibleSelectedIds.length === 1 ? 'transaction' : 'transactions'} to{' '}
              {targetBulkCategory.name}?
            </h2>
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              Only the {visibleSelectedIds.length} currently visible selected{' '}
              {visibleSelectedIds.length === 1 ? 'transaction' : 'transactions'} will be updated.
              You can reverse this change immediately using Undo.
            </p>
            {bulkCreateRule && (
              <div className="rounded-xl bg-amber-500/10 border border-amber-500/35 p-3 text-xs text-amber-100 flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <span>
                  <strong>Permanent merchant rule enabled:</strong> Future matching transactions
                  from these merchants (and unreviewed past matches) will also be categorised as{' '}
                  <strong>{targetBulkCategory.name}</strong>.
                </span>
              </div>
            )}
            <div className="flex items-center justify-end gap-2.5 pt-2">
              <button
                type="button"
                disabled={isApplyingBulk}
                onClick={() => setShowBulkConfirm(false)}
                className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm font-semibold transition"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={isApplyingBulk}
                onClick={handleConfirmBulkRecategorize}
                className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold disabled:opacity-50 transition"
              >
                {isApplyingBulk ? 'Updating...' : 'Update'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 2-Step Protected Delete Confirmation Modal */}
      <DoubleConfirmModal
        isOpen={Boolean(deleteTarget)}
        title="Delete Transaction Permanently?"
        description={
          deleteTarget
            ? `You are about to permanently delete "${deleteTarget.display_merchant}" (${formatAed(deleteTarget.amount)} on ${formatReadableDate(deleteTarget.date)}). Deleting an imported bank transaction can cause analytics to differ from your statement. Consider using "Exclude from Analysis" instead.`
            : ''
        }
        finalWarning={
          deleteTarget
            ? `Final confirmation: Permanently delete "${deleteTarget.display_merchant}" (${formatAed(deleteTarget.amount)})? This cannot be undone and will not affect similar transactions.`
            : ''
        }
        confirmLabel="Yes, Delete Permanently"
        isProcessing={isDeleting}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
