import React, { useState, useRef, useEffect } from 'react';
import {
  UploadCloud,
  FileText,
  AlertCircle,
  CheckCircle2,
  Trash2,
  Mail,
  History,
  Lock,
  CalendarClock,
  CheckSquare,
  Square,
  ChevronDown,
  ChevronUp,
  MoreVertical,
  Eye,
  Building2,
  X,
  Sparkles,
  ShieldCheck,
  SlidersHorizontal,
  ArrowRight,
  Flag,
  RefreshCw,
} from 'lucide-react';
import { api } from '../services/api';
import DoubleConfirmModal from '../components/DoubleConfirmModal';
import ImportEmailTab from '../components/ImportEmailTab';
import ReportParsingIssueModal from '../components/ReportParsingIssueModal';
import AddCategoryModal from '../components/AddCategoryModal';
import { isInstallmentTransaction, extractInstallmentProgress } from '../utils/installments';

const SUPPORTED_UAE_BANKS = [
  'Emirates NBD (ENBD)',
  'ADCB',
  'First Abu Dhabi Bank (FAB)',
  'HSBC UAE',
  'Mashreq',
  'Emirates Islamic',
  'Dubai Islamic Bank (DIB)',
  'Standard Chartered UAE',
  'Ajman Bank',
  'Commercial Bank of Dubai (CBD)',
  'RAKBANK',
];

function formatShortDate(iso) {
  if (!iso) return '';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

function formatStatementPeriod(startIso, endIso) {
  if (!startIso && !endIso) return 'Not available';
  if (!startIso) return formatShortDate(endIso);
  if (!endIso) return formatShortDate(startIso);
  const s = new Date(`${String(startIso).slice(0, 10)}T00:00:00`);
  const e = new Date(`${String(endIso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return `${startIso} – ${endIso}`;
  const sPart =
    s.getFullYear() === e.getFullYear()
      ? s.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
      : s.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  const ePart = e.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  return `${sPart} – ${ePart}`;
}

function formatAed(val) {
  const n = Number(val || 0);
  return `AED ${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

const IMPORT_STATUS_BADGE = {
  imported: { label: 'Imported', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
  needs_review: { label: 'Needs Review', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
  duplicate: { label: 'Duplicate', cls: 'bg-slate-800 text-slate-300 border-slate-700' },
  incomplete: { label: 'Incomplete', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
  failed: { label: 'Failed', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30' },
};

const PENDING_STATUS_BADGE = {
  ready: { label: 'Ready to review', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
  needs_password: { label: 'Password required', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
  needs_card: { label: 'Card confirmation required', cls: 'bg-blue-500/15 text-blue-300 border-blue-500/30' },
};

export default function ImportStatement({
  cards = [],
  categories = [],
  initialCardId = null,
  onImportSuccess,
  onCategoriesUpdated,
  onNavigateDashboard,
  onNavigateTransactions,
  onOpenAccountSettings,
  onOpenFreeConverter,
}) {
  const [activeTab, setActiveTab] = useState('upload'); // 'upload' | 'email' | 'history'
  const [selectedCardId, setSelectedCardId] = useState(initialCardId ? String(initialCardId) : '');
  const [file, setFile] = useState(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);
  const [isCommitting, setIsCommitting] = useState(false);
  const [previewData, setPreviewData] = useState(null);
  const [editableRows, setEditableRows] = useState([]);
  const [showTransactionsTable, setShowTransactionsTable] = useState(false);
  const [showColumnMapper, setShowColumnMapper] = useState(false);
  const [error, setError] = useState('');
  const [importSuccess, setImportSuccess] = useState(null); // { importedCount, skippedCount, cardLabel }

  const [history, setHistory] = useState([]);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [expandedHistoryId, setExpandedHistoryId] = useState(null);
  const [openHistoryMenuId, setOpenHistoryMenuId] = useState(null);
  const [rollbackTarget, setRollbackTarget] = useState(null);
  const [isRollingBack, setIsRollingBack] = useState(false);

  const [pendingQueue, setPendingQueue] = useState([]);
  const [activePendingId, setActivePendingId] = useState(null);
  const [pendingCardOverrides, setPendingCardOverrides] = useState({});

  const [showBanksModal, setShowBanksModal] = useState(false);
  const [showPasswordModal, setShowPasswordModal] = useState(false);
  const [pdfPassword, setPdfPassword] = useState('');
  const [savePassword, setSavePassword] = useState(false);
  const [passwordError, setPasswordError] = useState('');

  const [mappedDateCol, setMappedDateCol] = useState(0);
  const [mappedDescCol, setMappedDescCol] = useState(1);
  const [mappedAmtCol, setMappedAmtCol] = useState(2);

  const [statementDueDate, setStatementDueDate] = useState('');
  const [statementTotalDue, setStatementTotalDue] = useState('');
  const [statementMinDue, setStatementMinDue] = useState('');
  const [statementCurrentBalance, setStatementCurrentBalance] = useState('');

  const [issueModal, setIssueModal] = useState({ isOpen: false, context: {} });
  const [addCatRowIdx, setAddCatRowIdx] = useState(null);

  const fileInputRef = useRef(null);

  useEffect(() => {
    if (initialCardId) {
      setSelectedCardId(String(initialCardId));
    }
  }, [initialCardId]);

  const fetchPendingQueue = async () => {
    try {
      const data = await api.getPendingStatements();
      setPendingQueue(Array.isArray(data) ? data : []);
    } catch {
      // Non-fatal
    }
  };

  const fetchHistory = async () => {
    try {
      setIsLoadingHistory(true);
      const data = await api.getStatementsHistory(null);
      setHistory(Array.isArray(data) ? data : []);
    } catch {
      // Non-fatal
    } finally {
      setIsLoadingHistory(false);
    }
  };

  useEffect(() => {
    fetchHistory();
    fetchPendingQueue();
  }, []);

  const activeCards = cards.filter((c) => c.is_active !== false && c.card_status !== 'archived' && c.card_status !== 'closed');

  const applyPreviewData = (data) => {
    setPreviewData(data);
    setShowPasswordModal(false);
    setPasswordError('');
    setShowTransactionsTable(false);
    setShowColumnMapper(false);

    if (data.card_id) {
      setSelectedCardId(String(data.card_id));
    } else {
      setSelectedCardId('');
    }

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

  const handleFileSelected = (selectedFile) => {
    setError('');
    setPasswordError('');
    setPdfPassword('');
    setSavePassword(false);
    setShowPasswordModal(false);
    setImportSuccess(null);
    setActivePendingId(null);

    const ext = (selectedFile.name.split('.').pop() || '').toLowerCase();
    if (!['csv', 'xlsx', 'xls', 'pdf', 'txt'].includes(ext)) {
      setError(`We couldn't read .${ext} files. Please choose a PDF, Excel (.xlsx), or CSV statement.`);
      return;
    }
    setFile(selectedFile);
    // Automatic detection by default (only pass initialCardId if user explicitly came from a card's missing cell)
    const hintCardId = initialCardId ? Number(initialCardId) : null;
    generatePreview(selectedFile, hintCardId);
  };

  const handleFileDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFileSelected(e.dataTransfer.files[0]);
    }
  };

  const generatePreview = async (targetFile, cardId = null, password = null, shouldSavePassword = false) => {
    setIsLoadingPreview(true);
    setError('');
    setPasswordError('');
    try {
      const data = await api.previewStatement(cardId, targetFile, password, shouldSavePassword);
      applyPreviewData(data);
    } catch (err) {
      const detailStr = String(err.detail || err.message || '');
      if (detailStr.includes('PASSWORD_REQUIRED') || detailStr.includes('INVALID_PASSWORD') || err.status === 401) {
        setShowPasswordModal(true);
        if (detailStr.includes('INVALID_PASSWORD')) {
          setPasswordError('That password did not open this statement. Please check and try again.');
        } else if (detailStr.includes('saved password')) {
          setPasswordError('Your saved password did not open this statement. Enter the password provided by your bank.');
        } else {
          setPasswordError('');
        }
      } else {
        setShowPasswordModal(false);
        setPdfPassword('');
        setError(detailStr || 'We were unable to read this statement. Please check that it is an original PDF, Excel, or CSV bank statement.');
      }
    } finally {
      setIsLoadingPreview(false);
    }
  };

  const handlePasswordSubmit = (e) => {
    e.preventDefault();
    if (!pdfPassword.trim()) {
      setPasswordError('Please enter your statement password.');
      return;
    }
    if (activePendingId) {
      const item = pendingQueue.find((p) => p.id === activePendingId);
      if (item) {
        handleReviewPending(item, pdfPassword, savePassword);
      }
    } else if (file) {
      const cid = selectedCardId ? Number(selectedCardId) : initialCardId ? Number(initialCardId) : null;
      generatePreview(file, cid, pdfPassword, savePassword);
    }
  };

  const handleReviewPending = async (item, password = null, shouldSavePassword = false) => {
    const targetCardId = pendingCardOverrides[item.id] || item.card_id || selectedCardId || activeCards[0]?.id;
    if (!targetCardId) {
      setError('Please choose which credit card this statement belongs to before reviewing.');
      return;
    }
    setActivePendingId(item.id);
    setSelectedCardId(String(targetCardId));
    setActiveTab('upload');
    setIsLoadingPreview(true);
    setError('');
    setPasswordError('');
    setImportSuccess(null);
    try {
      const data = await api.previewPendingStatement(item.id, Number(targetCardId), password, shouldSavePassword);
      applyPreviewData(data);
      fetchPendingQueue();
    } catch (err) {
      const detailStr = String(err.detail || err.message || '');
      if (detailStr.includes('PASSWORD_REQUIRED') || detailStr.includes('INVALID_PASSWORD') || err.status === 401) {
        setShowPasswordModal(true);
        if (detailStr.includes('INVALID_PASSWORD')) {
          setPasswordError('That password did not open this statement. Please try again.');
        } else {
          setPasswordError('');
        }
      } else {
        setShowPasswordModal(false);
        setPdfPassword('');
        setError(detailStr || 'We were unable to open this statement.');
        fetchPendingQueue();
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
      setError(err.message || 'Could not remove statement from review list.');
    }
  };

  const handleTrySample = async () => {
    setError('');
    setImportSuccess(null);
    try {
      const sampleName = 'emirates_nbd_statement_sample.csv';
      const res = await fetch(`/sample_statements/${sampleName}`);
      let blob;
      if (res.ok) {
        blob = await res.blob();
      } else {
        const csvText =
          `Transaction Date,Description,Amount,Type\n` +
          `12/10/2026,CARREFOUR HYPERMARKET DUBAI,245.50,Debit\n` +
          `15/10/2026,ENOC SERVICE STATION,160.00,Debit\n` +
          `19/10/2026,TALABAT DUBAI,92.00,Debit\n` +
          `24/10/2026,ONLINE PAYMENT THANK YOU,500.00,Credit\n`;
        blob = new Blob([csvText], { type: 'text/csv' });
      }
      const sampleFile = new File([blob], sampleName, { type: blob.type });
      setFile(sampleFile);
      generatePreview(sampleFile, selectedCardId ? Number(selectedCardId) : null);
    } catch {
      setError('Could not load the sample statement right now.');
    }
  };

  const handleCardConfirmChange = async (newCardId) => {
    setSelectedCardId(newCardId);
    if (file && newCardId && !activePendingId) {
      // Re-check duplicates & card assignment cleanly for the selected card
      await generatePreview(file, Number(newCardId), pdfPassword || null, false);
    }
  };

  const applyCustomColumnMapping = (dCol, descCol, aCol) => {
    if (!previewData?.raw_rows?.length) return;
    const updated = previewData.raw_rows.map((r, idx) => {
      const rawDate = r[dCol] || '';
      const rawDesc = r[descCol] || 'Transaction';
      const rawAmtStr = String(r[aCol] || '0').replace(/[^0-9.\-]/g, '');
      const parsedVal = parseFloat(rawAmtStr) || 0;
      const prevRow = editableRows[idx] || {};
      return {
        ...prevRow,
        id: idx,
        is_included: prevRow.is_included ?? true,
        is_installment: isInstallmentTransaction(rawDesc),
        raw_date: rawDate,
        edited_date: prevRow.edited_date || rawDate,
        raw_description: rawDesc,
        edited_description: rawDesc,
        edited_amount: Math.abs(parsedVal),
        edited_type: parsedVal < 0 ? 'credit' : prevRow.edited_type || 'debit',
      };
    });
    setEditableRows(updated);
  };

  const updateRowField = (idx, field, value) => {
    setEditableRows((prev) => prev.map((r, i) => (i === idx ? { ...r, [field]: value } : r)));
  };

  const removeRowEntirely = (idx) => {
    setEditableRows((prev) => prev.filter((_, i) => i !== idx));
  };

  const includedRows = editableRows.filter((r) => r.is_included);
  const regularEntries = editableRows
    .map((row, idx) => ({ row, idx }))
    .filter(({ row }) => !row.is_installment);
  const installmentEntries = editableRows
    .map((row, idx) => ({ row, idx }))
    .filter(({ row }) => row.is_installment);

  const toggleSelectAll = () => {
    const allSelected = includedRows.length === editableRows.length;
    setEditableRows((prev) => prev.map((r) => ({ ...r, is_included: !allSelected })));
  };

  const toggleAllInstallments = () => {
    const allInc = installmentEntries.every(({ row }) => row.is_included);
    setEditableRows((prev) =>
      prev.map((r) => (r.is_installment ? { ...r, is_included: !allInc } : r))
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
      const chosenCard = cards.find((c) => Number(c.id) === Number(selectedCardId));
      setImportSuccess({
        importedCount: result.imported_count,
        skippedCount: result.skipped_duplicates,
        cardLabel: chosenCard
          ? `${chosenCard.bank} ${chosenCard.name} ending ${chosenCard.last4}`
          : result.card_name || 'your card',
      });
      setPreviewData(null);
      setEditableRows([]);
      setFile(null);
      setActivePendingId(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      fetchHistory();
      fetchPendingQueue();
      if (onImportSuccess) onImportSuccess();
    } catch (err) {
      setError(err.message || 'We could not save these transactions. Please try again.');
    } finally {
      setIsCommitting(false);
    }
  };

  const confirmRollbackHistory = async () => {
    if (!rollbackTarget) return;
    setIsRollingBack(true);
    try {
      await api.deleteStatement(rollbackTarget.id);
      setRollbackTarget(null);
      setExpandedHistoryId(null);
      fetchHistory();
      if (onImportSuccess) onImportSuccess();
    } catch (err) {
      setError(err.message || 'Could not remove that imported statement.');
    } finally {
      setIsRollingBack(false);
    }
  };

  const renderEditableRow = (row, idx, isInstallmentRow) => {
    const progress = isInstallmentRow ? extractInstallmentProgress(row.edited_description) : null;
    return (
      <tr key={row.id} className={row.is_included ? 'hover:bg-slate-800/30' : 'opacity-45 bg-slate-950/40'}>
        <td className="px-3 py-2.5 text-center">
          <button
            type="button"
            onClick={() => updateRowField(idx, 'is_included', !row.is_included)}
            className="text-slate-300 hover:text-white"
            aria-label={row.is_included ? 'Exclude transaction' : 'Include transaction'}
          >
            {row.is_included ? (
              <CheckSquare className="w-4 h-4 text-blue-400" />
            ) : (
              <Square className="w-4 h-4 text-slate-600" />
            )}
          </button>
        </td>
        <td className="px-3 py-2.5 whitespace-nowrap">
          <input
            type="date"
            disabled={!row.is_included}
            value={row.edited_date || ''}
            onChange={(e) => updateRowField(idx, 'edited_date', e.target.value)}
            className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-[13px] text-white"
          />
        </td>
        <td className="px-3 py-2.5 min-w-[200px]">
          <div className="flex items-center gap-2">
            <input
              type="text"
              disabled={!row.is_included}
              value={row.edited_description}
              onChange={(e) => updateRowField(idx, 'edited_description', e.target.value)}
              className="w-full bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1 text-[13px] text-white"
            />
            {progress && (
              <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-purple-500/20 text-purple-300 border border-purple-500/30 shrink-0">
                {progress.current}/{progress.total}
              </span>
            )}
            {row.is_duplicate && (
              <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30 shrink-0">
                Duplicate
              </span>
            )}
          </div>
        </td>
        <td className="px-3 py-2.5 whitespace-nowrap">
          <button
            type="button"
            disabled={!row.is_included}
            onClick={() =>
              updateRowField(idx, 'edited_type', row.edited_type === 'credit' ? 'debit' : 'credit')
            }
            className={`px-2.5 py-1 rounded-lg text-[12px] font-semibold border ${
              row.edited_type === 'credit'
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                : 'bg-slate-800 text-slate-200 border-slate-700'
            }`}
          >
            {row.edited_type === 'credit' ? 'Payment / Credit' : 'Purchase / Charge'}
          </button>
        </td>
        <td className="px-3 py-2.5 whitespace-nowrap text-right">
          <input
            type="number"
            step="0.01"
            disabled={!row.is_included}
            value={row.edited_amount}
            onChange={(e) => updateRowField(idx, 'edited_amount', parseFloat(e.target.value) || 0)}
            className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-white font-mono font-bold text-[13px] w-24 text-right"
          />
        </td>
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
            className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1 text-[13px] text-white w-full"
          >
            <option value="">Uncategorised</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
            <option value="__new__">+ New Category...</option>
          </select>
        </td>
        <td className="px-3 py-2.5 text-center">
          <button
            type="button"
            onClick={() => removeRowEntirely(idx)}
            className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-500/10"
            aria-label="Remove row"
          >
            <X className="w-4 h-4" />
          </button>
        </td>
      </tr>
    );
  };

  const selectedCard = cards.find((c) => Number(c.id) === Number(selectedCardId));
  const needsCardSelection = Boolean(previewData && !selectedCardId);

  return (
    <div className="space-y-6 max-w-5xl mx-auto">
      {/* Page Heading */}
      <div>
        <h1 className="text-[26px] sm:text-[28px] font-bold text-white tracking-tight">
          Import Statements
        </h1>
        <p className="text-[15px] text-slate-400 mt-1">
          Add your credit card statements by uploading a file or forwarding your bank email.
        </p>
      </div>

      {/* Three Simple Tabs */}
      <div
        role="tablist"
        aria-label="Import Statements sections"
        className="flex items-center gap-2 border-b border-slate-800 overflow-x-auto pb-px"
      >
        {[
          { id: 'upload', label: 'Upload Statement', icon: UploadCloud },
          {
            id: 'email',
            label: 'Import by Email',
            icon: Mail,
            badge: pendingQueue.length > 0 ? pendingQueue.length : null,
          },
          {
            id: 'history',
            label: 'Import History',
            icon: History,
            badge: history.length > 0 ? history.length : null,
          },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-2 min-h-[44px] px-4 py-2.5 text-[15px] font-semibold border-b-2 whitespace-nowrap transition ${
                active
                  ? 'border-blue-500 text-white'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              <Icon className="w-4 h-4" />
              <span>{tab.label}</span>
              {tab.badge ? (
                <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-blue-500/20 text-blue-300">
                  {tab.badge}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>

      {/* Customer-friendly Error Banner */}
      {error && (
        <div className="flex flex-wrap items-center justify-between gap-3 p-4 bg-rose-500/10 border border-rose-500/30 rounded-2xl text-rose-200 text-[14px]">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() =>
              setIssueModal({
                isOpen: true,
                context: {
                  cardId: selectedCard?.id || null,
                  bankName: selectedCard?.bank || previewData?.detected_bank || '',
                  filename: file?.name || '',
                  detectedFormat: file?.name?.split('.').pop()?.toLowerCase() || 'pdf',
                  issueType: 'missing_transactions',
                  sampleContext: `Error: ${error}`,
                },
              })
            }
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-300 text-[13px] font-semibold shrink-0"
          >
            <Flag className="w-3.5 h-3.5" />
            <span>Report a problem</span>
          </button>
        </div>
      )}

      {/* Statements Waiting for Review (shown cleanly whenever emailed statements have arrived) */}
      {pendingQueue.length > 0 && activeTab !== 'history' && !previewData && (
        <section className="bg-slate-900 border border-blue-500/35 rounded-2xl p-5 shadow-lg space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-[18px] font-bold text-white flex items-center gap-2">
                <span>Statements to Review</span>
                <span className="px-2.5 py-0.5 rounded-full text-[12px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/30">
                  {pendingQueue.length} waiting
                </span>
              </h2>
              <p className="text-[14px] text-slate-400 mt-0.5">
                These statements arrived by email and are waiting for your review before being added to your account.
              </p>
            </div>
            <button
              type="button"
              onClick={fetchPendingQueue}
              className="inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Refresh</span>
            </button>
          </div>

          <div className="space-y-3">
            {pendingQueue.map((item) => {
              const badge = PENDING_STATUS_BADGE[item.status] || PENDING_STATUS_BADGE.ready;
              const chosenCardId = pendingCardOverrides[item.id] || item.card_id || '';
              return (
                <div
                  key={item.id}
                  className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[15px] font-bold text-white truncate">
                        {item.card_bank && item.card_name
                          ? `${item.card_bank} ${item.card_name} ending ${item.card_last4}`
                          : item.email_subject || 'Statement waiting for review'}
                      </span>
                      <span className={`px-2.5 py-0.5 rounded-full text-[12px] font-semibold border ${badge.cls}`}>
                        {badge.label}
                      </span>
                    </div>
                    <p className="text-[13px] text-slate-400 truncate">
                      {item.total_parsed > 0 ? `${item.total_parsed} transactions found` : 'Open to check transactions'}
                      {item.email_date ? ` · Received ${item.email_date}` : ''}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {!item.card_id && (
                      <select
                        value={chosenCardId}
                        onChange={(e) =>
                          setPendingCardOverrides((prev) => ({ ...prev, [item.id]: e.target.value }))
                        }
                        aria-label="Choose card for emailed statement"
                        className="min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 py-1.5 text-[13px] text-white"
                      >
                        <option value="">Choose card...</option>
                        {activeCards.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.bank} {c.name} (•••• {c.last4})
                          </option>
                        ))}
                      </select>
                    )}
                    <button
                      type="button"
                      onClick={() => handleReviewPending(item)}
                      className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold"
                    >
                      {item.status === 'needs_password' ? 'Enter Password' : 'Review Statement'}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDismissPending(item.id)}
                      className="min-h-[40px] px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 text-[13px] font-semibold"
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* ============================================================
          TAB 1: UPLOAD STATEMENT (DEFAULT)
         ============================================================ */}
      {activeTab === 'upload' && (
        <div className="space-y-6">
          {/* Post-Import Success View */}
          {importSuccess && !previewData && (
            <div className="bg-slate-900 border border-emerald-500/35 rounded-2xl p-6 sm:p-8 text-center space-y-5 shadow-xl">
              <div className="w-14 h-14 rounded-2xl bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 flex items-center justify-center mx-auto">
                <CheckCircle2 className="w-8 h-8" />
              </div>
              <div className="space-y-1.5">
                <h2 className="text-[22px] font-bold text-white">Statement imported successfully.</h2>
                <p className="text-[15px] text-slate-300">
                  Added <strong>{importSuccess.importedCount}</strong>{' '}
                  {importSuccess.importedCount === 1 ? 'transaction' : 'transactions'} to{' '}
                  <strong>{importSuccess.cardLabel}</strong>
                  {importSuccess.skippedCount > 0
                    ? ` (${importSuccess.skippedCount} already imported and skipped).`
                    : '.'}
                </p>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
                {onNavigateDashboard && (
                  <button
                    type="button"
                    onClick={onNavigateDashboard}
                    className="inline-flex items-center gap-2 min-h-[46px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[15px] font-semibold transition"
                  >
                    <span>View Dashboard</span>
                    <ArrowRight className="w-4 h-4" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setImportSuccess(null);
                    setPreviewData(null);
                    setFile(null);
                  }}
                  className="inline-flex items-center gap-2 min-h-[46px] px-5 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-[15px] font-semibold transition"
                >
                  <span>Import Another Statement</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setImportSuccess(null);
                    setActiveTab('email');
                  }}
                  className="inline-flex items-center gap-2 min-h-[46px] px-5 py-2.5 rounded-xl bg-slate-950 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[15px] font-semibold transition"
                >
                  <Mail className="w-4 h-4 text-blue-400" />
                  <span>Set Up Email Import</span>
                </button>
              </div>
            </div>
          )}

          {/* Large Simple Upload Dropzone */}
          {!previewData && !importSuccess && (
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 sm:p-8 shadow-xl space-y-6">
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={handleFileDrop}
                className={`rounded-2xl border-2 border-dashed p-8 sm:p-12 text-center transition ${
                  isDragging
                    ? 'border-blue-400 bg-blue-500/10'
                    : 'border-slate-700 bg-slate-950/50 hover:border-slate-600'
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.csv,.xlsx,.xls,.txt"
                  onChange={(e) => {
                    if (e.target.files?.[0]) handleFileSelected(e.target.files[0]);
                  }}
                  className="hidden"
                />
                <div className="w-16 h-16 rounded-2xl bg-blue-600/15 border border-blue-500/30 text-blue-400 flex items-center justify-center mx-auto mb-5">
                  <UploadCloud className="w-8 h-8" />
                </div>
                <h2 className="text-[22px] sm:text-[24px] font-bold text-white">
                  Upload your credit card statement
                </h2>
                <p className="text-[15px] text-slate-400 mt-2 max-w-md mx-auto">
                  Choose your PDF, Excel or CSV statement.
                </p>

                <div className="flex flex-wrap items-center justify-center gap-3 mt-6">
                  <button
                    type="button"
                    disabled={isLoadingPreview}
                    onClick={() => fileInputRef.current?.click()}
                    className="inline-flex items-center justify-center gap-2 min-h-[48px] px-6 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[15px] font-bold shadow-lg shadow-blue-600/20 transition disabled:opacity-50"
                  >
                    <UploadCloud className="w-5 h-5" />
                    <span>{isLoadingPreview ? 'Reading statement...' : 'Choose File'}</span>
                  </button>
                  <button
                    type="button"
                    disabled={isLoadingPreview}
                    onClick={handleTrySample}
                    className="inline-flex items-center justify-center gap-2 min-h-[48px] px-5 py-3 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 text-[15px] font-semibold transition"
                  >
                    <Sparkles className="w-4 h-4 text-blue-400" />
                    <span>Try a Sample</span>
                  </button>
                </div>

                <p className="text-[13px] text-slate-500 mt-4">
                  Or drag and drop your statement anywhere in this box. We&apos;ll identify your card automatically when possible.
                </p>

                <div className="mt-5 pt-4 border-t border-slate-800/80 flex flex-wrap items-center justify-center gap-4 text-[14px]">
                  <button
                    type="button"
                    onClick={() => setShowBanksModal(true)}
                    className="inline-flex items-center gap-1.5 text-blue-400 hover:text-blue-300 font-semibold"
                  >
                    <Building2 className="w-4 h-4" />
                    <span>Supported Banks</span>
                  </button>
                  <span className="text-slate-700 hidden sm:inline">•</span>
                  <a
                    href="/bank-statement-to-excel"
                    onClick={(e) => {
                      if (onOpenFreeConverter) {
                        e.preventDefault();
                        onOpenFreeConverter();
                      }
                    }}
                    className="inline-flex items-center gap-1.5 text-emerald-400 hover:text-emerald-300 font-semibold"
                  >
                    <FileText className="w-4 h-4" />
                    <span>Just need Excel? Use our free converter.</span>
                  </a>
                </div>
              </div>

              {/* Concise Honest Privacy Disclosure */}
              <div className="flex items-start gap-2.5 text-[13px] text-slate-400 px-1">
                <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <p>
                  Uploaded statements are read privately in memory and are never saved on our servers. Only the transactions you confirm are added to your account.
                </p>
              </div>
            </div>
          )}

          {/* Simple Post-Upload Statement Review Card */}
          {previewData && (
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-6">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <h2 className="text-[20px] font-bold text-white">Review Your Statement</h2>
                  <p className="text-[14px] text-slate-400 mt-0.5">
                    Check the summary below, then confirm to save your transactions.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setPreviewData(null);
                    setEditableRows([]);
                    setFile(null);
                    setActivePendingId(null);
                    if (fileInputRef.current) fileInputRef.current.value = '';
                  }}
                  className="text-[13px] font-semibold text-slate-400 hover:text-white"
                >
                  Cancel &amp; Upload Another
                </button>
              </div>

              {/* Automatic Card Match / Required Card Confirmation */}
              <div
                className={`rounded-2xl p-4 border space-y-3 ${
                  needsCardSelection
                    ? 'bg-amber-500/10 border-amber-500/35'
                    : 'bg-slate-950/70 border-slate-800'
                }`}
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <span className="text-[13px] font-semibold text-slate-400 block">Credit Card</span>
                    {selectedCard ? (
                      <span className="text-[16px] font-bold text-white">
                        {selectedCard.bank} {selectedCard.name} ending {selectedCard.last4}
                      </span>
                    ) : (
                      <span className="text-[16px] font-bold text-amber-200">
                        Please choose which card this statement belongs to
                      </span>
                    )}
                    {previewData.card_match_reason && (
                      <p className="text-[13px] text-slate-400 mt-0.5">{previewData.card_match_reason}</p>
                    )}
                  </div>

                  <div className="sm:w-72 shrink-0">
                    <select
                      aria-label="Select credit card for this statement"
                      value={selectedCardId}
                      onChange={(e) => handleCardConfirmChange(e.target.value)}
                      className="w-full min-h-[42px] bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-[14px] text-white"
                    >
                      <option value="">Choose your credit card...</option>
                      {activeCards.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.bank} {c.name} (•••• {c.last4})
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </div>

              {/* Clean Review Summary Metrics */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4">
                  <span className="text-[12px] font-semibold text-slate-400 block">Statement Period</span>
                  <span className="text-[15px] font-bold text-white block mt-1">
                    {formatStatementPeriod(
                      previewData.statement_period_start,
                      previewData.statement_period_end
                    )}
                  </span>
                  {previewData.statement_due_date && (
                    <span className="text-[12px] text-amber-300 block mt-0.5">
                      Due {formatShortDate(previewData.statement_due_date)}
                    </span>
                  )}
                </div>
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4">
                  <span className="text-[12px] font-semibold text-slate-400 block">Transactions</span>
                  <span className="text-[20px] font-bold text-white tabular-nums block mt-1">
                    {previewData.total_parsed}
                  </span>
                  <span className="text-[12px] text-slate-400 block mt-0.5">
                    {previewData.duplicate_status === 'all_duplicates'
                      ? 'Already imported'
                      : previewData.duplicate_count > 0
                      ? `${previewData.duplicate_count} duplicates skipped`
                      : 'All new'}
                  </span>
                </div>
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4">
                  <span className="text-[12px] font-semibold text-slate-400 block">Purchases</span>
                  <span className="text-[18px] font-bold text-white tabular-nums block mt-1">
                    {formatAed(previewData.purchases_total_aed)}
                  </span>
                  <span className="text-[12px] text-slate-400 block mt-0.5">
                    Charges: {formatAed(previewData.bank_charges_total_aed)}
                  </span>
                </div>
                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4">
                  <span className="text-[12px] font-semibold text-slate-400 block">Payments &amp; Credits</span>
                  <span className="text-[18px] font-bold text-emerald-400 tabular-nums block mt-1">
                    {formatAed(previewData.payments_total_aed)}
                  </span>
                  <span className="text-[12px] text-slate-400 block mt-0.5">
                    {previewData.reconciliation_status === 'matched'
                      ? 'Totals verified'
                      : previewData.reconciliation_status === 'variance'
                      ? 'Check summary difference'
                      : 'Ready for review'}
                  </span>
                </div>
              </div>

              {/* Honest Reconciliation / Duplicate Notice */}
              {previewData.reconciliation_note && (
                <div
                  className={`rounded-xl px-4 py-3 text-[14px] border flex items-start gap-2.5 ${
                    previewData.reconciliation_status === 'matched'
                      ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-200'
                      : previewData.reconciliation_status === 'variance'
                      ? 'bg-amber-500/10 border-amber-500/30 text-amber-100'
                      : 'bg-slate-950/70 border-slate-800 text-slate-300'
                  }`}
                >
                  {previewData.reconciliation_status === 'matched' ? (
                    <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
                  ) : (
                    <AlertCircle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
                  )}
                  <span>{previewData.reconciliation_note}</span>
                </div>
              )}

              {previewData.duplicate_status === 'all_duplicates' && (
                <div className="rounded-xl px-4 py-3 text-[14px] bg-amber-500/10 border border-amber-500/30 text-amber-100">
                  All {previewData.total_parsed} transactions in this file have already been imported for this card. You can open Review Transactions if you want to check individual entries.
                </div>
              )}

              {/* Primary Review & Confirm Actions */}
              <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800">
                <div className="flex flex-wrap items-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => setShowTransactionsTable((v) => !v)}
                    className="inline-flex items-center gap-2 min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-[14px] font-semibold transition"
                  >
                    {showTransactionsTable ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    <span>{showTransactionsTable ? 'Hide Transactions' : 'Review Transactions'}</span>
                  </button>

                  {previewData.needs_column_mapping && (
                    <button
                      type="button"
                      onClick={() => setShowColumnMapper((v) => !v)}
                      className="inline-flex items-center gap-1.5 min-h-[44px] px-3.5 py-2 rounded-xl bg-slate-950 hover:bg-slate-800 border border-slate-700 text-slate-300 text-[13px] font-semibold"
                    >
                      <SlidersHorizontal className="w-4 h-4" />
                      <span>Match statement columns</span>
                    </button>
                  )}
                </div>

                <button
                  type="button"
                  disabled={isCommitting || needsCardSelection || includedRows.length === 0}
                  onClick={handleCommitImport}
                  className="inline-flex items-center justify-center gap-2 min-h-[48px] px-6 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-[15px] font-bold shadow-lg shadow-emerald-600/20 transition disabled:opacity-45"
                >
                  <CheckCircle2 className="w-5 h-5" />
                  <span>
                    {isCommitting
                      ? 'Importing...'
                      : `Confirm Import (${includedRows.length})`}
                  </span>
                </button>
              </div>

              {/* Contextual Column Matcher (ONLY shown if needed & expanded) */}
              {showColumnMapper && previewData.raw_headers?.length > 0 && (
                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-3">
                  <h3 className="text-[14px] font-bold text-white">Match statement columns</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-[13px]">
                    <div>
                      <label className="block text-slate-400 mb-1">Date column</label>
                      <select
                        value={mappedDateCol}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          setMappedDateCol(v);
                          applyCustomColumnMapping(v, mappedDescCol, mappedAmtCol);
                        }}
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-white"
                      >
                        {previewData.raw_headers.map((h, i) => (
                          <option key={i} value={i}>
                            {h || `Column ${i + 1}`}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-slate-400 mb-1">Merchant / description column</label>
                      <select
                        value={mappedDescCol}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          setMappedDescCol(v);
                          applyCustomColumnMapping(mappedDateCol, v, mappedAmtCol);
                        }}
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-white"
                      >
                        {previewData.raw_headers.map((h, i) => (
                          <option key={i} value={i}>
                            {h || `Column ${i + 1}`}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-slate-400 mb-1">Amount column</label>
                      <select
                        value={mappedAmtCol}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          setMappedAmtCol(v);
                          applyCustomColumnMapping(mappedDateCol, mappedDescCol, v);
                        }}
                        className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-white"
                      >
                        {previewData.raw_headers.map((h, i) => (
                          <option key={i} value={i}>
                            {h || `Column ${i + 1}`}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                </div>
              )}

              {/* Expandable Editable Transactions Table + Dedicated Purple Installments Section */}
              {showTransactionsTable && (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                    <button
                      type="button"
                      onClick={toggleSelectAll}
                      className="inline-flex items-center gap-1.5 font-semibold text-slate-300 hover:text-white"
                    >
                      {includedRows.length === editableRows.length ? (
                        <CheckSquare className="w-4 h-4 text-blue-400" />
                      ) : (
                        <Square className="w-4 h-4 text-slate-500" />
                      )}
                      <span>
                        {includedRows.length} of {editableRows.length} transactions selected
                      </span>
                    </button>
                  </div>

                  {regularEntries.length > 0 && (
                    <div className="border border-slate-800 rounded-xl overflow-hidden">
                      <div className="max-h-[420px] overflow-auto">
                        <table className="w-full text-left text-[13px]">
                          <thead className="bg-slate-950/90 sticky top-0 text-slate-400 text-[11px] uppercase border-b border-slate-800">
                            <tr>
                              <th className="px-3 py-2.5 text-center">Keep</th>
                              <th className="px-3 py-2.5">Date</th>
                              <th className="px-3 py-2.5">Merchant</th>
                              <th className="px-3 py-2.5">Type</th>
                              <th className="px-3 py-2.5 text-right">Amount (AED)</th>
                              <th className="px-3 py-2.5">Category</th>
                              <th className="px-3 py-2.5 text-center">Remove</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-800">
                            {regularEntries.map(({ row, idx }) => renderEditableRow(row, idx, false))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  {/* Preserved Dedicated Purple Installment Plans & EMIs Section */}
                  {installmentEntries.length > 0 && (
                    <div className="border border-purple-500/35 bg-purple-950/15 rounded-xl overflow-hidden">
                      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 bg-purple-950/40 border-b border-purple-500/25">
                        <div className="flex items-center gap-2">
                          <CalendarClock className="w-4 h-4 text-purple-300" />
                          <h3 className="text-[14px] font-bold text-white">
                            Installment Plans &amp; EMIs ({installmentEntries.length})
                          </h3>
                        </div>
                        <button
                          type="button"
                          onClick={toggleAllInstallments}
                          className="px-3 py-1 rounded-lg bg-purple-500/15 hover:bg-purple-500/25 text-purple-200 border border-purple-500/30 text-[12px] font-semibold"
                        >
                          {installmentEntries.every(({ row }) => row.is_included)
                            ? 'Uncheck Installments'
                            : 'Select Installments'}
                        </button>
                      </div>
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-[13px]">
                          <tbody className="divide-y divide-purple-500/15">
                            {installmentEntries.map(({ row, idx }) => renderEditableRow(row, idx, true))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* ============================================================
          TAB 2: IMPORT BY EMAIL
         ============================================================ */}
      {activeTab === 'email' && (
        <ImportEmailTab
          onCheckStatements={fetchPendingQueue}
          onOpenAccountSettings={onOpenAccountSettings}
        />
      )}

      {/* ============================================================
          TAB 3: IMPORT HISTORY
         ============================================================ */}
      {activeTab === 'history' && (
        <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[20px] font-bold text-white">Import History</h2>
              <p className="text-[14px] text-slate-400">
                Review past statements, check overlapping periods, or safely remove an import.
              </p>
            </div>
            <span className="text-[13px] font-semibold text-slate-400">
              {history.length} {history.length === 1 ? 'statement' : 'statements'}
            </span>
          </div>

          {isLoadingHistory ? (
            <div className="py-10 text-center text-[14px] text-slate-400">Loading import history...</div>
          ) : history.length === 0 ? (
            <div className="py-10 text-center rounded-2xl border border-dashed border-slate-800 space-y-3">
              <p className="text-[15px] text-slate-400">You haven&apos;t imported any statements yet.</p>
              <button
                type="button"
                onClick={() => setActiveTab('upload')}
                className="min-h-[42px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold"
              >
                Upload Your First Statement
              </button>
            </div>
          ) : (
            <div className="space-y-3">
              {history.map((item) => {
                const stBadge = IMPORT_STATUS_BADGE[item.import_status] || IMPORT_STATUS_BADGE.imported;
                const isExpanded = expandedHistoryId === item.id;
                const cardTitle =
                  item.card_bank && item.card_name
                    ? `${item.card_bank} ${item.card_name}${item.card_last4 ? ` ending ${item.card_last4}` : ''}`
                    : item.card_name || 'Credit Card';
                return (
                  <div
                    key={item.id}
                    className="rounded-2xl bg-slate-950/60 border border-slate-800 p-4 space-y-3"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[16px] font-bold text-white">{cardTitle}</span>
                          <span className={`px-2.5 py-0.5 rounded-full text-[12px] font-semibold border ${stBadge.cls}`}>
                            {stBadge.label}
                          </span>
                        </div>
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[14px] text-slate-400">
                          <span>{formatStatementPeriod(item.date_range_start, item.date_range_end)}</span>
                          <span>•</span>
                          <span>
                            {item.imported_count} {item.imported_count === 1 ? 'transaction' : 'transactions'}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 shrink-0">
                        <button
                          type="button"
                          onClick={() => setExpandedHistoryId(isExpanded ? null : item.id)}
                          className="inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          <span>{isExpanded ? 'Hide Details' : 'View Details'}</span>
                        </button>

                        {/* Protected More Options Menu (replaces exposed red Trash icon!) */}
                        <div className="relative">
                          <button
                            type="button"
                            aria-label={`More options for ${cardTitle}`}
                            onClick={() =>
                              setOpenHistoryMenuId(openHistoryMenuId === item.id ? null : item.id)
                            }
                            className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 transition"
                          >
                            <MoreVertical className="w-4 h-4" />
                          </button>
                          {openHistoryMenuId === item.id && (
                            <div className="absolute right-0 mt-1 w-48 bg-slate-950 border border-slate-700 rounded-xl shadow-2xl py-1.5 z-30 text-[13px]">
                              <button
                                type="button"
                                onClick={() => {
                                  setOpenHistoryMenuId(null);
                                  setExpandedHistoryId(isExpanded ? null : item.id);
                                }}
                                className="w-full px-3.5 py-2 text-left text-slate-200 hover:bg-slate-800"
                              >
                                View Details
                              </button>
                              {onNavigateTransactions && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setOpenHistoryMenuId(null);
                                    onNavigateTransactions(item.card_id);
                                  }}
                                  className="w-full px-3.5 py-2 text-left text-slate-200 hover:bg-slate-800"
                                >
                                  View Transactions
                                </button>
                              )}
                              <div className="my-1 border-t border-slate-800" />
                              <button
                                type="button"
                                onClick={() => {
                                  setOpenHistoryMenuId(null);
                                  setRollbackTarget({
                                    id: item.id,
                                    filename: item.filename,
                                    cardTitle,
                                    importedCount: item.imported_count,
                                  });
                                }}
                                className="w-full px-3.5 py-2 text-left text-rose-400 hover:bg-rose-500/10 flex items-center gap-2"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                                <span>Remove Import</span>
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    </div>

                    {item.overlap_warning && (
                      <div className="rounded-xl bg-amber-500/10 border border-amber-500/25 px-3.5 py-2 text-[13px] text-amber-200">
                        {item.overlap_warning}
                      </div>
                    )}

                    {/* Expandable Technical Details */}
                    {isExpanded && (
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-3 border-t border-slate-800 text-[13px]">
                        <div>
                          <span className="text-slate-500 block text-[12px]">Original File</span>
                          <span className="text-slate-200 break-all">{item.filename}</span>
                        </div>
                        <div>
                          <span className="text-slate-500 block text-[12px]">Imported On</span>
                          <span className="text-slate-200">{formatShortDate(item.import_timestamp)}</span>
                        </div>
                        <div>
                          <span className="text-slate-500 block text-[12px]">Purchases &amp; Charges</span>
                          <span className="text-white font-mono font-semibold">{formatAed(item.total_debits)}</span>
                        </div>
                        <div>
                          <span className="text-slate-500 block text-[12px]">Payments &amp; Credits</span>
                          <span className="text-emerald-400 font-mono font-semibold">{formatAed(item.total_credits)}</span>
                          {item.skipped_duplicates > 0 && (
                            <span className="block text-[11px] text-slate-400">
                              {item.skipped_duplicates} duplicates skipped
                            </span>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Supported Banks Modal */}
      {showBanksModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl max-w-md w-full p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-[18px] font-bold text-white">Supported UAE Banks</h3>
              <button
                type="button"
                onClick={() => setShowBanksModal(false)}
                aria-label="Close supported banks"
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-[14px] text-slate-400">
              CardWise reads PDF, Excel, and CSV credit card statements from these 11 UAE banks:
            </p>
            <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[14px] text-slate-200">
              {SUPPORTED_UAE_BANKS.map((bank) => (
                <li
                  key={bank}
                  className="flex items-center gap-2 px-3 py-2 rounded-xl bg-slate-950/70 border border-slate-800"
                >
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{bank}</span>
                </li>
              ))}
            </ul>
            <p className="text-[13px] text-slate-500">
              Have a CSV or Excel statement from another bank? You can upload it too and review every transaction before saving.
            </p>
          </div>
        </div>
      )}

      {/* Password-Protected Statement Modal (Opt-In Checkbox Unchecked By Default) */}
      {showPasswordModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handlePasswordSubmit}
            className="bg-slate-900 border border-slate-800 rounded-2xl max-w-md w-full p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-amber-500/15 text-amber-300 border border-amber-500/30">
                  <Lock className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-[18px] font-bold text-white">Statement Password Required</h3>
                  <p className="text-[13px] text-slate-400">Enter the statement password provided by your bank.</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  setShowPasswordModal(false);
                  setPdfPassword('');
                  setPasswordError('');
                }}
                aria-label="Close password prompt"
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {passwordError && (
              <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-[13px]">
                {passwordError}
              </div>
            )}

            <div>
              <label className="block text-[13px] font-semibold text-slate-300 mb-1.5">
                PDF Statement Password
              </label>
              <input
                type="password"
                autoFocus
                value={pdfPassword}
                onChange={(e) => setPdfPassword(e.target.value)}
                placeholder="Enter statement password"
                className="w-full min-h-[44px] bg-slate-950 border border-slate-700 rounded-xl px-3.5 py-2.5 text-[15px] text-white"
              />
              <p className="text-[12px] text-slate-500 mt-1.5">
                This is only the PDF file password (often your birth date or card digits). Never enter your online banking login password or OTP.
              </p>
            </div>

            <label className="flex items-start gap-2.5 text-[13px] text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={savePassword}
                onChange={(e) => setSavePassword(e.target.checked)}
                className="mt-0.5 rounded border-slate-600 bg-slate-950"
              />
              <span>Remember password for future statements for this card (optional)</span>
            </label>

            <div className="flex justify-end gap-2.5 pt-2">
              <button
                type="button"
                onClick={() => {
                  setShowPasswordModal(false);
                  setPdfPassword('');
                  setPasswordError('');
                }}
                className="min-h-[42px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[14px] font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isLoadingPreview}
                className="min-h-[42px] px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold disabled:opacity-50"
              >
                {isLoadingPreview ? 'Opening...' : 'Open Statement'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* 2-Step Double Confirmation Modal for Removing an Imported Statement */}
      <DoubleConfirmModal
        isOpen={Boolean(rollbackTarget)}
        title="Remove This Imported Statement?"
        description={
          rollbackTarget
            ? `You are about to remove the imported statement for ${rollbackTarget.cardTitle} ("${rollbackTarget.filename}"). This will permanently delete ${rollbackTarget.importedCount} linked ${
                rollbackTarget.importedCount === 1 ? 'transaction' : 'transactions'
              } and update your spending analytics.`
            : ''
        }
        finalWarning={
          rollbackTarget
            ? `Final confirmation: Permanently delete 1 statement record and ${rollbackTarget.importedCount} linked ${
                rollbackTarget.importedCount === 1 ? 'transaction' : 'transactions'
              }? This cannot be undone.`
            : ''
        }
        confirmLabel="Yes, Remove Statement & Transactions"
        isProcessing={isRollingBack}
        onCancel={() => setRollbackTarget(null)}
        onConfirm={confirmRollbackHistory}
      />

      <ReportParsingIssueModal
        isOpen={issueModal.isOpen}
        onClose={() => setIssueModal({ isOpen: false, context: {} })}
        context={issueModal.context}
      />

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
