import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  DollarSign,
  CalendarClock,
  Landmark,
  ChevronDown,
  ChevronUp,
  CheckCircle2,
  AlertTriangle,
  Info,
  RotateCcw,
  Calculator,
  Flag,
  Award,
  ShieldAlert,
  SlidersHorizontal,
  ArrowUpDown,
} from 'lucide-react';
import { api } from '../services/api';
import GlobalDateFilterBar from '../components/GlobalDateFilterBar';
import { PAYMENT_STATUS_STYLE } from '../components/AllPaymentsModal';
import { formatAed } from '../utils/dateRange';

function formatReadableDate(iso) {
  if (!iso) return 'Not available';
  const parts = String(iso).slice(0, 10).split('-').map(Number);
  if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) return String(iso);
  return new Date(parts[0], parts[1] - 1, parts[2]).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

const REVERSAL_STATUS_OPTIONS = [
  { id: 'original_charge', label: 'Original charge' },
  { id: 'reversal_requested', label: 'Reversal requested' },
  { id: 'awaiting_credit', label: 'Awaiting credit' },
  { id: 'partially_reversed', label: 'Partially reversed' },
  { id: 'fully_reversed', label: 'Fully reversed' },
  { id: 'rejected', label: 'Rejected' },
];

const PRODUCT_STRUCTURE_OPTIONS = [
  { id: 'conventional_revolving', label: 'Conventional Revolving' },
  { id: 'islamic_murabaha', label: 'Islamic Financing (Murabaha)' },
  { id: 'fixed_instalment', label: 'Fixed Instalment Plan' },
];

export default function FinanceCharges({
  cards = [],
  selectedCardId,
  hideAmounts = false,
  onEditCard,
  setActiveTab,
  onCardsUpdated,
  initialNav = null, // { subTab, dateRange: {preset,startDate,endDate}, scrollToLedger }
  onNavConsumed = null,
}) {
  const [subTab, setSubTab] = useState(initialNav?.subTab || 'balances'); // 'balances' | 'charges' | 'planner'
  const [dateRange, setDateRange] = useState(
    initialNav?.dateRange
      ? {
          preset: initialNav.dateRange.preset || 'all_time',
          startDate: initialNav.dateRange.startDate || '',
          endDate: initialNav.dateRange.endDate || '',
        }
      : { preset: 'all_time', startDate: '', endDate: '' }
  );
  const [data, setData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');
  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);
  const prevCardIdRef = useRef(selectedCardId);
  const ledgerRef = useRef(null);
  const pendingScrollToLedgerRef = useRef(Boolean(initialNav?.scrollToLedger));

  // Tab 1 state
  const [sortBy, setSortBy] = useState('urgent'); // 'urgent' | 'balance' | 'due_date' | 'utilization' | 'charges'
  const [expandedCardId, setExpandedCardId] = useState(null);
  const [showZeroCards, setShowZeroCards] = useState(false);
  const [showBalanceExplain, setShowBalanceExplain] = useState(false);
  const [busyPaymentKey, setBusyPaymentKey] = useState(null);

  // Tab 2 state
  const [filterChargeCardId, setFilterChargeCardId] = useState(null);
  const [filterChargeGroup, setFilterChargeGroup] = useState('all');
  const [expandedChargeId, setExpandedChargeId] = useState(null);
  const [reversalDrafts, setReversalDrafts] = useState({});
  const [savingReversalId, setSavingReversalId] = useState(null);
  const [reportDraftId, setReportDraftId] = useState(null);
  const [reportExpected, setReportExpected] = useState('Not a bank charge (regular purchase)');
  const [reportNotes, setReportNotes] = useState('');
  const [reportFeedback, setReportFeedback] = useState('');

  // Tab 3 state (Debt Planner)
  const [termsDrafts, setTermsDrafts] = useState({});
  const [savingTermsCardId, setSavingTermsCardId] = useState(null);
  const [monthlyBudget, setMonthlyBudget] = useState(5000);
  const [assumeNoNew, setAssumeNoNew] = useState(true);
  const [useCustomAlloc, setUseCustomAlloc] = useState(false);
  const [customAllocDrafts, setCustomAllocDrafts] = useState({});
  const [simResult, setSimResult] = useState(null);
  const [isSimulating, setIsSimulating] = useState(false);
  const [plannerNotice, setPlannerNotice] = useState('');

  // Apply dashboard deep-link navigation (e.g. Inspect Charges) once, then mark consumed
  useEffect(() => {
    if (!initialNav) return;
    if (initialNav.subTab) setSubTab(initialNav.subTab);
    if (initialNav.dateRange) {
      setDateRange({
        preset: initialNav.dateRange.preset || 'all_time',
        startDate: initialNav.dateRange.startDate || '',
        endDate: initialNav.dateRange.endDate || '',
      });
    }
    pendingScrollToLedgerRef.current = Boolean(initialNav.scrollToLedger);
    if (onNavConsumed) onNavConsumed();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialNav]);

  // Drop the previous card's data immediately when the selected card changes
  useEffect(() => {
    if (prevCardIdRef.current !== selectedCardId) {
      prevCardIdRef.current = selectedCardId;
      setData(null);
    }
  }, [selectedCardId]);

  const loadOverview = useCallback(async () => {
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
      const params = { preset: dateRange.preset || 'all_time' };
      if (selectedCardId) params.card_id = selectedCardId;
      if (dateRange.preset === 'custom') {
        if (dateRange.startDate) params.start_date = dateRange.startDate;
        if (dateRange.endDate) params.end_date = dateRange.endDate;
      }
      const res = await api.getBalancesAndCharges(params, controller.signal);
      if (seq !== requestSeqRef.current) return; // Discard outdated response
      setData(res);

      // Seed terms drafts from server without wiping user edits on cards already touched
      const plannerCards = res?.debt_planner?.cards || [];
      setTermsDrafts((prev) => {
        const next = { ...prev };
        plannerCards.forEach((c) => {
          if (!next[c.card_id]) {
            const t = c.financing_terms || {};
            next[c.card_id] = {
              product_structure: t.product_structure || 'conventional_revolving',
              monthly_rate_pct: t.monthly_rate_pct !== null && t.monthly_rate_pct !== undefined ? String(t.monthly_rate_pct) : '',
              min_payment_pct: String(t.min_payment_pct ?? 5.0),
              min_payment_floor_aed: String(t.min_payment_floor_aed ?? 100.0),
              promo_rate_pct: t.promo_rate_pct !== null && t.promo_rate_pct !== undefined ? String(t.promo_rate_pct) : '',
              promo_until_date: t.promo_until_date || '',
              early_settlement_fee_pct:
                t.early_settlement_fee_pct !== null && t.early_settlement_fee_pct !== undefined
                  ? String(t.early_settlement_fee_pct)
                  : '',
              early_settlement_allowed: t.early_settlement_allowed !== false,
              fixed_monthly_emi_aed:
                t.fixed_monthly_emi_aed !== null && t.fixed_monthly_emi_aed !== undefined
                  ? String(t.fixed_monthly_emi_aed)
                  : c.monthly_emi_commitment_aed
                  ? String(c.monthly_emi_commitment_aed)
                  : '',
            };
          }
        });
        return next;
      });
    } catch (err) {
      if (err?.name === 'AbortError' || seq !== requestSeqRef.current) return;
      setError(err.message || 'Could not load Balances & Bank Charges.');
    } finally {
      if (seq === requestSeqRef.current) {
        setIsLoading(false);
      }
    }
  }, [selectedCardId, dateRange.preset, dateRange.startDate, dateRange.endDate]);

  useEffect(() => {
    loadOverview();
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {
          // ignore
        }
      }
    };
  }, [loadOverview]);

  // After a dashboard deep-link, bring the individual charges list into view once loaded
  useEffect(() => {
    if (
      subTab === 'charges' &&
      data &&
      !isLoading &&
      pendingScrollToLedgerRef.current &&
      ledgerRef.current
    ) {
      pendingScrollToLedgerRef.current = false;
      try {
        ledgerRef.current.scrollIntoView({ behavior: 'smooth', block: 'start' });
      } catch {
        // ignore
      }
    }
  }, [subTab, data, isLoading]);

  // --- Tab 1 handlers ---
  const handleConfirmPayment = async (card, status, amount = null) => {
    if (!card.statement_due_date) return;
    const key = `${card.card_id}:${status}`;
    setBusyPaymentKey(key);
    try {
      await api.confirmCardPayment(card.card_id, {
        statement_due_date: card.statement_due_date,
        status,
        confirmed_amount_aed: amount,
      });
      await loadOverview();
      if (onCardsUpdated) onCardsUpdated();
    } catch (err) {
      setError(err.message || 'Failed to update payment confirmation.');
    } finally {
      setBusyPaymentKey(null);
    }
  };

  const handleUndoPayment = async (card) => {
    if (!card.statement_due_date) return;
    const key = `${card.card_id}:undo`;
    setBusyPaymentKey(key);
    try {
      await api.undoCardPaymentConfirmation(card.card_id, card.statement_due_date);
      await loadOverview();
      if (onCardsUpdated) onCardsUpdated();
    } catch (err) {
      setError(err.message || 'Failed to undo manual confirmation.');
    } finally {
      setBusyPaymentKey(null);
    }
  };

  // --- Tab 2 handlers ---
  const initReversalDraft = (row) => {
    if (reversalDrafts[row.id]) return;
    const rt = row.reversal_tracker || {};
    setReversalDrafts((prev) => ({
      ...prev,
      [row.id]: {
        status: rt.status || 'original_charge',
        request_date: rt.request_date || '',
        reversed_amount_aed:
          rt.reversed_amount_aed !== null && rt.reversed_amount_aed !== undefined
            ? String(rt.reversed_amount_aed)
            : '',
        customer_notes: rt.customer_notes || '',
      },
    }));
  };

  const handleSaveReversal = async (txId) => {
    const draft = reversalDrafts[txId];
    if (!draft) return;
    setSavingReversalId(txId);
    try {
      await api.updateFeeReversal(txId, {
        status: draft.status,
        request_date: draft.request_date || null,
        reversed_amount_aed: draft.reversed_amount_aed === '' ? null : Number(draft.reversed_amount_aed),
        customer_notes: draft.customer_notes || null,
      });
      await loadOverview();
    } catch (err) {
      setError(err.message || 'Could not save reversal tracking.');
    } finally {
      setSavingReversalId(null);
    }
  };

  const handleSubmitReport = async (txId) => {
    try {
      await api.reportChargeClassification(txId, {
        expected_classification: reportExpected,
        notes: reportNotes,
      });
      setReportFeedback('Classification report submitted — original statement description preserved.');
      setReportDraftId(null);
      setReportNotes('');
    } catch (err) {
      setError(err.message || 'Could not submit classification report.');
    }
  };

  // --- Tab 3 handlers (Debt Planner) ---
  const handleSaveTerms = async (cardId) => {
    const d = termsDrafts[cardId];
    if (!d) return;
    setSavingTermsCardId(cardId);
    setPlannerNotice('');
    try {
      await api.saveCardFinancingTerms(cardId, {
        product_structure: d.product_structure,
        monthly_rate_pct: d.monthly_rate_pct === '' ? null : Number(d.monthly_rate_pct),
        min_payment_pct: Number(d.min_payment_pct || 5),
        min_payment_floor_aed: Number(d.min_payment_floor_aed || 100),
        promo_rate_pct: d.promo_rate_pct === '' ? null : Number(d.promo_rate_pct),
        promo_until_date: d.promo_until_date || null,
        early_settlement_fee_pct: d.early_settlement_fee_pct === '' ? null : Number(d.early_settlement_fee_pct),
        early_settlement_allowed: Boolean(d.early_settlement_allowed),
        fixed_monthly_emi_aed: d.fixed_monthly_emi_aed === '' ? null : Number(d.fixed_monthly_emi_aed),
      });
      setPlannerNotice('Card financing terms saved.');
      await loadOverview();
    } catch (err) {
      setError(err.message || 'Could not save card financing terms.');
    } finally {
      setSavingTermsCardId(null);
    }
  };

  const handleRunSimulation = async () => {
    setIsSimulating(true);
    setError('');
    setPlannerNotice('');
    try {
      const plannerCards = data?.debt_planner?.cards || [];
      const overrides = plannerCards.map((c) => {
        const d = termsDrafts[c.card_id] || {};
        return {
          card_id: c.card_id,
          product_structure: d.product_structure || 'conventional_revolving',
          monthly_rate_pct: d.monthly_rate_pct === '' || d.monthly_rate_pct === undefined ? null : Number(d.monthly_rate_pct),
          min_payment_pct: Number(d.min_payment_pct || 5),
          min_payment_floor_aed: Number(d.min_payment_floor_aed || 100),
          promo_rate_pct: d.promo_rate_pct === '' || d.promo_rate_pct === undefined ? null : Number(d.promo_rate_pct),
          promo_until_date: d.promo_until_date || null,
          early_settlement_fee_pct:
            d.early_settlement_fee_pct === '' || d.early_settlement_fee_pct === undefined
              ? null
              : Number(d.early_settlement_fee_pct),
          early_settlement_allowed: d.early_settlement_allowed !== false,
          fixed_monthly_emi_aed:
            d.fixed_monthly_emi_aed === '' || d.fixed_monthly_emi_aed === undefined
              ? null
              : Number(d.fixed_monthly_emi_aed),
        };
      });

      const customAlloc = useCustomAlloc
        ? Object.fromEntries(
            Object.entries(customAllocDrafts)
              .filter(([, v]) => v !== '' && Number(v) > 0)
              .map(([k, v]) => [Number(k), Number(v)])
          )
        : null;

      const res = await api.simulateDebtPlan(
        {
          monthly_budget_aed: Number(monthlyBudget || 0),
          card_overrides: overrides,
          custom_allocations: customAlloc,
          assume_no_new_purchases: assumeNoNew,
        },
        selectedCardId || null
      );
      setSimResult(res);
    } catch (err) {
      setError(err.message || 'Could not calculate repayment strategies.');
    } finally {
      setIsSimulating(false);
    }
  };

  const balSec = data?.balances_and_payments || {};
  const balSum = balSec.summary || {};
  const payStatusSum = balSec.payment_status_summary || {};
  const rawActiveCards = balSec.active_cards || [];
  const zeroCards = balSec.zero_balance_cards || [];

  // Sort active cards for Tab 1
  const sortedActiveCards = [...rawActiveCards].sort((a, b) => {
    if (sortBy === 'balance') return b.outstanding_balance_aed - a.outstanding_balance_aed;
    if (sortBy === 'due_date') return (a.days_until_due ?? 999) - (b.days_until_due ?? 999);
    if (sortBy === 'utilization') return b.utilization_pct - a.utilization_pct;
    if (sortBy === 'charges') return b.period_bank_charges_aed - a.period_bank_charges_aed;
    return 0; // server already sorted urgent first
  });

  const chgSec = data?.interest_and_fees || {};
  const chgPeriod = chgSec.period || {};
  const breakdownGroups = chgSec.breakdown_groups || [];
  const cardRanking = chgSec.card_ranking || [];
  const avoidableOpps = chgSec.avoidable_opportunities || [];
  const fullLedger = chgSec.ledger || [];
  const ambiguousEntries = chgSec.ambiguous_entries || [];
  const benefitVsCost = chgSec.card_benefit_vs_cost || [];

  const filteredLedger = fullLedger.filter((row) => {
    if (filterChargeCardId && Number(row.card_id) !== Number(filterChargeCardId)) return false;
    if (filterChargeGroup !== 'all' && row.charge_group !== filterChargeGroup) return false;
    return true;
  });

  const maxGroupAmt = Math.max(...breakdownGroups.map((g) => Number(g.amount_aed || 0)), 1);
  const utilPct = Number(balSum.utilization_pct || 0);
  const utilColor = utilPct >= 75 ? 'bg-rose-500' : utilPct >= 35 ? 'bg-amber-500' : 'bg-emerald-500';
  const utilText = utilPct >= 75 ? 'text-rose-400' : utilPct >= 35 ? 'text-amber-400' : 'text-emerald-400';

  const plannerCards = data?.debt_planner?.cards || [];
  const totalDebtBal = Number(data?.debt_planner?.total_balance_aed || 0);
  const sliderMax = Math.max(10000, Math.ceil(totalDebtBal / 2 / 500) * 500);

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Compact 3-Tab Switcher (No repeated page title — Navbar displays 'Balances & Bank Charges') */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Balances and Bank Charges sections"
          className="inline-flex flex-wrap gap-1.5 p-1.5 rounded-2xl bg-slate-900 border border-slate-800"
        >
          {[
            { id: 'balances', label: 'Balances & Payments' },
            { id: 'charges', label: 'Interest & Fees' },
            { id: 'planner', label: 'Debt Planner' },
          ].map((tab) => (
            <button
              key={tab.id}
              role="tab"
              aria-selected={subTab === tab.id}
              type="button"
              onClick={() => setSubTab(tab.id)}
              className={`min-h-[42px] px-4 py-2 rounded-xl text-[14px] sm:text-[15px] font-semibold transition ${
                subTab === tab.id
                  ? 'bg-blue-600 text-white shadow-lg shadow-blue-600/25'
                  : 'text-slate-300 hover:text-white hover:bg-slate-800/70'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <span className="text-[13px] text-slate-400">
          As of {formatReadableDate(data?.as_of_date)}
        </span>
      </div>

      {error && (
        <div
          role="alert"
          className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-[14px] flex flex-wrap items-center justify-between gap-3"
        >
          <span className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{error}</span>
          </span>
          <button
            type="button"
            onClick={() => loadOverview()}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-100 text-[13px] font-semibold transition"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {reportFeedback && (
        <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-200 text-[14px] flex items-center justify-between gap-2">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
            {reportFeedback}
          </span>
          <button
            type="button"
            onClick={() => setReportFeedback('')}
            className="text-[12px] text-emerald-300 underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 1: BALANCES & PAYMENTS                                            */}
      {/* ===================================================================== */}
      {subTab === 'balances' && (
        <div className="space-y-6">
          {/* 3 Main Summary Cards (Skeleton while loading initial data — never flash AED 0.00) */}
          {isLoading && !data ? (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4" aria-busy="true" aria-label="Loading balances">
              {[0, 1, 2].map((idx) => (
                <div
                  key={idx}
                  className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-3 animate-pulse"
                >
                  <div className="flex items-center justify-between">
                    <div className="h-4 w-36 rounded bg-slate-800" />
                    <div className="h-8 w-8 rounded-xl bg-slate-800" />
                  </div>
                  <div className="h-8 w-44 rounded bg-slate-800" />
                  <div className="h-3.5 w-48 rounded bg-slate-800/80" />
                </div>
              ))}
            </div>
          ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[14px] font-semibold text-slate-400">Latest Outstanding Balance</span>
                <div className="p-2 rounded-xl bg-blue-500/10 text-blue-400">
                  <DollarSign className="w-4 h-4" />
                </div>
              </div>
              <div className="text-[28px] sm:text-[30px] font-bold text-white tabular-nums tracking-tight leading-none">
                {formatAed(balSum.latest_outstanding_balance_aed, hideAmounts)}
              </div>
              <p className="text-[13px] text-slate-400">
                {balSum.balance_as_of_date
                  ? `Last statement update: ${formatReadableDate(balSum.balance_as_of_date)}`
                  : 'Imported statement balances (not live)'}
              </p>
            </div>

            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[14px] font-semibold text-slate-400">Remaining Statement Payment Due</span>
                <div className="p-2 rounded-xl bg-amber-500/10 text-amber-400">
                  <CalendarClock className="w-4 h-4" />
                </div>
              </div>
              <div className="text-[28px] sm:text-[30px] font-bold text-amber-300 tabular-nums tracking-tight leading-none">
                {formatAed(balSum.remaining_statement_due_aed, hideAmounts)}
              </div>
              <p className="text-[13px] text-slate-400">
                Original statements due:{' '}
                <span className="font-mono text-slate-200">
                  {formatAed(balSum.original_statement_due_aed, hideAmounts)}
                </span>
              </p>
            </div>

            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[14px] font-semibold text-slate-400">Available Credit</span>
                <div className="p-2 rounded-xl bg-emerald-500/10 text-emerald-400">
                  <Landmark className="w-4 h-4" />
                </div>
              </div>
              <div className="text-[28px] sm:text-[30px] font-bold text-emerald-400 tabular-nums tracking-tight leading-none">
                {formatAed(balSum.available_credit_aed, hideAmounts)}
              </div>
              <p className="text-[13px] text-slate-400">
                Unique credit limit:{' '}
                <span className="font-mono text-slate-200">
                  {formatAed(balSum.total_unique_credit_limit_aed, hideAmounts, { decimals: 0 })}
                </span>
              </p>
            </div>
          </div>
          )}

          {/* Separate Credit Utilisation Progress Bar + Expandable Explanation */}
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-[18px] sm:text-[19px] font-bold text-white">Credit Utilisation</h2>
                {balSum.has_shared_limits && (
                  <span className="px-2.5 py-0.5 rounded-full text-[12px] font-semibold bg-blue-500/15 text-blue-300 border border-blue-500/30">
                    Shared limits deduplicated
                  </span>
                )}
              </div>
              <span className={`text-[20px] font-bold tabular-nums ${utilText}`}>
                {hideAmounts ? '••%' : `${utilPct}%`}
              </span>
            </div>

            <div className="w-full h-3 rounded-full bg-slate-950 overflow-hidden">
              <div
                className={`h-full rounded-full transition-all ${utilColor}`}
                style={{ width: `${Math.min(100, Math.max(0, utilPct))}%` }}
              />
            </div>

            <p className="text-[13px] text-slate-400">
              {balSum.balance_source_note || 'Based on last imported statements (not a live bank balance)'}.
            </p>

            {/* Expandable explanation: Why is my outstanding balance different from my payment due? */}
            <div className="pt-2 border-t border-slate-800">
              <button
                type="button"
                onClick={() => setShowBalanceExplain((v) => !v)}
                className="inline-flex items-center gap-1.5 text-[14px] font-semibold text-blue-400 hover:text-blue-300 transition"
              >
                <Info className="w-4 h-4 shrink-0" />
                <span>Why is my outstanding balance different from my payment due?</span>
                {showBalanceExplain ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>
              {showBalanceExplain && (
                <div className="mt-3 p-4 rounded-xl bg-slate-950/70 border border-slate-800 text-[14px] text-slate-300 space-y-2 leading-relaxed">
                  <p>
                    <strong className="text-white">Latest Outstanding Balance</strong> includes your full balance owed on each card, which on UAE bank statements often includes <strong className="text-white">future unbilled EMI / instalment principal</strong>.
                  </p>
                  <p>
                    <strong className="text-white">Remaining Statement Payment Due</strong> is the amount required from your latest statement cycle (after deducting confirmed repayments) to avoid revolving interest or late charges.
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* Payment Status Summary + Sort Controls */}
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-[18px] sm:text-[19px] font-bold text-white">Your Cards &amp; Payment Status</h2>
                <p className="text-[13px] text-slate-400 mt-0.5">
                  Payment statuses tracked independently from historical date filters (as of {formatReadableDate(payStatusSum.as_of_date)}).
                </p>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <ArrowUpDown className="w-4 h-4 text-slate-400 shrink-0" />
                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value)}
                  aria-label="Sort cards"
                  className="bg-slate-950 border border-slate-700 rounded-xl px-3 py-2 text-[14px] text-white focus:outline-none focus:border-blue-500 min-h-[40px]"
                >
                  <option value="urgent">Sort: Urgent Payments First</option>
                  <option value="balance">Sort: Highest Balance</option>
                  <option value="due_date">Sort: Nearest Due Date</option>
                  <option value="utilization">Sort: Highest Utilisation</option>
                  <option value="charges">Sort: Highest Bank Charges</option>
                </select>
              </div>
            </div>

            {/* Financing charge notice whenever any card has minimum covered or partial payment */}
            {sortedActiveCards.some(
              (c) =>
                (c.payment_status === 'minimum_paid' || c.payment_status === 'partially_paid') &&
                Number(c.remaining_statement_due_aed || 0) > 0.01
            ) && (
              <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 px-4 py-3 flex items-start gap-2.5 text-[13px] text-amber-100">
                <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <span>
                  One or more cards have only the minimum or a partial payment covered while carrying a remaining statement balance. Paying only the minimum may result in additional financing charges.
                </span>
              </div>
            )}

            {/* Compact Expandable Card List (Mobile-friendly, zero wide table) */}
            {isLoading && !data ? (
              <div className="space-y-3" aria-busy="true" aria-label="Loading card payment statuses">
                {[0, 1, 2].map((idx) => (
                  <div
                    key={idx}
                    className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 animate-pulse space-y-2.5"
                  >
                    <div className="h-5 w-64 rounded bg-slate-800" />
                    <div className="h-3.5 w-44 rounded bg-slate-800/80" />
                  </div>
                ))}
              </div>
            ) : sortedActiveCards.length === 0 ? (
              <div className="py-10 text-center text-[15px] text-slate-400">
                No cards currently carry an active balance or payment due.
              </div>
            ) : (
              <div className="space-y-3">
                {sortedActiveCards.map((card) => {
                  const isExp = expandedCardId === card.card_id;
                  const stStyle = PAYMENT_STATUS_STYLE[card.payment_status] || PAYMENT_STATUS_STYLE.upcoming;
                  const fullCardObj = cards.find((c) => Number(c.id) === Number(card.card_id));
                  return (
                    <div
                      key={card.card_id}
                      className="rounded-xl bg-slate-950/60 border border-slate-800 overflow-hidden"
                    >
                      <button
                        type="button"
                        onClick={() => setExpandedCardId(isExp ? null : card.card_id)}
                        className="w-full p-4 text-left hover:bg-slate-800/40 transition"
                      >
                        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                          {/* Card Name & Status */}
                          <div className="min-w-0 space-y-1.5">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-[16px] font-bold text-white">
                                {card.bank} — {card.card_name}{' '}
                                <span className="font-mono text-slate-400 text-[14px]">(*{card.last4})</span>
                              </span>
                              <span
                                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[12px] font-semibold border ${stStyle.badge}`}
                              >
                                <span className={`w-1.5 h-1.5 rounded-full ${stStyle.dot}`} />
                                {card.payment_status_label}
                              </span>
                            </div>
                            <div className="text-[13px] text-slate-400 flex flex-wrap items-center gap-x-3 gap-y-0.5">
                              <span>Due {formatReadableDate(card.statement_due_date)}</span>
                              {card.shared_limit_group && (
                                <span className="text-blue-300">Shared limit: {card.shared_limit_group}</span>
                              )}
                              {card.has_ambiguous_payments && (
                                <span className="text-amber-300">Payment allocation needs review</span>
                              )}
                            </div>
                          </div>

                          {/* Default visible financial figures */}
                          <div className="flex flex-wrap items-center gap-5 shrink-0">
                            <div>
                              <div className="text-[12px] text-slate-400">Outstanding Balance</div>
                              <div className="text-[16px] font-mono font-bold text-white">
                                {formatAed(card.outstanding_balance_aed, hideAmounts)}
                              </div>
                            </div>
                            <div>
                              <div className="text-[12px] text-slate-400">Remaining Due</div>
                              <div className="text-[16px] font-mono font-bold text-amber-300">
                                {formatAed(card.remaining_statement_due_aed, hideAmounts)}
                              </div>
                            </div>
                            <div className="text-slate-400">
                              {isExp ? <ChevronUp className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
                            </div>
                          </div>
                        </div>
                      </button>

                      {/* Expanded Details */}
                      {isExp && (
                        <div className="px-4 pb-4 pt-3 border-t border-slate-800 space-y-4 bg-slate-900/40">
                          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 text-[13px]">
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Credit Limit</span>
                              <span className="font-mono font-semibold text-white">
                                {formatAed(card.credit_limit_aed, hideAmounts, { decimals: 0 })}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Card Utilisation</span>
                              <span className="font-mono font-semibold text-white">
                                {hideAmounts ? '••%' : `${card.utilization_pct}%`}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Available Credit</span>
                              <span className="font-mono font-semibold text-emerald-400">
                                {formatAed(card.available_credit_aed, hideAmounts)}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Original Statement Due</span>
                              <span className="font-mono font-semibold text-slate-200">
                                {formatAed(card.original_statement_due_aed, hideAmounts)}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Payments Confirmed</span>
                              <span className="font-mono font-semibold text-emerald-400">
                                {formatAed(card.confirmed_payments_aed, hideAmounts)}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Remaining Minimum Due</span>
                              <span className="font-mono font-semibold text-amber-300">
                                {formatAed(card.remaining_min_due_aed, hideAmounts)}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Future Instalments</span>
                              <span className="font-mono font-semibold text-purple-300">
                                {card.future_instalments_aed !== null && card.future_instalments_aed !== undefined
                                  ? formatAed(card.future_instalments_aed, hideAmounts)
                                  : 'Not reported'}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Unbilled Transactions</span>
                              <span className="font-mono font-semibold text-slate-200">
                                {card.unbilled_transactions_aed !== null && card.unbilled_transactions_aed !== undefined
                                  ? formatAed(card.unbilled_transactions_aed, hideAmounts)
                                  : 'Not available'}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Last Statement Date</span>
                              <span className="font-semibold text-slate-200">
                                {formatReadableDate(card.last_statement_date || card.last_import_at)}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Recorded Bank Charges</span>
                              <span className="font-mono font-semibold text-rose-300">
                                {formatAed(card.period_bank_charges_aed, hideAmounts)} ({card.period_bank_charges_count})
                              </span>
                            </div>
                          </div>

                          {/* Clearly defined correction & confirmation actions */}
                          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
                            <span className="text-[13px] text-slate-400">
                              Payment confidence:{' '}
                              <strong className="text-slate-200 capitalize">{card.payment_confidence}</strong>
                            </span>

                            <div className="flex flex-wrap items-center gap-2">
                              {card.payment_status !== 'fully_paid' && card.payment_status !== 'no_balance_due' && (
                                <>
                                  <button
                                    type="button"
                                    disabled={Boolean(busyPaymentKey)}
                                    onClick={() => handleConfirmPayment(card, 'fully_paid', card.original_statement_due_aed)}
                                    className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/35 text-emerald-300 text-[13px] font-semibold transition"
                                  >
                                    Confirm Full Payment
                                  </button>
                                  {card.min_due_aed > 0 && card.payment_status !== 'minimum_paid' && (
                                    <button
                                      type="button"
                                      disabled={Boolean(busyPaymentKey)}
                                      onClick={() => handleConfirmPayment(card, 'minimum_paid', card.min_due_aed)}
                                      className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-blue-500/15 hover:bg-blue-500/25 border border-blue-500/35 text-blue-300 text-[13px] font-semibold transition"
                                    >
                                      Confirm Minimum Paid
                                    </button>
                                  )}
                                </>
                              )}
                              {card.manual_confirmation && (
                                <button
                                  type="button"
                                  disabled={Boolean(busyPaymentKey)}
                                  onClick={() => handleUndoPayment(card)}
                                  className="inline-flex items-center gap-1 min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold transition"
                                >
                                  <RotateCcw className="w-3.5 h-3.5" />
                                  <span>Undo Confirmation</span>
                                </button>
                              )}
                              {onEditCard && fullCardObj && (
                                <button
                                  type="button"
                                  onClick={() => onEditCard(fullCardObj)}
                                  className="min-h-[38px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold transition"
                                >
                                  Update Card Details
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            {/* Collapsible Zero-Balance Cards Group */}
            {zeroCards.length > 0 && (
              <div className="pt-2 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => setShowZeroCards((v) => !v)}
                  className="inline-flex items-center gap-2 text-[14px] font-semibold text-slate-300 hover:text-white transition"
                >
                  <span>
                    Zero-Balance Cards ({zeroCards.length})
                  </span>
                  {showZeroCards ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                </button>
                {showZeroCards && (
                  <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {zeroCards.map((c) => (
                      <div
                        key={c.card_id}
                        className="rounded-xl bg-slate-950/50 border border-slate-800 p-3.5 flex items-center justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <div className="text-[15px] font-semibold text-white truncate">
                            {c.bank} — {c.card_name} <span className="font-mono text-slate-400">(*{c.last4})</span>
                          </div>
                          <div className="text-[13px] text-slate-400">
                            Limit {formatAed(c.credit_limit_aed, hideAmounts, { decimals: 0 })} · {c.payment_status_label}
                          </div>
                        </div>
                        <span className="font-mono text-[14px] font-semibold text-emerald-400 shrink-0">
                          {formatAed(0, hideAmounts)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 2: INTEREST & FEES                                                */}
      {/* ===================================================================== */}
      {subTab === 'charges' && (
        <div className="space-y-6">
          {/* Period Filter Bar */}
          <div className="space-y-2">
            <GlobalDateFilterBar
              dateRange={dateRange}
              onChangeDateRange={setDateRange}
              periodLabel={chgPeriod.label || 'All Time'}
              compact
            />
            {chgPeriod.actual_first_date && chgPeriod.actual_last_date && (
              <p className="text-[13px] text-slate-400">
                Available statement data in selected period:{' '}
                <strong className="text-slate-200">
                  {formatReadableDate(chgPeriod.actual_first_date)} – {formatReadableDate(chgPeriod.actual_last_date)}
                </strong>
                . Historical charge filters do not affect your current outstanding balances.
              </p>
            )}
          </div>

          {/* Headline: How much are your cards costing you? */}
          <div className="bg-slate-900 border border-rose-500/30 rounded-2xl p-6 shadow-lg space-y-4">
            <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
              <div>
                <h2 className="text-[26px] sm:text-[28px] font-bold text-white tracking-tight">
                  How much are your cards costing you?
                </h2>
                <p className="text-[15px] text-slate-400 mt-1">
                  Net recorded interest, Islamic financing profit, Credit Shield, VAT, FX/DCC, and bank fees ({chgPeriod.label || 'All Time'}).
                </p>
              </div>

              <div className="text-left md:text-right shrink-0">
                <div className="text-[13px] font-semibold text-rose-300 uppercase tracking-wider">
                  Total Net Charges
                </div>
                {isLoading && !data ? (
                  <div className="h-9 w-40 rounded bg-slate-800 animate-pulse mt-1" aria-label="Loading charges total" />
                ) : (
                  <div className="text-[30px] sm:text-[32px] font-bold text-rose-300 tabular-nums leading-tight">
                    {formatAed(chgPeriod.net_charges_aed, hideAmounts)}
                  </div>
                )}
                {!isLoading && data && (chgPeriod.charge_count || 0) > 0 && (
                  <button
                    type="button"
                    onClick={() =>
                      ledgerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                    }
                    className="mt-1 text-[13px] font-semibold text-blue-400 hover:text-blue-300 underline underline-offset-2"
                  >
                    View the {chgPeriod.charge_count} individual {chgPeriod.charge_count === 1 ? 'charge' : 'charges'}
                  </button>
                )}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-3 border-t border-slate-800 text-[14px]">
              <div>
                <span className="text-slate-400">Gross Charges: </span>
                <span className="font-mono font-bold text-white">
                  {formatAed(chgPeriod.gross_charges_aed, hideAmounts)} ({chgPeriod.charge_count || 0})
                </span>
              </div>
              <div>
                <span className="text-slate-400">Fee Reversals &amp; Waivers: </span>
                <span className="font-mono font-bold text-emerald-400">
                  -{formatAed(chgPeriod.reversals_aed, hideAmounts)} ({chgPeriod.reversal_count || 0})
                </span>
              </div>
              <div>
                <span className="text-slate-400">Net Charges: </span>
                <span className="font-mono font-bold text-rose-300">
                  {formatAed(chgPeriod.net_charges_aed, hideAmounts)}
                </span>
              </div>
            </div>

            {(chgPeriod.reconciliation_warnings || []).map((w, idx) => (
              <div
                key={idx}
                className="flex items-start gap-2 rounded-xl bg-blue-500/10 border border-blue-500/25 px-3.5 py-2.5 text-[13px] text-blue-200"
              >
                <Info className="w-4 h-4 shrink-0 mt-0.5 text-blue-400" />
                <span>{w}</span>
              </div>
            ))}
          </div>

          {/* Horizontal Breakdown Chart + Card Cost Ranking */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Horizontal Charge Breakdown */}
            <div className="lg:col-span-6 bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[18px] sm:text-[19px] font-bold text-white">Charge Breakdown</h3>
                {filterChargeGroup !== 'all' && (
                  <button
                    type="button"
                    onClick={() => setFilterChargeGroup('all')}
                    className="text-[13px] font-semibold text-blue-400 hover:text-blue-300"
                  >
                    Clear filter
                  </button>
                )}
              </div>

              {breakdownGroups.length === 0 ? (
                <div className="py-10 text-center text-[15px] text-slate-400">
                  No bank charges recorded in this period.
                </div>
              ) : (
                <div className="space-y-3">
                  {breakdownGroups.map((g) => {
                    const widthPct = Math.max(4, Math.round((Number(g.amount_aed || 0) / maxGroupAmt) * 100));
                    const isActive = filterChargeGroup === g.group;
                    return (
                      <button
                        key={g.group}
                        type="button"
                        onClick={() => setFilterChargeGroup(isActive ? 'all' : g.group)}
                        className={`w-full text-left space-y-1.5 p-2.5 rounded-xl transition ${
                          isActive ? 'bg-slate-800 ring-1 ring-blue-500/50' : 'hover:bg-slate-800/50'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2 text-[14px]">
                          <div className="flex items-center gap-2 min-w-0">
                            <span
                              className="w-2.5 h-2.5 rounded-full shrink-0"
                              style={{ backgroundColor: g.color }}
                            />
                            <span className="font-semibold text-slate-200 truncate">{g.label}</span>
                            <span className="text-[12px] text-slate-400">({g.count})</span>
                          </div>
                          <div className="flex items-center gap-2.5 font-mono shrink-0">
                            <span className="font-bold text-white">{formatAed(g.amount_aed, hideAmounts)}</span>
                            <span className="text-[13px] text-slate-400 w-11 text-right">{g.percentage}%</span>
                          </div>
                        </div>
                        <div className="w-full h-2 rounded-full bg-slate-950 overflow-hidden">
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${widthPct}%`, backgroundColor: g.color }}
                          />
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Card Cost Ranking + Top Insight */}
            <div className="lg:col-span-6 bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[18px] sm:text-[19px] font-bold text-white">Cost by Card</h3>
                {filterChargeCardId && (
                  <button
                    type="button"
                    onClick={() => setFilterChargeCardId(null)}
                    className="text-[13px] font-semibold text-blue-400 hover:text-blue-300"
                  >
                    Show all cards
                  </button>
                )}
              </div>

              {chgSec.top_cost_insight && (
                <div className="rounded-xl bg-rose-500/10 border border-rose-500/25 px-4 py-3 text-[14px] text-rose-100">
                  {hideAmounts
                    ? `${cardRanking[0]?.bank} ${cardRanking[0]?.card_name} accounts for approximately ${Math.round(cardRanking[0]?.share_pct || 0)}% of your recorded card charges.`
                    : chgSec.top_cost_insight}
                </div>
              )}

              {cardRanking.length === 0 ? (
                <div className="py-8 text-center text-[15px] text-slate-400">
                  No card-level charges recorded in this period.
                </div>
              ) : (
                <div className="space-y-3">
                  {cardRanking.map((c) => {
                    const isSelected = Number(filterChargeCardId) === Number(c.card_id);
                    return (
                      <div
                        key={c.card_id}
                        className={`rounded-xl border p-3.5 space-y-2 ${
                          isSelected
                            ? 'bg-slate-800/80 border-blue-500/50'
                            : 'bg-slate-950/60 border-slate-800'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="min-w-0">
                            <span className="text-[15px] font-bold text-white truncate block">
                              {c.bank} — {c.card_name}{' '}
                              <span className="font-mono text-slate-400 text-[13px]">(*{c.last4})</span>
                            </span>
                            <span className="text-[13px] text-slate-400">
                              {c.share_pct}% of total · {c.charge_count} {c.charge_count === 1 ? 'charge' : 'charges'}
                            </span>
                          </div>
                          <div className="text-right shrink-0 space-y-1">
                            <div className="font-mono text-[16px] font-bold text-rose-300">
                              {formatAed(c.net_charges_aed, hideAmounts)}
                            </div>
                            <button
                              type="button"
                              onClick={() => setFilterChargeCardId(isSelected ? null : c.card_id)}
                              className="text-[12px] font-semibold text-blue-400 hover:text-blue-300"
                            >
                              {isSelected ? 'Showing Charges' : 'View Charges'}
                            </button>
                          </div>
                        </div>
                        <div className="w-full h-1.5 rounded-full bg-slate-900 overflow-hidden">
                          <div
                            className="h-full rounded-full bg-rose-500"
                            style={{ width: `${Math.min(100, Math.max(4, c.share_pct))}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Ambiguous Entries Flagged for Manual Review (never silently reclassified) */}
          {ambiguousEntries.length > 0 && (
            <div className="bg-amber-950/25 border border-amber-500/35 rounded-2xl p-5 space-y-3">
              <div className="flex items-center gap-2 text-amber-300">
                <AlertTriangle className="w-5 h-5 shrink-0" />
                <h3 className="text-[18px] font-bold text-white">
                  Ambiguous Entries Needing Review ({ambiguousEntries.length})
                </h3>
              </div>
              <p className="text-[14px] text-amber-100/85">
                These transactions contain wording such as &ldquo;FINANCE PAYMENT&rdquo; or &ldquo;PAYMENT DUE&rdquo; without clear profit/fee markers, so CardWise did not silently reclassify them.
              </p>
              <div className="space-y-2">
                {ambiguousEntries.map((a) => (
                  <div
                    key={a.transaction_id}
                    className="rounded-xl bg-slate-950/70 border border-amber-500/25 p-3.5 flex flex-wrap items-center justify-between gap-2 text-[14px]"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold text-white">{a.original_description}</div>
                      <div className="text-[13px] text-slate-400">
                        {formatReadableDate(a.date)} · {a.bank} {a.card_name} (*{a.last4}) · {a.reason}
                      </div>
                    </div>
                    <div className="font-mono font-bold text-amber-300">
                      {formatAed(a.amount_aed, hideAmounts)}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Conditional Avoidable Charges Opportunities */}
          {avoidableOpps.length > 0 && (
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
              <div>
                <h3 className="text-[18px] sm:text-[19px] font-bold text-white">
                  Charges You May Be Able to Reduce
                </h3>
                <p className="text-[14px] text-slate-400 mt-0.5">
                  Conditional suggestions based on your recorded charges — always verify policy cover and bank terms before cancelling protection or settling contracts early.
                </p>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
                {avoidableOpps.map((opp) => (
                  <div
                    key={opp.subtype}
                    className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 flex flex-col justify-between gap-2.5"
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-start justify-between gap-2">
                        <h4 className="text-[15px] font-bold text-white">{opp.title}</h4>
                        <span className="font-mono text-[14px] font-bold text-amber-300 shrink-0">
                          {formatAed(opp.gross_amount_aed, hideAmounts)}
                        </span>
                      </div>
                      <p className="text-[13px] text-slate-400 leading-relaxed">{opp.guidance}</p>
                    </div>
                    <div className="text-[12px] text-slate-500">
                      {opp.count} related {opp.count === 1 ? 'charge' : 'charges'}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Clean 4-Column / Mobile-Card Charge Ledger with Expandable Audit + Fee Reversal Tracker */}
          <div ref={ledgerRef} className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4 scroll-mt-20">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-[18px] sm:text-[19px] font-bold text-white">
                  Recorded Charges &amp; Reversal Tracker ({filteredLedger.length})
                </h3>
                <p className="text-[13px] text-slate-400 mt-0.5">
                  Click any entry to inspect the original statement description, reconciliation source, reversal tracker, or report a classification issue.
                </p>
              </div>
              {(filterChargeCardId || filterChargeGroup !== 'all') && (
                <button
                  type="button"
                  onClick={() => {
                    setFilterChargeCardId(null);
                    setFilterChargeGroup('all');
                  }}
                  className="text-[13px] font-semibold text-blue-400 hover:text-blue-300"
                >
                  Reset filters
                </button>
              )}
            </div>

            {filteredLedger.length === 0 ? (
              <div className="py-10 text-center text-[15px] text-slate-400">
                No bank charges match the active filters.
              </div>
            ) : (
              <div className="divide-y divide-slate-800 border border-slate-800 rounded-xl overflow-hidden bg-slate-950/40">
                {filteredLedger.map((row) => {
                  const isExp = expandedChargeId === row.id;
                  const rt = row.reversal_tracker;
                  const draft = reversalDrafts[row.id];
                  return (
                    <div key={row.id} className="bg-slate-950/30">
                      <button
                        type="button"
                        onClick={() => {
                          const nextOpen = isExp ? null : row.id;
                          setExpandedChargeId(nextOpen);
                          if (nextOpen && !row.is_reversal) initReversalDraft(row);
                        }}
                        className="w-full p-4 text-left hover:bg-slate-800/40 transition"
                      >
                        <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 sm:items-center">
                          <div className="sm:col-span-2 text-[13px] text-slate-300 font-medium">
                            {formatReadableDate(row.date)}
                          </div>
                          <div className="sm:col-span-3 text-[14px] text-slate-200 font-semibold truncate">
                            {row.bank} {row.card_name}{' '}
                            <span className="font-mono text-slate-400 text-[12px]">(*{row.last4})</span>
                          </div>
                          <div className="sm:col-span-5 min-w-0 space-y-1">
                            <div className="text-[15px] font-semibold text-white truncate">
                              {row.simplified_description}
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
                              <span
                                className="px-2 py-0.5 rounded-full font-semibold"
                                style={{
                                  backgroundColor: `${row.color}22`,
                                  color: row.color,
                                }}
                              >
                                {row.charge_subtype_label}
                              </span>
                              {row.related_vat_aed > 0 && (
                                <span className="px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-300">
                                  +{formatAed(row.related_vat_aed, hideAmounts)} linked VAT
                                </span>
                              )}
                              {rt && rt.status !== 'original_charge' && (
                                <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 capitalize">
                                  {rt.status.replace(/_/g, ' ')}
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="sm:col-span-2 flex items-center justify-between sm:justify-end gap-2">
                            <span
                              className={`text-[16px] font-mono font-bold ${
                                row.is_reversal ? 'text-emerald-400' : 'text-rose-300'
                              }`}
                            >
                              {row.is_reversal ? '-' : ''}
                              {formatAed(Math.abs(row.amount_aed), hideAmounts)}
                            </span>
                            {isExp ? (
                              <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" />
                            ) : (
                              <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
                            )}
                          </div>
                        </div>
                      </button>

                      {/* Expandable Audit & Reversal Tracking Drawer */}
                      {isExp && (
                        <div className="px-4 pb-4 pt-3 border-t border-slate-800 bg-slate-900/50 space-y-4 text-[13px]">
                          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Original Statement Description</span>
                              <span className="text-white font-medium break-words">
                                {row.original_description}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Charge Type &amp; Source</span>
                              <span className="text-slate-200 font-medium">
                                {row.charge_subtype_label} ·{' '}
                                {row.source_type === 'statement_summary_gap'
                                  ? 'Statement Summary Gap'
                                  : 'Itemised Statement Row'}
                              </span>
                            </div>
                            <div className="rounded-lg bg-slate-950/70 p-3">
                              <span className="text-slate-400 block">Reason for Classification</span>
                              <span className="text-slate-200">{row.classification_reason}</span>
                            </div>
                          </div>

                          {row.reconciliation_note && (
                            <div className="rounded-lg bg-blue-500/10 border border-blue-500/25 px-3 py-2 text-blue-200">
                              {row.reconciliation_note}
                            </div>
                          )}

                          {/* Fee Reversal Tracker (for debit charges) */}
                          {!row.is_reversal && draft && (
                            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5 space-y-3">
                              <div className="font-semibold text-white text-[14px]">
                                Fee Reversal / Waiver Tracker
                              </div>
                              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                                <div>
                                  <label className="text-[12px] text-slate-400 block mb-1">Reversal Status</label>
                                  <select
                                    value={draft.status}
                                    onChange={(e) =>
                                      setReversalDrafts((prev) => ({
                                        ...prev,
                                        [row.id]: { ...prev[row.id], status: e.target.value },
                                      }))
                                    }
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-[13px] text-white"
                                  >
                                    {REVERSAL_STATUS_OPTIONS.map((o) => (
                                      <option key={o.id} value={o.id}>
                                        {o.label}
                                      </option>
                                    ))}
                                  </select>
                                </div>
                                <div>
                                  <label className="text-[12px] text-slate-400 block mb-1">Request Date</label>
                                  <input
                                    type="date"
                                    value={draft.request_date}
                                    onChange={(e) =>
                                      setReversalDrafts((prev) => ({
                                        ...prev,
                                        [row.id]: { ...prev[row.id], request_date: e.target.value },
                                      }))
                                    }
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-[13px] text-white font-mono"
                                  />
                                </div>
                                <div>
                                  <label className="text-[12px] text-slate-400 block mb-1">Reversed Amount (AED)</label>
                                  <input
                                    type="number"
                                    step="0.01"
                                    min="0"
                                    placeholder="0.00"
                                    value={draft.reversed_amount_aed}
                                    onChange={(e) =>
                                      setReversalDrafts((prev) => ({
                                        ...prev,
                                        [row.id]: { ...prev[row.id], reversed_amount_aed: e.target.value },
                                      }))
                                    }
                                    className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-[13px] text-white font-mono"
                                  />
                                </div>
                              </div>
                              <div className="flex flex-col sm:flex-row gap-2">
                                <input
                                  type="text"
                                  placeholder="Notes (e.g. Case #12345 called bank on 22 Nov)"
                                  value={draft.customer_notes}
                                  onChange={(e) =>
                                    setReversalDrafts((prev) => ({
                                      ...prev,
                                      [row.id]: { ...prev[row.id], customer_notes: e.target.value },
                                    }))
                                  }
                                  className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-[13px] text-white"
                                />
                                <button
                                  type="button"
                                  disabled={savingReversalId === row.id}
                                  onClick={() => handleSaveReversal(row.id)}
                                  className="min-h-[38px] px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold transition shrink-0"
                                >
                                  {savingReversalId === row.id ? 'Saving...' : 'Save Tracker'}
                                </button>
                              </div>
                            </div>
                          )}

                          {/* Report Classification Error */}
                          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                            {reportDraftId === row.id ? (
                              <div className="w-full flex flex-col sm:flex-row gap-2">
                                <input
                                  type="text"
                                  value={reportExpected}
                                  onChange={(e) => setReportExpected(e.target.value)}
                                  placeholder="Expected classification"
                                  className="flex-1 bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-white"
                                />
                                <input
                                  type="text"
                                  value={reportNotes}
                                  onChange={(e) => setReportNotes(e.target.value)}
                                  placeholder="Optional notes"
                                  className="flex-1 bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-white"
                                />
                                <button
                                  type="button"
                                  onClick={() => handleSubmitReport(row.id)}
                                  className="px-3.5 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white font-semibold"
                                >
                                  Submit Report
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setReportDraftId(null)}
                                  className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300"
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                onClick={() => setReportDraftId(row.id)}
                                className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-slate-400 hover:text-amber-300 transition"
                              >
                                <Flag className="w-3.5 h-3.5" />
                                <span>Report classification error</span>
                              </button>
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

          {/* Card Benefit vs Cost Comparison (Integrated with Cashback Optimiser) */}
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Award className="w-5 h-5 text-blue-400 shrink-0" />
                <div>
                  <h3 className="text-[18px] sm:text-[19px] font-bold text-white">
                    Card Benefit vs Cost ({chgPeriod.label || 'Selected Period'})
                  </h3>
                  <p className="text-[13px] text-slate-400">
                    Confirmed cashback credits are kept separate from estimated cashback (never double-counted). Membership net benefit excludes carried-balance financing costs.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setActiveTab && setActiveTab('cashback')}
                className="text-[14px] font-semibold text-blue-400 hover:text-blue-300 shrink-0"
              >
                Open Cashback Optimiser
              </button>
            </div>

            <div className="space-y-3">
              {benefitVsCost.map((c) => (
                <div
                  key={c.card_id}
                  className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <div className="text-[15px] font-bold text-white">
                        {c.bank} — {c.card_name}{' '}
                        <span className="font-mono text-slate-400 text-[13px]">(*{c.last4})</span>
                      </div>
                      {c.linked_product_name && (
                        <div className="text-[12px] text-blue-300">Linked product: {c.linked_product_name}</div>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-4 text-[13px]">
                      <div>
                        <span className="text-slate-400 block">Membership Net</span>
                        <span
                          className={`font-mono font-bold ${
                            c.membership_net_benefit_aed >= 0 ? 'text-emerald-400' : 'text-amber-300'
                          }`}
                        >
                          {formatAed(c.membership_net_benefit_aed, hideAmounts, { signed: true })}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400 block">Overall Net (incl. Financing)</span>
                        <span
                          className={`font-mono font-bold ${
                            c.overall_net_benefit_aed >= 0 ? 'text-emerald-400' : 'text-rose-300'
                          }`}
                        >
                          {formatAed(c.overall_net_benefit_aed, hideAmounts, { signed: true })}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-[12px] pt-2 border-t border-slate-800/80">
                    <div>
                      <span className="text-slate-400 block">Confirmed Cashback</span>
                      <span className="font-mono font-semibold text-emerald-400">
                        {formatAed(c.confirmed_cashback_aed, hideAmounts)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400 block">Estimated Cashback</span>
                      <span className="font-mono font-semibold text-blue-300">
                        {formatAed(c.estimated_cashback_aed, hideAmounts)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400 block">Annual Fee</span>
                      <span className="font-mono text-slate-200">{formatAed(c.annual_membership_fees_aed, hideAmounts)}</span>
                    </div>
                    <div>
                      <span className="text-slate-400 block">Bank &amp; Service Fees</span>
                      <span className="font-mono text-slate-200">{formatAed(c.bank_service_fees_aed, hideAmounts)}</span>
                    </div>
                    <div>
                      <span className="text-slate-400 block">Insurance / Shield</span>
                      <span className="font-mono text-slate-200">{formatAed(c.insurance_charges_aed, hideAmounts)}</span>
                    </div>
                    <div>
                      <span className="text-slate-400 block">Financing Charges</span>
                      <span className="font-mono text-rose-300">{formatAed(c.financing_charges_aed, hideAmounts)}</span>
                    </div>
                  </div>

                  {c.annual_fee_waiver_note && (
                    <div className="text-[12px] text-slate-400 pt-1">
                      Verified issuer rule: <span className="text-slate-200">{c.annual_fee_waiver_note}</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ===================================================================== */}
      {/* TAB 3: DEBT PLANNER                                                   */}
      {/* ===================================================================== */}
      {subTab === 'planner' && (
        <div className="space-y-6">
          <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-lg space-y-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <Calculator className="w-5 h-5 text-blue-400 shrink-0" />
                  <h2 className="text-[22px] sm:text-[26px] font-bold text-white">Debt Repayment Planner</h2>
                </div>
                <p className="text-[15px] text-slate-400 mt-1">
                  Compare repayment strategies using your confirmed card balances, interest or Islamic profit rates, and instalment commitments.
                </p>
              </div>
            </div>

            {plannerCards.length === 0 ? (
              <div className="py-10 text-center text-[15px] text-slate-400">
                You have no active card balances requiring a repayment plan.
              </div>
            ) : (
              <>
                {/* Step 1: Confirm card interest / Islamic profit rates (never invented!) */}
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-[18px] font-bold text-white">
                      1. Confirm Each Card&apos;s Financing Terms
                    </h3>
                    <span className="text-[13px] text-slate-400">
                      CardWise never invents missing bank rates
                    </span>
                  </div>

                  {plannerNotice && (
                    <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-[13px]">
                      {plannerNotice}
                    </div>
                  )}

                  <div className="space-y-3">
                    {plannerCards.map((c) => {
                      const d = termsDrafts[c.card_id] || {};
                      return (
                        <div
                          key={c.card_id}
                          className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 space-y-3"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <span className="text-[15px] font-bold text-white">
                                {c.bank} — {c.card_name}{' '}
                                <span className="font-mono text-slate-400 text-[13px]">(*{c.last4})</span>
                              </span>
                              <span className="block text-[13px] text-slate-400">
                                Balance:{' '}
                                <strong className="font-mono text-white">
                                  {formatAed(c.outstanding_balance_aed, hideAmounts)}
                                </strong>
                                {c.monthly_emi_commitment_aed > 0 && (
                                  <span>
                                    {' '}· Fixed EMI: {formatAed(c.monthly_emi_commitment_aed, hideAmounts)}/mo
                                  </span>
                                )}
                              </span>
                            </div>
                            <button
                              type="button"
                              disabled={savingTermsCardId === c.card_id}
                              onClick={() => handleSaveTerms(c.card_id)}
                              className="min-h-[36px] px-3.5 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-blue-300 text-[13px] font-semibold transition"
                            >
                              {savingTermsCardId === c.card_id ? 'Saving...' : 'Save Terms'}
                            </button>
                          </div>

                          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-[13px]">
                            <div>
                              <label className="text-[12px] text-slate-400 block mb-1">Financing Structure</label>
                              <select
                                value={d.product_structure || 'conventional_revolving'}
                                onChange={(e) =>
                                  setTermsDrafts((prev) => ({
                                    ...prev,
                                    [c.card_id]: { ...prev[c.card_id], product_structure: e.target.value },
                                  }))
                                }
                                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-white"
                              >
                                {PRODUCT_STRUCTURE_OPTIONS.map((o) => (
                                  <option key={o.id} value={o.id}>
                                    {o.label}
                                  </option>
                                ))}
                              </select>
                            </div>
                            <div>
                              <label className="text-[12px] text-slate-400 block mb-1">
                                Monthly Rate (%) <span className="text-amber-300">*</span>
                              </label>
                              <input
                                type="number"
                                step="0.01"
                                min="0"
                                max="20"
                                placeholder="e.g. 3.45"
                                value={d.monthly_rate_pct ?? ''}
                                onChange={(e) =>
                                  setTermsDrafts((prev) => ({
                                    ...prev,
                                    [c.card_id]: { ...prev[c.card_id], monthly_rate_pct: e.target.value },
                                  }))
                                }
                                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-white font-mono"
                              />
                            </div>
                            <div>
                              <label className="text-[12px] text-slate-400 block mb-1">Min Payment (%)</label>
                              <input
                                type="number"
                                step="0.5"
                                min="1"
                                max="100"
                                value={d.min_payment_pct ?? '5'}
                                onChange={(e) =>
                                  setTermsDrafts((prev) => ({
                                    ...prev,
                                    [c.card_id]: { ...prev[c.card_id], min_payment_pct: e.target.value },
                                  }))
                                }
                                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-white font-mono"
                              />
                            </div>
                            <div>
                              <label className="text-[12px] text-slate-400 block mb-1">Fixed EMI (AED/mo)</label>
                              <input
                                type="number"
                                step="1"
                                min="0"
                                placeholder="0"
                                value={d.fixed_monthly_emi_aed ?? ''}
                                onChange={(e) =>
                                  setTermsDrafts((prev) => ({
                                    ...prev,
                                    [c.card_id]: { ...prev[c.card_id], fixed_monthly_emi_aed: e.target.value },
                                  }))
                                }
                                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-white font-mono"
                              />
                            </div>
                            <div>
                              <label className="text-[12px] text-slate-400 block mb-1">Early Settlement Fee (%)</label>
                              <input
                                type="number"
                                step="0.1"
                                min="0"
                                max="20"
                                placeholder="Optional"
                                value={d.early_settlement_fee_pct ?? ''}
                                onChange={(e) =>
                                  setTermsDrafts((prev) => ({
                                    ...prev,
                                    [c.card_id]: { ...prev[c.card_id], early_settlement_fee_pct: e.target.value },
                                  }))
                                }
                                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-white font-mono"
                              />
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* Step 2: Affordable Monthly Budget Slider + Calculate */}
                <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h3 className="text-[18px] font-bold text-white">
                        2. Set Your Monthly Repayment Budget
                      </h3>
                      <p className="text-[13px] text-slate-400">
                        Total starting balance: {formatAed(totalDebtBal, hideAmounts)}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-[14px] text-slate-400 font-semibold">AED</span>
                      <input
                        type="number"
                        min="0"
                        step="100"
                        value={monthlyBudget}
                        onChange={(e) => setMonthlyBudget(Number(e.target.value) || 0)}
                        className="w-36 bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-[18px] font-mono font-bold text-white text-right"
                      />
                    </div>
                  </div>

                  <input
                    type="range"
                    min="500"
                    max={sliderMax}
                    step="100"
                    value={Math.min(sliderMax, monthlyBudget)}
                    onChange={(e) => setMonthlyBudget(Number(e.target.value))}
                    aria-label="Monthly repayment budget slider"
                    className="w-full accent-blue-500 cursor-pointer"
                  />

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                    <div className="flex flex-wrap items-center gap-4 text-[14px] text-slate-300">
                      <label className="inline-flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={assumeNoNew}
                          onChange={(e) => setAssumeNoNew(e.target.checked)}
                          className="rounded border-slate-600 bg-slate-800 text-blue-500"
                        />
                        <span>Assume no new card purchases</span>
                      </label>
                      <label className="inline-flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={useCustomAlloc}
                          onChange={(e) => setUseCustomAlloc(e.target.checked)}
                          className="rounded border-slate-600 bg-slate-800 text-blue-500"
                        />
                        <span className="inline-flex items-center gap-1">
                          <SlidersHorizontal className="w-3.5 h-3.5" />
                          Custom extra allocation
                        </span>
                      </label>
                    </div>

                    <button
                      type="button"
                      disabled={isSimulating}
                      onClick={handleRunSimulation}
                      className="min-h-[44px] px-6 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[15px] font-bold shadow-lg shadow-blue-600/25 transition"
                    >
                      {isSimulating ? 'Calculating...' : 'Compare Strategies'}
                    </button>
                  </div>

                  {useCustomAlloc && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 pt-3 border-t border-slate-800">
                      {plannerCards.map((c) => (
                        <div key={c.card_id} className="space-y-1">
                          <label className="text-[12px] text-slate-400 block">
                            Extra AED/mo for {c.bank} {c.card_name} (*{c.last4})
                          </label>
                          <input
                            type="number"
                            min="0"
                            step="50"
                            placeholder="0"
                            value={customAllocDrafts[c.card_id] || ''}
                            onChange={(e) =>
                              setCustomAllocDrafts((prev) => ({
                                ...prev,
                                [c.card_id]: e.target.value,
                              }))
                            }
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-[14px] text-white font-mono"
                          />
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Simulation Results */}
                {simResult && (
                  <div className="space-y-4">
                    {simResult.requires_rate_confirmation ? (
                      <div className="rounded-xl bg-amber-500/10 border border-amber-500/35 p-4 text-[14px] text-amber-100 space-y-2">
                        <div className="font-bold text-amber-300 flex items-center gap-2">
                          <AlertTriangle className="w-4 h-4 shrink-0" />
                          <span>Confirm Missing Monthly Rates Before Projecting</span>
                        </div>
                        <p>{simResult.message}</p>
                        <ul className="list-disc pl-5 text-[13px] text-amber-200/90 space-y-0.5">
                          {(simResult.cards_missing_rates || []).map((m) => (
                            <li key={m.card_id}>
                              {m.bank} {m.card_name} (*{m.last4}) — Balance {formatAed(m.balance_aed, hideAmounts)}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : (
                      <>
                        {simResult.insufficient_budget && (
                          <div className="rounded-xl bg-rose-500/10 border border-rose-500/35 p-4 text-[14px] text-rose-200 flex items-start gap-2.5">
                            <ShieldAlert className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
                            <span>{simResult.insufficient_budget_warning}</span>
                          </div>
                        )}

                        {(simResult.early_settlement_warnings || []).length > 0 && (
                          <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-4 text-[13px] text-amber-100 space-y-1">
                            <div className="font-bold text-amber-300">Early Settlement Caveats</div>
                            {simResult.early_settlement_warnings.map((w, i) => (
                              <p key={i}>{w}</p>
                            ))}
                          </div>
                        )}

                        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                          {Object.values(simResult.strategies || {}).map((st) => (
                            <div
                              key={st.strategy}
                              className={`rounded-2xl border p-5 space-y-3 ${
                                st.strategy === 'avalanche'
                                  ? 'bg-blue-950/25 border-blue-500/45'
                                  : 'bg-slate-950/60 border-slate-800'
                              }`}
                            >
                              <div>
                                <div className="flex items-center justify-between gap-2">
                                  <h4 className="text-[16px] font-bold text-white">{st.label}</h4>
                                  {st.strategy === 'avalanche' && (
                                    <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-blue-500/20 text-blue-300">
                                      Lowest Cost
                                    </span>
                                  )}
                                </div>
                                <div className="text-[13px] text-slate-400 mt-0.5">
                                  {st.cleared_within_horizon
                                    ? `Est. ${st.estimated_months} months · ${formatReadableDate(st.estimated_completion_date)}`
                                    : 'Over 20 years at this monthly payment'}
                                </div>
                              </div>

                              <div className="space-y-2 pt-2 border-t border-slate-800 text-[14px]">
                                <div className="flex justify-between">
                                  <span className="text-slate-400">Est. Interest / Profit</span>
                                  <span className="font-mono font-bold text-rose-300">
                                    {formatAed(st.estimated_total_interest_profit_aed, hideAmounts)}
                                  </span>
                                </div>
                                <div className="flex justify-between">
                                  <span className="text-slate-400">Est. Total Repayment</span>
                                  <span className="font-mono font-bold text-white">
                                    {formatAed(st.estimated_total_repayment_aed, hideAmounts)}
                                  </span>
                                </div>
                                {st.potential_financing_cost_reduction_aed > 0 && (
                                  <div className="flex justify-between pt-1 border-t border-slate-800/70">
                                    <span className="text-emerald-300">Potential Cost Reduction</span>
                                    <span className="font-mono font-bold text-emerald-400">
                                      {formatAed(st.potential_financing_cost_reduction_aed, hideAmounts)}
                                    </span>
                                  </div>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>

                        {/* Assumptions & Disclaimer */}
                        <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 text-[13px] text-slate-400 space-y-1.5">
                          <div className="font-semibold text-slate-200">Assumptions &amp; Important Notes</div>
                          <ul className="list-disc pl-5 space-y-1">
                            {(simResult.assumptions || []).map((a, i) => (
                              <li key={i}>{a}</li>
                            ))}
                          </ul>
                        </div>
                      </>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
