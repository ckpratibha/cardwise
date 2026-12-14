import React, { useState, useEffect } from 'react';
import {
  Search,
  Filter,
  Download,
  Trash2,
  Edit,
  Tag,
  CheckSquare,
  Square,
  Sparkles,
  ArrowUpDown,
  Check,
  X,
  CreditCard as CardIcon,
  CalendarClock,
  Plus,
} from 'lucide-react';
import { api } from '../services/api';
import CategoryBadge from '../components/CategoryBadge';
import DoubleConfirmModal from '../components/DoubleConfirmModal';
import AddCategoryModal from '../components/AddCategoryModal';
import { isInstallmentTransaction, extractInstallmentProgress } from '../utils/installments';

export default function Transactions({
  cards = [],
  categories = [],
  selectedCardId,
  setSelectedCardId,
  onDataChanged,
}) {
  const [transactions, setTransactions] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [selectedCategoryId, setSelectedCategoryId] = useState('');
  const [transactionType, setTransactionType] = useState('');
  const [selectedTxIds, setSelectedTxIds] = useState(new Set());
  const [bulkCategoryId, setBulkCategoryId] = useState('');
  const [bulkCreateRule, setBulkCreateRule] = useState(true);

  // Editing state for individual row category
  const [editingTxId, setEditingTxId] = useState(null);
  const [editCatId, setEditCatId] = useState('');
  const [editCreateRule, setEditCreateRule] = useState(true);

  // Quick Add Custom Category Modal ('row' | 'bulk' | 'header' | null)
  const [addCatTarget, setAddCatTarget] = useState(null);

  // Double-confirmation modal state for destructive deletions
  const [deleteModal, setDeleteModal] = useState({
    isOpen: false,
    mode: null, // 'single' | 'selected' | 'all'
    tx: null,
  });
  const [isDeleting, setIsDeleting] = useState(false);

  const activeCard = cards.find((c) => Number(c.id) === Number(selectedCardId));

  useEffect(() => {
    loadTransactions();
  }, [selectedCardId, selectedCategoryId, transactionType]);

  const loadTransactions = async () => {
    setIsLoading(true);
    try {
      const data = await api.getTransactions({
        card_id: selectedCardId || '',
        category_id: selectedCategoryId || '',
        transaction_type: transactionType || '',
        search: search || '',
        limit: 1000,
      });
      setTransactions(data);
    } catch (err) {
      console.error(err);
    } finally {
      setIsLoading(false);
    }
  };

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    loadTransactions();
  };

  const handleToggleSelectAll = () => {
    if (selectedTxIds.size === transactions.length) {
      setSelectedTxIds(new Set());
    } else {
      setSelectedTxIds(new Set(transactions.map((t) => t.id)));
    }
  };

  const handleToggleSelectOne = (id) => {
    const next = new Set(selectedTxIds);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelectedTxIds(next);
  };

  const handleBulkRecategorize = async () => {
    if (!bulkCategoryId || selectedTxIds.size === 0) return;
    try {
      await api.bulkUpdateTransactions({
        transaction_ids: Array.from(selectedTxIds),
        category_id: Number(bulkCategoryId),
        create_rule: bulkCreateRule,
      });
      setSelectedTxIds(new Set());
      setBulkCategoryId('');
      loadTransactions();
    } catch (err) {
      alert(err.message || 'Bulk recategorize failed');
    }
  };

  const handleSaveRowCategory = async (txId) => {
    if (!editCatId) {
      setEditingTxId(null);
      return;
    }
    try {
      await api.updateTransaction(txId, {
        category_id: Number(editCatId),
        create_rule: editCreateRule,
      });
      setEditingTxId(null);
      loadTransactions();
    } catch (err) {
      alert(err.message || 'Failed to update transaction category');
    }
  };

  const requestDeleteSingle = (tx) => {
    setDeleteModal({ isOpen: true, mode: 'single', tx });
  };

  const requestDeleteSelected = () => {
    if (selectedTxIds.size === 0) return;
    setDeleteModal({ isOpen: true, mode: 'selected', tx: null });
  };

  const requestDeleteAll = () => {
    if (transactions.length === 0) return;
    setDeleteModal({ isOpen: true, mode: 'all', tx: null });
  };

  const executeConfirmedDelete = async () => {
    setIsDeleting(true);
    try {
      if (deleteModal.mode === 'single' && deleteModal.tx) {
        await api.deleteTransaction(deleteModal.tx.id);
        setSelectedTxIds((prev) => {
          const next = new Set(prev);
          next.delete(deleteModal.tx.id);
          return next;
        });
      } else if (deleteModal.mode === 'selected') {
        await api.bulkDeleteTransactions(Array.from(selectedTxIds));
        setSelectedTxIds(new Set());
      } else if (deleteModal.mode === 'all') {
        await api.clearAllTransactions(selectedCardId || null);
        setSelectedTxIds(new Set());
      }
      setDeleteModal({ isOpen: false, mode: null, tx: null });
      await loadTransactions();
      if (onDataChanged) onDataChanged();
    } catch (err) {
      alert(err.message || 'Failed to delete transactions');
    } finally {
      setIsDeleting(false);
    }
  };

  const getDeleteModalCopy = () => {
    if (deleteModal.mode === 'single' && deleteModal.tx) {
      return {
        title: 'Delete Transaction?',
        description: `You are about to delete "${deleteModal.tx.description}" (AED ${Number(deleteModal.tx.amount).toFixed(2)} on ${deleteModal.tx.date}).`,
        finalWarning: `Confirm permanent deletion of "${deleteModal.tx.description}" (AED ${Number(deleteModal.tx.amount).toFixed(2)}). This cannot be undone.`,
        confirmLabel: 'Yes, Delete Transaction',
      };
    }
    if (deleteModal.mode === 'selected') {
      return {
        title: `Delete ${selectedTxIds.size} Selected Transactions?`,
        description: `You are about to permanently remove ${selectedTxIds.size} selected transactions from your ledger.`,
        finalWarning: `All ${selectedTxIds.size} selected transactions will be permanently erased and balances will be recalculated.`,
        confirmLabel: `Yes, Delete ${selectedTxIds.size} Transactions`,
      };
    }
    const scopeText = activeCard
      ? `${activeCard.bank} - ${activeCard.name} (*${activeCard.last4})`
      : 'ALL credit cards';
    return {
      title: activeCard ? `Delete All Transactions for ${activeCard.name}?` : 'Delete ALL Transactions?',
      description: `You are about to delete the entire transaction history and statement import records for ${scopeText}. Use this if statements were imported wrongly and you want a clean slate.`,
      finalWarning: `This will permanently erase ALL transactions and statement imports for ${scopeText}. This action cannot be undone.`,
      confirmLabel: 'Yes, Permanently Delete All',
    };
  };

  const handleExportCsv = () => {
    const params = {};
    if (selectedCardId) params.card_id = selectedCardId;
    if (selectedCategoryId) params.category_id = selectedCategoryId;
    window.location.href = api.exportCsvUrl(params);
  };

  const isInst = (tx) =>
    isInstallmentTransaction(tx.description) ||
    String(tx.category_name || '').toLowerCase() === 'installments';
  const installmentTransactions = transactions.filter(isInst);
  const regularTransactions = transactions.filter((tx) => !isInst(tx));
  const totalInstallmentAmount = installmentTransactions.reduce(
    (sum, tx) => sum + (Number(tx.amount) || 0),
    0
  );

  const renderTransactionRow = (tx, isInstallment = false) => {
    const isSelected = selectedTxIds.has(tx.id);
    const isEditing = editingTxId === tx.id;
    const progress = isInstallment ? extractInstallmentProgress(tx.description) : null;

    return (
      <tr
        key={tx.id}
        className={`group transition ${
          isSelected
            ? 'bg-blue-900/15'
            : isInstallment
            ? 'hover:bg-purple-900/20'
            : 'hover:bg-slate-800/40'
        }`}
      >
        <td className="px-4 py-3">
          <button
            onClick={() => handleToggleSelectOne(tx.id)}
            className="text-slate-400 hover:text-white"
          >
            {isSelected ? (
              <CheckSquare className="w-4 h-4 text-blue-400" />
            ) : (
              <Square className="w-4 h-4" />
            )}
          </button>
        </td>
        <td className="px-4 py-3 text-slate-400 font-mono whitespace-nowrap">
          {tx.date}
        </td>
        <td className="px-4 py-3 whitespace-nowrap text-slate-300 font-medium">
          {tx.card_name} <span className="text-slate-500 font-mono">(*{tx.card_last4})</span>
        </td>
        <td className="px-4 py-3 text-white font-medium max-w-sm">
          <div className="flex items-center gap-2">
            <span className="truncate">{tx.description}</span>
            {progress && (
              <span className="shrink-0 px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-500/20 text-purple-300 border border-purple-500/30 font-mono">
                EMI {progress.label}
              </span>
            )}
          </div>
          {tx.notes && (
            <span className="block text-[10px] text-slate-500 truncate font-mono">
              {tx.notes}
            </span>
          )}
        </td>
        <td className="px-4 py-3 whitespace-nowrap">
          {isEditing ? (
            <div className="space-y-1.5">
              <div className="flex items-center gap-1.5">
                <select
                  value={editCatId}
                  onChange={(e) => {
                    if (e.target.value === '__new__') {
                      setAddCatTarget('row');
                    } else {
                      setEditCatId(e.target.value);
                    }
                  }}
                  className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-xs text-white focus:outline-none"
                >
                  <option value="">Select category</option>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                  <option value="__new__">+ Create New Category...</option>
                </select>
                <button
                  onClick={() => handleSaveRowCategory(tx.id)}
                  className="p-1 rounded bg-blue-600 hover:bg-blue-500 text-white"
                  title="Save"
                >
                  <Check className="w-3.5 h-3.5" />
                </button>
                <button
                  onClick={() => setEditingTxId(null)}
                  className="p-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-400"
                  title="Cancel"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              <label className="flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={editCreateRule}
                  onChange={(e) => setEditCreateRule(e.target.checked)}
                  className="rounded bg-slate-800 border-slate-700 text-blue-600 focus:ring-0"
                />
                <span>Remember merchant</span>
              </label>
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <CategoryBadge
                name={tx.category_name}
                color={tx.category_color}
                icon={tx.category_icon}
              />
              <button
                onClick={() => {
                  setEditingTxId(tx.id);
                  setEditCatId(tx.category_id || '');
                }}
                className="opacity-0 group-hover:opacity-100 text-slate-500 hover:text-slate-300 p-1"
                title="Recategorize"
              >
                <Edit className="w-3 h-3" />
              </button>
            </div>
          )}
        </td>
        <td
          className={`px-4 py-3 text-right font-mono font-bold whitespace-nowrap ${
            tx.transaction_type === 'credit'
              ? 'text-emerald-400'
              : isInstallment
              ? 'text-purple-300'
              : 'text-white'
          }`}
        >
          {tx.transaction_type === 'credit' ? '-' : '+'}AED {tx.amount.toFixed(2)}
        </td>
        <td className="px-4 py-3 text-right whitespace-nowrap">
          <button
            onClick={() => requestDeleteSingle(tx)}
            className="p-1.5 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition"
            title="Delete transaction"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </td>
      </tr>
    );
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Transactions Ledger</h1>
          <p className="text-slate-400 text-sm mt-1">
            Search, filter, and recategorize transactions across all your imported statements.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => setAddCatTarget('header')}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition"
          >
            <Plus className="w-3.5 h-3.5 text-blue-400" />
            <span>New Category</span>
          </button>
          {transactions.length > 0 && (
            <button
              onClick={requestDeleteAll}
              className="flex items-center gap-2 px-4 py-2 rounded-xl bg-red-500/10 hover:bg-red-500/20 border border-red-500/30 text-red-400 hover:text-red-300 text-xs font-semibold transition active:scale-95"
              title="Delete entire imported transaction list (requires double confirmation)"
            >
              <Trash2 className="w-4 h-4" />
              <span>
                {activeCard ? `Delete All (${activeCard.name})` : 'Delete All Transactions'}
              </span>
            </button>
          )}
          <button
            onClick={handleExportCsv}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition active:scale-95"
          >
            <Download className="w-4 h-4 text-blue-400" />
            <span>Export to CSV</span>
          </button>
        </div>
      </div>

      {/* Filter Bar */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-xl space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {/* Search box */}
          <form onSubmit={handleSearchSubmit} className="relative">
            <input
              type="text"
              placeholder="Search merchant, notes..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-xl pl-9 pr-4 py-2 text-xs text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          </form>

          {/* Card filter */}
          <div>
            <select
              value={selectedCardId || ''}
              onChange={(e) => setSelectedCardId(e.target.value ? Number(e.target.value) : '')}
              className="w-full bg-slate-800 border border-slate-700 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
            >
              <option value="">All Cards</option>
              {cards.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.bank} - {c.name} (*{c.last4})
                </option>
              ))}
            </select>
          </div>

          {/* Category filter */}
          <div>
            <select
              value={selectedCategoryId}
              onChange={(e) => setSelectedCategoryId(e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
            >
              <option value="">All Categories</option>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          {/* Type filter */}
          <div>
            <select
              value={transactionType}
              onChange={(e) => setTransactionType(e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
            >
              <option value="">All Types (Debits & Credits)</option>
              <option value="debit">Debits Only (Expenses)</option>
              <option value="credit">Credits Only (Payments/Refunds)</option>
            </select>
          </div>
        </div>

        {/* Bulk Actions Banner (appears when rows selected) */}
        {selectedTxIds.size > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 p-3 bg-blue-600/10 border border-blue-500/30 rounded-xl">
            <span className="text-xs font-semibold text-blue-300">
              {selectedTxIds.size} transactions selected
            </span>
            <div className="flex flex-wrap items-center gap-3">
              <select
                value={bulkCategoryId}
                onChange={(e) => {
                  if (e.target.value === '__new__') {
                    setAddCatTarget('bulk');
                  } else {
                    setBulkCategoryId(e.target.value);
                  }
                }}
                className="bg-slate-800 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none"
              >
                <option value="">Choose Category...</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
                <option value="__new__">+ Create New Category...</option>
              </select>

              <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={bulkCreateRule}
                  onChange={(e) => setBulkCreateRule(e.target.checked)}
                  className="rounded bg-slate-800 border-slate-700 text-blue-600 focus:ring-0"
                />
                <span>Remember merchant rules</span>
              </label>

              <button
                type="button"
                onClick={handleBulkRecategorize}
                disabled={!bulkCategoryId}
                className="px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold text-xs shadow transition disabled:opacity-50"
              >
                Apply Category
              </button>

              <button
                type="button"
                onClick={requestDeleteSelected}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-red-600/90 hover:bg-red-500 text-white font-semibold text-xs shadow transition"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Delete Selected ({selectedTxIds.size})</span>
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Installment Plans & EMIs Section (Displayed separately when present) */}
      {!isLoading && installmentTransactions.length > 0 && (
        <div className="bg-slate-900 border border-purple-500/30 rounded-2xl shadow-xl overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 bg-purple-950/30 border-b border-purple-500/20">
            <div className="flex items-center gap-2.5">
              <div className="p-1.5 rounded-lg bg-purple-500/15 text-purple-300 border border-purple-500/30">
                <CalendarClock className="w-4 h-4" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-bold text-white">Installment Plans &amp; EMIs</h2>
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-500/20 text-purple-300 border border-purple-500/30">
                    {installmentTransactions.length}{' '}
                    {installmentTransactions.length === 1 ? 'item' : 'items'}
                  </span>
                </div>
                <p className="text-[11px] text-slate-400">
                  Monthly installment plan charges separated from regular spending
                </p>
              </div>
            </div>
            <div className="text-right">
              <span className="block text-[10px] font-semibold uppercase tracking-wider text-purple-300">
                Total Installments
              </span>
              <span className="text-sm font-mono font-bold text-white">
                AED {totalInstallmentAmount.toLocaleString('en-US', { minimumFractionDigits: 2 })}
              </span>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-800/80 text-slate-400 font-semibold border-b border-slate-700 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="px-4 py-3 w-8"></th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Card</th>
                  <th className="px-4 py-3">Installment Plan / Description</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3 text-right">Amount</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {installmentTransactions.map((tx) => renderTransactionRow(tx, true))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Regular Transactions Ledger Table */}
      {(isLoading || transactions.length === 0 || regularTransactions.length > 0) && (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl shadow-xl overflow-hidden">
          {!isLoading && installmentTransactions.length > 0 && regularTransactions.length > 0 && (
            <div className="flex items-center justify-between px-5 py-3 bg-slate-800/40 border-b border-slate-800">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Regular Transactions ({regularTransactions.length})
              </h2>
            </div>
          )}
          {isLoading ? (
            <div className="p-12 text-center text-xs text-slate-500">Loading transactions...</div>
          ) : transactions.length === 0 ? (
            <div className="p-12 text-center text-xs text-slate-500">
              No transactions found matching your filters.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-800/80 text-slate-400 font-semibold border-b border-slate-700 uppercase tracking-wider text-[10px]">
                  <tr>
                    <th className="px-4 py-3 w-8">
                      <button
                        onClick={handleToggleSelectAll}
                        className="text-slate-400 hover:text-white"
                      >
                        {selectedTxIds.size === transactions.length ? (
                          <CheckSquare className="w-4 h-4 text-blue-400" />
                        ) : (
                          <Square className="w-4 h-4" />
                        )}
                      </button>
                    </th>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Card</th>
                    <th className="px-4 py-3">Merchant / Description</th>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3 text-right">Amount</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {regularTransactions.map((tx) => renderTransactionRow(tx, false))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* 2-Step Double Confirmation Modal */}
      {(() => {
        const copy = getDeleteModalCopy();
        return (
          <DoubleConfirmModal
            isOpen={deleteModal.isOpen}
            title={copy.title}
            description={copy.description}
            finalWarning={copy.finalWarning}
            confirmLabel={copy.confirmLabel}
            isProcessing={isDeleting}
            onCancel={() => setDeleteModal({ isOpen: false, mode: null, tx: null })}
            onConfirm={executeConfirmedDelete}
          />
        );
      })()}
      {/* Quick Add Custom Category Modal */}
      <AddCategoryModal
        isOpen={Boolean(addCatTarget)}
        onClose={() => setAddCatTarget(null)}
        onSaved={async (created) => {
          if (onDataChanged) await onDataChanged();
          if (created?.id) {
            if (addCatTarget === 'row') setEditCatId(String(created.id));
            else if (addCatTarget === 'bulk') setBulkCategoryId(String(created.id));
          }
        }}
      />
    </div>
  );
}
