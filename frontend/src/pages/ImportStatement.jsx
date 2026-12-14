import React, { useState, useRef } from 'react';
import {
  UploadCloud,
  FileText,
  AlertCircle,
  CheckCircle2,
  Trash2,
  Calendar,
  Layers,
  ArrowRight,
  RefreshCw,
  Sparkles,
  FileSpreadsheet,
  FileCheck,
  CheckSquare,
  Square,
  Edit2,
  RotateCcw,
  SlidersHorizontal,
  Lock,
  CalendarClock,
  Mail,
  XCircle,
  Flag,
} from 'lucide-react';
import { api } from '../services/api';
import CategoryBadge from '../components/CategoryBadge';
import DoubleConfirmModal from '../components/DoubleConfirmModal';
import EmailIngestionCard from '../components/EmailIngestionCard';
import ReportParsingIssueModal from '../components/ReportParsingIssueModal';
import AddCategoryModal from '../components/AddCategoryModal';
import { isInstallmentTransaction, extractInstallmentProgress } from '../utils/installments';

export default function ImportStatement({
  cards = [],
  categories = [],
  initialCardId = null,
  onImportSuccess,
  onCategoriesUpdated,
}) {
  const [selectedCardId, setSelectedCardId] = useState(initialCardId || cards[0]?.id || '');
  const [file, setFile] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);
  const [isCommitting, setIsCommitting] = useState(false);
  const [previewData, setPreviewData] = useState(null);
  const [editableRows, setEditableRows] = useState([]);
  const [error, setError] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [history, setHistory] = useState([]);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const fileInputRef = useRef(null);

  // Password-protected PDF modal state
  const [showPasswordModal, setShowPasswordModal] = useState(false);
  const [pdfPassword, setPdfPassword] = useState('');
  const [savePassword, setSavePassword] = useState(true);
  const [passwordError, setPasswordError] = useState('');

  // Column override mapping state
  const [mappedDateCol, setMappedDateCol] = useState(0);
  const [mappedDescCol, setMappedDescCol] = useState(1);
  const [mappedAmtCol, setMappedAmtCol] = useState(2);

  // Auto-detected statement payment due summary (saved onto card on commit)
  const [statementDueDate, setStatementDueDate] = useState('');
  const [statementTotalDue, setStatementTotalDue] = useState('');
  const [statementMinDue, setStatementMinDue] = useState('');
  const [statementCurrentBalance, setStatementCurrentBalance] = useState('');

  // Pending Email Statements Review Queue state
  const [pendingQueue, setPendingQueue] = useState([]);
  const [activePendingId, setActivePendingId] = useState(null);
  const [pendingCardOverrides, setPendingCardOverrides] = useState({});
  const [issueModal, setIssueModal] = useState({ isOpen: false, context: {} });
  const [addCatRowIdx, setAddCatRowIdx] = useState(null);

  React.useEffect(() => {
    if (initialCardId) {
      setSelectedCardId(initialCardId);
    } else if (cards.length > 0 && !selectedCardId) {
      setSelectedCardId(cards[0].id);
    }
  }, [cards, initialCardId]);

  const selectedCard = cards.find((c) => Number(c.id) === Number(selectedCardId));

  React.useEffect(() => {
    fetchHistory();
    fetchPendingQueue();
  }, [selectedCardId]);

  const fetchPendingQueue = async () => {
    try {
      const data = await api.getPendingStatements();
      setPendingQueue(Array.isArray(data) ? data : []);
    } catch (err) {
      console.error('Failed to fetch pending statements:', err);
    }
  };

  const applyPreviewData = (data) => {
    setPreviewData(data);
    setShowPasswordModal(false);
    setPasswordError('');

    if (data.password_saved && onImportSuccess) {
      onImportSuccess();
    }

    const dCol = data.columns_detected?.date ?? 0;
    const descCol = data.columns_detected?.description ?? (data.raw_headers?.length > 3 ? 3 : 1);
    const aCol = data.columns_detected?.amount ?? (data.raw_headers?.length > 4 ? 4 : 2);

    setMappedDateCol(dCol);
    setMappedDescCol(descCol);
    setMappedAmtCol(aCol);

    setStatementDueDate(data.statement_due_date || '');
    setStatementTotalDue(
      data.statement_total_due !== null && data.statement_total_due !== undefined
        ? String(data.statement_total_due)
        : ''
    );
    setStatementMinDue(
      data.statement_min_due !== null && data.statement_min_due !== undefined
        ? String(data.statement_min_due)
        : ''
    );
    setStatementCurrentBalance(
      data.statement_current_balance !== null && data.statement_current_balance !== undefined
        ? String(data.statement_current_balance)
        : ''
    );

    setEditableRows(
      (data.preview_rows || []).map((row, idx) => ({
        ...row,
        id: idx,
        is_included: !row.is_duplicate,
        is_installment: isInstallmentTransaction(row.cleaned_description || row.raw_description),
        edited_date: row.parsed_date || row.raw_date,
        edited_description: row.cleaned_description,
        edited_amount: row.parsed_amount,
        edited_type: row.transaction_type,
        edited_category_id: row.suggested_category_id,
      }))
    );
  };

  const handleReviewPending = async (item, password = null, shouldSavePassword = true) => {
    const targetCardId = pendingCardOverrides[item.id] || item.card_id || selectedCardId;
    if (!targetCardId) {
      setError('Please select which card this pending statement belongs to.');
      return;
    }
    setActivePendingId(item.id);
    setSelectedCardId(Number(targetCardId));
    setIsLoadingPreview(true);
    setError('');
    setPasswordError('');
    setSuccessMessage('');
    try {
      const data = await api.previewPendingStatement(item.id, targetCardId, password, shouldSavePassword);
      applyPreviewData(data);
      fetchPendingQueue();
    } catch (err) {
      const detailStr = String(err.detail || err.message || '');
      if (detailStr.includes('PASSWORD_REQUIRED') || detailStr.includes('INVALID_PASSWORD') || err.status === 401) {
        setShowPasswordModal(true);
        if (detailStr.includes('INVALID_PASSWORD')) {
          setPasswordError('Incorrect password. Please try again.');
        } else if (detailStr.includes('saved password')) {
          setPasswordError('Saved password did not unlock this file. Enter the new password to update it.');
        } else {
          setPasswordError('');
        }
      } else {
        setShowPasswordModal(false);
        setPdfPassword('');
        setError(detailStr || 'Failed to preview pending statement');
        fetchPendingQueue();
        if (onImportSuccess) onImportSuccess();
      }
    } finally {
      setIsLoadingPreview(false);
    }
  };

  const handleDismissPending = async (pendingId) => {
    try {
      await api.dismissPendingStatement(pendingId);
      if (activePendingId === pendingId) {
        setActivePendingId(null);
        setPreviewData(null);
        setEditableRows([]);
      }
      fetchPendingQueue();
      if (onImportSuccess) onImportSuccess();
    } catch (err) {
      setError(err.message || 'Failed to dismiss pending statement');
    }
  };

  const fetchHistory = async () => {
    try {
      setIsLoadingHistory(true);
      const data = await api.getStatementsHistory(selectedCardId || null);
      setHistory(data);
    } catch (err) {
      console.error(err);
    } finally {
      setIsLoadingHistory(false);
    }
  };

  const handleFileDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFileSelected(e.dataTransfer.files[0]);
    }
  };

  const handleFileSelected = (selectedFile) => {
    setError('');
    setPasswordError('');
    setPdfPassword('');
    setShowPasswordModal(false);
    setSuccessMessage('');
    setActivePendingId(null);
    const ext = selectedFile.name.split('.').pop().toLowerCase();
    if (!['csv', 'xlsx', 'xls', 'pdf', 'txt'].includes(ext)) {
      setError(`Unsupported file type: .${ext}. Please upload CSV, XLSX, or PDF.`);
      return;
    }
    setFile(selectedFile);
    generatePreview(selectedFile, selectedCardId);
  };

  const generatePreview = async (targetFile, cardId, password = null, shouldSavePassword = true) => {
    if (!cardId) {
      setError('Please select which card this statement belongs to.');
      return;
    }
    setIsLoadingPreview(true);
    setError('');
    setPasswordError('');
    try {
      const data = await api.previewStatement(cardId, targetFile, password, shouldSavePassword);
      setPreviewData(data);
      setShowPasswordModal(false);
      setPasswordError('');

      // Refresh card list immediately so saved-password badge updates without reload
      if (data.password_saved && onImportSuccess) {
        onImportSuccess();
      }

      const dCol = data.columns_detected?.date ?? 0;
      const descCol = data.columns_detected?.description ?? (data.raw_headers?.length > 3 ? 3 : 1);
      const aCol = data.columns_detected?.amount ?? (data.raw_headers?.length > 4 ? 4 : 2);

      setMappedDateCol(dCol);
      setMappedDescCol(descCol);
      setMappedAmtCol(aCol);

      // Populate auto-detected payment due date & total due from statement summary
      setStatementDueDate(data.statement_due_date || '');
      setStatementTotalDue(
        data.statement_total_due !== null && data.statement_total_due !== undefined
          ? String(data.statement_total_due)
          : ''
      );
      setStatementMinDue(
        data.statement_min_due !== null && data.statement_min_due !== undefined
          ? String(data.statement_min_due)
          : ''
      );
      setStatementCurrentBalance(
        data.statement_current_balance !== null && data.statement_current_balance !== undefined
          ? String(data.statement_current_balance)
          : ''
      );

      // Initialize interactive editable rows
      setEditableRows(
        (data.preview_rows || []).map((row, idx) => ({
          ...row,
          id: idx,
          is_included: !row.is_duplicate,
          is_installment: isInstallmentTransaction(row.cleaned_description || row.raw_description),
          edited_date: row.parsed_date || row.raw_date,
          edited_description: row.cleaned_description,
          edited_amount: row.parsed_amount,
          edited_type: row.transaction_type,
          edited_category_id: row.suggested_category_id,
        }))
      );
    } catch (err) {
      const detailStr = String(err.detail || err.message || '');
      if (detailStr.includes('PASSWORD_REQUIRED') || detailStr.includes('INVALID_PASSWORD') || err.status === 401) {
        setShowPasswordModal(true);
        if (detailStr.includes('INVALID_PASSWORD')) {
          setPasswordError('Incorrect password. Please try again.');
        } else if (detailStr.includes('saved password')) {
          setPasswordError('Saved password did not unlock this file. Enter the new password to update it.');
        } else {
          setPasswordError('');
        }
      } else {
        setShowPasswordModal(false);
        setPdfPassword('');
        setError(detailStr || 'Failed to preview statement');
        setPreviewData(null);
        setEditableRows([]);
      }
    } finally {
      setIsLoadingPreview(false);
    }
  };

  const handlePasswordSubmit = (e) => {
    e.preventDefault();
    if (!pdfPassword) {
      setPasswordError('Please enter a password.');
      return;
    }
    if (activePendingId) {
      const item = pendingQueue.find((p) => p.id === activePendingId);
      if (item) {
        handleReviewPending(item, pdfPassword, savePassword);
        return;
      }
    }
    if (file && selectedCardId) {
      generatePreview(file, selectedCardId, pdfPassword, savePassword);
    }
  };

  const reMapFromRawRows = (newDateCol, newDescCol, newAmtCol) => {
    if (!previewData || !previewData.raw_rows || previewData.raw_rows.length === 0) return;

    const updated = previewData.raw_rows
      .filter((row) => {
        if (!row || row.length === 0) return false;
        const first = String(row[0] || '').toLowerCase();
        return !['primary card', 'card no', 'subtotal', 'total', 'previous balance', 'closing balance', 'page '].some((t) =>
          first.includes(t)
        );
      })
      .map((row, idx) => {
        const rawDate = row[newDateCol] ? String(row[newDateCol]).trim() : '';
        const rawDesc = row[newDescCol] ? String(row[newDescCol]).trim() : '';
        const rawAmt = row[newAmtCol] ? String(row[newAmtCol]).trim() : '0';

        const cleanAmtStr = rawAmt.replace(/[^\d.-]/g, '');
        const parsedAmt = Math.abs(parseFloat(cleanAmtStr) || 0);

        const amtUpper = rawAmt.toUpperCase();
        let txType = 'debit';
        if (amtUpper.endsWith('CR') || amtUpper.includes(' CR') || rawAmt.includes('-')) {
          txType = 'credit';
        }

        const descUpper = rawDesc.toUpperCase();
        let matchedCat = null;
        if (descUpper.includes('ENOC') || descUpper.includes('EPPCO') || descUpper.includes('ADNOC')) {
          matchedCat = categories.find((c) => c.name === 'Fuel');
        } else if (descUpper.includes('MADINA') || descUpper.includes('LULU') || descUpper.includes('GROCERY') || descUpper.includes('CARREFOUR')) {
          matchedCat = categories.find((c) => c.name === 'Groceries');
        } else if (descUpper.includes('HOSPITAL') || descUpper.includes('ASTER') || descUpper.includes('PHARM') || descUpper.includes('CLINIC')) {
          matchedCat = categories.find((c) => c.name === 'Health & Medical');
        } else if (descUpper.includes('GAS') || descUpper.includes('UTILITY') || descUpper.includes('DEWA') || descUpper.includes('ELECTRIC')) {
          matchedCat = categories.find((c) => c.name === 'Bills & Utilities');
        } else if (descUpper.includes('FOOD') || descUpper.includes('RESTAU') || descUpper.includes('CAFE') || descUpper.includes('DINING') || descUpper.includes('MANDI') || descUpper.includes('KITCHEN') || descUpper.includes('PIZZA')) {
          matchedCat = categories.find((c) => c.name === 'Food & Dining');
        } else if (descUpper.includes('AIR') || descUpper.includes('HOTEL') || descUpper.includes('TRAVEL')) {
          matchedCat = categories.find((c) => c.name === 'Travel & Lodging');
        } else {
          matchedCat = categories.find((c) => c.name === 'Other');
        }

        return {
          id: idx,
          is_included: parsedAmt > 0 && Boolean(rawDate),
          is_installment: isInstallmentTransaction(rawDesc),
          is_duplicate: false,
          raw_date: rawDate,
          edited_date: rawDate,
          raw_description: rawDesc,
          edited_description: rawDesc,
          raw_amount: rawAmt,
          edited_amount: parsedAmt,
          edited_type: txType,
          edited_category_id: matchedCat ? matchedCat.id : null,
          suggested_category_name: matchedCat ? matchedCat.name : 'Other',
          hash_fingerprint: `${selectedCardId}_${rawDate}_${parsedAmt}_${rawDesc.slice(0, 25)}`,
        };
      })
      .filter((r) => r.edited_amount > 0 && r.edited_description);

    setEditableRows(updated);
  };

  const handleCardChange = (newCardId) => {
    setSelectedCardId(newCardId);
    if (file) {
      generatePreview(file, newCardId);
    }
  };

  // Row update helpers
  const updateRowField = (index, field, value) => {
    setEditableRows((prev) => {
      const updated = [...prev];
      updated[index] = { ...updated[index], [field]: value };
      return updated;
    });
  };

  const toggleRowInclusion = (index) => {
    setEditableRows((prev) => {
      const updated = [...prev];
      updated[index] = { ...updated[index], is_included: !updated[index].is_included };
      return updated;
    });
  };

  const removeRowEntirely = (index) => {
    setEditableRows((prev) => prev.filter((_, i) => i !== index));
  };

  const toggleSelectAll = () => {
    const allIncluded = editableRows.every((r) => r.is_included);
    setEditableRows((prev) =>
      prev.map((r) => ({
        ...r,
        is_included: !allIncluded,
      }))
    );
  };

  const excludeDuplicates = () => {
    setEditableRows((prev) =>
      prev.map((r) => ({
        ...r,
        is_included: r.is_duplicate ? false : r.is_included,
      }))
    );
  };

  const removeAllExcluded = () => {
    setEditableRows((prev) => prev.filter((r) => r.is_included));
  };

  // Dynamic calculations based only on INCLUDED rows
  const indexedRows = editableRows.map((row, idx) => ({ row, idx }));
  const regularEntries = indexedRows.filter(({ row }) => !row.is_installment);
  const installmentEntries = indexedRows.filter(({ row }) => row.is_installment);

  const includedRows = editableRows.filter((r) => r.is_included);
  const includedInstallments = installmentEntries.filter(({ row }) => row.is_included);
  const totalInstallments = includedInstallments.reduce(
    (sum, { row }) => sum + (parseFloat(row.edited_amount) || 0),
    0
  );
  const totalRegularDebits = regularEntries
    .filter(({ row }) => row.is_included && row.edited_type === 'debit')
    .reduce((sum, { row }) => sum + (parseFloat(row.edited_amount) || 0), 0);
  const totalDebits = includedRows
    .filter((r) => r.edited_type === 'debit')
    .reduce((sum, r) => sum + (parseFloat(r.edited_amount) || 0), 0);
  const totalCredits = includedRows
    .filter((r) => r.edited_type === 'credit')
    .reduce((sum, r) => sum + (parseFloat(r.edited_amount) || 0), 0);
  const duplicateCount = includedRows.filter((r) => r.is_duplicate).length;
  const newCount = includedRows.length - duplicateCount;
  const excludedCount = editableRows.length - includedRows.length;

  const toggleAllInstallments = () => {
    const allInstallmentsIncluded = installmentEntries.every(({ row }) => row.is_included);
    setEditableRows((prev) =>
      prev.map((r) =>
        r.is_installment ? { ...r, is_included: !allInstallmentsIncluded } : r
      )
    );
  };

  const renderEditableRow = (row, idx, isInstallment = false) => {
    const progress = isInstallment
      ? extractInstallmentProgress(row.edited_description || row.raw_description)
      : null;

    return (
      <tr
        key={idx}
        className={`transition ${
          !row.is_included
            ? 'opacity-35 bg-slate-950/60 line-through'
            : row.is_duplicate
            ? 'bg-amber-950/15 hover:bg-slate-800/40'
            : isInstallment
            ? 'hover:bg-purple-900/20'
            : 'hover:bg-slate-800/40'
        }`}
      >
        {/* Checkbox */}
        <td className="px-3 py-2.5 text-center">
          <button
            type="button"
            onClick={() => toggleRowInclusion(idx)}
            className="p-1 rounded text-slate-400 hover:text-white"
            title={row.is_included ? 'Exclude this transaction' : 'Include this transaction'}
          >
            {row.is_included ? (
              <CheckSquare className={`w-4 h-4 ${isInstallment ? 'text-purple-400' : 'text-emerald-400'}`} />
            ) : (
              <Square className="w-4 h-4 text-slate-600" />
            )}
          </button>
        </td>

        {/* Date (Editable) */}
        <td className="px-3 py-2.5 whitespace-nowrap">
          <input
            type="text"
            value={row.edited_date || ''}
            disabled={!row.is_included}
            onChange={(e) => updateRowField(idx, 'edited_date', e.target.value)}
            className="bg-slate-800 border border-slate-700 focus:border-blue-500 rounded px-2 py-1 text-slate-200 font-mono text-xs w-28 focus:outline-none"
            placeholder="YYYY-MM-DD"
          />
        </td>

        {/* Merchant Description (Editable) */}
        <td className="px-3 py-2.5">
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={row.edited_description || ''}
              disabled={!row.is_included}
              onChange={(e) => updateRowField(idx, 'edited_description', e.target.value)}
              className="bg-slate-800 border border-slate-700 focus:border-blue-500 rounded px-2 py-1 text-white font-medium text-xs w-full focus:outline-none"
              placeholder="Merchant name..."
            />
            {progress && (
              <span className="shrink-0 px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-500/20 text-purple-300 border border-purple-500/30 font-mono">
                EMI {progress.label}
              </span>
            )}
          </div>
          {row.raw_description && row.raw_description !== row.edited_description && (
            <span className="block text-[10px] text-slate-500 truncate mt-0.5 font-mono">
              Raw: {row.raw_description}
            </span>
          )}
        </td>

        {/* Type Toggle (Debit vs Credit) */}
        <td className="px-3 py-2.5 whitespace-nowrap">
          <button
            type="button"
            disabled={!row.is_included}
            onClick={() =>
              updateRowField(
                idx,
                'edited_type',
                row.edited_type === 'debit' ? 'credit' : 'debit'
              )
            }
            className={`px-2 py-1 rounded text-[10px] font-bold uppercase transition ${
              row.edited_type === 'credit'
                ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 hover:bg-emerald-500/25'
                : isInstallment
                ? 'bg-purple-500/15 text-purple-300 border border-purple-500/30 hover:bg-purple-500/25'
                : 'bg-blue-500/15 text-blue-400 border border-blue-500/30 hover:bg-blue-500/25'
            }`}
            title="Click to toggle Debit (Expense) or Credit (Payment/Refund)"
          >
            {row.edited_type}
          </button>
        </td>

        {/* Amount (Editable) */}
        <td className="px-3 py-2.5 whitespace-nowrap text-right">
          <div className="flex items-center justify-end gap-1 font-mono">
            <span className="text-slate-400 text-[10px]">
              {row.edited_type === 'credit' ? '-' : '+'}AED
            </span>
            <input
              type="number"
              step="0.01"
              disabled={!row.is_included}
              value={row.edited_amount}
              onChange={(e) => updateRowField(idx, 'edited_amount', parseFloat(e.target.value) || 0)}
              className="bg-slate-800 border border-slate-700 focus:border-blue-500 rounded px-2 py-1 text-white font-mono font-bold text-xs w-24 text-right focus:outline-none"
            />
          </div>
        </td>

        {/* Category Selector */}
        <td className="px-3 py-2.5 whitespace-nowrap">
          <select
            value={row.edited_category_id || ''}
            disabled={!row.is_included}
            onChange={(e) => {
              if (e.target.value === '__new__') {
                setAddCatRowIdx(idx);
              } else {
                updateRowField(idx, 'edited_category_id', e.target.value ? Number(e.target.value) : null);
              }
            }}
            className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-white focus:outline-none focus:border-blue-500 w-full"
          >
            <option value="">Uncategorized</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
            <option value="__new__">+ Create New Category...</option>
          </select>
        </td>

        {/* Delete / Remove Row Button */}
        <td className="px-3 py-2.5 whitespace-nowrap text-center">
          <button
            type="button"
            onClick={() => removeRowEntirely(idx)}
            className="p-1 rounded text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition"
            title="Exclude & remove this row completely"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </td>
      </tr>
    );
  };

  const handleCommitImport = async () => {
    if (!previewData || !selectedCardId || includedRows.length === 0) return;

    setIsCommitting(true);
    setError('');
    try {
      const payload = {
        card_id: Number(selectedCardId),
        filename: previewData.filename,
        file_format: previewData.detected_format,
        statement_due_date: statementDueDate || null,
        statement_total_due: statementTotalDue !== '' ? parseFloat(statementTotalDue) : null,
        statement_min_due: statementMinDue !== '' ? parseFloat(statementMinDue) : null,
        statement_current_balance:
          statementCurrentBalance !== '' ? parseFloat(statementCurrentBalance) : null,
        pending_statement_id: activePendingId || null,
        transactions: includedRows.map((row) => {
          const finalCatId = row.edited_category_id ? Number(row.edited_category_id) : null;
          const origCatId = row.suggested_category_id ? Number(row.suggested_category_id) : null;
          const userChangedCategory = finalCatId !== null && finalCatId !== origCatId;
          return {
            date: row.edited_date,
            description: row.edited_description,
            original_description: row.raw_description,
            amount: parseFloat(row.edited_amount) || 0,
            transaction_type: row.edited_type,
            category_id: finalCatId,
            category_source: userChangedCategory ? 'user_manual' : 'user_reviewed',
            hash_fingerprint: row.hash_fingerprint,
            notes: row.matched_rule ? `Rule: ${row.matched_rule}` : null,
          };
        }),
      };

      const result = await api.commitStatement(payload);
      setSuccessMessage(
        `Successfully imported ${result.imported_count} transactions (${result.skipped_duplicates} duplicates skipped) from ${result.filename}!`
      );
      setPreviewData(null);
      setEditableRows([]);
      setFile(null);
      setActivePendingId(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      fetchHistory();
      fetchPendingQueue();
      if (onImportSuccess) onImportSuccess();
    } catch (err) {
      setError(err.message || 'Failed to import transactions');
    } finally {
      setIsCommitting(false);
    }
  };

  // Double-confirmation modal state for statement rollback
  const [rollbackTarget, setRollbackTarget] = useState(null);
  const [isRollingBack, setIsRollingBack] = useState(false);

  const handleDeleteHistory = (id, filename) => {
    setRollbackTarget({ id, filename });
  };

  const confirmRollbackHistory = async () => {
    if (!rollbackTarget) return;
    setIsRollingBack(true);
    try {
      await api.deleteStatement(rollbackTarget.id);
      setRollbackTarget(null);
      fetchHistory();
      if (onImportSuccess) onImportSuccess();
    } catch (err) {
      alert(err.message || 'Failed to rollback statement');
    } finally {
      setIsRollingBack(false);
    }
  };

  // Helper to load sample files
  const loadSampleStatement = async (type) => {
    setError('');
    setSuccessMessage('');
    try {
      let sampleName = 'chase_statement_sample.csv';
      if (type === 'amex') sampleName = 'amex_statement_sample.csv';
      if (type === 'capital_one') sampleName = 'capital_one_statement_sample.xlsx';

      const res = await fetch(`/sample_statements/${sampleName}`);
      let blob;
      if (res.ok) {
        blob = await res.blob();
      } else {
        const csvText =
          `Transaction Date,Post Date,Description,Category,Type,Amount,Memo\n` +
          `11/01/2026,11/02/2026,UBER *TRIP 8291,Travel,Sale,-32.40,\n` +
          `11/02/2026,11/03/2026,CHIPOTLE ONLINE 1024,Food & Drink,Sale,-16.85,\n` +
          `11/04/2026,11/05/2026,SHELL OIL 57543201,Gas,Sale,-45.50,\n` +
          `11/06/2026,11/07/2026,APPLE.COM/BILL,Shopping,Sale,-9.99,\n` +
          `11/08/2026,11/09/2026,TRADER JOE'S #215,Groceries,Sale,-78.30,\n` +
          `11/10/2026,11/11/2026,CVS/PHARMACY #0432,Health & Wellness,Sale,-24.15,\n` +
          `11/12/2026,11/13/2026,AUTOMATIC PAYMENT - THANK YOU,Payment,Payment,500.00,\n` +
          `11/14/2026,11/15/2026,TARGET STORE T-1823,Shopping,Sale,-68.90,\n` +
          `11/15/2026,11/16/2026,STARBUCKS STORE #0884,Food & Drink,Sale,-6.75,`;
        blob = new Blob([csvText], { type: 'text/csv' });
      }

      const sampleFile = new File([blob], sampleName, { type: blob.type });
      setFile(sampleFile);
      generatePreview(sampleFile, selectedCardId);
    } catch (e) {
      console.error(e);
      setError('Could not load sample statement');
    }
  };

  const getFormatIcon = (fmt) => {
    if (fmt === 'pdf') return <FileText className="w-5 h-5 text-red-400" />;
    if (fmt === 'xlsx' || fmt === 'xls') return <FileSpreadsheet className="w-5 h-5 text-emerald-400" />;
    return <FileCheck className="w-5 h-5 text-blue-400" />;
  };

  return (
    <div className="space-y-8 max-w-7xl mx-auto">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold text-white tracking-tight">Import Card Statements</h1>
        <p className="text-slate-400 text-sm mt-1">
          Universal multi-bank statement importer (CSV, Excel, PDF). Supports any bank, column mapping overrides, inline corrections, and row exclusions.
        </p>
      </div>

      {error && (
        <div className="flex flex-wrap items-center justify-between gap-3 p-4 bg-red-500/10 border border-red-500/30 rounded-xl text-red-400 text-sm">
          <div className="flex items-center gap-3">
            <AlertCircle className="w-5 h-5 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() =>
              setIssueModal({
                isOpen: true,
                context: {
                  cardId: selectedCard?.id || null,
                  bankName: selectedCard?.bank || selectedCard?.name || '',
                  filename: file?.name || '',
                  detectedFormat: file?.name?.split('.').pop()?.toLowerCase() || 'pdf',
                  issueType: 'missing_transactions',
                  sampleContext: `Error: ${error}`,
                },
              })
            }
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-300 text-xs font-semibold shrink-0 transition"
          >
            <Flag className="w-3.5 h-3.5" />
            <span>Report Parsing Issue</span>
          </button>
        </div>
      )}

      {successMessage && (
        <div className="flex items-center gap-3 p-4 bg-emerald-500/10 border border-emerald-500/30 rounded-xl text-emerald-400 text-sm">
          <CheckCircle2 className="w-5 h-5 shrink-0" />
          <span>{successMessage}</span>
        </div>
      )}

      {/* Pending Email Statements — Review Queue (shown first only when statements are waiting) */}
      {pendingQueue.length > 0 && (
        <div className="bg-slate-900 border border-indigo-500/35 rounded-2xl p-6 shadow-xl space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-300">
                <Mail className="w-5 h-5" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold text-white">Pending Email Statements — Review Queue</h2>
                  <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/35">
                    {pendingQueue.length} waiting
                  </span>
                </div>
                <p className="text-xs text-slate-400">
                  Automatically fetched from Gmail, unlocked with saved passwords, and staged here for 1-click review before committing.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={fetchPendingQueue}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-300 hover:text-white transition"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Refresh Queue</span>
            </button>
          </div>

          <div className="space-y-3">
            {pendingQueue.map((item) => {
              const chosenCardId = pendingCardOverrides[item.id] || item.card_id || '';
              const isActive = activePendingId === item.id;
              return (
                <div
                  key={item.id}
                  className={`rounded-xl border p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4 transition ${
                    isActive
                      ? 'bg-indigo-950/35 border-indigo-400/50'
                      : 'bg-slate-800/40 border-slate-700/70 hover:border-slate-600'
                  }`}
                >
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-bold text-white truncate">{item.filename}</span>
                      {item.status === 'ready' ? (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                          Ready · {item.total_parsed} txns
                        </span>
                      ) : item.status === 'needs_password' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/35">
                          <Lock className="w-3 h-3" />
                          Password Needed
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-500/15 text-blue-300 border border-blue-500/30">
                          Select Card
                        </span>
                      )}
                      {item.statement_total_due > 0 && (
                        <span className="text-[11px] font-mono text-amber-300 font-semibold">
                          Due: AED {Number(item.statement_total_due).toLocaleString('en-US', { minimumFractionDigits: 2 })}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-300 truncate">
                      {item.email_subject || 'Emailed Credit Card Statement'}
                    </p>
                    <p className="text-[11px] text-slate-400 font-mono truncate">
                      From: {item.email_sender || 'Gmail'} {item.email_date ? `· ${item.email_date}` : ''}
                      {item.status === 'ready' && item.total_debits > 0
                        ? ` · Debits: AED ${Number(item.total_debits).toLocaleString('en-US', { minimumFractionDigits: 2 })}`
                        : ''}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2.5 shrink-0">
                    <select
                      value={chosenCardId}
                      onChange={(e) =>
                        setPendingCardOverrides((prev) => ({
                          ...prev,
                          [item.id]: Number(e.target.value),
                        }))
                      }
                      className="bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
                    >
                      <option value="">Choose card...</option>
                      {cards.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.bank} - {c.name} (*{c.last4})
                        </option>
                      ))}
                    </select>

                    <button
                      type="button"
                      onClick={() => handleReviewPending(item)}
                      disabled={isLoadingPreview || !chosenCardId}
                      className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold shadow transition disabled:opacity-50"
                    >
                      {item.status === 'needs_password' ? (
                        <>
                          <Lock className="w-3.5 h-3.5" />
                          <span>Unlock &amp; Review</span>
                        </>
                      ) : (
                        <>
                          <Sparkles className="w-3.5 h-3.5" />
                          <span>Review &amp; Import</span>
                        </>
                      )}
                    </button>

                    <button
                      type="button"
                      onClick={() => handleDismissPending(item.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-red-500/20 border border-slate-700 hover:border-red-500/40 text-slate-400 hover:text-red-300 text-xs font-semibold transition"
                      title="Dismiss this email statement from the queue"
                    >
                      <XCircle className="w-3.5 h-3.5" />
                      <span>Dismiss</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Upload Box Card */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
          {/* Left: Card Selection & Instructions */}
          <div className="space-y-4">
            <div>
              <label className="block text-xs font-bold text-slate-300 uppercase tracking-wider mb-2">
                1. Select Credit Card
              </label>
              <select
                value={selectedCardId}
                onChange={(e) => handleCardChange(Number(e.target.value))}
                className="w-full bg-slate-800 border border-slate-700 rounded-xl px-4 py-2.5 text-sm font-medium text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
              >
                {cards.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.bank} - {c.name} (*{c.last4}) {c.has_saved_password ? '🔒' : ''}
                  </option>
                ))}
              </select>

              {selectedCard && (
                <div
                  className={`mt-2.5 flex items-center gap-2 px-3 py-2 rounded-xl text-[11px] border ${
                    selectedCard.has_saved_password
                      ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
                      : 'bg-slate-800/60 border-slate-700/60 text-slate-400'
                  }`}
                >
                  <Lock className="w-3.5 h-3.5 shrink-0" />
                  <span>
                    {selectedCard.has_saved_password
                      ? 'Saved password active — protected PDF statements will unlock automatically.'
                      : 'No saved password yet — entering a PDF password will save it automatically for this card.'}
                  </span>
                </div>
              )}
            </div>

            <div className="p-4 bg-slate-800/50 border border-slate-700/60 rounded-xl space-y-2">
              <h4 className="text-xs font-bold text-slate-300 uppercase tracking-wider">
                Universal Bank Support
              </h4>
              <ul className="text-xs text-slate-400 space-y-1.5 list-disc list-inside">
                <li><strong className="text-slate-200">PDF E-Statements</strong> (UAE, US, UK, Global banks with Dr/Cr or +/-)</li>
                <li><strong className="text-slate-200">CSV Statements</strong> (Chase, Amex, Apple, Citi, Capital One, Generic)</li>
                <li><strong className="text-slate-200">Excel Files</strong> (.xlsx, .xls spreadsheets)</li>
              </ul>
            </div>

            <div>
              <span className="block text-xs font-bold text-slate-400 uppercase tracking-wider mb-2">
                Quick Sample Statements
              </span>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => loadSampleStatement('chase')}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-semibold border border-slate-700 transition"
                >
                  Chase CSV Sample
                </button>
                <button
                  type="button"
                  onClick={() => loadSampleStatement('amex')}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-semibold border border-slate-700 transition"
                >
                  Amex CSV Sample
                </button>
              </div>
            </div>
          </div>

          {/* Right: Drag and Drop Area */}
          <div className="lg:col-span-2">
            <label className="block text-xs font-bold text-slate-300 uppercase tracking-wider mb-2">
              2. Upload Statement File
            </label>
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={handleFileDrop}
              onClick={() => fileInputRef.current?.click()}
              className={`border-2 border-dashed rounded-2xl p-8 flex flex-col items-center justify-center text-center cursor-pointer transition-all min-h-[220px] ${
                isDragging
                  ? 'border-blue-500 bg-blue-500/10 scale-101'
                  : 'border-slate-700 hover:border-slate-500 bg-slate-800/40 hover:bg-slate-800/70'
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,.xlsx,.xls,.pdf,.txt"
                className="hidden"
                onChange={(e) => {
                  if (e.target.files?.[0]) handleFileSelected(e.target.files[0]);
                }}
              />

              <div className="w-14 h-14 rounded-2xl bg-blue-500/10 border border-blue-500/20 text-blue-400 flex items-center justify-center mb-3 shadow-inner">
                {isLoadingPreview ? (
                  <RefreshCw className="w-7 h-7 animate-spin" />
                ) : (
                  <UploadCloud className="w-7 h-7" />
                )}
              </div>

              {isLoadingPreview ? (
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-white">Analyzing Statement...</p>
                  <p className="text-xs text-slate-400">Isolating transactions table, detecting columns & merchants</p>
                </div>
              ) : file ? (
                <div className="space-y-1">
                  <p className="text-sm font-bold text-white flex items-center justify-center gap-2">
                    {getFormatIcon(file.name.split('.').pop())}
                    <span>{file.name}</span>
                  </p>
                  <p className="text-xs text-slate-400">
                    {(file.size / 1024).toFixed(1)} KB • Click or drop another to replace
                  </p>
                </div>
              ) : (
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-white">
                    Drop your statement here, or <span className="text-blue-400 underline">browse</span>
                  </p>
                  <p className="text-xs text-slate-400">Supports PDF, CSV, and Excel (.xlsx) statements from any bank</p>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Optional Auto-Import from Email (Collapsed by default so manual upload stays clean & simple) */}
      <EmailIngestionCard
        onQueueUpdated={() => {
          fetchPendingQueue();
          if (onImportSuccess) onImportSuccess();
        }}
      />

      {/* Password Required Modal */}
      {showPasswordModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-in fade-in duration-200">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl max-w-md w-full p-6 shadow-2xl space-y-5">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-amber-500/10 border border-amber-500/20 text-amber-400 flex items-center justify-center">
                <Lock className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-white">Password Protected Statement</h3>
                <p className="text-xs text-slate-400 mt-0.5">Enter the document password to decrypt and preview</p>
              </div>
            </div>

            <form onSubmit={handlePasswordSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                  Statement Password
                </label>
                <input
                  type="password"
                  autoFocus
                  placeholder="e.g. DDMMYYYY, Mother's name, or bank PIN"
                  value={pdfPassword}
                  onChange={(e) => {
                    setPdfPassword(e.target.value);
                    setPasswordError('');
                  }}
                  className="w-full bg-slate-950 border border-slate-700 focus:border-blue-500 focus:ring-1 focus:ring-blue-500 rounded-xl px-4 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition"
                />
                <p className="text-[11px] text-slate-400 mt-1.5">
                  Tip: Many banks use your Date of Birth (e.g. DDMMYYYY) or Mother's Maiden Name as the default statement password.
                </p>
                <div className="mt-2.5 flex items-center gap-2">
                  <input
                    type="checkbox"
                    id="savePasswordCheckbox"
                    checked={savePassword}
                    onChange={(e) => setSavePassword(e.target.checked)}
                    className="w-3.5 h-3.5 rounded text-blue-600 bg-slate-900 border-slate-700 focus:ring-0 cursor-pointer"
                  />
                  <label htmlFor="savePasswordCheckbox" className="text-xs text-slate-300 cursor-pointer select-none">
                    Remember password for this card (auto-unlock future statements)
                  </label>
                </div>
                {passwordError && (
                  <p className="text-xs font-semibold text-rose-400 mt-2 flex items-center gap-1.5">
                    <AlertCircle className="w-3.5 h-3.5" />
                    <span>{passwordError}</span>
                  </p>
                )}
              </div>

              <div className="flex items-center justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setShowPasswordModal(false);
                    setPdfPassword('');
                    setPasswordError('');
                    setFile(null);
                    if (fileInputRef.current) fileInputRef.current.value = '';
                  }}
                  className="px-4 py-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 text-xs font-semibold transition"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isLoadingPreview || !pdfPassword}
                  className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-bold text-xs shadow-lg shadow-blue-600/25 transition disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {isLoadingPreview ? (
                    <>
                      <RefreshCw className="w-4 h-4 animate-spin" />
                      <span>Unlocking...</span>
                    </>
                  ) : (
                    <>
                      <Lock className="w-4 h-4" />
                      <span>Unlock & Preview</span>
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Interactive Preview & Correction Section */}
      {previewData && (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-6">
          {/* Header & Commit Action */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-slate-800">
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                  <Sparkles className="w-4 h-4" />
                </span>
                <h3 className="text-lg font-bold text-white">Statement Preview & Inline Corrections</h3>
                {previewData.detected_bank && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-indigo-500/15 text-indigo-300 border border-indigo-500/35">
                    Detected: {previewData.detected_bank}
                  </span>
                )}
                {previewData.unlocked_with_saved_password && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                    <Lock className="w-3 h-3" />
                    Auto-unlocked with saved password
                  </span>
                )}
                {previewData.password_saved && (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-blue-500/15 text-blue-300 border border-blue-500/30">
                    <Lock className="w-3 h-3" />
                    Password saved for {previewData.card_name}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-1">
                Card: <strong className="text-slate-200">{previewData.card_name}</strong> | File:{' '}
                <strong className="text-slate-200">{previewData.filename}</strong> ({previewData.detected_format.toUpperCase()})
                — <span className="text-blue-400">Verify column mappings below or edit/exclude any row directly!</span>
              </p>
            </div>

            {/* Commit Button */}
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() =>
                  setIssueModal({
                    isOpen: true,
                    context: {
                      cardId: previewData.card_id,
                      bankName: previewData.detected_bank || selectedCard?.bank || previewData.card_name || '',
                      filename: previewData.filename,
                      detectedFormat: previewData.detected_format,
                      sampleContext: `Parsed ${previewData.total_parsed} rows | Debits: ${previewData.total_debits} | Credits: ${previewData.total_credits} | Due: ${previewData.statement_due_date || 'none'} / ${previewData.statement_total_due ?? 'none'}`,
                    },
                  })
                }
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/30 text-amber-300 text-xs font-semibold transition"
              >
                <Flag className="w-3.5 h-3.5" />
                <span>Report Issue</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setPreviewData(null);
                  setEditableRows([]);
                }}
                className="px-4 py-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 text-xs font-semibold transition"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleCommitImport}
                disabled={isCommitting || includedRows.length === 0}
                className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white font-bold text-xs shadow-lg shadow-emerald-600/25 transition disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {isCommitting ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    <span>Importing...</span>
                  </>
                ) : (
                  <>
                    <ArrowRight className="w-4 h-4" />
                    <span>Commit {includedRows.length} Transactions</span>
                  </>
                )}
              </button>
            </div>
          </div>

          {/* Dynamic Stat cards (reflecting only included transactions) */}
          <div
            className={`grid grid-cols-2 gap-4 ${
              installmentEntries.length > 0 ? 'sm:grid-cols-5' : 'sm:grid-cols-4'
            }`}
          >
            <div className="bg-slate-800/60 border border-slate-700/50 rounded-xl p-3.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 block">
                Total Rows in File
              </span>
              <span className="text-xl font-bold text-white mt-0.5 block">{editableRows.length}</span>
            </div>
            <div className="bg-slate-800/60 border border-slate-700/50 rounded-xl p-3.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400 block">
                Ready to Import
              </span>
              <span className="text-xl font-bold text-emerald-400 mt-0.5 block">
                {includedRows.length}
                {excludedCount > 0 && (
                  <span className="text-xs text-slate-400 font-normal ml-1.5">({excludedCount} excluded)</span>
                )}
              </span>
            </div>
            <div className="bg-slate-800/60 border border-slate-700/50 rounded-xl p-3.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 block">
                {installmentEntries.length > 0 ? 'Regular Debits' : 'Debits (Expenses)'}
              </span>
              <span className="text-xl font-bold text-white mt-0.5 block">
                AED {(installmentEntries.length > 0 ? totalRegularDebits : totalDebits).toLocaleString('en-US', { minimumFractionDigits: 2 })}
              </span>
            </div>
            {installmentEntries.length > 0 && (
              <div className="bg-purple-950/30 border border-purple-500/30 rounded-xl p-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-purple-300 block">
                  Installments / EMIs
                </span>
                <span className="text-xl font-bold text-purple-300 mt-0.5 block">
                  AED {totalInstallments.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                </span>
              </div>
            )}
            <div className="bg-slate-800/60 border border-slate-700/50 rounded-xl p-3.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400 block">
                Credits (Payments)
              </span>
              <span className="text-xl font-bold text-emerald-400 mt-0.5 block">
                AED {totalCredits.toLocaleString('en-US', { minimumFractionDigits: 2 })}
              </span>
            </div>
          </div>

          {/* Statement Payment Due Summary (Auto-detected & editable — updates card header on commit) */}
          <div className="bg-amber-500/5 border border-amber-500/25 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <CalendarClock className="w-4 h-4 text-amber-400" />
                <span className="font-bold text-white text-xs uppercase tracking-wider">
                  Statement Payment Due Summary
                </span>
                <span className="text-[11px] text-slate-400">
                  (Updates the top of your card with the Payment Due Date &amp; Total Payment Due)
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
              <div>
                <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
                  Payment Due Date
                </label>
                <input
                  type="date"
                  value={statementDueDate}
                  onChange={(e) => setStatementDueDate(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-700 focus:border-amber-500 rounded-lg px-2.5 py-1.5 text-xs text-white font-mono focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-[10px] font-bold text-amber-300 uppercase tracking-wider mb-1">
                  Total Payment Due (AED)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="e.g. 1513.86"
                  value={statementTotalDue}
                  onChange={(e) => setStatementTotalDue(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-700 focus:border-amber-500 rounded-lg px-2.5 py-1.5 text-xs text-white font-mono font-bold focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-[10px] font-bold text-blue-300 uppercase tracking-wider mb-1">
                  Current Balance (AED)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="e.g. 16325.21"
                  value={statementCurrentBalance}
                  onChange={(e) => setStatementCurrentBalance(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-700 focus:border-blue-500 rounded-lg px-2.5 py-1.5 text-xs text-white font-mono font-bold focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
                  Minimum Payment Due (AED)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="e.g. 100.00"
                  value={statementMinDue}
                  onChange={(e) => setStatementMinDue(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-700 focus:border-amber-500 rounded-lg px-2.5 py-1.5 text-xs text-white font-mono focus:outline-none"
                />
              </div>
            </div>
          </div>

          {/* Universal Column Override Bar (Supports Any Bank Layout) */}
          {previewData.raw_headers && previewData.raw_headers.length > 0 && (
            <div className="bg-slate-850 bg-slate-800/70 border border-blue-500/30 rounded-xl p-4 space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <SlidersHorizontal className="w-4 h-4 text-blue-400" />
                  <span className="font-bold text-white text-xs uppercase tracking-wider">
                    Bank Column Mapping
                  </span>
                  <span className="text-[11px] text-slate-400">
                    (Auto-detected. If your bank uses different column positions, change them here!)
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                {/* Date Column */}
                <div>
                  <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
                    Date Column
                  </label>
                  <select
                    value={mappedDateCol}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setMappedDateCol(val);
                      reMapFromRawRows(val, mappedDescCol, mappedAmtCol);
                    }}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
                  >
                    {previewData.raw_headers.map((h, i) => (
                      <option key={i} value={i}>
                        Col {i + 1}: {h || `Column ${i + 1}`}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Description Column */}
                <div>
                  <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
                    Description / Merchant Column
                  </label>
                  <select
                    value={mappedDescCol}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setMappedDescCol(val);
                      reMapFromRawRows(mappedDateCol, val, mappedAmtCol);
                    }}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
                  >
                    {previewData.raw_headers.map((h, i) => (
                      <option key={i} value={i}>
                        Col {i + 1}: {h || `Column ${i + 1}`}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Amount Column */}
                <div>
                  <label className="block text-[10px] font-bold text-slate-400 uppercase tracking-wider mb-1">
                    Amount Column
                  </label>
                  <select
                    value={mappedAmtCol}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setMappedAmtCol(val);
                      reMapFromRawRows(mappedDateCol, mappedDescCol, val);
                    }}
                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-blue-500"
                  >
                    {previewData.raw_headers.map((h, i) => (
                      <option key={i} value={i}>
                        Col {i + 1}: {h || `Column ${i + 1}`}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>
          )}

          {/* Bulk Exclusion & Inclusions Toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-3 p-3 bg-slate-800/40 border border-slate-800 rounded-xl text-xs">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={toggleSelectAll}
                className="flex items-center gap-1.5 font-semibold text-slate-300 hover:text-white transition"
              >
                {includedRows.length === editableRows.length ? (
                  <CheckSquare className="w-4 h-4 text-blue-400" />
                ) : (
                  <Square className="w-4 h-4 text-slate-500" />
                )}
                <span>
                  {includedRows.length === editableRows.length ? 'Deselect All' : 'Select All'} ({includedRows.length}/{editableRows.length} active)
                </span>
              </button>

              {duplicateCount > 0 && (
                <button
                  type="button"
                  onClick={excludeDuplicates}
                  className="px-2.5 py-1 rounded bg-amber-500/10 hover:bg-amber-500/20 text-amber-300 border border-amber-500/30 font-medium transition"
                >
                  Uncheck {duplicateCount} Duplicates
                </button>
              )}
            </div>

            {excludedCount > 0 && (
              <button
                type="button"
                onClick={removeAllExcluded}
                className="flex items-center gap-1.5 text-red-400 hover:text-red-300 font-semibold transition"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Remove {excludedCount} Excluded Rows from List</span>
              </button>
            )}
          </div>

          {/* Interactive Editable Table — Regular Transactions */}
          {regularEntries.length > 0 && (
            <div className="border border-slate-800 rounded-xl overflow-hidden">
              {installmentEntries.length > 0 && (
                <div className="flex items-center justify-between px-4 py-2.5 bg-slate-800/50 border-b border-slate-800">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-300">
                    Regular Transactions ({regularEntries.length})
                  </span>
                  <span className="text-xs font-mono text-slate-400">
                    Regular Debits: AED{' '}
                    {totalRegularDebits.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                  </span>
                </div>
              )}
              <div className="max-h-[500px] overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-800/90 sticky top-0 text-slate-400 font-semibold border-b border-slate-700 uppercase tracking-wider text-[10px] z-10 backdrop-blur-sm">
                    <tr>
                      <th className="px-3 py-3 w-10 text-center">Include</th>
                      <th className="px-3 py-3 w-32">Date</th>
                      <th className="px-3 py-3">Merchant / Description (Editable)</th>
                      <th className="px-3 py-3 w-24">Type</th>
                      <th className="px-3 py-3 w-32 text-right">Amount</th>
                      <th className="px-3 py-3 w-48">Category</th>
                      <th className="px-3 py-3 w-16 text-center">Exclude</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {regularEntries.map(({ row, idx }) => renderEditableRow(row, idx, false))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Dedicated Installment Plans & EMIs Section */}
          {installmentEntries.length > 0 && (
            <div className="border border-purple-500/35 bg-purple-950/15 rounded-xl overflow-hidden shadow-lg">
              <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 bg-purple-950/40 border-b border-purple-500/25">
                <div className="flex items-center gap-2.5">
                  <span className="p-1.5 rounded-lg bg-purple-500/15 text-purple-300 border border-purple-500/30">
                    <CalendarClock className="w-4 h-4" />
                  </span>
                  <div>
                    <div className="flex items-center gap-2">
                      <h4 className="text-sm font-bold text-white">Installment Plans &amp; EMIs</h4>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-500/20 text-purple-300 border border-purple-500/30">
                        {includedInstallments.length}/{installmentEntries.length} selected
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-400">
                      Detected installment / EMI rows separated from regular statement spending
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-4">
                  <button
                    type="button"
                    onClick={toggleAllInstallments}
                    className="px-2.5 py-1 rounded-lg bg-purple-500/15 hover:bg-purple-500/25 text-purple-200 border border-purple-500/30 text-[11px] font-semibold transition"
                  >
                    {installmentEntries.every(({ row }) => row.is_included)
                      ? 'Exclude Installments'
                      : 'Include Installments'}
                  </button>
                  <div className="text-right">
                    <span className="block text-[10px] font-semibold uppercase tracking-wider text-purple-300">
                      Installment Total
                    </span>
                    <span className="text-sm font-mono font-bold text-white">
                      AED {totalInstallments.toLocaleString('en-US', { minimumFractionDigits: 2 })}
                    </span>
                  </div>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-purple-950/25 text-slate-300 font-semibold border-b border-purple-500/20 uppercase tracking-wider text-[10px]">
                    <tr>
                      <th className="px-3 py-3 w-10 text-center">Include</th>
                      <th className="px-3 py-3 w-32">Date</th>
                      <th className="px-3 py-3">Installment Plan / Description (Editable)</th>
                      <th className="px-3 py-3 w-24">Type</th>
                      <th className="px-3 py-3 w-32 text-right">Amount</th>
                      <th className="px-3 py-3 w-48">Category</th>
                      <th className="px-3 py-3 w-16 text-center">Exclude</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-purple-500/15">
                    {installmentEntries.map(({ row, idx }) => renderEditableRow(row, idx, true))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Import History Table */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Layers className="w-5 h-5 text-blue-400" />
            <h3 className="text-base font-bold text-white">Statement Import History</h3>
          </div>
          <span className="text-xs text-slate-400">{history.length} Statements Imported</span>
        </div>

        {history.length === 0 ? (
          <div className="p-8 text-center border border-dashed border-slate-800 rounded-xl text-slate-500 text-xs">
            No statement import records yet. Upload a statement file above to begin!
          </div>
        ) : (
          <div className="border border-slate-800 rounded-xl overflow-hidden">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-800/80 text-slate-400 font-semibold border-b border-slate-700 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="px-4 py-3">File / Card</th>
                  <th className="px-4 py-3">Import Date</th>
                  <th className="px-4 py-3">Date Range</th>
                  <th className="px-4 py-3 text-center">Transactions</th>
                  <th className="px-4 py-3 text-right">Debits</th>
                  <th className="px-4 py-3 text-right">Credits</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {history.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-800/30 transition">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        {getFormatIcon(item.file_format)}
                        <div>
                          <span className="font-semibold text-white block">{item.filename}</span>
                          <span className="text-[10px] text-slate-400">{item.card_name}</span>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-400 font-mono">
                      {new Date(item.import_timestamp).toLocaleDateString()}
                    </td>
                    <td className="px-4 py-3 text-slate-300 font-mono text-[11px]">
                      {item.date_range_start && item.date_range_end
                        ? `${item.date_range_start} to ${item.date_range_end}`
                        : '—'}
                    </td>
                    <td className="px-4 py-3 text-center">
                      <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-blue-500/10 text-blue-400">
                        {item.imported_count} imported
                      </span>
                      {item.skipped_duplicates > 0 && (
                        <span className="block text-[10px] text-slate-500">
                          {item.skipped_duplicates} dups
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right font-mono font-semibold text-white">
                      AED {item.total_debits.toFixed(2)}
                    </td>
                    <td className="px-4 py-3 text-right font-mono font-semibold text-emerald-400">
                      AED {item.total_credits.toFixed(2)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        onClick={() => handleDeleteHistory(item.id, item.filename)}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10 transition"
                        title="Rollback statement (delete transactions)"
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

      {/* 2-Step Double Confirmation Modal for Statement Rollback */}
      <DoubleConfirmModal
        isOpen={Boolean(rollbackTarget)}
        title="Delete Entire Imported Statement?"
        description={
          rollbackTarget
            ? `You are about to roll back "${rollbackTarget.filename}" and permanently delete every transaction imported from that statement.`
            : ''
        }
        finalWarning={
          rollbackTarget
            ? `Final confirmation: Permanently delete "${rollbackTarget.filename}" and all of its imported transactions? This cannot be undone.`
            : ''
        }
        confirmLabel="Yes, Delete Statement & Transactions"
        isProcessing={isRollingBack}
        onCancel={() => setRollbackTarget(null)}
        onConfirm={confirmRollbackHistory}
      />

      {/* Report Parsing Issue Modal */}
      <ReportParsingIssueModal
        isOpen={issueModal.isOpen}
        onClose={() => setIssueModal({ isOpen: false, context: {} })}
        context={issueModal.context}
      />

      {/* Quick Add Custom Category Modal */}
      <AddCategoryModal
        isOpen={addCatRowIdx !== null}
        onClose={() => setAddCatRowIdx(null)}
        onSaved={async (created) => {
          if (onCategoriesUpdated) await onCategoriesUpdated();
          if (created?.id && addCatRowIdx !== null) {
            updateRowField(addCatRowIdx, 'edited_category_id', Number(created.id));
          }
        }}
      />
    </div>
  );
}
