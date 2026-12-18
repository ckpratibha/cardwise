import React, { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import {
  UploadCloud,
  FileText,
  FileSpreadsheet,
  Lock,
  Eye,
  EyeOff,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  Download,
  Share2,
  Trash2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Building2,
  PieChart as PieChartIcon,
  BarChart3,
  Store,
  Percent,
  Repeat,
  Sliders,
  HelpCircle,
  X,
  Check,
  ShoppingCart,
  Utensils,
  Bike,
  ShoppingBag,
  Fuel,
  Car,
  Home,
  Zap,
  Wifi,
  GraduationCap,
  HeartPulse,
  Shield,
  Plane,
  Film,
  Landmark,
  Send,
  Briefcase,
  Tag,
} from 'lucide-react';
import { ResponsiveContainer, PieChart, Pie, Cell, Tooltip } from 'recharts';
import FreeToolsLayout from '../components/FreeToolsLayout';
import ShareSpendingSummaryModal from '../components/ShareSpendingSummaryModal';
import { trackConversionEvent } from '../utils/analytics';

const PROGRESS_STEPS = [
  'Reading your statement...',
  'Categorising merchants...',
  'Checking bank charges & totals...',
  'Building your spending report...',
];

const CAT_ICON_MAP = {
  'shopping-cart': ShoppingCart,
  utensils: Utensils,
  bike: Bike,
  'shopping-bag': ShoppingBag,
  store: Store,
  fuel: Fuel,
  car: Car,
  parking: Car,
  home: Home,
  zap: Zap,
  wifi: Wifi,
  'graduation-cap': GraduationCap,
  'heart-pulse': HeartPulse,
  shield: Shield,
  plane: Plane,
  film: Film,
  repeat: Repeat,
  landmark: Landmark,
  send: Send,
  briefcase: Briefcase,
  tag: Tag,
  'help-circle': HelpCircle,
};

const ANALYSER_FAQS = [
  {
    q: 'How does the Free Bank Statement Analyser work without an account?',
    a: 'Upload your PDF, Excel (.xlsx), or CSV statement (or hand off directly from our free PDF-to-Excel converter). CardWise categorises your transactions, identifies top merchants and bank charges, and renders your interactive spending report immediately — no signup, email, or phone number required.',
  },
  {
    q: 'Are my uploaded statements or passwords stored permanently?',
    a: 'No. Your statement is transmitted over encrypted HTTPS and processed strictly in isolated temporary server memory. Neither your PDF, transactions, temporary category edits, nor PDF passwords are saved to disk or our database. Temporary sessions expire automatically after 10 minutes — or immediately when you click Clear My Data.',
  },
  {
    q: 'Does CardWise treat credit card repayments or transfers as spending or income?',
    a: 'No. Credit card repayments are separated from consumer purchasing spend and are never treated as income. On bank account statements, internal transfers and card bill payments are separated from consumer expenses, and only identifiable salary/payroll credits are labelled as verified income.',
  },
  {
    q: 'Can I fix a category during my analysis?',
    a: 'Yes. Click any spending category in "Where Your Money Went" to view its transactions and choose a different category from the dropdown. Your charts, totals, insights, and savings calculator recalculate immediately for your temporary session (never saved permanently).',
  },
  {
    q: 'Can I download both a printable PDF report and an Excel file?',
    a: 'Yes. Both Download PDF Report and Download Excel (.xlsx) are completely free with no login wall. Sensitive card and account numbers are masked in every download.',
  },
  {
    q: 'How does the Share My Spending Summary image protect my privacy?',
    a: 'The shareable PNG card is rendered locally inside your browser — nothing is uploaded or turned into a public link. Financial amounts, merchant names, and personal details are hidden by default unless you explicitly toggle them on.',
  },
];

function formatMoney(val, currency = 'AED') {
  if (val === null || val === undefined || val === '') return '—';
  const n = Number(val);
  if (Number.isNaN(n)) return '—';
  return `${currency} ${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatDateShort(iso) {
  if (!iso) return '—';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

export default function BankStatementAnalyser({
  user = null,
  cards = [],
  handoffConverterSessionId = null,
  onClearHandoff,
  onNavigateHome,
  onOpenTool,
  onExploreDemo,
  onSignIn,
  onGetStarted,
  onBackToDashboard,
  onImportedToAccount,
}) {
  const fileInputRef = useRef(null);
  const progressTimerRef = useRef(null);

  const [banksMatrix, setBanksMatrix] = useState([]);
  const [limits, setLimits] = useState({ max_file_mb: 15, max_pages: 60, session_ttl_minutes: 10 });
  const [privacyDisclosure, setPrivacyDisclosure] = useState(
    'Your statement is processed securely over HTTPS in temporary server memory to generate your spending report. Nothing is permanently stored on disk or in our database. Temporary data clears automatically after 10 minutes or immediately when you click Clear My Data.'
  );

  // Upload & processing state
  const [isDragging, setIsDragging] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [progressIdx, setProgressIdx] = useState(0);
  const [errorMsg, setErrorMsg] = useState('');
  const [clearedNotice, setClearedNotice] = useState(false);
  const [showBanksModal, setShowBanksModal] = useState(false);
  const [showPrivacyInfo, setShowPrivacyInfo] = useState(false);

  // Password prompt
  const [pendingUnlockId, setPendingUnlockId] = useState(null);
  const [pdfPassword, setPdfPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [passwordError, setPasswordError] = useState('');
  const [isUnlocking, setIsUnlocking] = useState(false);

  // Friendly Column Mapping fallback for non-standard CSV/Excel headers
  const [pendingMapping, setPendingMapping] = useState(null);
  const [colMapForm, setColMapForm] = useState({
    sheet_name: '',
    date_col: '',
    description_col: '',
    amount_mode: 'separate', // 'separate' | 'single'
    debit_col: '',
    credit_col: '',
    amount_col: '',
    balance_col: '',
    statement_type_override: '',
  });
  const [mappingError, setMappingError] = useState('');
  const [isApplyingMapping, setIsApplyingMapping] = useState(false);

  // Expandable "How We Calculate" transparency panel
  const [showHowWeCalculate, setShowHowWeCalculate] = useState(false);

  // Analysis session state
  const [sessionId, setSessionId] = useState(null);
  const [report, setReport] = useState(null);
  const [chartMode, setChartMode] = useState('bars'); // 'bars' | 'donut'
  const [selectedCategory, setSelectedCategory] = useState(null);
  const [isUpdatingCategory, setIsUpdatingCategory] = useState(false);
  const [merchantTab, setMerchantTab] = useState('highest'); // 'highest' | 'frequent' | 'largest'
  const [expandedMerchant, setExpandedMerchant] = useState(null);
  const [savingsSelections, setSavingsSelections] = useState({}); // { [category]: pct }
  const [isDownloading, setIsDownloading] = useState(''); // '' | 'pdf' | 'excel'
  const [shareModalOpen, setShareModalOpen] = useState(false);
  const [openFaqIdx, setOpenFaqIdx] = useState(0);

  // Explicit-consent save for signed-in users
  const [showSaveToAccount, setShowSaveToAccount] = useState(false);
  const [targetCardId, setTargetCardId] = useState('');
  const [saveConsent, setSaveConsent] = useState(false);
  const [isSavingToAccount, setIsSavingToAccount] = useState(false);
  const [savedNotice, setSavedNotice] = useState('');

  const stopProgress = useCallback(() => {
    if (progressTimerRef.current) {
      clearInterval(progressTimerRef.current);
      progressTimerRef.current = null;
    }
  }, []);

  const startProgress = useCallback(() => {
    stopProgress();
    setProgressIdx(0);
    progressTimerRef.current = setInterval(() => {
      setProgressIdx((p) => (p < PROGRESS_STEPS.length - 1 ? p + 1 : p));
    }, 600);
  }, [stopProgress]);

  useEffect(() => () => stopProgress(), [stopProgress]);

  useEffect(() => {
    trackConversionEvent('analyser_page_visited', { source: 'analyser_tool', oncePerSession: true });
    fetch('/api/tools/converter/supported-banks', { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data) return;
        if (Array.isArray(data.banks)) setBanksMatrix(data.banks);
        if (data.limits) setLimits(data.limits);
        if (data.privacy?.disclosure) setPrivacyDisclosure(data.privacy.disclosure);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (cards.length > 0 && !targetCardId) setTargetCardId(String(cards[0].id));
  }, [cards, targetCardId]);

  const applySessionReport = useCallback((data, preserveSavings = false) => {
    setSessionId(data.session_id);
    setReport(data.report);
    setClearedNotice(false);
    setSavedNotice('');
    if (!preserveSavings && data.report?.savings_calculator?.eligible_categories) {
      const defaults = {};
      data.report.savings_calculator.eligible_categories.forEach((c) => {
        defaults[c.category] = c.default_reduction_pct || 0;
      });
      setSavingsSelections(defaults);
    }
  }, []);

  // Seamless handoff from Prompt 15A ("Analyse My Spending Free" without re-uploading!)
  useEffect(() => {
    if (!handoffConverterSessionId) return;
    let active = true;
    const runHandoff = async () => {
      setIsProcessing(true);
      setErrorMsg('');
      startProgress();
      try {
        const res = await fetch('/api/tools/analyser/from-converter', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({ converter_session_id: handoffConverterSessionId }),
        });
        const data = await res.json().catch(() => ({}));
        if (!active) return;
        if (!res.ok) {
          setErrorMsg(data.detail || 'Your previous converter session expired. Please upload your statement below.');
          return;
        }
        applySessionReport(data);
      } catch {
        if (active) setErrorMsg('Could not load converted transactions. Please upload your statement below.');
      } finally {
        if (active) {
          stopProgress();
          setIsProcessing(false);
          if (onClearHandoff) onClearHandoff();
        }
      }
    };
    runHandoff();
    return () => {
      active = false;
    };
  }, [handoffConverterSessionId, applySessionReport, onClearHandoff, startProgress, stopProgress]);

  const handleFileUpload = async (file) => {
    if (!file) return;
    setErrorMsg('');
    setPasswordError('');
    setClearedNotice(false);

    const low = (file.name || '').toLowerCase();
    if (!low.endsWith('.pdf') && !low.endsWith('.xlsx') && !low.endsWith('.csv') && !low.endsWith('.xls')) {
      setErrorMsg('Please select a PDF, Excel (.xlsx), or CSV bank or credit card statement.');
      return;
    }
    if (file.size > limits.max_file_mb * 1024 * 1024) {
      setErrorMsg(`This file is larger than the ${limits.max_file_mb} MB limit.`);
      return;
    }

    setIsProcessing(true);
    setReport(null);
    setSessionId(null);
    setPendingUnlockId(null);
    setPendingMapping(null);
    setMappingError('');
    setSelectedCategory(null);
    startProgress();

    try {
      const form = new FormData();
      form.append('file', file);
      const res = await fetch('/api/tools/analyser/analyze', {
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
      if (data.status === 'needs_column_mapping' && data.mapping_id) {
        const sm = data.suggested_mapping || {};
        const hasSeparate = sm.debit !== null && sm.debit !== undefined && sm.credit !== null && sm.credit !== undefined;
        setPendingMapping(data);
        setColMapForm({
          sheet_name: data.selected_sheet || '',
          date_col: sm.date !== null && sm.date !== undefined ? String(sm.date) : '0',
          description_col: sm.description !== null && sm.description !== undefined ? String(sm.description) : (data.headers?.length > 1 ? '1' : '0'),
          amount_mode: hasSeparate ? 'separate' : 'single',
          debit_col: sm.debit !== null && sm.debit !== undefined ? String(sm.debit) : '',
          credit_col: sm.credit !== null && sm.credit !== undefined ? String(sm.credit) : '',
          amount_col: sm.amount !== null && sm.amount !== undefined ? String(sm.amount) : '',
          balance_col: sm.balance !== null && sm.balance !== undefined ? String(sm.balance) : '',
          statement_type_override: '',
        });
        return;
      }
      applySessionReport(data);
    } catch {
      setErrorMsg('Unable to reach the analyser right now. Please try again.');
    } finally {
      stopProgress();
      setIsProcessing(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleUnlockSubmit = async (e) => {
    e.preventDefault();
    if (!pendingUnlockId || !pdfPassword.trim()) return;
    setPasswordError('');
    setIsUnlocking(true);
    startProgress();
    try {
      const res = await fetch('/api/tools/analyser/unlock', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ unlock_id: pendingUnlockId, password: pdfPassword }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setPasswordError(data.detail || 'That password did not unlock your statement. Please try again.');
        if (res.status === 404 || res.status === 403 || String(data.detail || '').includes('Too many')) {
          setPendingUnlockId(null);
          setErrorMsg(data.detail || 'Your upload session expired. Please select your file again.');
        }
        return;
      }
      setPendingUnlockId(null);
      setPdfPassword('');
      applySessionReport(data);
    } catch {
      setPasswordError('Connection error while unlocking. Please try again.');
    } finally {
      stopProgress();
      setIsUnlocking(false);
    }
  };

  const handleTrySample = async (sampleId = 'uae_card') => {
    setErrorMsg('');
    setPasswordError('');
    setPendingUnlockId(null);
    setSelectedCategory(null);
    setClearedNotice(false);
    setIsProcessing(true);
    startProgress();
    try {
      const res = await fetch('/api/tools/analyser/sample', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ sample_id: sampleId }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErrorMsg(data.detail || 'Could not load sample statement.');
        return;
      }
      applySessionReport(data);
    } catch {
      setErrorMsg('Unable to load sample statement right now.');
    } finally {
      stopProgress();
      setIsProcessing(false);
    }
  };

  const handleOverrideCategory = async (txIndices, nextCategory) => {
    if (!sessionId || !nextCategory) return;
    setIsUpdatingCategory(true);
    setErrorMsg('');
    try {
      const res = await fetch('/api/tools/analyser/override-category', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          session_id: sessionId,
          transaction_indices: txIndices,
          category: nextCategory,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErrorMsg(data.detail || 'Could not update category.');
        return;
      }
      applySessionReport(data, true);
      // Keep drilldown panel synced if category still has rows
      if (selectedCategory) {
        const stillThere = (data.report?.categories || []).find((c) => c.category === selectedCategory);
        if (!stillThere) setSelectedCategory(null);
      }
    } catch {
      setErrorMsg('Connection error while updating category.');
    } finally {
      setIsUpdatingCategory(false);
    }
  };

  const handleDownload = async (fmt) => {
    if (!sessionId) return;
    setIsDownloading(fmt);
    setErrorMsg('');
    try {
      const res =
        fmt === 'pdf'
          ? await fetch(`/api/tools/analyser/download/${encodeURIComponent(sessionId)}/pdf`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              credentials: 'include',
              body: JSON.stringify({ savings_selections: savingsSelections }),
            })
          : await fetch(`/api/tools/analyser/download/${encodeURIComponent(sessionId)}/excel?mode=detailed`, {
              method: 'GET',
              credentials: 'include',
            });

      if (!res.ok) {
        const errD = await res.json().catch(() => ({}));
        setErrorMsg(errD.detail || 'This temporary session expired. Please upload your statement again.');
        return;
      }
      const blob = await res.blob();
      const disp = res.headers.get('Content-Disposition') || '';
      const fm = disp.match(/filename="([^"]+)"/i);
      const filename =
        fm ? fm[1] : fmt === 'pdf' ? 'CardWise_Spending_Report.pdf' : 'CardWise_Statement_Detailed.xlsx';

      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => window.URL.revokeObjectURL(url), 1500);
    } catch {
      setErrorMsg('Download failed. Please try again.');
    } finally {
      setIsDownloading('');
    }
  };

  const handleColumnMappingSubmit = async (e) => {
    e.preventDefault();
    if (!pendingMapping?.mapping_id) return;
    setMappingError('');
    if (colMapForm.date_col === '' || colMapForm.description_col === '') {
      setMappingError('Please choose both a Date column and a Description column.');
      return;
    }
    if (colMapForm.amount_mode === 'separate' && colMapForm.debit_col === '' && colMapForm.credit_col === '') {
      setMappingError('Please select at least one Debit or Credit column.');
      return;
    }
    if (colMapForm.amount_mode === 'single' && colMapForm.amount_col === '') {
      setMappingError('Please select your Amount column.');
      return;
    }

    setIsApplyingMapping(true);
    startProgress();
    try {
      const payload = {
        mapping_id: pendingMapping.mapping_id,
        sheet_name: colMapForm.sheet_name || null,
        date_col: Number(colMapForm.date_col),
        description_col: Number(colMapForm.description_col),
        debit_col: colMapForm.amount_mode === 'separate' && colMapForm.debit_col !== '' ? Number(colMapForm.debit_col) : null,
        credit_col: colMapForm.amount_mode === 'separate' && colMapForm.credit_col !== '' ? Number(colMapForm.credit_col) : null,
        amount_col: colMapForm.amount_mode === 'single' && colMapForm.amount_col !== '' ? Number(colMapForm.amount_col) : null,
        balance_col: colMapForm.balance_col !== '' ? Number(colMapForm.balance_col) : null,
        statement_type_override: colMapForm.statement_type_override || null,
      };
      const res = await fetch('/api/tools/analyser/map-columns', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setMappingError(data.detail || 'Could not read transactions with those columns. Please verify your selection.');
        return;
      }
      setPendingMapping(null);
      setMappingError('');
      applySessionReport(data);
    } catch {
      setMappingError('Connection error while reading your spreadsheet. Please try again.');
    } finally {
      stopProgress();
      setIsApplyingMapping(false);
    }
  };

  const handleClearMyData = async () => {
    const sid = sessionId || pendingUnlockId || pendingMapping?.mapping_id;
    if (sid) {
      await fetch(`/api/tools/analyser/session/${encodeURIComponent(sid)}`, {
        method: 'DELETE',
        credentials: 'include',
      }).catch(() => {});
    }
    setSessionId(null);
    setReport(null);
    setPendingUnlockId(null);
    setPendingMapping(null);
    setMappingError('');
    setPdfPassword('');
    setPasswordError('');
    setErrorMsg('');
    setSelectedCategory(null);
    setExpandedMerchant(null);
    setShowHowWeCalculate(false);
    setShowSaveToAccount(false);
    setSaveConsent(false);
    setSavedNotice('');
    setClearedNotice(true);
  };

  const handleSaveToAccount = async () => {
    if (!sessionId || !targetCardId || !saveConsent) return;
    setIsSavingToAccount(true);
    setErrorMsg('');
    try {
      const res = await fetch('/api/tools/analyser/import-to-account', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({
          session_id: sessionId,
          card_id: Number(targetCardId),
          consent_confirmed: true,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setErrorMsg(data.detail || 'Could not save transactions to your account.');
        return;
      }
      setSavedNotice(
        `Saved ${data.imported_count} transaction(s) to your CardWise account (${data.skipped_count} duplicate(s) skipped) and cleared temporary data.`
      );
      setShowSaveToAccount(false);
      if (onImportedToAccount) onImportedToAccount();
    } catch {
      setErrorMsg('Connection error while saving transactions.');
    } finally {
      setIsSavingToAccount(false);
    }
  };

  // Interactive Savings Calculator totals (live reactive!)
  const savingsCalc = useMemo(() => {
    const elig = report?.savings_calculator?.eligible_categories || [];
    const monthsInPeriod = Math.max(1, Number(report?.savings_calculator?.months_in_period || 1));
    const supportsMonthly = Boolean(report?.savings_calculator?.supports_monthly_estimate);
    let totalPeriodReduction = 0;
    const rows = elig.map((item) => {
      const pct = Math.max(0, Math.min(100, Number(savingsSelections[item.category] || 0)));
      const red = Math.round(Number(item.current_spending || 0) * pct) / 100;
      totalPeriodReduction += red;
      return { ...item, pct, reduction: red };
    });
    const monthlyReduction = supportsMonthly ? totalPeriodReduction / monthsInPeriod : null;
    const annualReduction = supportsMonthly ? monthlyReduction * 12 : null;
    return { rows, totalPeriodReduction, monthlyReduction, annualReduction, supportsMonthly };
  }, [report, savingsSelections]);

  const activeCategoryObj = useMemo(() => {
    if (!report || !selectedCategory) return null;
    return (report.categories || []).find((c) => c.category === selectedCategory) || null;
  }, [report, selectedCategory]);

  const currency = report?.currency || 'AED';

  return (
    <FreeToolsLayout
      user={user}
      onNavigateHome={onNavigateHome}
      onOpenTool={onOpenTool}
      onExploreDemo={onExploreDemo}
      onSignIn={onSignIn}
      onGetStarted={() => {
        trackConversionEvent('analyser_signup_clicked', { source: 'analyser_tool' });
        if (onGetStarted) onGetStarted();
      }}
      onBackToDashboard={onBackToDashboard}
    >
      {/* Hero & Upload / Interactive Report Section */}
      <section className="pt-8 pb-12 sm:pt-12 sm:pb-16 px-4 sm:px-6">
        {!report && (
          <div className="max-w-3xl mx-auto text-center space-y-4">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-blue-500/10 border border-blue-500/30 text-blue-300 text-xs font-semibold">
              <Sparkles className="w-3.5 h-3.5 shrink-0" />
              <span>Free UAE Tool • Instant Spending Report • No Sign-Up</span>
            </div>

            <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-[1.12]">
              Where Is Your{' '}
              <span className="bg-gradient-to-r from-blue-400 via-cyan-400 to-emerald-400 bg-clip-text text-transparent">
                Money Going?
              </span>
            </h1>

            <p className="text-sm sm:text-base text-slate-300 max-w-xl mx-auto leading-relaxed">
              Upload your bank or credit card statement and discover your spending habits, top
              merchants and bank charges.
            </p>
          </div>
        )}

        <div className={`${report ? 'max-w-5xl' : 'max-w-3xl'} mx-auto ${report ? 'mt-2' : 'mt-8'} space-y-5`}>
          {clearedNotice && !report && !pendingUnlockId && (
            <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-200 text-xs sm:text-sm flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
                <span>Your temporary analysis data has been cleared from memory.</span>
              </div>
              <button type="button" onClick={() => setClearedNotice(false)} className="text-emerald-300 hover:text-white p-1">
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {errorMsg && (
            <div
              role="alert"
              className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-200 text-xs sm:text-sm flex items-start justify-between gap-3"
            >
              <div className="flex items-start gap-2.5">
                <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
                <p className="font-semibold text-white">{errorMsg}</p>
              </div>
              <button type="button" onClick={() => setErrorMsg('')} className="text-rose-300 hover:text-white p-1 shrink-0">
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {/* STATE 1: Processing */}
          {(isProcessing || isUnlocking) && (
            <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-8 sm:p-10 text-center space-y-5 shadow-2xl">
              <div className="w-14 h-14 rounded-2xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center mx-auto">
                <div className="w-7 h-7 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
              </div>
              <div>
                <p className="text-base sm:text-lg font-bold text-white">{PROGRESS_STEPS[progressIdx]}</p>
                <p className="text-xs text-slate-400 mt-1">
                  Analysed securely in temporary memory — never stored permanently.
                </p>
              </div>
              <div className="max-w-sm mx-auto grid grid-cols-4 gap-2">
                {PROGRESS_STEPS.map((s, i) => (
                  <div key={s} className={`h-1.5 rounded-full ${i <= progressIdx ? 'bg-emerald-400' : 'bg-slate-800'}`} />
                ))}
              </div>
            </div>
          )}

          {/* STATE 2: Password Unlock */}
          {!isProcessing && !isUnlocking && pendingUnlockId && !report && (
            <div className="bg-slate-900/95 border border-blue-500/30 rounded-2xl p-6 sm:p-8 shadow-2xl space-y-5">
              <div className="flex items-start gap-3.5">
                <div className="w-12 h-12 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-400 shrink-0">
                  <Lock className="w-6 h-6" />
                </div>
                <div>
                  <h2 className="text-lg sm:text-xl font-bold text-white">Your statement is password protected.</h2>
                  <p className="text-xs sm:text-sm text-slate-300 mt-1">
                    Enter the PDF password provided by your bank. Used once in memory and never saved.
                  </p>
                </div>
              </div>

              {passwordError && (
                <div role="alert" className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-200 text-xs sm:text-sm flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
                  <span>{passwordError}</span>
                </div>
              )}

              <form onSubmit={handleUnlockSubmit} className="space-y-4">
                <div className="relative">
                  <input
                    type={showPassword ? 'text' : 'password'}
                    value={pdfPassword}
                    onChange={(e) => setPdfPassword(e.target.value)}
                    placeholder="Enter your bank PDF password"
                    autoFocus
                    autoComplete="off"
                    className="w-full min-h-[48px] bg-slate-950 border border-slate-700 focus:border-blue-500 rounded-xl pl-4 pr-12 text-sm text-white placeholder-slate-500 focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-2 top-1/2 -translate-y-1/2 min-w-[40px] min-h-[40px] flex items-center justify-center text-slate-400 hover:text-white"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
                <div className="flex flex-col sm:flex-row gap-2.5">
                  <button
                    type="submit"
                    disabled={!pdfPassword.trim()}
                    className="flex-1 min-h-[48px] px-5 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-sm font-bold shadow-lg transition inline-flex items-center justify-center gap-2"
                  >
                    <Lock className="w-4 h-4" />
                    <span>Unlock &amp; Analyse Statement</span>
                  </button>
                  <button
                    type="button"
                    onClick={handleClearMyData}
                    className="min-h-[48px] px-5 py-3 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm font-semibold"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </div>
          )}

          {/* STATE 2B: Friendly Column Selection Screen (when CSV/Excel headers are non-standard) */}
          {!isProcessing && !isUnlocking && !isApplyingMapping && pendingMapping && !report && (
            <div className="max-w-3xl mx-auto bg-slate-900 border border-blue-500/40 rounded-2xl p-5 sm:p-7 shadow-2xl space-y-5">
              <div className="flex items-start gap-3">
                <div className="w-11 h-11 rounded-xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-blue-400 shrink-0">
                  <FileSpreadsheet className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-white">Confirm Your Spreadsheet Columns</h2>
                  <p className="text-xs sm:text-sm text-slate-300 mt-1">
                    {pendingMapping.message || 'Select which columns hold the date, merchant description, and amounts.'}
                  </p>
                </div>
              </div>

              {mappingError && (
                <div role="alert" className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-200 text-xs sm:text-sm flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
                  <span>{mappingError}</span>
                </div>
              )}

              {Array.isArray(pendingMapping.sample_rows) && pendingMapping.sample_rows.length > 0 && (
                <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/70">
                  <table className="w-full text-left text-[11px] text-slate-300">
                    <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
                      <tr>
                        {(pendingMapping.headers || []).map((h, idx) => (
                          <th key={idx} className="px-3 py-2 font-semibold whitespace-nowrap">
                            #{idx + 1}: {h || `Column ${idx + 1}`}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {pendingMapping.sample_rows.slice(0, 3).map((r, rIdx) => (
                        <tr key={rIdx}>
                          {(pendingMapping.headers || []).map((_, cIdx) => (
                            <td key={cIdx} className="px-3 py-1.5 whitespace-nowrap max-w-[180px] truncate">
                              {r[cIdx] || '—'}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <form onSubmit={handleColumnMappingSubmit} className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  {Array.isArray(pendingMapping.sheet_names) && pendingMapping.sheet_names.length > 1 && (
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-semibold text-slate-300 mb-1">Worksheet</label>
                      <select
                        value={colMapForm.sheet_name}
                        onChange={(e) => setColMapForm((f) => ({ ...f, sheet_name: e.target.value }))}
                        className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                      >
                        {pendingMapping.sheet_names.map((sn) => (
                          <option key={sn} value={sn}>{sn}</option>
                        ))}
                      </select>
                    </div>
                  )}

                  <div>
                    <label className="block text-xs font-semibold text-slate-300 mb-1">Date Column *</label>
                    <select
                      value={colMapForm.date_col}
                      onChange={(e) => setColMapForm((f) => ({ ...f, date_col: e.target.value }))}
                      className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                    >
                      <option value="">Select column...</option>
                      {(pendingMapping.headers || []).map((h, i) => (
                        <option key={i} value={String(i)}>#{i + 1} — {h || `Column ${i + 1}`}</option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-300 mb-1">Description / Merchant Column *</label>
                    <select
                      value={colMapForm.description_col}
                      onChange={(e) => setColMapForm((f) => ({ ...f, description_col: e.target.value }))}
                      className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                    >
                      <option value="">Select column...</option>
                      {(pendingMapping.headers || []).map((h, i) => (
                        <option key={i} value={String(i)}>#{i + 1} — {h || `Column ${i + 1}`}</option>
                      ))}
                    </select>
                  </div>

                  <div className="sm:col-span-2 flex flex-wrap gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => setColMapForm((f) => ({ ...f, amount_mode: 'separate' }))}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
                        colMapForm.amount_mode === 'separate'
                          ? 'bg-blue-600/20 border-blue-500 text-blue-200'
                          : 'bg-slate-950 border-slate-800 text-slate-400'
                      }`}
                    >
                      Separate Debit &amp; Credit Columns
                    </button>
                    <button
                      type="button"
                      onClick={() => setColMapForm((f) => ({ ...f, amount_mode: 'single' }))}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
                        colMapForm.amount_mode === 'single'
                          ? 'bg-blue-600/20 border-blue-500 text-blue-200'
                          : 'bg-slate-950 border-slate-800 text-slate-400'
                      }`}
                    >
                      Single Amount Column
                    </button>
                  </div>

                  {colMapForm.amount_mode === 'separate' ? (
                    <>
                      <div>
                        <label className="block text-xs font-semibold text-slate-300 mb-1">Debit (Spent) Column</label>
                        <select
                          value={colMapForm.debit_col}
                          onChange={(e) => setColMapForm((f) => ({ ...f, debit_col: e.target.value }))}
                          className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                        >
                          <option value="">None</option>
                          {(pendingMapping.headers || []).map((h, i) => (
                            <option key={i} value={String(i)}>#{i + 1} — {h || `Column ${i + 1}`}</option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-slate-300 mb-1">Credit (Received) Column</label>
                        <select
                          value={colMapForm.credit_col}
                          onChange={(e) => setColMapForm((f) => ({ ...f, credit_col: e.target.value }))}
                          className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                        >
                          <option value="">None</option>
                          {(pendingMapping.headers || []).map((h, i) => (
                            <option key={i} value={String(i)}>#{i + 1} — {h || `Column ${i + 1}`}</option>
                          ))}
                        </select>
                      </div>
                    </>
                  ) : (
                    <div>
                      <label className="block text-xs font-semibold text-slate-300 mb-1">Amount Column *</label>
                      <select
                        value={colMapForm.amount_col}
                        onChange={(e) => setColMapForm((f) => ({ ...f, amount_col: e.target.value }))}
                        className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                      >
                        <option value="">Select column...</option>
                        {(pendingMapping.headers || []).map((h, i) => (
                          <option key={i} value={String(i)}>#{i + 1} — {h || `Column ${i + 1}`}</option>
                        ))}
                      </select>
                    </div>
                  )}

                  <div>
                    <label className="block text-xs font-semibold text-slate-300 mb-1">Balance Column (Optional)</label>
                    <select
                      value={colMapForm.balance_col}
                      onChange={(e) => setColMapForm((f) => ({ ...f, balance_col: e.target.value }))}
                      className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                    >
                      <option value="">None</option>
                      {(pendingMapping.headers || []).map((h, i) => (
                        <option key={i} value={String(i)}>#{i + 1} — {h || `Column ${i + 1}`}</option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-300 mb-1">Statement Type (Optional)</label>
                    <select
                      value={colMapForm.statement_type_override}
                      onChange={(e) => setColMapForm((f) => ({ ...f, statement_type_override: e.target.value }))}
                      className="w-full min-h-[42px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white"
                    >
                      <option value="">Auto-detect</option>
                      <option value="bank_account">Bank Account Statement</option>
                      <option value="credit_card">Credit Card Statement</option>
                    </select>
                  </div>
                </div>

                <div className="flex flex-col sm:flex-row gap-2.5 pt-1">
                  <button
                    type="submit"
                    className="flex-1 min-h-[46px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold shadow-lg transition"
                  >
                    Analyse With Selected Columns
                  </button>
                  <button
                    type="button"
                    onClick={handleClearMyData}
                    className="min-h-[46px] px-5 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm font-semibold"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </div>
          )}

          {/* STATE 3: Upload Box */}
          {!isProcessing && !isUnlocking && !isApplyingMapping && !pendingUnlockId && !pendingMapping && !report && (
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
                  isDragging ? 'border-emerald-400 bg-emerald-500/10' : 'border-slate-700 hover:border-blue-500/70 bg-slate-950/60'
                }`}
              >
                <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-blue-600/20 to-emerald-500/20 border border-blue-500/30 flex items-center justify-center text-blue-400 mx-auto mb-4">
                  <BarChart3 className="w-8 h-8" />
                </div>

                <h2 className="text-lg sm:text-xl font-bold text-white">
                  Upload your bank or credit card statement
                </h2>
                <p className="text-xs sm:text-sm text-slate-400 mt-1.5 max-w-md mx-auto">
                  Supports PDF (including password-protected), Excel (.xlsx), and CSV statements up
                  to {limits.max_file_mb} MB.
                </p>

                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf,.pdf,.xlsx,.csv"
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
                    <span>Choose File</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => handleTrySample('uae_card')}
                    className="inline-flex items-center justify-center gap-2 min-h-[48px] px-5 py-3 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 hover:border-emerald-500/50 text-slate-100 text-sm font-semibold transition active:scale-95 whitespace-nowrap"
                  >
                    <Sparkles className="w-4 h-4 text-emerald-400 shrink-0" />
                    <span>Try a Sample</span>
                  </button>
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-center gap-3 text-[11px] text-slate-400">
                  <span>Samples:</span>
                  <button type="button" onClick={() => handleTrySample('uae_card')} className="text-blue-400 hover:text-blue-300 underline">
                    UAE Credit Card
                  </button>
                  <span>•</span>
                  <button type="button" onClick={() => handleTrySample('enbd_account')} className="text-blue-400 hover:text-blue-300 underline">
                    UAE Bank Account
                  </button>
                </div>

                <div className="mt-5 pt-4 border-t border-slate-800/80 flex flex-wrap items-center justify-center gap-4 text-xs">
                  <button
                    type="button"
                    onClick={() => setShowBanksModal(true)}
                    className="inline-flex items-center gap-1.5 text-blue-400 hover:text-blue-300 font-semibold"
                  >
                    <Building2 className="w-4 h-4" />
                    <span>Supported Banks</span>
                  </button>
                  <span className="text-slate-700">•</span>
                  <button
                    type="button"
                    onClick={() => setShowPrivacyInfo((v) => !v)}
                    className="inline-flex items-center gap-1.5 text-emerald-400 hover:text-emerald-300 font-semibold"
                  >
                    <ShieldCheck className="w-4 h-4" />
                    <span>Privacy Information</span>
                  </button>
                  <span className="text-slate-700">•</span>
                  <a
                    href="/bank-statement-to-excel"
                    onClick={(e) => {
                      e.preventDefault();
                      if (onOpenTool) onOpenTool('/bank-statement-to-excel');
                    }}
                    className="inline-flex items-center gap-1.5 text-slate-300 hover:text-white font-medium"
                  >
                    <FileSpreadsheet className="w-4 h-4 text-emerald-400" />
                    <span>Just need Excel? Use PDF-to-Excel</span>
                  </a>
                </div>
              </div>

              {showPrivacyInfo ? (
                <div className="p-4 rounded-xl bg-slate-950/90 border border-emerald-500/30 text-xs text-slate-300 space-y-2">
                  <p className="font-bold text-white flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-emerald-400" /> How we protect your statement
                  </p>
                  <p>{privacyDisclosure}</p>
                  <p className="text-slate-400">
                    No bank login credentials, OTPs, CVVs, or registration are ever required. We do
                    not send your financial data to third-party AI services.
                  </p>
                </div>
              ) : (
                <div className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 flex items-start gap-2.5 text-left">
                  <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <p className="text-xs text-slate-400 leading-relaxed">{privacyDisclosure}</p>
                </div>
              )}
            </div>
          )}

          {/* STATE 4: FULL INTERACTIVE FINANCIAL REPORT */}
          {!isProcessing && !isUnlocking && report && (
            <div className="space-y-6">
              {/* Top Report Header + Action Bar */}
              <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-2xl space-y-4">
                <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="px-2.5 py-0.5 rounded-full bg-blue-500/15 border border-blue-500/30 text-blue-300 text-[11px] font-bold">
                        {report.statement_type_label}
                      </span>
                      {report.is_sample && (
                        <span className="px-2.5 py-0.5 rounded-full bg-purple-500/15 border border-purple-500/30 text-purple-300 text-[11px] font-bold">
                          Fictional Sample Data
                        </span>
                      )}
                      <span
                        className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${
                          report.reconciliation?.status === 'verified'
                            ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'
                            : 'bg-amber-500/15 border-amber-500/30 text-amber-300'
                        }`}
                      >
                        {report.reconciliation?.status === 'verified' ? (
                          <CheckCircle2 className="w-3 h-3" />
                        ) : (
                          <AlertTriangle className="w-3 h-3" />
                        )}
                        <span>{report.reconciliation?.label}</span>
                      </span>
                    </div>
                    <h1 className="text-xl sm:text-2xl font-extrabold text-white truncate">
                      {report.bank_name}{' '}
                      {report.masked_identifier && (
                        <span className="text-slate-400 font-mono text-base font-semibold">
                          {report.masked_identifier}
                        </span>
                      )}
                    </h1>
                    <p className="text-xs text-slate-400">
                      {report.period_label} • {report.transaction_count} transactions • {report.currency}
                    </p>
                  </div>

                  {/* Report Download & Privacy Actions */}
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={Boolean(isDownloading)}
                      onClick={() => handleDownload('pdf')}
                      className="min-h-[42px] px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white text-xs font-bold shadow-lg shadow-emerald-600/20 transition inline-flex items-center gap-1.5 whitespace-nowrap"
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>{isDownloading === 'pdf' ? 'Building PDF...' : 'Download PDF Report'}</span>
                    </button>
                    <button
                      type="button"
                      disabled={Boolean(isDownloading)}
                      onClick={() => handleDownload('excel')}
                      className="min-h-[42px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs font-bold transition inline-flex items-center gap-1.5 whitespace-nowrap"
                    >
                      <FileSpreadsheet className="w-3.5 h-3.5" />
                      <span>{isDownloading === 'excel' ? 'Building Excel...' : 'Download Excel'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setShareModalOpen(true)}
                      className="min-h-[42px] px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 text-xs font-semibold transition inline-flex items-center gap-1.5 whitespace-nowrap"
                    >
                      <Share2 className="w-3.5 h-3.5 text-blue-400" />
                      <span>Share Summary</span>
                    </button>
                    <button
                      type="button"
                      onClick={handleClearMyData}
                      className="min-h-[42px] px-3 py-2 rounded-xl text-rose-300 hover:bg-rose-500/10 text-xs font-semibold transition inline-flex items-center gap-1.5 whitespace-nowrap"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      <span>Clear My Data</span>
                    </button>
                  </div>
                </div>

                {/* Coverage Disclosure */}
                <div className="px-3.5 py-2.5 rounded-xl bg-slate-950/70 border border-slate-800 text-[11px] text-slate-400 flex flex-wrap items-center justify-between gap-2">
                  <span>{report.coverage_note}</span>
                  {Number(report.detailed_totals?.merchant_refunds || 0) > 0 && (
                    <span className="text-emerald-300 font-semibold">
                      Merchant Refunds (separate): {formatMoney(report.detailed_totals.merchant_refunds, currency)}
                    </span>
                  )}
                </div>
              </div>

              {/* 4 Primary Financial Summary Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
                {(report.primary_metrics || []).slice(0, 4).map((m) => {
                  const toneMap = {
                    blue: 'border-blue-500/30 bg-slate-900/90 text-white',
                    purple: 'border-purple-500/30 bg-purple-950/20 text-purple-100',
                    rose: 'border-rose-500/30 bg-rose-950/20 text-rose-200',
                    emerald: 'border-emerald-500/30 bg-emerald-950/20 text-emerald-200',
                  };
                  return (
                    <div
                      key={m.key}
                      className={`p-5 rounded-2xl border shadow-xl ${toneMap[m.tone] || toneMap.blue}`}
                    >
                      <span className="text-xs font-semibold text-slate-400 block">{m.label}</span>
                      <span className="text-xl sm:text-2xl font-mono font-extrabold tracking-tight mt-1.5 block tabular-nums">
                        {formatMoney(m.amount, currency)}
                      </span>
                      <span className="text-[11px] text-slate-400 mt-1 block">{m.subtext}</span>
                    </div>
                  );
                })}
              </div>

              {/* Expandable "How We Calculate" Transparent Reconciliation Panel */}
              {report.calculation_breakdown && (
                <div className="bg-slate-900/90 border border-slate-800 rounded-2xl overflow-hidden shadow-lg">
                  <button
                    type="button"
                    onClick={() => setShowHowWeCalculate((v) => !v)}
                    aria-expanded={showHowWeCalculate}
                    className="w-full px-5 py-3.5 flex flex-wrap items-center justify-between gap-2 text-left hover:bg-slate-800/40 transition"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <HelpCircle className="w-4 h-4 text-blue-400 shrink-0" />
                      <div className="min-w-0">
                        <span className="text-xs sm:text-sm font-bold text-white block">
                          How We Calculate These Totals
                        </span>
                        <span className="text-[11px] text-slate-400 block truncate sm:whitespace-normal">
                          {report.calculation_breakdown.formula_summary}
                        </span>
                      </div>
                    </div>
                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-blue-400 shrink-0">
                      <span>{showHowWeCalculate ? 'Hide Breakdown' : 'Show Formula'}</span>
                      {showHowWeCalculate ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </span>
                  </button>

                  {showHowWeCalculate && (
                    <div className="px-5 pb-5 pt-2 border-t border-slate-800/80 space-y-3">
                      <div className="divide-y divide-slate-800/70 rounded-xl border border-slate-800 bg-slate-950/60">
                        {(report.calculation_breakdown.lines || []).map((ln) => {
                          const opBadge =
                            ln.operator === '+'
                              ? 'bg-blue-500/15 text-blue-300 border-blue-500/30'
                              : ln.operator === '-'
                              ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                              : ln.operator === '='
                              ? 'bg-indigo-500/20 text-indigo-200 border-indigo-500/40'
                              : 'bg-slate-800 text-slate-400 border-slate-700';
                          const opText =
                            ln.operator === 'excluded'
                              ? 'Excluded'
                              : ln.operator === 'separate'
                              ? 'Separate'
                              : ln.operator === 'summary'
                              ? 'Net'
                              : ln.operator;
                          return (
                            <div
                              key={ln.key}
                              className={`px-4 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 ${
                                ln.highlight ? 'bg-blue-950/30' : ''
                              }`}
                            >
                              <div className="flex items-start gap-2.5 min-w-0">
                                <span
                                  className={`px-1.5 py-0.5 rounded border text-[10px] font-bold uppercase shrink-0 mt-0.5 ${opBadge}`}
                                >
                                  {opText}
                                </span>
                                <div className="min-w-0">
                                  <span className={`text-xs block ${ln.highlight ? 'font-bold text-white' : 'font-semibold text-slate-200'}`}>
                                    {ln.label}
                                  </span>
                                  <span className="text-[11px] text-slate-400 block">{ln.note}</span>
                                </div>
                              </div>
                              <span
                                className={`text-xs sm:text-sm font-mono tabular-nums whitespace-nowrap shrink-0 ${
                                  ln.highlight ? 'font-extrabold text-white' : 'font-semibold text-slate-200'
                                }`}
                              >
                                {ln.operator === '-' && Number(ln.amount) > 0 ? '− ' : ''}
                                {formatMoney(ln.amount, currency)}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                      <p className="text-[11px] text-slate-400 leading-relaxed">
                        {report.calculation_breakdown.category_chart_basis_label}
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* SECTION: Where Your Money Went (Horizontal Bars + Optional Donut Chart + Temporary Category Edits) */}
              <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-5">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg sm:text-xl font-bold text-white">Where Your Money Went</h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Categorised spend total:{' '}
                      <span className="font-mono font-semibold text-slate-200">
                        {formatMoney(
                          report.calculation_breakdown?.category_chart_denominator ??
                            report.detailed_totals?.category_reconciled_total,
                          currency
                        )}
                      </span>{' '}
                      (percentages are shares of this categorised spend). Click any category to inspect or re-categorise.
                    </p>
                  </div>
                  <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-1 self-start">
                    <button
                      type="button"
                      onClick={() => setChartMode('bars')}
                      className={`min-h-[34px] px-3 py-1 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 transition ${
                        chartMode === 'bars' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      <BarChart3 className="w-3.5 h-3.5" />
                      <span>Bars</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setChartMode('donut')}
                      className={`min-h-[34px] px-3 py-1 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 transition ${
                        chartMode === 'donut' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      <PieChartIcon className="w-3.5 h-3.5" />
                      <span>Donut</span>
                    </button>
                  </div>
                </div>

                {(report.categories || []).length === 0 ? (
                  <p className="text-sm text-slate-400 py-4 text-center">
                    No consumer spending categories found in this statement.
                  </p>
                ) : (
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
                    {chartMode === 'donut' && (
                      <div className="lg:col-span-5 h-64 sm:h-72 bg-slate-950/60 rounded-2xl border border-slate-800/80 p-3">
                        <ResponsiveContainer width="100%" height="100%">
                          <PieChart>
                            <Pie
                              data={report.categories}
                              dataKey="amount"
                              nameKey="category"
                              innerRadius="55%"
                              outerRadius="85%"
                              paddingAngle={2}
                              onClick={(entry) => setSelectedCategory(entry?.category || null)}
                            >
                              {report.categories.map((c) => (
                                <Cell key={c.category} fill={c.color} className="cursor-pointer" />
                              ))}
                            </Pie>
                            <Tooltip
                              formatter={(value) => formatMoney(value, currency)}
                              contentStyle={{
                                backgroundColor: '#0f172a',
                                borderColor: '#334155',
                                borderRadius: '12px',
                                fontSize: '12px',
                                color: '#f8fafc',
                              }}
                            />
                          </PieChart>
                        </ResponsiveContainer>
                      </div>
                    )}

                    <div className={`${chartMode === 'donut' ? 'lg:col-span-7' : 'lg:col-span-12'} space-y-2.5`}>
                      {report.categories.map((c) => {
                        const Icon = CAT_ICON_MAP[c.icon] || Tag;
                        const isSelected = selectedCategory === c.category;
                        return (
                          <button
                            key={c.category}
                            type="button"
                            onClick={() => setSelectedCategory(isSelected ? null : c.category)}
                            className={`w-full text-left p-3.5 rounded-xl border transition ${
                              isSelected
                                ? 'bg-blue-500/10 border-blue-500/50'
                                : 'bg-slate-950/60 border-slate-800/80 hover:border-slate-700'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2 mb-2">
                              <div className="flex items-center gap-2.5 min-w-0">
                                <span
                                  className="w-7 h-7 rounded-lg flex items-center justify-center shrink-0"
                                  style={{ backgroundColor: `${c.color}22`, color: c.color }}
                                >
                                  <Icon className="w-3.5 h-3.5" />
                                </span>
                                <span className="text-sm font-bold text-white truncate">{c.category}</span>
                                <span className="text-[11px] text-slate-400 shrink-0">
                                  ({c.transaction_count})
                                </span>
                              </div>
                              <div className="text-right shrink-0">
                                <span className="text-sm font-mono font-bold text-white block">
                                  {formatMoney(c.amount, currency)}
                                </span>
                                <span className="text-[11px] text-slate-400">{c.share_pct}%</span>
                              </div>
                            </div>
                            <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
                              <div
                                className="h-full rounded-full transition-all"
                                style={{
                                  width: `${Math.max(2, Math.min(100, Number(c.share_pct || 0)))}%`,
                                  backgroundColor: c.color,
                                }}
                              />
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Clicked Category Drilldown + Temporary Category Editor */}
                {activeCategoryObj && (
                  <div className="p-4 sm:p-5 rounded-2xl bg-slate-950/90 border border-blue-500/40 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <h3 className="text-sm font-bold text-white">
                          {activeCategoryObj.category} — {activeCategoryObj.transaction_count} transaction(s)
                        </h3>
                        <p className="text-[11px] text-slate-400">
                          Need to recategorise an item? Changes recalculate immediately for this temporary session.
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setSelectedCategory(null)}
                        className="min-w-[36px] min-h-[36px] rounded-lg flex items-center justify-center text-slate-400 hover:text-white hover:bg-slate-800"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                    <div className="divide-y divide-slate-800/80">
                      {activeCategoryObj.transactions.map((tx) => (
                        <div
                          key={tx.index}
                          className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5"
                        >
                          <div className="min-w-0">
                            <p className="text-xs font-bold text-white truncate">{tx.merchant}</p>
                            <p className="text-[11px] text-slate-400 truncate">
                              {formatDateShort(tx.date)} • {tx.original_description}
                            </p>
                          </div>
                          <div className="flex items-center gap-2.5 shrink-0">
                            <select
                              aria-label={`Change category for ${tx.merchant}`}
                              value={tx.category}
                              disabled={isUpdatingCategory}
                              onChange={(e) => handleOverrideCategory([tx.index], e.target.value)}
                              className="min-h-[36px] bg-slate-900 border border-slate-700 rounded-lg px-2.5 text-xs text-slate-200"
                            >
                              {(report.available_categories || []).map((catOpt) => (
                                <option key={catOpt} value={catOpt}>
                                  {catOpt}
                                </option>
                              ))}
                            </select>
                            <span className="text-xs font-mono font-bold text-white whitespace-nowrap min-w-[90px] text-right">
                              {formatMoney(tx.amount, currency)}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* SECTION: Interesting Facts About Your Spending */}
              {(report.facts || []).length > 0 && (
                <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-4">
                  <div className="flex items-center gap-2">
                    <Sparkles className="w-5 h-5 text-emerald-400 shrink-0" />
                    <h2 className="text-lg sm:text-xl font-bold text-white">
                      Interesting Facts About Your Spending
                    </h2>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {report.facts.map((f) => (
                      <div
                        key={f.id}
                        className="p-4 rounded-xl bg-slate-950/75 border border-slate-800/90 flex items-start gap-3"
                      >
                        <span className="w-2 h-2 rounded-full bg-emerald-400 shrink-0 mt-2" />
                        <p className="text-xs sm:text-sm text-slate-200 leading-relaxed">{f.text}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* SECTION: Top Merchants (3 Views) */}
              <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg sm:text-xl font-bold text-white">Top Merchants</h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Excludes repayments, transfers, fees, interest, and EMI principal. Click any merchant to view transactions.
                    </p>
                  </div>
                  <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-1 self-start flex-wrap">
                    {[
                      { id: 'highest', label: 'Highest Spending' },
                      { id: 'frequent', label: 'Most Frequent' },
                      { id: 'largest', label: 'Largest Purchases' },
                    ].map((tab) => (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => {
                          setMerchantTab(tab.id);
                          setExpandedMerchant(null);
                        }}
                        className={`min-h-[34px] px-3 py-1 rounded-lg text-xs font-semibold transition whitespace-nowrap ${
                          merchantTab === tab.id ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>
                </div>

                {merchantTab === 'largest' ? (
                  <div className="divide-y divide-slate-800/80">
                    {(report.merchants?.largest_purchases || []).map((tx) => (
                      <div key={tx.index} className="py-3 flex items-center justify-between gap-3">
                        <div className="min-w-0">
                          <p className="text-sm font-bold text-white truncate">{tx.merchant}</p>
                          <p className="text-[11px] text-slate-400 truncate">
                            {formatDateShort(tx.date)} • {tx.category} • {tx.original_description}
                          </p>
                        </div>
                        <span className="text-sm font-mono font-bold text-white shrink-0 whitespace-nowrap">
                          {formatMoney(tx.amount, currency)}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="space-y-2">
                    {(merchantTab === 'highest'
                      ? report.merchants?.highest_spending || []
                      : report.merchants?.most_frequent || []
                    ).map((m) => {
                      const isExp = expandedMerchant === m.merchant;
                      return (
                        <div key={m.merchant} className="rounded-xl bg-slate-950/70 border border-slate-800 overflow-hidden">
                          <button
                            type="button"
                            onClick={() => setExpandedMerchant(isExp ? null : m.merchant)}
                            className="w-full p-3.5 text-left flex flex-col sm:flex-row sm:items-center justify-between gap-2 hover:bg-slate-800/30 transition"
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="text-sm font-bold text-white truncate">{m.merchant}</span>
                                <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 text-[10px]">
                                  {m.category}
                                </span>
                              </div>
                              <p className="text-[11px] text-slate-400 mt-0.5">
                                {m.transaction_count} transaction{m.transaction_count === 1 ? '' : 's'} • Avg{' '}
                                {formatMoney(m.average_transaction, currency)} • {m.share_pct}% of spend
                              </p>
                            </div>
                            <div className="flex items-center gap-2 self-end sm:self-center shrink-0">
                              <span className="text-sm font-mono font-bold text-white whitespace-nowrap">
                                {formatMoney(m.total_amount, currency)}
                              </span>
                              {isExp ? (
                                <ChevronUp className="w-4 h-4 text-slate-400" />
                              ) : (
                                <ChevronDown className="w-4 h-4 text-slate-400" />
                              )}
                            </div>
                          </button>
                          {isExp && (
                            <div className="px-4 pb-3 pt-1 border-t border-slate-800/80 divide-y divide-slate-800/60 bg-slate-950">
                              {(m.transactions || []).map((tx) => (
                                <div key={tx.index} className="py-2 flex items-center justify-between gap-2 text-xs">
                                  <div className="min-w-0">
                                    <span className="text-slate-300">{formatDateShort(tx.date)}</span>
                                    <span className="text-slate-500 ml-2 truncate block sm:inline">
                                      {tx.original_description}
                                    </span>
                                  </div>
                                  <span className="font-mono font-semibold text-white shrink-0">
                                    {formatMoney(tx.amount, currency)}
                                  </span>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* SECTION: How Much Did Your Bank Charge You? */}
              <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <div className="w-9 h-9 rounded-xl bg-rose-500/15 border border-rose-500/30 flex items-center justify-center text-rose-400 shrink-0">
                      <Percent className="w-4 h-4" />
                    </div>
                    <div>
                      <h2 className="text-lg sm:text-xl font-bold text-white">
                        How Much Did Your Bank Charge You?
                      </h2>
                      <p className="text-xs text-slate-400">
                        Interest, Islamic financing profit, fees, Credit Shield, FX charges &amp; VAT.
                      </p>
                    </div>
                  </div>
                  <span className="text-xl font-mono font-extrabold text-rose-300 tabular-nums">
                    {formatMoney(report.bank_charges?.total_net_charges || 0, currency)}
                  </span>
                </div>

                {(report.bank_charges?.items || []).length === 0 ? (
                  <p className="text-xs sm:text-sm text-emerald-300 bg-emerald-500/10 border border-emerald-500/20 rounded-xl p-3.5">
                    Good news — no bank fees, interest, insurance, or VAT charges were detected on this statement.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {report.bank_charges.items.map((ch) => (
                      <div
                        key={ch.index}
                        className="p-3.5 rounded-xl bg-slate-950/75 border border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-xs font-bold text-white">{ch.charge_type}</span>
                            <span className="text-[11px] text-slate-400">{formatDateShort(ch.date)}</span>
                          </div>
                          <p className="text-[11px] text-slate-400 truncate">{ch.original_description}</p>
                          {ch.associated_purchase && (
                            <p className="text-[11px] text-blue-300">
                              {ch.associated_purchase.confidence === 'confirmed'
                                ? 'Confirmed related purchase:'
                                : 'Possible related purchase:'}{' '}
                              <strong>{ch.associated_purchase.merchant}</strong> (
                              {formatMoney(ch.associated_purchase.amount, currency)} on{' '}
                              {formatDateShort(ch.associated_purchase.date)})
                            </p>
                          )}
                        </div>
                        <span
                          className={`text-sm font-mono font-bold shrink-0 whitespace-nowrap ${
                            ch.direction === 'credit' ? 'text-emerald-300' : 'text-rose-300'
                          }`}
                        >
                          {ch.direction === 'credit' ? '-' : ''}
                          {formatMoney(ch.amount, currency)}
                        </span>
                      </div>
                    ))}
                    <p className="text-[11px] text-slate-500">{report.bank_charges.disclaimer}</p>
                  </div>
                )}
              </div>

              {/* SECTION: Recurring Payments & Subscriptions (Hidden cleanly when no findings exist!) */}
              {(report.recurring_payments || []).length > 0 && (
                <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-4">
                  <div className="flex items-center gap-2.5">
                    <div className="w-9 h-9 rounded-xl bg-purple-500/15 border border-purple-500/30 flex items-center justify-center text-purple-300 shrink-0">
                      <Repeat className="w-4 h-4" />
                    </div>
                    <div>
                      <h2 className="text-lg sm:text-xl font-bold text-white">
                        Possible Subscriptions &amp; Recurring Payments
                      </h2>
                      <p className="text-xs text-slate-400">
                        Distinguishes confirmed multi-month patterns from recognised subscription merchants on a single statement.
                      </p>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {report.recurring_payments.map((sub) => (
                      <div key={sub.merchant} className="p-4 rounded-xl bg-slate-950/75 border border-slate-800 space-y-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-sm font-bold text-white">{sub.merchant}</span>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                              sub.confidence === 'High'
                                ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'
                                : 'bg-amber-500/15 border-amber-500/30 text-amber-300'
                            }`}
                          >
                            {sub.confidence} confidence
                          </span>
                        </div>
                        <div className="flex items-center justify-between text-xs text-slate-300">
                          <span>
                            {formatMoney(sub.recurring_amount, currency)} ({sub.estimated_frequency})
                          </span>
                          <span className="font-mono text-purple-300">
                            ~{formatMoney(sub.estimated_annual_cost, currency)}/yr
                          </span>
                        </div>
                        <p className="text-[11px] text-slate-500">{sub.note}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* SECTION: Interactive Savings Calculator ("How Much Could You Save?") */}
              {savingsCalc.rows.length > 0 && (
                <div className="bg-slate-900/95 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-5">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <div className="w-9 h-9 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
                        <Sliders className="w-4 h-4" />
                      </div>
                      <div>
                        <h2 className="text-lg sm:text-xl font-bold text-white">How Much Could You Save?</h2>
                        <p className="text-xs text-slate-400">
                          Explore hypothetical reductions on discretionary categories (essentials like rent &amp; utilities excluded by default).
                        </p>
                      </div>
                    </div>
                    <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-right shrink-0">
                      <span className="text-[11px] text-emerald-300 block font-semibold">
                        {savingsCalc.supportsMonthly
                          ? 'Hypothetical Monthly Reduction'
                          : 'Hypothetical Period Reduction'}
                      </span>
                      <span className="text-xl font-mono font-extrabold text-white block">
                        {formatMoney(
                          savingsCalc.supportsMonthly
                            ? savingsCalc.monthlyReduction
                            : savingsCalc.totalPeriodReduction,
                          currency
                        )}
                      </span>
                      {savingsCalc.supportsMonthly && (
                        <span className="text-[11px] text-emerald-300/80 block">
                          ~{formatMoney(savingsCalc.annualReduction, currency)} / year if sustained
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="space-y-3">
                    {savingsCalc.rows.map((row) => (
                      <div
                        key={row.category}
                        className="p-4 rounded-xl bg-slate-950/75 border border-slate-800 flex flex-col lg:flex-row lg:items-center justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <p className="text-sm font-bold text-white">{row.category}</p>
                          <p className="text-xs text-slate-400">
                            Current spending: <strong className="text-slate-200">{formatMoney(row.current_spending, currency)}</strong>
                          </p>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          {[0, 5, 10, 15, 20].map((pct) => (
                            <button
                              key={pct}
                              type="button"
                              onClick={() =>
                                setSavingsSelections((prev) => ({ ...prev, [row.category]: pct }))
                              }
                              className={`min-h-[34px] px-2.5 py-1 rounded-lg text-xs font-semibold transition ${
                                Number(row.pct) === pct
                                  ? 'bg-emerald-600 text-white'
                                  : 'bg-slate-900 border border-slate-700 text-slate-300 hover:text-white'
                              }`}
                            >
                              {pct === 0 ? 'Off' : `${pct}%`}
                            </button>
                          ))}
                          <div className="inline-flex items-center gap-1 bg-slate-900 border border-slate-700 rounded-lg px-2">
                            <input
                              type="number"
                              min="0"
                              max="100"
                              aria-label={`Custom reduction percentage for ${row.category}`}
                              value={row.pct}
                              onChange={(e) =>
                                setSavingsSelections((prev) => ({
                                  ...prev,
                                  [row.category]: Math.max(0, Math.min(100, Number(e.target.value || 0))),
                                }))
                              }
                              className="w-11 min-h-[32px] bg-transparent text-xs text-white text-center focus:outline-none"
                            />
                            <span className="text-[11px] text-slate-400">%</span>
                          </div>
                        </div>

                        <div className="text-right min-w-[120px] shrink-0">
                          <span className="text-[11px] text-slate-400 block">Potential reduction</span>
                          <span className="text-sm font-mono font-bold text-emerald-300">
                            {formatMoney(row.reduction, currency)}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>

                  <p className="text-[11px] text-slate-500">{report.savings_calculator?.assumption_note}</p>
                </div>
              )}

              {/* SECTION: Optional Customer Conversion ("Want to track your spending every month?") */}
              <div className="bg-gradient-to-br from-blue-950/60 via-slate-900 to-emerald-950/40 border border-blue-500/30 rounded-2xl p-6 sm:p-7 shadow-2xl space-y-5">
                <div className="space-y-1.5">
                  <h2 className="text-xl sm:text-2xl font-extrabold text-white">
                    Want to track your spending every month?
                  </h2>
                  <p className="text-xs sm:text-sm text-slate-300 max-w-2xl">
                    Keep your full financial picture organised automatically across all your UAE cards — free for up to 5 cards.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs text-slate-200">
                  {[
                    'Manage multiple credit cards',
                    'Compare monthly spending',
                    'Track budgets',
                    'Receive payment reminders',
                    'Discover cashback opportunities',
                    'Identify recurring bank charges',
                  ].map((b) => (
                    <div key={b} className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                      <span>{b}</span>
                    </div>
                  ))}
                </div>

                {savedNotice && (
                  <div className="p-3.5 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 text-xs sm:text-sm flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                    <span>{savedNotice}</span>
                  </div>
                )}

                {!user ? (
                  <div className="flex flex-col sm:flex-row flex-wrap gap-2.5">
                    <button
                      type="button"
                      onClick={() => {
                        trackConversionEvent('analyser_signup_clicked', { source: 'analyser_post_report' });
                        if (onGetStarted) onGetStarted();
                      }}
                      className="min-h-[46px] px-6 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold shadow-lg shadow-blue-600/25 transition inline-flex items-center justify-center gap-2"
                    >
                      <span>Create Free Account</span>
                      <ArrowRight className="w-4 h-4" />
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        await handleClearMyData();
                        setClearedNotice(false);
                      }}
                      className="min-h-[46px] px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-100 text-sm font-semibold transition inline-flex items-center justify-center gap-2"
                    >
                      <RefreshCw className="w-4 h-4" />
                      <span>Analyse Another Statement</span>
                    </button>
                    <button
                      type="button"
                      onClick={handleClearMyData}
                      className="min-h-[46px] px-4 py-2.5 rounded-xl text-rose-300 hover:bg-rose-500/10 text-sm font-semibold transition inline-flex items-center justify-center gap-1.5"
                    >
                      <Trash2 className="w-4 h-4" />
                      <span>Clear My Data</span>
                    </button>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {!showSaveToAccount && !savedNotice && (
                      <div className="flex flex-wrap gap-2.5">
                        {cards.length > 0 && report.statement_type === 'credit_card' && (
                          <button
                            type="button"
                            onClick={() => setShowSaveToAccount(true)}
                            className="min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs sm:text-sm font-bold inline-flex items-center gap-2"
                          >
                            <span>Save Statement to My Account</span>
                            <ArrowRight className="w-4 h-4" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={onBackToDashboard}
                          className="min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-900 border border-slate-700 text-slate-100 text-xs sm:text-sm font-semibold"
                        >
                          Return to Dashboard
                        </button>
                        <button
                          type="button"
                          onClick={handleClearMyData}
                          className="min-h-[44px] px-4 py-2.5 rounded-xl text-rose-300 hover:bg-rose-500/10 text-xs sm:text-sm font-semibold"
                        >
                          Clear My Data
                        </button>
                      </div>
                    )}

                    {showSaveToAccount && (
                      <div className="p-4 rounded-xl bg-slate-950/90 border border-slate-700 space-y-3">
                        <p className="text-xs font-semibold text-white">
                          Would you like to save these {report.transaction_count} transactions into one of your cards?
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
                          <span>I confirm I want to save this analysed statement to my CardWise account.</span>
                        </label>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            disabled={!saveConsent || !targetCardId || isSavingToAccount}
                            onClick={handleSaveToAccount}
                            className="min-h-[40px] px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-bold"
                          >
                            {isSavingToAccount ? 'Saving...' : 'Confirm & Save'}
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
            </div>
          )}
        </div>
      </section>

      {/* PUBLIC SEO SECTIONS */}
      <section id="how-it-works" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-5xl mx-auto grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-2.5">
            <h2 className="text-lg font-bold text-white">How to Analyse a Bank Statement</h2>
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              Download your monthly digital PDF, Excel (.xlsx), or CSV statement from your UAE bank,
              upload it above, and enter the bank-provided PDF password if encrypted. Within seconds
              you get a clear breakdown of spending categories, top merchants, bank charges, and
              downloadable PDF &amp; Excel reports.
            </p>
          </div>
          <div className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-2.5">
            <h2 className="text-lg font-bold text-white">How to Categorise Bank Expenses</h2>
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              CardWise automatically recognises major UAE merchants including Talabat, Deliveroo,
              Carrefour, Lulu, Noon, Amazon, ADNOC, ENOC, DEWA, Etisalat, Du, Salik, and RTA — while
              keeping credit card repayments and internal transfers strictly separate from spending.
            </p>
          </div>
          <div className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-2.5">
            <h2 className="text-lg font-bold text-white">How to Track Credit Card Spending</h2>
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              Credit card statements mix everyday retail purchases, EMI instalments, foreign currency
              fees, refunds, and repayments. CardWise separates each bucket accurately so refunds are
              never double-subtracted and EMI plans are never double-counted alongside original
              purchases.
            </p>
          </div>
          <div className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-2.5">
            <h2 className="text-lg font-bold text-white">How to Identify Hidden Bank Charges</h2>
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              Our Bank Charges Detector isolates conventional interest, Islamic Murabaha financing
              profit, Credit Shield / Takaful insurance, annual fees, foreign transaction markups,
              and 5% VAT — linking fees back to related purchases where reliably matched.
            </p>
          </div>
        </div>
      </section>

      {/* Supported Banks & Privacy Summary */}
      <section id="supported-banks" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-5xl mx-auto space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
            <div>
              <h2 className="text-2xl font-extrabold text-white">Supported UAE Banks &amp; Formats</h2>
              <p className="text-xs sm:text-sm text-slate-400 mt-1">
                Works with Emirates NBD, ADCB, FAB, Mashreq, HSBC UAE, DIB, Emirates Islamic,
                RAKBANK, CBD, Ajman Bank, Standard Chartered UAE, Wio Bank, and ADIB.
              </p>
            </div>
            <a
              href="/bank-statement-to-excel"
              onClick={(e) => {
                e.preventDefault();
                if (onOpenTool) onOpenTool('/bank-statement-to-excel');
              }}
              className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-400 hover:text-emerald-300 whitespace-nowrap"
            >
              <span>Need Excel only? Open PDF-to-Excel Converter</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </a>
          </div>

          <div id="privacy" className="p-6 rounded-2xl bg-slate-900/70 border border-slate-800 flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="space-y-1.5">
              <h3 className="text-base font-bold text-white flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-emerald-400" /> Statement Privacy &amp; Temporary Processing
              </h3>
              <p className="text-xs sm:text-sm text-slate-300 leading-relaxed max-w-3xl">
                {privacyDisclosure}
              </p>
            </div>
            <div className="flex flex-col gap-1.5 text-xs text-slate-400 shrink-0">
              <span className="inline-flex items-center gap-1.5">
                <Check className="w-3.5 h-3.5 text-emerald-400" /> Zero permanent storage
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Check className="w-3.5 h-3.5 text-emerald-400" /> Zero third-party AI calls
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Check className="w-3.5 h-3.5 text-emerald-400" /> Instant Clear My Data
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* FAQ Accordion */}
      <section id="faq" className="py-12 px-4 sm:px-6 border-t border-slate-800/70">
        <div className="max-w-3xl mx-auto space-y-5">
          <div className="text-center">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white">Frequently Asked Questions</h2>
          </div>
          <div className="space-y-2.5">
            {ANALYSER_FAQS.map((item, idx) => {
              const isOpen = openFaqIdx === idx;
              return (
                <div key={item.q} className="rounded-2xl bg-slate-900/70 border border-slate-800 overflow-hidden">
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() => setOpenFaqIdx(isOpen ? -1 : idx)}
                    className="w-full min-h-[52px] px-5 py-3.5 text-left flex items-center justify-between gap-3 text-sm font-semibold text-white hover:bg-slate-800/40 transition"
                  >
                    <span>{item.q}</span>
                    <ChevronDown className={`w-4 h-4 text-slate-400 shrink-0 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
                  </button>
                  {isOpen && (
                    <div className="px-5 pb-4 pt-3 border-t border-slate-800/70 text-xs sm:text-sm text-slate-300 leading-relaxed">
                      {item.a}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Supported Banks Quick Modal */}
      {showBanksModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-lg bg-slate-900 border border-slate-700 rounded-2xl p-5 space-y-4 max-h-[82vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-white">Supported UAE Banks</h3>
              <button type="button" onClick={() => setShowBanksModal(false)} className="text-slate-400 hover:text-white p-1">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-2 text-xs">
              {banksMatrix.map((b) => (
                <div key={b.id} className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
                  <div>
                    <p className="font-bold text-white">{b.name}</p>
                    <p className="text-[11px] text-slate-400">{b.notes}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Privacy-Safe Shareable Spending Summary Modal */}
      <ShareSpendingSummaryModal
        isOpen={shareModalOpen}
        onClose={() => setShareModalOpen(false)}
        report={report}
      />
    </FreeToolsLayout>
  );
}
