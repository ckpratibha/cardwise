import React, { useState, useRef, useEffect, useCallback } from 'react';
import {
  FileText,
  FileSpreadsheet,
  UploadCloud,
  Lock,
  Eye,
  EyeOff,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  Download,
  Trash2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  ArrowRight,
  ChevronDown,
  Building2,
  CreditCard,
  Landmark,
  Table2,
  HelpCircle,
  Check,
  X,
} from 'lucide-react';
import FreeToolsLayout from '../components/FreeToolsLayout';
import { trackConversionEvent } from '../utils/analytics';

const PROGRESS_STEPS = [
  'Reading your statement...',
  'Identifying transactions...',
  'Checking totals...',
  'Preparing your Excel file...',
];

const FALLBACK_BANKS = [
  { id: 'enbd', name: 'Emirates NBD', credit_card: 'tested', bank_account: 'tested', notes: 'Credit cards (incl. Liv.) and Current/Savings account PDFs' },
  { id: 'adcb', name: 'ADCB', credit_card: 'tested', bank_account: 'tested', notes: 'Touchpoints, Essential & Cashback cards and bank accounts' },
  { id: 'fab', name: 'FAB (First Abu Dhabi Bank)', credit_card: 'tested', bank_account: 'tested', notes: 'Credit cards and Current/Savings account PDFs' },
  { id: 'mashreq', name: 'Mashreq', credit_card: 'tested', bank_account: 'tested', notes: 'Mashreq & Neo credit cards and bank accounts' },
  { id: 'hsbc', name: 'HSBC UAE', credit_card: 'tested', bank_account: 'tested', notes: 'Live+ & Cashback cards and HSBC UAE bank accounts' },
  { id: 'dib', name: 'Dubai Islamic Bank', credit_card: 'tested', bank_account: 'tested', notes: 'Al Islami covered cards and DIB bank accounts' },
  { id: 'ei', name: 'Emirates Islamic', credit_card: 'tested', bank_account: 'tested', notes: 'RTA, Switch & Skywards cards and bank accounts' },
  { id: 'rakbank', name: 'RAKBANK', credit_card: 'tested', bank_account: 'tested', notes: 'RAKBANK credit cards and bank account statements' },
  { id: 'cbd', name: 'Commercial Bank of Dubai', credit_card: 'tested', bank_account: 'tested', notes: 'CBD credit cards and bank account PDFs' },
  { id: 'ajman', name: 'Ajman Bank', credit_card: 'tested', bank_account: 'generic_fallback', notes: 'ULTRACASH credit cards (tested) & tabular bank accounts' },
  { id: 'scb', name: 'Standard Chartered UAE', credit_card: 'tested', bank_account: 'generic_fallback', notes: 'SimplyCash credit cards (tested) & tabular bank accounts' },
  { id: 'wio', name: 'Wio Bank', credit_card: 'generic_fallback', bank_account: 'tested', notes: 'Wio Personal & Business accounts (tested) & credit statements' },
  { id: 'adib', name: 'ADIB (Abu Dhabi Islamic Bank)', credit_card: 'tested', bank_account: 'tested', notes: 'ADIB Covered Cards and Current/Savings account PDFs' },
];

const CONVERTER_FAQS = [
  {
    q: 'Is the PDF Bank Statement to Excel Converter really free?',
    a: 'Yes. You can convert supported bank account and credit card PDF statements into Excel (.xlsx) and CSV files completely free with no registration, email address, or credit card required.',
  },
  {
    q: 'Do I need to create an account or log in to download my Excel file?',
    a: 'No. Your Excel and CSV downloads unlock immediately after conversion without signing up. Creating a CardWise account is completely optional if you later want automated spending insights, budgets, or EMI tracking.',
  },
  {
    q: 'How are my PDF statements and passwords handled for privacy?',
    a: 'Your PDF is sent over encrypted HTTPS and processed strictly in temporary server memory to extract transactions and generate your spreadsheet. We never permanently store guest PDFs, passwords, transactions, or Excel files in our database or on disk. Temporary download access expires automatically after 10 minutes — or immediately when you click Clear My Data.',
  },
  {
    q: 'What if my UAE bank statement PDF is password protected?',
    a: 'Upload your encrypted PDF normally. CardWise automatically detects password protection and asks for the PDF unlock password provided by your bank. Your password is used once in memory to unlock the document and is never saved, logged, or included in your download.',
  },
  {
    q: 'Does it work with scanned or photographed bank statements?',
    a: 'No. This converter works with original digital PDF statements downloaded directly from your bank or emailed to you. If you upload a scanned image PDF, CardWise will let you know so you can download the original digital PDF from your bank instead.',
  },
  {
    q: 'What is the difference between Standard Excel and Detailed Excel?',
    a: 'Standard Excel gives you a single clean Transactions worksheet ready for sorting, filtering, accounting, or pivot tables. Detailed Excel adds Statement Summary, Category Summary, Monthly Summary, Bank Charges, and (when needed) a Review Required worksheet.',
  },
  {
    q: 'How does CardWise verify conversion accuracy?',
    a: 'Before generating your Excel file, CardWise checks whether Opening/Previous Balance plus Credits minus Debits matches the Closing Balance printed on your statement (using decimal-safe arithmetic). If anything cannot be reconciled, CardWise clearly flags it rather than inventing missing numbers.',
  },
  {
    q: 'Is CardWise affiliated with any UAE bank?',
    a: 'No. CardWise is an independent financial tool built to help UAE residents organise their own downloaded bank and credit card statements. Never share your online banking login, PIN, CVV, or OTP.',
  },
];

function formatDateReadable(iso) {
  if (!iso) return '—';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

function formatMoney(val, currency = 'AED') {
  if (val === null || val === undefined || val === '') return '—';
  const n = Number(val);
  if (Number.isNaN(n)) return '—';
  return `${currency} ${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function getStatusStyles(statusCode) {
  if (statusCode === 'verified') {
    return {
      badge: 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300',
      icon: CheckCircle2,
      banner: 'bg-emerald-500/10 border-emerald-500/30',
    };
  }
  if (statusCode === 'review_recommended') {
    return {
      badge: 'bg-amber-500/15 border-amber-500/40 text-amber-300',
      icon: AlertTriangle,
      banner: 'bg-amber-500/10 border-amber-500/30',
    };
  }
  if (statusCode === 'incomplete') {
    return {
      badge: 'bg-rose-500/15 border-rose-500/40 text-rose-300',
      icon: AlertCircle,
      banner: 'bg-rose-500/10 border-rose-500/30',
    };
  }
  return {
    badge: 'bg-blue-500/15 border-blue-500/40 text-blue-300',
    icon: ShieldCheck,
    banner: 'bg-blue-500/10 border-blue-500/30',
  };
}

export default function BankStatementConverter({
  user = null,
  cards = [],
  onNavigateHome,
  onOpenTool,
  onAnalyseSession,
  onExploreDemo,
  onSignIn,
  onGetStarted,
  onBackToDashboard,
  onImportedToAccount,
}) {
  const fileInputRef = useRef(null);
  const progressTimerRef = useRef(null);

  const [banksMatrix, setBanksMatrix] = useState(FALLBACK_BANKS);
  const [limits, setLimits] = useState({ max_file_mb: 15, max_pages: 60, session_ttl_minutes: 10 });
  const [privacyDisclosure, setPrivacyDisclosure] = useState(
    'Your PDF is processed securely over HTTPS in temporary server memory to build your Excel or CSV file. Neither your PDF, password, nor transactions are permanently saved. Temporary data is removed automatically after 10 minutes or immediately when you click Clear My Data.'
  );

  // Converter state
  const [isDragging, setIsDragging] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [progressStepIdx, setProgressStepIdx] = useState(0);
  const [errorMsg, setErrorMsg] = useState('');
  const [clearedNotice, setClearedNotice] = useState(false);

  // Password prompt state (retry without re-upload!)
  const [pendingUnlockId, setPendingUnlockId] = useState(null);
  const [pdfPassword, setPdfPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [passwordError, setPasswordError] = useState('');
  const [isUnlocking, setIsUnlocking] = useState(false);

  // Converted session state
  const [result, setResult] = useState(null);
  const [excelMode, setExcelMode] = useState('detailed'); // 'detailed' | 'standard'
  const [includeCategories, setIncludeCategories] = useState(true);
  const [isReconfiguring, setIsReconfiguring] = useState(false);
  const [bankOverride, setBankOverride] = useState('');
  const [typeOverride, setTypeOverride] = useState('');
  const [hasDownloaded, setHasDownloaded] = useState(false);
  const [isDownloading, setIsDownloading] = useState(''); // '' | 'excel' | 'csv'

  // Optional explicit-consent import for signed-in users
  const [showSaveToAccount, setShowSaveToAccount] = useState(false);
  const [targetCardId, setTargetCardId] = useState('');
  const [saveConsent, setSaveConsent] = useState(false);
  const [isSavingToAccount, setIsSavingToAccount] = useState(false);
  const [savedAccountNotice, setSavedAccountNotice] = useState('');

  // Sample output preview tab & FAQ accordion
  const [sampleTab, setSampleTab] = useState('bank_account'); // 'bank_account' | 'credit_card'
  const [openFaqIdx, setOpenFaqIdx] = useState(0);

  useEffect(() => {
    trackConversionEvent('converter_page_visited', { source: 'converter_tool', oncePerSession: true });
    fetch('/api/tools/converter/supported-banks', { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data) return;
        if (Array.isArray(data.banks) && data.banks.length > 0) setBanksMatrix(data.banks);
        if (data.limits) setLimits(data.limits);
        if (data.privacy?.disclosure) setPrivacyDisclosure(data.privacy.disclosure);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (cards.length > 0 && !targetCardId) {
      setTargetCardId(String(cards[0].id));
    }
  }, [cards, targetCardId]);

  const stopProgressTimer = useCallback(() => {
    if (progressTimerRef.current) {
      clearInterval(progressTimerRef.current);
      progressTimerRef.current = null;
    }
  }, []);

  const startProgressTimer = useCallback(() => {
    stopProgressTimer();
    setProgressStepIdx(0);
    progressTimerRef.current = setInterval(() => {
      setProgressStepIdx((prev) => (prev < PROGRESS_STEPS.length - 1 ? prev + 1 : prev));
    }, 650);
  }, [stopProgressTimer]);

  useEffect(() => () => stopProgressTimer(), [stopProgressTimer]);

  const applyConvertedResult = (data) => {
    setResult(data);
    setIncludeCategories(Boolean(data.include_categories));
    setBankOverride(data.bank_confidence === 'high' ? data.bank_name : '');
    setTypeOverride(data.statement_type || 'bank_account');
    setHasDownloaded(false);
    setClearedNotice(false);
    setSavedAccountNotice('');
    setShowSaveToAccount(false);
    setSaveConsent(false);
  };

  const handleFileUpload = async (file) => {
    if (!file) return;
    setErrorMsg('');
    setPasswordError('');
    setClearedNotice(false);

    // Quick client-side PDF check (server also validates %PDF- magic bytes)
    const nameLow = (file.name || '').toLowerCase();
    if (!nameLow.endsWith('.pdf') && file.type && file.type !== 'application/pdf') {
      setErrorMsg('Please select a bank or credit card statement PDF.');
      return;
    }
    if (file.size > limits.max_file_mb * 1024 * 1024) {
      setErrorMsg(`This PDF is larger than the ${limits.max_file_mb} MB limit. Please upload a single statement PDF.`);
      return;
    }

    setIsProcessing(true);
    setResult(null);
    setPendingUnlockId(null);
    startProgressTimer();

    try {
      const form = new FormData();
      form.append('file', file);
      form.append('include_categories', String(includeCategories));

      const res = await fetch('/api/tools/converter/convert', {
        method: 'POST',
        body: form,
        credentials: 'include',
      });
      const data = await res.json().catch(() => ({}));

      if (!res.ok) {
        setErrorMsg(data.detail || "We couldn't recognise this statement format.");
        return;
      }

      if (data.status === 'password_required' && data.unlock_id) {
        setPendingUnlockId(data.unlock_id);
        setPdfPassword('');
        setShowPassword(false);
        return;
      }

      applyConvertedResult(data);
    } catch {
      setErrorMsg('Unable to reach the converter right now. Please check your connection and try again.');
    } finally {
      stopProgressTimer();
      setIsProcessing(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleUnlockSubmit = async (e) => {
    e.preventDefault();
    if (!pendingUnlockId || !pdfPassword.trim()) return;
    setPasswordError('');
    setIsUnlocking(true);
    startProgressTimer();

    try {
      const res = await fetch('/api/tools/converter/unlock', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          unlock_id: pendingUnlockId,
          password: pdfPassword,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setPasswordError(data.detail || 'That password did not unlock your statement. Please try again.');
        if (res.status === 404 || res.status === 403 || String(data.detail || '').includes('Too many')) {
          setPendingUnlockId(null);
          setErrorMsg(data.detail || 'Your upload session expired. Please select your PDF again.');
        }
        return;
      }
      setPendingUnlockId(null);
      setPdfPassword('');
      applyConvertedResult(data);
    } catch {
      setPasswordError('Connection error while unlocking your statement. Please try again.');
    } finally {
      stopProgressTimer();
      setIsUnlocking(false);
    }
  };

  const handleTrySample = async (sampleId = 'enbd_account') => {
    setErrorMsg('');
    setPasswordError('');
    setPendingUnlockId(null);
    setClearedNotice(false);
    setIsProcessing(true);
    startProgressTimer();

    try {
      const res = await fetch('/api/tools/converter/sample', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ sample_id: sampleId, include_categories: includeCategories }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErrorMsg(data.detail || 'Unable to load the sample statement right now.');
        return;
      }
      applyConvertedResult(data);
    } catch {
      setErrorMsg('Unable to load the sample statement right now.');
    } finally {
      stopProgressTimer();
      setIsProcessing(false);
    }
  };

  const handleReconfigure = async (overrides = {}) => {
    if (!result?.session_id) return;
    setIsReconfiguring(true);
    setErrorMsg('');
    try {
      const payload = {
        session_id: result.session_id,
        ...overrides,
      };
      const res = await fetch('/api/tools/converter/reconfigure', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErrorMsg(data.detail || 'Could not update statement settings.');
        return;
      }
      applyConvertedResult(data);
    } catch {
      setErrorMsg('Connection error while updating settings.');
    } finally {
      setIsReconfiguring(false);
    }
  };

  const handleDownload = async (format) => {
    if (!result?.session_id) return;
    setIsDownloading(format);
    setErrorMsg('');
    try {
      const url =
        format === 'excel'
          ? `/api/tools/converter/download/${encodeURIComponent(result.session_id)}/excel?mode=${encodeURIComponent(excelMode)}`
          : `/api/tools/converter/download/${encodeURIComponent(result.session_id)}/csv`;

      const res = await fetch(url, { method: 'GET', credentials: 'include' });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        setErrorMsg(errData.detail || 'This temporary session expired. Please convert your statement again.');
        return;
      }
      const blob = await res.blob();
      const disp = res.headers.get('Content-Disposition') || '';
      const fnMatch = disp.match(/filename="([^"]+)"/i);
      const fallbackName =
        format === 'excel'
          ? `CardWise_Statement_${excelMode === 'standard' ? 'Standard' : 'Detailed'}.xlsx`
          : 'CardWise_Statement_Transactions.csv';
      const filename = fnMatch ? fnMatch[1] : fallbackName;

      const blobUrl = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => window.URL.revokeObjectURL(blobUrl), 1500);
      setHasDownloaded(true);
    } catch {
      setErrorMsg('Download failed. Please try again.');
    } finally {
      setIsDownloading('');
    }
  };

  const handleClearMyData = async () => {
    const sid = result?.session_id || pendingUnlockId;
    if (sid) {
      await fetch(`/api/tools/converter/session/${encodeURIComponent(sid)}`, {
        method: 'DELETE',
        credentials: 'include',
      }).catch(() => {});
    }
    setResult(null);
    setPendingUnlockId(null);
    setPdfPassword('');
    setPasswordError('');
    setErrorMsg('');
    setHasDownloaded(false);
    setShowSaveToAccount(false);
    setSaveConsent(false);
    setSavedAccountNotice('');
    setClearedNotice(true);
  };

  const handleConvertAnother = async () => {
    await handleClearMyData();
    setClearedNotice(false);
  };

  const handleSaveToAccountSubmit = async () => {
    if (!result?.session_id || !targetCardId || !saveConsent) return;
    setIsSavingToAccount(true);
    setErrorMsg('');
    try {
      const res = await fetch('/api/tools/converter/import-to-account', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          session_id: result.session_id,
          card_id: Number(targetCardId),
          consent_confirmed: true,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErrorMsg(data.detail || 'Could not save transactions to your CardWise account.');
        return;
      }
      setSavedAccountNotice(
        `Saved ${data.imported_count} transaction(s) to your CardWise account (${data.skipped_count} duplicate(s) skipped) and cleared the temporary converter session.`
      );
      setShowSaveToAccount(false);
      if (onImportedToAccount) onImportedToAccount();
    } catch {
      setErrorMsg('Connection error while saving to your account.');
    } finally {
      setIsSavingToAccount(false);
    }
  };

  const handleSignupClick = (action) => {
    trackConversionEvent('converter_signup_clicked', { source: 'converter_post_download' });
    if (onGetStarted) onGetStarted(action);
  };

  const statusMeta = result ? getStatusStyles(result.reconciliation?.status) : null;
  const StatusIcon = statusMeta?.icon || CheckCircle2;

  return (
    <FreeToolsLayout
      user={user}
      onNavigateHome={onNavigateHome}
      onOpenTool={onOpenTool}
      onExploreDemo={onExploreDemo}
      onSignIn={onSignIn}
      onGetStarted={() => handleSignupClick('header')}
      onBackToDashboard={onBackToDashboard}
    >
      {/* Centred Converter Hero */}
      <section className="pt-8 pb-12 sm:pt-12 sm:pb-16 px-4 sm:px-6">
        <div className="max-w-3xl mx-auto text-center space-y-4">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs font-semibold">
            <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" />
            <span>Free UAE Tool • Excel &amp; CSV • No Login Needed</span>
          </div>

          <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-[1.12]">
            Convert PDF Bank Statements to{' '}
            <span className="bg-gradient-to-r from-blue-400 via-cyan-400 to-emerald-400 bg-clip-text text-transparent">
              Excel
            </span>
          </h1>

          <p className="text-sm sm:text-base text-slate-300 max-w-xl mx-auto leading-relaxed">
            Turn your bank or credit card statement into a clean, organised Excel spreadsheet.
          </p>

          {/* 4 Simple Benefits */}
          <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-2 text-xs text-slate-300 pt-1">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" /> Free to use
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" /> No registration required
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" /> Excel and CSV downloads
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" /> Password-protected PDF support
            </span>
          </div>
        </div>

        {/* Main Interactive Converter Card */}
        <div className="max-w-3xl mx-auto mt-8">
          {/* Cleared confirmation notice */}
          {clearedNotice && !result && !pendingUnlockId && (
            <div className="mb-4 p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-200 text-xs sm:text-sm flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
                <span>Your temporary conversion data has been cleared from memory.</span>
              </div>
              <button
                type="button"
                onClick={() => setClearedNotice(false)}
                className="text-emerald-300 hover:text-white p-1"
                aria-label="Dismiss notice"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {/* Friendly Error Banner */}
          {errorMsg && (
            <div
              role="alert"
              className="mb-4 p-4 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-200 text-xs sm:text-sm flex items-start justify-between gap-3"
            >
              <div className="flex items-start gap-2.5">
                <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-white">{errorMsg}</p>
                  <p className="text-xs text-rose-200/80 mt-1">
                    Make sure you are uploading the original digital PDF downloaded from your bank.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setErrorMsg('')}
                className="text-rose-300 hover:text-white p-1 shrink-0"
                aria-label="Dismiss error"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {/* STATE 1: Processing Progress */}
          {(isProcessing || isUnlocking) && (
            <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-8 sm:p-10 text-center space-y-5 shadow-2xl">
              <div className="w-14 h-14 rounded-2xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center mx-auto">
                <div className="w-7 h-7 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
              </div>
              <div className="space-y-1.5">
                <p className="text-base sm:text-lg font-bold text-white">
                  {PROGRESS_STEPS[progressStepIdx]}
                </p>
                <p className="text-xs text-slate-400">
                  Processing securely in temporary memory — never saved permanently.
                </p>
              </div>
              <div className="max-w-sm mx-auto grid grid-cols-4 gap-2 pt-2">
                {PROGRESS_STEPS.map((label, idx) => (
                  <div
                    key={label}
                    className={`h-1.5 rounded-full transition-colors ${
                      idx <= progressStepIdx ? 'bg-emerald-400' : 'bg-slate-800'
                    }`}
                  />
                ))}
              </div>
            </div>
          )}

          {/* STATE 2: Password Unlock Prompt (Zero Re-Upload Needed) */}
          {!isProcessing && !isUnlocking && pendingUnlockId && !result && (
            <div className="bg-slate-900/90 border border-blue-500/30 rounded-2xl p-6 sm:p-8 shadow-2xl space-y-5">
              <div className="flex items-start gap-3.5">
                <div className="w-12 h-12 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-400 shrink-0">
                  <Lock className="w-6 h-6" />
                </div>
                <div>
                  <h2 className="text-lg sm:text-xl font-bold text-white">
                    Your statement is password protected.
                  </h2>
                  <p className="text-xs sm:text-sm text-slate-300 mt-1">
                    Enter the PDF password provided by your bank. It is used once to open your file
                    and is never saved.
                  </p>
                </div>
              </div>

              {passwordError && (
                <div
                  role="alert"
                  className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-200 text-xs sm:text-sm flex items-center gap-2"
                >
                  <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
                  <span>{passwordError}</span>
                </div>
              )}

              <form onSubmit={handleUnlockSubmit} className="space-y-4">
                <div>
                  <label htmlFor="conv-pdf-password" className="block text-xs font-semibold text-slate-300 mb-1.5">
                    PDF Statement Password
                  </label>
                  <div className="relative">
                    <input
                      id="conv-pdf-password"
                      type={showPassword ? 'text' : 'password'}
                      value={pdfPassword}
                      onChange={(e) => setPdfPassword(e.target.value)}
                      placeholder="Enter your bank PDF password"
                      autoFocus
                      autoComplete="off"
                      className="w-full min-h-[48px] bg-slate-950 border border-slate-700 focus:border-blue-500 rounded-xl pl-4 pr-12 text-sm text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500/30"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((v) => !v)}
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                      className="absolute right-2 top-1/2 -translate-y-1/2 min-w-[40px] min-h-[40px] flex items-center justify-center text-slate-400 hover:text-white rounded-lg"
                    >
                      {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                    </button>
                  </div>
                </div>

                <div className="flex flex-col sm:flex-row gap-2.5">
                  <button
                    type="submit"
                    disabled={!pdfPassword.trim()}
                    className="flex-1 min-h-[48px] px-5 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-sm font-bold shadow-lg shadow-blue-600/25 transition inline-flex items-center justify-center gap-2"
                  >
                    <Lock className="w-4 h-4 shrink-0" />
                    <span>Unlock Statement</span>
                  </button>
                  <button
                    type="button"
                    onClick={handleClearMyData}
                    className="min-h-[48px] px-5 py-3 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm font-semibold transition"
                  >
                    Cancel &amp; Clear
                  </button>
                </div>
              </form>

              <p className="text-[11px] text-slate-400">
                Never enter online banking logins, card PINs, CVVs, or OTPs — only the PDF document
                unlock password from your bank.
              </p>
            </div>
          )}

          {/* STATE 3: Upload Dropzone */}
          {!isProcessing && !isUnlocking && !pendingUnlockId && !result && (
            <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-5 sm:p-8 shadow-2xl space-y-5">
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setIsDragging(false);
                  const f = e.dataTransfer?.files?.[0];
                  if (f) handleFileUpload(f);
                }}
                className={`rounded-2xl border-2 border-dashed p-6 sm:p-10 text-center transition-all ${
                  isDragging
                    ? 'border-emerald-400 bg-emerald-500/10'
                    : 'border-slate-700 hover:border-blue-500/70 bg-slate-950/60'
                }`}
              >
                <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-blue-600/20 to-emerald-500/20 border border-blue-500/30 flex items-center justify-center text-blue-400 mx-auto mb-4">
                  <FileText className="w-8 h-8" />
                </div>

                <h2 className="text-lg sm:text-xl font-bold text-white">
                  Drop your bank or credit card statement PDF here
                </h2>
                <p className="text-xs sm:text-sm text-slate-400 mt-1.5 max-w-md mx-auto">
                  Supports UAE bank accounts and credit card PDFs — including password-protected
                  statements (up to {limits.max_file_mb} MB, {limits.max_pages} pages).
                </p>

                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf,.pdf"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleFileUpload(f);
                  }}
                />

                <div className="mt-6 flex flex-col sm:flex-row items-stretch sm:items-center justify-center gap-3">
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="inline-flex items-center justify-center gap-2 min-h-[48px] px-6 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold shadow-xl shadow-blue-600/30 transition active:scale-95 whitespace-nowrap"
                  >
                    <UploadCloud className="w-4 h-4 shrink-0" />
                    <span>Select PDF File</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => handleTrySample('enbd_account')}
                    className="inline-flex items-center justify-center gap-2 min-h-[48px] px-5 py-3 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 hover:border-emerald-500/50 text-slate-100 text-sm font-semibold transition active:scale-95 whitespace-nowrap"
                  >
                    <Sparkles className="w-4 h-4 text-emerald-400 shrink-0" />
                    <span>Try a Sample Statement</span>
                  </button>
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-center gap-3 text-[11px] text-slate-400">
                  <span>Or try sample:</span>
                  <button
                    type="button"
                    onClick={() => handleTrySample('enbd_account')}
                    className="text-blue-400 hover:text-blue-300 underline font-medium"
                  >
                    Emirates NBD Bank Account
                  </button>
                  <span>•</span>
                  <button
                    type="button"
                    onClick={() => handleTrySample('adcb_card')}
                    className="text-blue-400 hover:text-blue-300 underline font-medium"
                  >
                    ADCB Credit Card
                  </button>
                </div>
              </div>

              {/* Pre-upload Honest Privacy Disclosure */}
              <div className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 flex items-start gap-2.5 text-left">
                <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <p className="text-xs text-slate-400 leading-relaxed">{privacyDisclosure}</p>
              </div>
            </div>
          )}

          {/* STATE 4: Conversion Results Panel */}
          {!isProcessing && !isUnlocking && result && (
            <div className="space-y-5">
              <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-7 shadow-2xl space-y-5">
                {/* Status Banner */}
                <div className={`p-4 rounded-xl border flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${statusMeta.banner}`}>
                  <div className="flex items-start gap-3">
                    <StatusIcon className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
                    <div>
                      <h2 className="text-base sm:text-lg font-bold text-white">
                        {result.reconciliation?.status === 'incomplete'
                          ? 'Conversion incomplete.'
                          : result.reconciliation?.status === 'review_recommended'
                          ? 'Statement converted — review recommended.'
                          : 'Statement converted successfully.'}
                      </h2>
                      {result.is_sample && (
                        <p className="text-xs text-emerald-300/90 mt-0.5">
                          Showing fictional sample statement data so you can inspect the Excel &amp; CSV output.
                        </p>
                      )}
                    </div>
                  </div>
                  <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full border text-xs font-semibold self-start sm:self-center shrink-0 ${statusMeta.badge}`}>
                    <StatusIcon className="w-3.5 h-3.5 shrink-0" />
                    <span>{result.reconciliation?.label}</span>
                  </span>
                </div>

                {/* Key Metadata Grid */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="p-3.5 rounded-xl bg-slate-950/80 border border-slate-800">
                    <span className="text-[11px] text-slate-400 block">Bank</span>
                    <span className="text-sm font-bold text-white mt-0.5 block truncate">
                      {result.bank_name}
                    </span>
                    {result.masked_identifier && (
                      <span className="text-[11px] font-mono text-slate-400 block mt-0.5">
                        {result.masked_identifier}
                      </span>
                    )}
                  </div>
                  <div className="p-3.5 rounded-xl bg-slate-950/80 border border-slate-800">
                    <span className="text-[11px] text-slate-400 block">Statement type</span>
                    <span className="text-sm font-bold text-white mt-0.5 block">
                      {result.statement_type_label}
                    </span>
                    <span className="text-[11px] text-slate-400 block mt-0.5">{result.currency}</span>
                  </div>
                  <div className="p-3.5 rounded-xl bg-slate-950/80 border border-slate-800">
                    <span className="text-[11px] text-slate-400 block">Period</span>
                    <span className="text-sm font-bold text-white mt-0.5 block">
                      {result.period_label}
                    </span>
                    <span className="text-[11px] text-slate-400 block mt-0.5">
                      {result.pages_processed} page{result.pages_processed === 1 ? '' : 's'}
                    </span>
                  </div>
                  <div className="p-3.5 rounded-xl bg-slate-950/80 border border-slate-800">
                    <span className="text-[11px] text-slate-400 block">Transactions</span>
                    <span className="text-sm font-bold text-white mt-0.5 block tabular-nums">
                      {result.transaction_count}
                    </span>
                    <span className="text-[11px] text-slate-400 block mt-0.5">
                      {result.review_required_count > 0
                        ? `${result.review_required_count} to review`
                        : 'Ready to export'}
                    </span>
                  </div>
                </div>

                {/* Reconciliation Summary Strip */}
                {result.reconciliation && (
                  <div className="p-3.5 rounded-xl bg-slate-950/60 border border-slate-800/90 space-y-1.5 text-xs">
                    <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-slate-300">
                      {result.reconciliation.extracted_opening_balance !== null && (
                        <span>
                          {result.statement_type === 'bank_account' ? 'Opening:' : 'Previous:'}{' '}
                          <strong className="text-white font-mono">
                            {formatMoney(result.reconciliation.extracted_opening_balance, result.currency)}
                          </strong>
                        </span>
                      )}
                      <span>
                        Debits:{' '}
                        <strong className="text-rose-300 font-mono">
                          {formatMoney(result.reconciliation.calculated_total_debits, result.currency)}
                        </strong>
                      </span>
                      <span>
                        Credits:{' '}
                        <strong className="text-emerald-300 font-mono">
                          {formatMoney(result.reconciliation.calculated_total_credits, result.currency)}
                        </strong>
                      </span>
                      {result.reconciliation.extracted_closing_balance !== null && (
                        <span>
                          Closing:{' '}
                          <strong className="text-white font-mono">
                            {formatMoney(result.reconciliation.extracted_closing_balance, result.currency)}
                          </strong>
                        </span>
                      )}
                    </div>
                    {result.reconciliation.notes?.length > 0 && (
                      <p className="text-[11px] text-slate-400">{result.reconciliation.notes[0]}</p>
                    )}
                  </div>
                )}

                {/* Uncertain Bank / Statement Type Confirmation Prompt */}
                {(result.needs_bank_confirmation || result.needs_type_confirmation) && (
                  <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-3">
                    <div className="flex items-start gap-2.5">
                      <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                      <div className="text-xs sm:text-sm">
                        <p className="font-bold text-white">Which bank issued this statement?</p>
                        <p className="text-xs text-amber-200/80 mt-0.5">
                          Confirm the bank or statement type to ensure the right columns are included
                          in your Excel file.
                        </p>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                      <select
                        aria-label="Select issuing bank"
                        value={bankOverride}
                        onChange={(e) => setBankOverride(e.target.value)}
                        className="min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-xs font-medium text-white"
                      >
                        <option value="">Select bank...</option>
                        {(result.bank_options || []).map((b) => (
                          <option key={b} value={b}>
                            {b}
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label="Select statement type"
                        value={typeOverride}
                        onChange={(e) => setTypeOverride(e.target.value)}
                        className="min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-xs font-medium text-white"
                      >
                        <option value="bank_account">Bank Account</option>
                        <option value="credit_card">Credit Card</option>
                      </select>
                      <button
                        type="button"
                        disabled={isReconfiguring}
                        onClick={() =>
                          handleReconfigure({
                            bank_override: bankOverride || undefined,
                            statement_type_override: typeOverride || undefined,
                          })
                        }
                        className="min-h-[42px] px-4 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold transition disabled:opacity-50"
                      >
                        {isReconfiguring ? 'Updating...' : 'Apply Selection'}
                      </button>
                    </div>
                  </div>
                )}

                {/* Excel Format & Suggested Categories Options */}
                <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div className="space-y-1.5">
                    <span className="text-xs font-semibold text-slate-300 block">Excel Workbook Format</span>
                    <div className="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-1">
                      <button
                        type="button"
                        onClick={() => setExcelMode('detailed')}
                        className={`min-h-[36px] px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                          excelMode === 'detailed'
                            ? 'bg-blue-600 text-white shadow'
                            : 'text-slate-400 hover:text-white'
                        }`}
                      >
                        Detailed Excel
                      </button>
                      <button
                        type="button"
                        onClick={() => setExcelMode('standard')}
                        className={`min-h-[36px] px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                          excelMode === 'standard'
                            ? 'bg-blue-600 text-white shadow'
                            : 'text-slate-400 hover:text-white'
                        }`}
                      >
                        Standard Excel
                      </button>
                    </div>
                    <p className="text-[11px] text-slate-400">
                      {excelMode === 'detailed'
                        ? 'Includes Transactions, Statement Summary, Category Summary, Monthly Summary & Bank Charges.'
                        : 'Clean Transactions sheet only — ready for pivot tables and accounting imports.'}
                    </p>
                  </div>

                  <label className="inline-flex items-center gap-2.5 cursor-pointer select-none text-xs text-slate-200 shrink-0 min-h-[40px]">
                    <input
                      type="checkbox"
                      checked={includeCategories}
                      disabled={isReconfiguring}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setIncludeCategories(checked);
                        handleReconfigure({ include_categories: checked });
                      }}
                      className="w-4 h-4 rounded border-slate-600 bg-slate-900 text-blue-600 focus:ring-blue-500"
                    />
                    <span>Include suggested categories</span>
                  </label>
                </div>

                {/* Primary Download Buttons */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <button
                    type="button"
                    disabled={Boolean(isDownloading)}
                    onClick={() => handleDownload('excel')}
                    className="min-h-[50px] px-5 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white text-sm font-bold shadow-xl shadow-emerald-600/25 transition active:scale-95 inline-flex items-center justify-center gap-2"
                  >
                    <Download className="w-4 h-4 shrink-0" />
                    <span>{isDownloading === 'excel' ? 'Preparing Excel...' : 'Download Excel'}</span>
                  </button>

                  <button
                    type="button"
                    disabled={Boolean(isDownloading)}
                    onClick={() => handleDownload('csv')}
                    className="min-h-[50px] px-5 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-sm font-bold shadow-xl shadow-blue-600/20 transition active:scale-95 inline-flex items-center justify-center gap-2"
                  >
                    <FileText className="w-4 h-4 shrink-0" />
                    <span>{isDownloading === 'csv' ? 'Preparing CSV...' : 'Download CSV'}</span>
                  </button>
                </div>

                {/* Secondary Actions + Seamless Expense Analyser Handoff */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
                  <div className="flex flex-wrap items-center gap-2">
                    {onAnalyseSession && result.session_id && (
                      <button
                        type="button"
                        onClick={() => onAnalyseSession(result.session_id)}
                        className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-500/15 hover:bg-blue-500/25 border border-blue-500/40 text-xs font-bold text-blue-200 transition inline-flex items-center gap-1.5"
                      >
                        <Sparkles className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                        <span>Analyse My Spending Free</span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={handleConvertAnother}
                      className="min-h-[40px] px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-300 hover:text-white hover:bg-slate-800 transition inline-flex items-center gap-1.5"
                    >
                      <RefreshCw className="w-3.5 h-3.5 shrink-0" />
                      <span>Convert Another Statement</span>
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={handleClearMyData}
                    className="min-h-[40px] px-3.5 py-2 rounded-xl text-xs font-semibold text-rose-300 hover:text-rose-200 hover:bg-rose-500/10 transition inline-flex items-center gap-1.5"
                  >
                    <Trash2 className="w-3.5 h-3.5 shrink-0" />
                    <span>Clear My Data</span>
                  </button>
                </div>

                {/* Up to 5 Preview Transactions (Desktop Table + Mobile Cards) */}
                <div className="space-y-2.5 pt-2">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                      Preview (First {Math.min(5, result.preview_transactions?.length || 0)} of{' '}
                      {result.transaction_count} Transactions)
                    </h3>
                    {includeCategories && (
                      <span className="text-[11px] text-slate-500">Categories are suggestions</span>
                    )}
                  </div>

                  {/* Desktop Table */}
                  <div className="hidden md:block overflow-x-auto rounded-xl border border-slate-800">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-slate-950 text-slate-400 border-b border-slate-800">
                          <th className="py-2.5 px-3 font-semibold">Date</th>
                          <th className="py-2.5 px-3 font-semibold">Merchant / Description</th>
                          {includeCategories && <th className="py-2.5 px-3 font-semibold">Suggested Category</th>}
                          <th className="py-2.5 px-3 font-semibold text-right">Debit</th>
                          <th className="py-2.5 px-3 font-semibold text-right">Credit</th>
                          {result.statement_type === 'bank_account' && (
                            <th className="py-2.5 px-3 font-semibold text-right">Balance</th>
                          )}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70">
                        {(result.preview_transactions || []).map((tx, i) => (
                          <tr key={i} className="hover:bg-slate-800/30">
                            <td className="py-2.5 px-3 text-slate-300 whitespace-nowrap">
                              {formatDateReadable(tx.transaction_date)}
                            </td>
                            <td className="py-2.5 px-3">
                              <span className="font-semibold text-white block truncate max-w-[240px]">
                                {tx.clean_merchant || tx.original_description}
                              </span>
                              <span className="text-[11px] text-slate-500 block truncate max-w-[240px]">
                                {tx.original_description}
                              </span>
                            </td>
                            {includeCategories && (
                              <td className="py-2.5 px-3">
                                <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 text-[11px] whitespace-nowrap">
                                  {tx.suggested_category || 'Uncategorised'}
                                </span>
                              </td>
                            )}
                            <td className="py-2.5 px-3 text-right font-mono text-rose-300 whitespace-nowrap">
                              {tx.debit !== null ? formatMoney(tx.debit, tx.currency) : '—'}
                            </td>
                            <td className="py-2.5 px-3 text-right font-mono text-emerald-300 whitespace-nowrap">
                              {tx.credit !== null ? formatMoney(tx.credit, tx.currency) : '—'}
                            </td>
                            {result.statement_type === 'bank_account' && (
                              <td className="py-2.5 px-3 text-right font-mono text-slate-300 whitespace-nowrap">
                                {tx.running_balance !== null && tx.running_balance !== undefined
                                  ? formatMoney(tx.running_balance, tx.currency)
                                  : '—'}
                              </td>
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {/* Mobile Cards (< md) — zero horizontal overflow */}
                  <div className="md:hidden space-y-2.5">
                    {(result.preview_transactions || []).map((tx, i) => (
                      <div key={i} className="p-3.5 rounded-xl bg-slate-950/80 border border-slate-800 space-y-1.5">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-xs font-bold text-white truncate">
                              {tx.clean_merchant || tx.original_description}
                            </p>
                            <p className="text-[11px] text-slate-400">
                              {formatDateReadable(tx.transaction_date)}
                            </p>
                          </div>
                          <span
                            className={`text-xs font-mono font-bold whitespace-nowrap ${
                              tx.credit !== null ? 'text-emerald-300' : 'text-rose-300'
                            }`}
                          >
                            {tx.credit !== null
                              ? `+${formatMoney(tx.credit, tx.currency)}`
                              : `-${formatMoney(tx.debit, tx.currency)}`}
                          </span>
                        </div>
                        <div className="flex items-center justify-between gap-2 text-[11px]">
                          {includeCategories && (
                            <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300">
                              {tx.suggested_category || 'Uncategorised'}
                            </span>
                          )}
                          {result.statement_type === 'bank_account' && tx.running_balance !== null && tx.running_balance !== undefined && (
                            <span className="text-slate-400 font-mono">
                              Bal: {formatMoney(tx.running_balance, tx.currency)}
                            </span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* Post-Download Optional Benefit Card (NEVER blocks downloads) */}
              {hasDownloaded && (
                <div className="bg-gradient-to-br from-blue-950/60 via-slate-900 to-emerald-950/40 border border-blue-500/30 rounded-2xl p-6 shadow-2xl space-y-4">
                  <div className="space-y-1">
                    <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-blue-300">
                      <Sparkles className="w-3.5 h-3.5" /> Optional Next Step
                    </span>
                    <h3 className="text-lg sm:text-xl font-bold text-white">
                      Want to know where your money went?
                    </h3>
                    <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
                      CardWise automatically tracks monthly UAE spending trends, bank fees, EMI
                      schedules, upcoming payment dates, and cashback opportunities — free for up to
                      5 cards.
                    </p>
                  </div>

                  {savedAccountNotice && (
                    <div className="p-3.5 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 text-xs sm:text-sm flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                      <span>{savedAccountNotice}</span>
                    </div>
                  )}

                  {!user ? (
                    <div className="flex flex-col sm:flex-row flex-wrap gap-2.5">
                      <button
                        type="button"
                        onClick={() => {
                          if (onAnalyseSession && result?.session_id) {
                            onAnalyseSession(result.session_id);
                          } else {
                            handleSignupClick('analyse_spending');
                          }
                        }}
                        className="min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs sm:text-sm font-bold shadow-lg shadow-blue-600/25 transition inline-flex items-center justify-center gap-2"
                      >
                        <span>Analyse My Spending Free</span>
                        <ArrowRight className="w-4 h-4 shrink-0" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSignupClick('create_account')}
                        className="min-h-[44px] px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-100 text-xs sm:text-sm font-semibold transition"
                      >
                        Create Free CardWise Account
                      </button>
                      <button
                        type="button"
                        onClick={handleConvertAnother}
                        className="min-h-[44px] px-4 py-2.5 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800/60 text-xs sm:text-sm font-semibold transition"
                      >
                        Convert Another Statement
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {!showSaveToAccount && !savedAccountNotice && (
                        <div className="flex flex-wrap gap-2.5">
                          {cards.length > 0 && result.statement_type === 'credit_card' && (
                            <button
                              type="button"
                              onClick={() => setShowSaveToAccount(true)}
                              className="min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs sm:text-sm font-bold transition inline-flex items-center gap-2"
                            >
                              <span>Save to My CardWise Account</span>
                              <ArrowRight className="w-4 h-4" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={onBackToDashboard}
                            className="min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-100 text-xs sm:text-sm font-semibold transition"
                          >
                            Return to My Dashboard
                          </button>
                          <button
                            type="button"
                            onClick={handleConvertAnother}
                            className="min-h-[44px] px-4 py-2.5 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800/60 text-xs sm:text-sm font-semibold transition"
                          >
                            Convert Another Statement
                          </button>
                        </div>
                      )}

                      {showSaveToAccount && (
                        <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-700 space-y-3">
                          <p className="text-xs font-semibold text-white">
                            Choose the card to save these {result.transaction_count} transactions into
                            (no re-upload needed):
                          </p>
                          <select
                            value={targetCardId}
                            onChange={(e) => setTargetCardId(e.target.value)}
                            className="w-full min-h-[42px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-xs text-white"
                          >
                            {cards.map((c) => (
                              <option key={c.id} value={c.id}>
                                {c.bank} — {c.name} (•••• {c.last4})
                              </option>
                            ))}
                          </select>
                          <label className="flex items-start gap-2 text-xs text-slate-300 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={saveConsent}
                              onChange={(e) => setSaveConsent(e.target.checked)}
                              className="mt-0.5 rounded border-slate-600 bg-slate-900 text-blue-600"
                            />
                            <span>
                              I confirm I want to import these extracted transactions into my
                              CardWise account.
                            </span>
                          </label>
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              disabled={!saveConsent || !targetCardId || isSavingToAccount}
                              onClick={handleSaveToAccountSubmit}
                              className="min-h-[40px] px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-bold transition"
                            >
                              {isSavingToAccount ? 'Saving...' : 'Confirm & Save Transactions'}
                            </button>
                            <button
                              type="button"
                              onClick={() => setShowSaveToAccount(false)}
                              className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 text-slate-300 text-xs font-semibold"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      {/* SEO SECTION 1: How to Convert Bank Statements to Excel */}
      <section id="how-it-works" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-5xl mx-auto space-y-8">
          <div className="text-center space-y-2">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white">
              How to Convert Bank Statements to Excel
            </h2>
            <p className="text-xs sm:text-sm text-slate-400 max-w-xl mx-auto">
              Three quick steps — no copy-pasting tables or fixing broken PDF columns.
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {[
              {
                step: '1',
                icon: UploadCloud,
                title: 'Select your PDF statement',
                desc: 'Choose a digital bank account or credit card PDF statement from your phone or computer.',
              },
              {
                step: '2',
                icon: Lock,
                title: 'Unlock if password protected',
                desc: 'If your bank encrypts PDF statements, enter the document password provided by your bank.',
              },
              {
                step: '3',
                icon: FileSpreadsheet,
                title: 'Download Excel or CSV',
                desc: 'Review the reconciled summary and download a clean, structured .xlsx workbook or .csv file.',
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div key={item.step} className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="w-10 h-10 rounded-xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-blue-400">
                      <Icon className="w-5 h-5" />
                    </div>
                    <span className="text-xs font-mono font-bold text-slate-500">STEP 0{item.step}</span>
                  </div>
                  <h3 className="text-base font-bold text-white">{item.title}</h3>
                  <p className="text-xs text-slate-400 leading-relaxed">{item.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* SEO SECTION 2: Supported UAE Banks Matrix */}
      <section id="supported-banks" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-5xl mx-auto space-y-6">
          <div className="text-center space-y-2">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white">Supported UAE Banks</h2>
            <p className="text-xs sm:text-sm text-slate-400 max-w-2xl mx-auto">
              Tested across major UAE credit card and bank account statement formats, with automatic
              tabular fallback for additional banks.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {banksMatrix.map((b) => (
              <div
                key={b.id}
                className="p-4 rounded-2xl bg-slate-900/70 border border-slate-800 flex flex-col justify-between gap-3"
              >
                <div className="flex items-start gap-2.5">
                  <Building2 className="w-4 h-4 text-blue-400 shrink-0 mt-0.5" />
                  <div className="min-w-0">
                    <h3 className="text-sm font-bold text-white truncate">{b.name}</h3>
                    <p className="text-[11px] text-slate-400 mt-0.5 leading-snug">{b.notes}</p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5 text-[10px] font-semibold">
                  <span
                    className={`px-2 py-0.5 rounded-full border ${
                      b.bank_account === 'tested'
                        ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                        : 'bg-slate-800 border-slate-700 text-slate-300'
                    }`}
                  >
                    Bank Account: {b.bank_account === 'tested' ? 'Tested' : 'Standard PDF'}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full border ${
                      b.credit_card === 'tested'
                        ? 'bg-blue-500/10 border-blue-500/30 text-blue-300'
                        : 'bg-slate-800 border-slate-700 text-slate-300'
                    }`}
                  >
                    Credit Card: {b.credit_card === 'tested' ? 'Tested' : 'Standard PDF'}
                  </span>
                </div>
              </div>
            ))}
          </div>

          <p className="text-center text-[11px] text-slate-500">
            CardWise is an independent tool and is not officially affiliated with or endorsed by any
            listed bank. Bank names are used solely to describe statement compatibility.
          </p>
        </div>
      </section>

      {/* SEO SECTION 3: Bank Account vs Credit Card Statements */}
      <section className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-5xl mx-auto space-y-6">
          <div className="text-center space-y-2">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white">
              Bank Account vs Credit Card Statements
            </h2>
            <p className="text-xs sm:text-sm text-slate-400 max-w-2xl mx-auto">
              Each statement type produces tailored Excel columns designed for accurate accounting
              and reconciliation.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-3">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
                  <Landmark className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-white">Bank Account Excel Format</h3>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                Designed for Current and Savings accounts with Opening, Closing, and Running Balance
                checks.
              </p>
              <div className="flex flex-wrap gap-1.5 pt-1">
                {[
                  'Transaction Date',
                  'Value Date',
                  'Original Description',
                  'Clean Merchant Name',
                  'Reference Number',
                  'Debit',
                  'Credit',
                  'Running Balance',
                  'Currency',
                  'Suggested Category',
                  'Bank',
                  'Masked Account',
                  'Source Page',
                ].map((col) => (
                  <span
                    key={col}
                    className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-300"
                  >
                    {col}
                  </span>
                ))}
              </div>
            </div>

            <div className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-3">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-blue-400">
                  <CreditCard className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-white">Credit Card Excel Format</h3>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                Separates purchases, card repayments, refunds, EMI instalments, interest, insurance,
                bank fees, VAT, and foreign currency spend.
              </p>
              <div className="flex flex-wrap gap-1.5 pt-1">
                {[
                  'Transaction Date',
                  'Posting Date',
                  'Original Description',
                  'Clean Merchant Name',
                  'Transaction Type',
                  'Debit',
                  'Credit',
                  'Currency',
                  'Original Foreign Amount',
                  'Original Currency',
                  'Suggested Category',
                  'EMI Information',
                  'Bank',
                  'Masked Card Number',
                  'Reference Number',
                  'Source Page',
                ].map((col) => (
                  <span
                    key={col}
                    className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-300"
                  >
                    {col}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* SEO SECTION 4: Sample Excel Output Preview */}
      <section id="sample-output" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-5xl mx-auto space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
            <div className="space-y-1.5">
              <h2 className="text-2xl sm:text-3xl font-extrabold text-white">Sample Excel Output</h2>
              <p className="text-xs sm:text-sm text-slate-400">
                Genuine .xlsx workbooks with frozen headers, filters, real Excel dates, numeric AED
                columns, and leading-zero reference formatting.
              </p>
            </div>
            <div className="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-1 self-start">
              <button
                type="button"
                onClick={() => setSampleTab('bank_account')}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  sampleTab === 'bank_account' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Bank Account Sample
              </button>
              <button
                type="button"
                onClick={() => setSampleTab('credit_card')}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  sampleTab === 'credit_card' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Credit Card Sample
              </button>
            </div>
          </div>

          <div className="rounded-2xl bg-slate-900/80 border border-slate-800 overflow-hidden">
            <div className="px-4 py-3 bg-slate-950 border-b border-slate-800 flex flex-wrap items-center gap-2 text-[11px]">
              <Table2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span className="font-semibold text-white">Detailed Excel Sheets:</span>
              {['Transactions', 'Statement Summary', 'Category Summary', 'Monthly Summary', 'Bank Charges'].map(
                (sheet, i) => (
                  <span
                    key={sheet}
                    className={`px-2 py-0.5 rounded ${
                      i === 0
                        ? 'bg-emerald-500/20 text-emerald-300 font-semibold'
                        : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    {sheet}
                  </span>
                )
              )}
            </div>

            <div className="overflow-x-auto">
              {sampleTab === 'bank_account' ? (
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-900 text-slate-400 border-b border-slate-800">
                      <th className="py-2.5 px-3">Transaction Date</th>
                      <th className="py-2.5 px-3">Clean Merchant</th>
                      <th className="py-2.5 px-3">Reference</th>
                      <th className="py-2.5 px-3 text-right">Debit</th>
                      <th className="py-2.5 px-3 text-right">Credit</th>
                      <th className="py-2.5 px-3 text-right">Running Balance</th>
                      <th className="py-2.5 px-3">Suggested Category</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    <tr>
                      <td className="py-2.5 px-3 whitespace-nowrap">01 Nov 2026</td>
                      <td className="py-2.5 px-3 font-medium text-white">WPS Salary Credit Acme Tech</td>
                      <td className="py-2.5 px-3 font-mono text-slate-400">REF00048102</td>
                      <td className="py-2.5 px-3 text-right font-mono">—</td>
                      <td className="py-2.5 px-3 text-right font-mono text-emerald-300">22,500.00</td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-200">36,750.00</td>
                      <td className="py-2.5 px-3">Salary</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-3 whitespace-nowrap">05 Nov 2026</td>
                      <td className="py-2.5 px-3 font-medium text-white">DEWA Electricity Water Bill</td>
                      <td className="py-2.5 px-3 font-mono text-slate-400">FT2630900112</td>
                      <td className="py-2.5 px-3 text-right font-mono text-rose-300">685.40</td>
                      <td className="py-2.5 px-3 text-right font-mono">—</td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-200">29,564.60</td>
                      <td className="py-2.5 px-3">Utilities</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-3 whitespace-nowrap">07 Nov 2026</td>
                      <td className="py-2.5 px-3 font-medium text-white">Carrefour Hypermarket</td>
                      <td className="py-2.5 px-3 font-mono text-slate-400">—</td>
                      <td className="py-2.5 px-3 text-right font-mono text-rose-300">412.80</td>
                      <td className="py-2.5 px-3 text-right font-mono">—</td>
                      <td className="py-2.5 px-3 text-right font-mono text-slate-200">29,151.80</td>
                      <td className="py-2.5 px-3">Groceries</td>
                    </tr>
                  </tbody>
                </table>
              ) : (
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-900 text-slate-400 border-b border-slate-800">
                      <th className="py-2.5 px-3">Date</th>
                      <th className="py-2.5 px-3">Clean Merchant</th>
                      <th className="py-2.5 px-3">Transaction Type</th>
                      <th className="py-2.5 px-3 text-right">Debit</th>
                      <th className="py-2.5 px-3 text-right">Credit</th>
                      <th className="py-2.5 px-3">Foreign / EMI</th>
                      <th className="py-2.5 px-3">Suggested Category</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    <tr>
                      <td className="py-2.5 px-3 whitespace-nowrap">10 Nov 2026</td>
                      <td className="py-2.5 px-3 font-medium text-white">Payment Received Thank You</td>
                      <td className="py-2.5 px-3">Card Repayment</td>
                      <td className="py-2.5 px-3 text-right font-mono">—</td>
                      <td className="py-2.5 px-3 text-right font-mono text-emerald-300">3,200.00</td>
                      <td className="py-2.5 px-3 text-slate-400">—</td>
                      <td className="py-2.5 px-3">Card Repayments</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-3 whitespace-nowrap">12 Nov 2026</td>
                      <td className="py-2.5 px-3 font-medium text-white">Amazon.com Seattle</td>
                      <td className="py-2.5 px-3">Purchase</td>
                      <td className="py-2.5 px-3 text-right font-mono text-rose-300">368.50</td>
                      <td className="py-2.5 px-3 text-right font-mono">—</td>
                      <td className="py-2.5 px-3 font-mono text-slate-300">USD 100.00</td>
                      <td className="py-2.5 px-3">Shopping</td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-3 whitespace-nowrap">15 Nov 2026</td>
                      <td className="py-2.5 px-3 font-medium text-white">Personal Payment Plan Electronics</td>
                      <td className="py-2.5 px-3">Instalment Principal</td>
                      <td className="py-2.5 px-3 text-right font-mono text-rose-300">850.00</td>
                      <td className="py-2.5 px-3 text-right font-mono">—</td>
                      <td className="py-2.5 px-3 text-purple-300">Instalment 4 of 12</td>
                      <td className="py-2.5 px-3">Instalments</td>
                    </tr>
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* SEO SECTION 5: Password-Protected Statements & Privacy/File Handling */}
      <section id="privacy" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-5xl mx-auto grid grid-cols-1 md:grid-cols-2 gap-5">
          <div className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-3">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-400">
                <Lock className="w-5 h-5" />
              </div>
              <h2 className="text-lg font-bold text-white">Password-Protected Statements</h2>
            </div>
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              Most UAE banks encrypt emailed PDF statements using a combination of your birth date,
              Emirates ID, or mobile digits. CardWise detects encrypted PDFs automatically and lets
              you enter the bank-provided PDF password without re-uploading.
            </p>
            <ul className="space-y-1.5 text-xs text-slate-400">
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                <span>Guest PDF passwords are never saved, logged, or returned in exports.</span>
              </li>
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                <span>Never requires online banking credentials, card PIN, CVV, or OTP.</span>
              </li>
            </ul>
          </div>

          <div className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-3">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
                <ShieldCheck className="w-5 h-5" />
              </div>
              <h2 className="text-lg font-bold text-white">Privacy and File Handling</h2>
            </div>
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              Statements are transmitted over encrypted HTTPS and processed in isolated temporary
              server memory to extract transactions and generate your Excel or CSV file.
            </p>
            <ul className="space-y-1.5 text-xs text-slate-400">
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                <span>No permanent database or disk storage for guest uploads or generated workbooks.</span>
              </li>
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                <span>
                  Download access is isolated to your browser session cookie and automatically purged
                  after {limits.session_ttl_minutes} minutes — or instantly via Clear My Data.
                </span>
              </li>
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                <span>Zero ad trackers and spreadsheet formula-injection protection built in.</span>
              </li>
            </ul>
          </div>
        </div>
      </section>

      {/* SEO SECTION 6: Frequently Asked Questions */}
      <section id="faq" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-3xl mx-auto space-y-6">
          <div className="text-center space-y-2">
            <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-blue-400">
              <HelpCircle className="w-4 h-4" /> FAQ
            </div>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white">
              Frequently Asked Questions
            </h2>
          </div>

          <div className="space-y-2.5">
            {CONVERTER_FAQS.map((item, idx) => {
              const isOpen = openFaqIdx === idx;
              return (
                <div
                  key={item.q}
                  className="rounded-2xl bg-slate-900/70 border border-slate-800 overflow-hidden"
                >
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() => setOpenFaqIdx(isOpen ? -1 : idx)}
                    className="w-full min-h-[52px] px-5 py-3.5 text-left flex items-center justify-between gap-3 text-sm font-semibold text-white hover:bg-slate-800/40 transition"
                  >
                    <span>{item.q}</span>
                    <ChevronDown
                      className={`w-4 h-4 text-slate-400 shrink-0 transition-transform ${
                        isOpen ? 'rotate-180' : ''
                      }`}
                    />
                  </button>
                  {isOpen && (
                    <div className="px-5 pb-4 text-xs sm:text-sm text-slate-300 leading-relaxed border-t border-slate-800/70 pt-3">
                      {item.a}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </section>
    </FreeToolsLayout>
  );
}
