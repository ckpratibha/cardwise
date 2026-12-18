import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  LayoutGrid,
  List,
  Search,
  MoreVertical,
  UploadCloud,
  CheckCircle2,
  Eye,
  Edit2,
  Archive,
  Trash2,
  Receipt,
  Calendar,
  Info,
  RotateCcw,
} from 'lucide-react';
import { api } from '../services/api';
import CreditCardVisual from '../components/CreditCardVisual';
import CardDetailsModal from '../components/CardDetailsModal';
import { PAYMENT_STATUS_STYLE } from '../components/AllPaymentsModal';
import { formatAed } from '../utils/dateRange';

const VIEW_PREF_KEY = 'cardwise_my_cards_view_v1';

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

const MATRIX_STATE_STYLE = {
  imported_complete: { label: 'Imported', cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40' },
  partial: { label: 'Partial', cls: 'bg-amber-500/20 text-amber-300 border-amber-500/40' },
  missing: { label: 'Missing', cls: 'bg-rose-500/20 text-rose-300 border-rose-500/40 hover:bg-rose-500/35 cursor-pointer' },
  not_yet_expected: { label: 'Awaiting', cls: 'bg-blue-500/15 text-blue-300 border-blue-500/30' },
  needs_review: { label: 'Review', cls: 'bg-purple-500/20 text-purple-300 border-purple-500/40' },
  not_applicable: { label: '—', cls: 'bg-slate-900/60 text-slate-600 border-slate-800' },
};

export default function Cards({
  cards: rawCardsProp = [],
  categories = [],
  hideAmounts = false,
  onEditCard,
  onSelectCard,
  onOpenImportForCard,
  onOpenCashback,
  onCardsUpdated,
}) {
  const [portfolio, setPortfolio] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');

  // Persisted Card View vs List View preference
  const [viewMode, setViewMode] = useState(() => {
    try {
      return window.localStorage.getItem(VIEW_PREF_KEY) === 'list' ? 'list' : 'card';
    } catch {
      return 'card';
    }
  });
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState('due_asc');
  const [activeFilter, setActiveFilter] = useState('active'); // active | attention | upcoming | missing | high_util | zero | archived
  const [coverageMonths, setCoverageMonths] = useState(6);
  const [openMenuCardId, setOpenMenuCardId] = useState(null);
  const [detailsModal, setDetailsModal] = useState({ open: false, cardId: null, tab: 'overview' });
  const [busyCardId, setBusyCardId] = useState(null);

  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);

  const loadPortfolio = useCallback(async () => {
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
      const data = await api.getCardsPortfolio(coverageMonths, controller.signal);
      if (seq !== requestSeqRef.current) return;
      setPortfolio(data);
    } catch (err) {
      if (err?.name === 'AbortError' || seq !== requestSeqRef.current) return;
      setError(err.message || 'Failed to load My Cards portfolio.');
    } finally {
      if (seq === requestSeqRef.current) setIsLoading(false);
    }
  }, [coverageMonths]);

  useEffect(() => {
    loadPortfolio();
    return () => {
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {
          // ignore
        }
      }
    };
  }, [loadPortfolio, rawCardsProp.length]);

  const switchViewMode = (mode) => {
    setViewMode(mode);
    try {
      window.localStorage.setItem(VIEW_PREF_KEY, mode);
    } catch {
      // ignore
    }
  };

  const handleConfirmPayment = async (card) => {
    if (!card?.dates?.payment_due_date) return;
    setBusyCardId(card.id);
    try {
      await api.confirmCardPayment(card.id, {
        statement_due_date: card.dates.payment_due_date,
        status: 'fully_paid',
        confirmed_amount_aed: card.original_statement_due_aed,
      });
      await loadPortfolio();
      if (onCardsUpdated) onCardsUpdated();
    } catch (err) {
      setError(err.message || 'Could not confirm payment.');
    } finally {
      setBusyCardId(null);
    }
  };

  const handleUndoPayment = async (card) => {
    if (!card?.dates?.payment_due_date) return;
    setBusyCardId(card.id);
    try {
      await api.undoCardPaymentConfirmation(card.id, card.dates.payment_due_date);
      await loadPortfolio();
      if (onCardsUpdated) onCardsUpdated();
    } catch (err) {
      setError(err.message || 'Could not undo confirmation.');
    } finally {
      setBusyCardId(null);
    }
  };

  const handleQuickArchiveToggle = async (card) => {
    const nextStatus = card.card_status === 'active' ? 'archived' : 'active';
    setBusyCardId(card.id);
    setOpenMenuCardId(null);
    try {
      await api.updateCardStatus(card.id, nextStatus);
      await loadPortfolio();
      if (onCardsUpdated) onCardsUpdated();
    } catch (err) {
      setError(err.message || 'Could not update card status.');
    } finally {
      setBusyCardId(null);
    }
  };

  const summary = portfolio?.summary || {};
  const allCards = portfolio?.cards || [];
  const matrix = portfolio?.coverage_matrix || { columns: [], rows: [] };

  // Filter & Search
  const filteredCards = allCards.filter((c) => {
    if (activeFilter === 'archived') {
      if (c.card_status === 'active') return false;
    } else {
      if (c.card_status !== 'active') return false;
      if (activeFilter === 'attention') {
        if (!['confirmed_overdue', 'past_due_unconfirmed', 'due_today', 'due_within_7_days', 'partially_paid'].includes(c.payment_status)) {
          return false;
        }
      } else if (activeFilter === 'upcoming') {
        if (!['upcoming', 'due_within_7_days', 'due_today'].includes(c.payment_status)) return false;
      } else if (activeFilter === 'missing') {
        if (!['no_statement_imported', 'awaiting_statement'].includes(c.spending_state)) return false;
      } else if (activeFilter === 'high_util') {
        if (c.utilization_pct === null || c.utilization_pct < 50) return false;
      } else if (activeFilter === 'zero') {
        if (c.balance_state !== 'confirmed_zero') return false;
      }
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const hay = `${c.bank} ${c.display_title} ${c.nickname || ''} ${c.last4}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  // Sort
  const sortedCards = [...filteredCards].sort((a, b) => {
    if (sortBy === 'bank') return (a.bank || '').localeCompare(b.bank || '');
    if (sortBy === 'name') return (a.display_title || '').localeCompare(b.display_title || '');
    if (sortBy === 'balance_desc') return (b.outstanding_balance_aed ?? -1) - (a.outstanding_balance_aed ?? -1);
    if (sortBy === 'avail_asc') return (a.available_credit_aed ?? 9999999) - (b.available_credit_aed ?? 9999999);
    if (sortBy === 'util_desc') return (b.utilization_pct ?? -1) - (a.utilization_pct ?? -1);
    if (sortBy === 'charges_desc') return (b.finance_charges_aed || 0) - (a.finance_charges_aed || 0);
    if (sortBy === 'import_desc') return String(b.last_import_at || '').localeCompare(String(a.last_import_at || ''));
    // Default: earliest payment due
    return (a.days_until_due ?? 999) - (b.days_until_due ?? 999);
  });

  const utilPct = Number(summary.overall_utilization_pct || 0);
  const utilColor = utilPct >= 75 ? 'bg-rose-500' : utilPct >= 35 ? 'bg-amber-500' : 'bg-emerald-500';
  const utilText = utilPct >= 75 ? 'text-rose-400' : utilPct >= 35 ? 'text-amber-400' : 'text-emerald-400';

  const openDetails = (cardId, tab = 'overview') => {
    setOpenMenuCardId(null);
    setDetailsModal({ open: true, cardId, tab });
  };

  const isInitialLoading = isLoading && !portfolio;

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Header with card count (No duplicate Add Card button — Navbar holds '+ Add Card') */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[26px] sm:text-[28px] font-bold text-white tracking-tight">
            {isInitialLoading
              ? 'My Cards'
              : `My Cards (${summary.active_cards_count ?? rawCardsProp.length})`}
          </h1>
          <p className="text-[14px] text-slate-400 mt-0.5">
            {isInitialLoading ? (
              <span className="inline-block h-4 w-64 rounded bg-slate-800 animate-pulse align-middle" />
            ) : (
              <>
                {summary.balance_source_note || 'Based on last imported statements (not a live bank balance)'}
                {summary.balance_as_of_date ? ` · As of ${formatReadableDate(summary.balance_as_of_date)}` : ''}.
              </>
            )}
          </p>
        </div>

        {/* Card View / List View Toggle */}
        <div className="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-1 shrink-0">
          <button
            type="button"
            onClick={() => switchViewMode('card')}
            className={`inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-lg text-[13px] font-semibold transition ${
              viewMode === 'card' ? 'bg-blue-600 text-white' : 'text-slate-300 hover:text-white'
            }`}
          >
            <LayoutGrid className="w-4 h-4" />
            <span>Card View</span>
          </button>
          <button
            type="button"
            onClick={() => switchViewMode('list')}
            className={`inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-lg text-[13px] font-semibold transition ${
              viewMode === 'list' ? 'bg-blue-600 text-white' : 'text-slate-300 hover:text-white'
            }`}
          >
            <List className="w-4 h-4" />
            <span>List View</span>
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-[14px] flex flex-wrap items-center justify-between gap-3"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={() => loadPortfolio()}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-100 text-[13px] font-semibold transition"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {/* Portfolio Summary (4 Clean KPIs + Utilisation Progress Bar) */}
      {isInitialLoading ? (
        <section
          className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4 animate-pulse"
          aria-busy="true"
          aria-label="Loading card portfolio"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {[0, 1, 2, 3].map((idx) => (
              <div key={idx} className="space-y-2">
                <div className="h-3.5 w-32 rounded bg-slate-800" />
                <div className="h-7 w-40 rounded bg-slate-800" />
              </div>
            ))}
          </div>
          <div className="h-2.5 w-full rounded-full bg-slate-800" />
        </section>
      ) : (
      <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <span className="text-[13px] font-semibold text-slate-400 block">Total Outstanding Balance</span>
            <span className="text-[24px] sm:text-[26px] font-bold text-white tabular-nums block mt-1">
              {formatAed(summary.total_outstanding_balance_aed, hideAmounts)}
            </span>
          </div>
          <div>
            <span className="text-[13px] font-semibold text-slate-400 block">Available Credit</span>
            <span className="text-[24px] sm:text-[26px] font-bold text-emerald-400 tabular-nums block mt-1">
              {formatAed(summary.available_credit_aed, hideAmounts)}
            </span>
          </div>
          <div>
            <span className="text-[13px] font-semibold text-slate-400 block">
              Total Credit Limit {summary.has_shared_limits ? '(Unique)' : ''}
            </span>
            <span className="text-[24px] sm:text-[26px] font-bold text-white tabular-nums block mt-1">
              {formatAed(
                summary.incomplete_portfolio_coverage
                  ? summary.known_balance_credit_limit_aed
                  : summary.total_unique_credit_limit_aed,
                hideAmounts,
                { decimals: 0 }
              )}
            </span>
            {summary.incomplete_portfolio_coverage &&
              (summary.total_unique_credit_limit_aed || 0) > (summary.known_balance_credit_limit_aed || 0) && (
                <span className="text-[12px] text-slate-400 block mt-0.5">
                  +{formatAed(
                    (summary.total_unique_credit_limit_aed || 0) - (summary.known_balance_credit_limit_aed || 0),
                    hideAmounts,
                    { decimals: 0 }
                  )}{' '}
                  unimported limit
                </span>
              )}
          </div>
          <div>
            <span className="text-[13px] font-semibold text-slate-400 block">Credit Utilisation</span>
            <span className={`text-[24px] sm:text-[26px] font-bold tabular-nums block mt-1 ${utilText}`}>
              {hideAmounts ? '••%' : `${utilPct}%`}
            </span>
          </div>
        </div>

        <div className="w-full h-2.5 rounded-full bg-slate-950 overflow-hidden">
          <div
            className={`h-full rounded-full transition-all ${utilColor}`}
            style={{ width: `${Math.min(100, Math.max(0, utilPct))}%` }}
          />
        </div>

        {summary.incomplete_portfolio_coverage && summary.incomplete_coverage_note && (
          <div className="rounded-xl bg-amber-500/10 border border-amber-500/25 px-3.5 py-2.5 text-[13px] text-amber-100 flex items-start gap-2">
            <Info className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <span>{summary.incomplete_coverage_note}</span>
          </div>
        )}
      </section>
      )}

      {/* Search, Sort & Filter Toolbar */}
      <section className="space-y-3">
        <div className="flex flex-col sm:flex-row gap-3">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search by bank, card product, nickname, or last 4 digits..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full bg-slate-900 border border-slate-800 rounded-xl pl-10 pr-4 py-2.5 text-[14px] text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
            />
          </div>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            aria-label="Sort cards"
            className="bg-slate-900 border border-slate-800 rounded-xl px-3.5 py-2.5 text-[14px] text-white focus:outline-none focus:border-blue-500 min-h-[44px]"
          >
            <option value="due_asc">Sort: Earliest Payment Due</option>
            <option value="balance_desc">Sort: Highest Balance</option>
            <option value="avail_asc">Sort: Lowest Available Credit</option>
            <option value="util_desc">Sort: Highest Utilisation</option>
            <option value="charges_desc">Sort: Highest Finance Charges</option>
            <option value="import_desc">Sort: Latest Statement Import</option>
            <option value="bank">Sort: Bank Name</option>
            <option value="name">Sort: Card Name</option>
          </select>
        </div>

        {/* Filter Pills */}
        <div className="flex flex-wrap items-center gap-2">
          {[
            { id: 'active', label: isInitialLoading ? 'All Active' : `All Active (${summary.active_cards_count ?? 0})` },
            { id: 'attention', label: 'Payments Requiring Attention' },
            { id: 'upcoming', label: 'Upcoming Payments' },
            { id: 'missing', label: 'Missing Statements' },
            { id: 'high_util', label: 'High Utilisation' },
            { id: 'zero', label: 'Zero Confirmed Balance' },
            { id: 'archived', label: isInitialLoading ? 'Archived / Closed' : `Archived / Closed (${summary.archived_cards_count ?? 0})` },
          ].map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setActiveFilter(f.id)}
              className={`min-h-[36px] px-3.5 py-1.5 rounded-xl text-[13px] font-semibold border transition ${
                activeFilter === f.id
                  ? 'bg-blue-600 text-white border-blue-500'
                  : 'bg-slate-900 text-slate-300 border-slate-800 hover:border-slate-700 hover:text-white'
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </section>

      {/* CARD VIEW OR LIST VIEW */}
      {isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5" aria-busy="true" aria-label="Loading cards">
          {[0, 1, 2].map((idx) => (
            <div
              key={idx}
              className="rounded-2xl bg-slate-900 border border-slate-800 p-5 space-y-4 animate-pulse"
            >
              <div className="h-36 w-full rounded-xl bg-slate-800/80" />
              <div className="grid grid-cols-2 gap-3">
                <div className="h-10 rounded-lg bg-slate-800/70" />
                <div className="h-10 rounded-lg bg-slate-800/70" />
              </div>
              <div className="h-2.5 w-full rounded-full bg-slate-800" />
            </div>
          ))}
        </div>
      ) : sortedCards.length === 0 ? (
        <div className="py-12 text-center bg-slate-900 border border-slate-800 rounded-2xl text-[15px] text-slate-400">
          No cards match this filter.
        </div>
      ) : viewMode === 'card' ? (
        /* CARD VIEW (3-col Desktop / 2-col Tablet / 1-col Mobile) */
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {sortedCards.map((card) => {
            const stStyle = PAYMENT_STATUS_STYLE[card.payment_status] || PAYMENT_STATUS_STYLE.upcoming;
            const cUtil = card.utilization_pct;
            const cUtilBar =
              cUtil === null ? 'bg-slate-700' : cUtil >= 75 ? 'bg-rose-500' : cUtil >= 35 ? 'bg-amber-500' : 'bg-emerald-500';
            const fullRec = rawCardsProp.find((r) => Number(r.id) === Number(card.id));
            const needsPmtConfirm =
              card.balance_known &&
              ['confirmed_overdue', 'past_due_unconfirmed', 'due_today', 'due_within_7_days', 'partially_paid'].includes(card.payment_status);

            return (
              <article
                key={card.id}
                data-card-last4={card.last4}
                className="bg-slate-900 border border-slate-800 hover:border-slate-700 rounded-2xl p-4 sm:p-5 shadow-lg flex flex-col justify-between gap-4 transition relative"
              >
                {/* Top Card Header + 3-Dot Action Menu (replaces exposed Trash delete icon!) */}
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[12px] font-semibold border ${stStyle.badge}`}
                  >
                    <span className={`w-1.5 h-1.5 rounded-full ${stStyle.dot}`} />
                    {card.payment_status_label}
                  </span>

                  <div className="relative">
                    <button
                      type="button"
                      aria-label={`Actions for ${card.display_title}`}
                      onClick={() => setOpenMenuCardId(openMenuCardId === card.id ? null : card.id)}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
                    >
                      <MoreVertical className="w-4 h-4" />
                    </button>

                    {openMenuCardId === card.id && (
                      <div className="absolute right-0 mt-1 w-52 bg-slate-950 border border-slate-700 rounded-xl shadow-2xl py-1.5 z-30 text-[13px]">
                        <button
                          type="button"
                          onClick={() => openDetails(card.id, 'overview')}
                          className="w-full px-3.5 py-2 text-left text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                        >
                          <Eye className="w-4 h-4 text-blue-400" />
                          <span>View Details</span>
                        </button>
                        {onOpenImportForCard && (
                          <button
                            type="button"
                            onClick={() => {
                              setOpenMenuCardId(null);
                              onOpenImportForCard(card.id);
                            }}
                            className="w-full px-3.5 py-2 text-left text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                          >
                            <UploadCloud className="w-4 h-4 text-emerald-400" />
                            <span>Import Statement</span>
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            setOpenMenuCardId(null);
                            if (onSelectCard) onSelectCard(card.id);
                          }}
                          className="w-full px-3.5 py-2 text-left text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                        >
                          <Receipt className="w-4 h-4 text-slate-400" />
                          <span>View Transactions</span>
                        </button>
                        {onEditCard && (
                          <button
                            type="button"
                            onClick={() => {
                              setOpenMenuCardId(null);
                              onEditCard(fullRec || card);
                            }}
                            className="w-full px-3.5 py-2 text-left text-slate-200 hover:bg-slate-800 flex items-center gap-2"
                          >
                            <Edit2 className="w-4 h-4 text-slate-400" />
                            <span>Edit Card</span>
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleQuickArchiveToggle(card)}
                          className="w-full px-3.5 py-2 text-left text-amber-300 hover:bg-slate-800 flex items-center gap-2"
                        >
                          <Archive className="w-4 h-4" />
                          <span>{card.card_status === 'active' ? 'Archive Card' : 'Restore Card'}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => openDetails(card.id, 'settings')}
                          className="w-full px-3.5 py-2 text-left text-rose-400 hover:bg-rose-950/50 flex items-center gap-2 border-t border-slate-800 mt-1 pt-2"
                        >
                          <Trash2 className="w-4 h-4" />
                          <span>Delete Permanently...</span>
                        </button>
                      </div>
                    )}
                  </div>
                </div>

                {/* Colourful Virtual Card Face (Clickable -> Card Details) */}
                <CreditCardVisual
                  card={card}
                  hideAmounts={hideAmounts}
                  onClick={() => openDetails(card.id, 'overview')}
                />

                {/* Clean Essential Info Below Card */}
                <div className="space-y-3 text-[13px]">
                  {/* Utilisation Progress Bar */}
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-slate-400">
                      <span>
                        Limit: <strong className="font-mono text-slate-200">{formatAed(card.credit_limit_aed, hideAmounts, { decimals: 0 })}</strong>
                      </span>
                      <span className="font-mono font-bold text-white">
                        {!card.balance_known ? 'Unknown' : hideAmounts ? '••%' : `${cUtil}%`}
                      </span>
                    </div>
                    <div className="w-full h-1.5 rounded-full bg-slate-950 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${cUtilBar}`}
                        style={{ width: `${cUtil !== null ? Math.min(100, cUtil) : 0}%` }}
                      />
                    </div>
                    {(card.shared_limit_group || card.is_supplementary) && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                        {card.shared_limit_group && (
                          <span className="text-[11px] font-medium text-blue-300 bg-blue-500/10 border border-blue-500/20 px-2 py-0.5 rounded-md">
                            Shared: {card.shared_limit_group}
                          </span>
                        )}
                        {card.is_supplementary && (
                          <span className="text-[11px] font-medium text-purple-300 bg-purple-500/10 border border-purple-500/20 px-2 py-0.5 rounded-md">
                            Supplementary
                          </span>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Key Metrics Grid */}
                  <div className="grid grid-cols-2 gap-2.5 pt-1">
                    <div>
                      <span className="text-slate-400 block text-[12px]">Available Credit</span>
                      <span className="font-mono font-bold text-emerald-400">
                        {card.balance_known ? formatAed(card.available_credit_aed, hideAmounts) : 'Awaiting statement'}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[12px]">Statement Due</span>
                      <span className="font-mono font-bold text-amber-300">
                        {card.balance_known && card.remaining_statement_due_aed !== null
                          ? formatAed(card.remaining_statement_due_aed, hideAmounts)
                          : 'Awaiting statement'}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[12px]">
                        {card.spend_this_month_aed !== null ? 'Spend This Month' : 'Latest Statement Spend'}
                      </span>
                      <span className="font-mono font-semibold text-white">
                        {card.spend_this_month_aed !== null
                          ? formatAed(card.spend_this_month_aed, hideAmounts)
                          : card.latest_statement_spending_aed !== null
                          ? formatAed(card.latest_statement_spending_aed, hideAmounts)
                          : card.spending_state_label}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[12px]">Due Date</span>
                      <span className="font-semibold text-slate-200">
                        {card.dates?.payment_due_date
                          ? formatReadableDate(card.dates.payment_due_date)
                          : card.balance_known
                          ? formatReadableDate(card.dates?.expected_next_payment_date)
                          : 'Awaiting statement'}
                      </span>
                    </div>
                  </div>
                </div>

                {/* Two Prominent Actions */}
                <div className="flex items-center gap-2 pt-2 border-t border-slate-800">
                  {!card.balance_known && onOpenImportForCard ? (
                    <button
                      type="button"
                      onClick={() => onOpenImportForCard(card.id)}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[13px] font-semibold transition"
                    >
                      <UploadCloud className="w-4 h-4" />
                      <span>Import First Statement</span>
                    </button>
                  ) : card.manual_confirmation ? (
                    <button
                      type="button"
                      disabled={busyCardId === card.id}
                      onClick={() => handleUndoPayment(card)}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[13px] font-semibold transition"
                    >
                      <RotateCcw className="w-4 h-4" />
                      <span>Undo Paid</span>
                    </button>
                  ) : needsPmtConfirm ? (
                    <button
                      type="button"
                      disabled={busyCardId === card.id}
                      onClick={() => handleConfirmPayment(card)}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3 py-2 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/35 text-emerald-300 text-[13px] font-semibold transition"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      <span>Confirm Payment</span>
                    </button>
                  ) : null}

                  <button
                    type="button"
                    onClick={() => openDetails(card.id, 'overview')}
                    className="flex-1 inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-[13px] font-semibold transition"
                  >
                    <span>View Details</span>
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        /* LIST VIEW (Compact Multi-Card Comparison Table with Responsive Contained Scroll) */
        <div className="bg-slate-900 border border-slate-800 rounded-2xl shadow-lg overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="bg-slate-950/70 text-slate-400 border-b border-slate-800 text-[11px] uppercase tracking-wider">
                <tr>
                  <th className="px-3 py-3">Card</th>
                  <th className="px-3 py-3 text-right">Outstanding Balance</th>
                  <th className="px-3 py-3 text-right">Available Credit</th>
                  <th className="px-3 py-3 text-right">Utilisation</th>
                  <th className="px-3 py-3 text-right">Statement Due</th>
                  <th className="px-3 py-3">Due Date</th>
                  <th className="px-3 py-3">Payment Status</th>
                  <th className="px-3 py-3 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {sortedCards.map((card) => {
                  const stStyle = PAYMENT_STATUS_STYLE[card.payment_status] || PAYMENT_STATUS_STYLE.upcoming;
                  return (
                    <tr
                      key={card.id}
                      onClick={() => openDetails(card.id, 'overview')}
                      className="hover:bg-slate-800/40 cursor-pointer transition"
                    >
                      <td className="px-3 py-3">
                        <div className="font-bold text-white leading-snug">
                          {card.display_title}{' '}
                          <span className="font-mono text-slate-400 text-[12px]">•••• {card.last4}</span>
                        </div>
                        {card.shared_limit_group && (
                          <span className="text-[11px] text-blue-300">Shared: {card.shared_limit_group}</span>
                        )}
                      </td>
                      <td className="px-3 py-3 text-right font-mono font-bold text-white whitespace-nowrap">
                        {card.balance_known ? formatAed(card.outstanding_balance_aed, hideAmounts) : 'Unknown'}
                      </td>
                      <td className="px-3 py-3 text-right font-mono font-semibold text-emerald-400 whitespace-nowrap">
                        {card.balance_known ? formatAed(card.available_credit_aed, hideAmounts) : 'Awaiting'}
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-slate-200 whitespace-nowrap">
                        {!card.balance_known ? '—' : hideAmounts ? '••%' : `${card.utilization_pct}%`}
                      </td>
                      <td className="px-3 py-3 text-right font-mono font-semibold text-amber-300 whitespace-nowrap">
                        {card.balance_known && card.remaining_statement_due_aed !== null
                          ? formatAed(card.remaining_statement_due_aed, hideAmounts)
                          : 'Awaiting'}
                      </td>
                      <td className="px-3 py-3 text-slate-300 whitespace-nowrap">
                        {card.dates?.payment_due_date
                          ? formatReadableDate(card.dates.payment_due_date)
                          : '—'}
                      </td>
                      <td className="px-3 py-3 whitespace-nowrap">
                        <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-semibold border ${stStyle.badge}`}>
                          <span className={`w-1.5 h-1.5 rounded-full ${stStyle.dot}`} />
                          {card.payment_status_label}
                        </span>
                      </td>
                      <td className="px-3 py-3 text-right whitespace-nowrap">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            openDetails(card.id, 'overview');
                          }}
                          className="text-[12px] font-semibold text-blue-400 hover:text-blue-300"
                        >
                          Open
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Statement Coverage Calendar Matrix */}
      <section className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-lg space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[18px] sm:text-[19px] font-bold text-white flex items-center gap-2">
              <Calendar className="w-5 h-5 text-blue-400" />
              <span>Statement Coverage Calendar</span>
            </h2>
            <p className="text-[13px] text-slate-400 mt-0.5">
              Click any Missing statement cell to jump straight to Import Statement for that card.
            </p>
          </div>
          <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-1">
            {[6, 12].map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setCoverageMonths(m)}
                className={`px-3 py-1 rounded-lg text-[13px] font-semibold transition ${
                  coverageMonths === m ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Last {m} Months
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead className="text-slate-400 border-b border-slate-800 text-[12px]">
              <tr>
                <th className="py-2.5 pr-4 font-semibold">Card</th>
                {matrix.columns.map((col) => (
                  <th key={col.key} className="py-2.5 px-2 text-center font-semibold whitespace-nowrap">
                    {col.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {matrix.rows.map((row) => (
                <tr key={row.card_id}>
                  <td className="py-2.5 pr-4 whitespace-nowrap font-semibold text-slate-200">
                    {row.card_title} <span className="font-mono text-slate-500 text-[12px]">(*{row.last4})</span>
                  </td>
                  {row.cells.map((cell) => {
                    const st = MATRIX_STATE_STYLE[cell.state] || MATRIX_STATE_STYLE.not_applicable;
                    const clickable = cell.state === 'missing' && Boolean(onOpenImportForCard);
                    return (
                      <td key={cell.month_key} className="py-2 px-1.5 text-center whitespace-nowrap">
                        <button
                          type="button"
                          disabled={!clickable}
                          onClick={() => clickable && onOpenImportForCard(row.card_id)}
                          title={`${row.card_title} — ${cell.month_label}: ${st.label}`}
                          className={`px-2 py-1 rounded-lg text-[11px] font-semibold border transition ${st.cls}`}
                        >
                          {st.label}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 5-Tab Card Details Modal */}
      <CardDetailsModal
        cardId={detailsModal.cardId}
        initialTab={detailsModal.tab}
        isOpen={detailsModal.open}
        onClose={() => setDetailsModal({ open: false, cardId: null, tab: 'overview' })}
        categories={categories}
        hideAmounts={hideAmounts}
        onEditCard={onEditCard}
        onOpenImportForCard={onOpenImportForCard}
        onOpenCashback={onOpenCashback}
        onRefreshPortfolio={async () => {
          await loadPortfolio();
          if (onCardsUpdated) await onCardsUpdated();
        }}
        fullCardRecord={rawCardsProp.find((r) => Number(r.id) === Number(detailsModal.cardId))}
      />
    </div>
  );
}
