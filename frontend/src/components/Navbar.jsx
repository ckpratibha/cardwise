import React, { useState, useRef, useEffect } from 'react';
import {
  UploadCloud,
  Plus,
  ChevronDown,
  Bell,
  BellRing,
  CheckCircle2,
  CalendarPlus,
  AlertTriangle,
  Menu,
  Eye,
  EyeOff,
} from 'lucide-react';
import { downloadPaymentReminderICS } from '../utils/reminders';
import { formatAed } from '../utils/dateRange';

export default function Navbar({
  cards = [],
  cardsLoaded = true,
  selectedCardId,
  setSelectedCardId,
  onOpenImport,
  onOpenAddCard,
  onToggleMobileMenu,
  activeTab,
  reminders = [],
  reminderDays = 7,
  onUpdateReminderDays,
  onMarkReminderPaid,
  notificationPermission = 'default',
  onRequestNotificationPermission,
  hideAmounts = false,
  onToggleHideAmounts,
}) {
  const [isBellOpen, setIsBellOpen] = useState(false);
  const [customDaysInput, setCustomDaysInput] = useState(String(reminderDays));
  const [isSavingDays, setIsSavingDays] = useState(false);
  const bellRef = useRef(null);

  useEffect(() => {
    setCustomDaysInput(String(reminderDays));
  }, [reminderDays]);

  const applyReminderDays = async (daysVal) => {
    if (!onUpdateReminderDays) return;
    const parsed = Math.max(1, Math.min(30, parseInt(daysVal, 10) || 7));
    setIsSavingDays(true);
    try {
      await onUpdateReminderDays(parsed);
    } catch (err) {
      alert(err.message || 'Failed to save reminder days');
    } finally {
      setIsSavingDays(false);
    }
  };

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (bellRef.current && !bellRef.current.contains(e.target)) {
        setIsBellOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const pageTitles = {
    dashboard: 'Financial Overview',
    cards: 'My Cards',
    import: 'Import Statements',
    transactions: 'Transactions',
    finance: 'Balances & Bank Charges',
    insights: 'Savings & Insights',
    cashback: 'Cashback Optimiser',
    analytics: 'Analytics & Trends',
    rules: 'Budgets & Reminders',
    admin_rewards: 'Reward Rules Admin',
  };

  const urgentCount = reminders.length;

  return (
    <header className="h-16 bg-slate-900/85 backdrop-blur-md border-b border-slate-800 px-3 sm:px-6 flex items-center justify-between gap-2 sticky top-0 z-40">
      <div className="flex items-center gap-2 min-w-0">
        {onToggleMobileMenu && (
          <button
            type="button"
            onClick={onToggleMobileMenu}
            aria-label="Open navigation menu"
            className="lg:hidden inline-flex items-center justify-center min-w-[40px] min-h-[40px] rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 transition shrink-0"
          >
            <Menu className="w-5 h-5" />
          </button>
        )}
        <h2 className="text-sm sm:text-lg font-bold text-white tracking-tight truncate">
          {pageTitles[activeTab] || 'Dashboard'}
        </h2>
      </div>

      <div className="flex items-center gap-2 sm:gap-3 shrink-0">
        {/* Card Selector Filter */}
        <div className="relative hidden md:block">
          <select
            value={selectedCardId || ''}
            onChange={(e) => setSelectedCardId(e.target.value ? Number(e.target.value) : null)}
            className="appearance-none bg-slate-800 border border-slate-700 hover:border-slate-600 rounded-xl px-4 py-2 pr-9 text-xs font-semibold text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer transition shadow-sm max-w-[200px]"
          >
            <option value="">
              {cardsLoaded ? `All Cards (${cards.length})` : 'Loading cards...'}
            </option>
            {cards.map((c) => (
              <option key={c.id} value={c.id}>
                {c.bank} - {c.name} (*{c.last4})
              </option>
            ))}
          </select>
          <ChevronDown className="w-3.5 h-3.5 text-slate-400 absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none" />
        </div>

        {/* Financial Privacy Toggle (Hide / Show AED amounts) */}
        {onToggleHideAmounts && (
          <button
            type="button"
            onClick={onToggleHideAmounts}
            aria-label={hideAmounts ? 'Show financial amounts' : 'Hide financial amounts'}
            title={hideAmounts ? 'Show AED amounts' : 'Hide AED amounts (Privacy Mode)'}
            className={`inline-flex items-center justify-center gap-1.5 min-w-[40px] min-h-[40px] px-2.5 rounded-xl border text-xs font-semibold transition ${
              hideAmounts
                ? 'bg-indigo-500/20 border-indigo-400/40 text-indigo-300'
                : 'bg-slate-800 border-slate-700 text-slate-300 hover:text-white hover:bg-slate-700'
            }`}
          >
            {hideAmounts ? <EyeOff className="w-4 h-4 shrink-0" /> : <Eye className="w-4 h-4 shrink-0" />}
            <span className="hidden xl:inline">{hideAmounts ? 'Hidden' : 'Privacy'}</span>
          </button>
        )}

        {/* 7-Day Payment Reminders Bell */}
        <div className="relative" ref={bellRef}>
          <button
            type="button"
            onClick={() => setIsBellOpen((prev) => !prev)}
            className={`relative p-2 rounded-xl border transition ${
              urgentCount > 0
                ? 'bg-amber-500/15 border-amber-500/35 text-amber-300 hover:bg-amber-500/25'
                : 'bg-slate-800 border-slate-700 text-slate-300 hover:text-white hover:bg-slate-700'
            }`}
            title={`Payment Due Reminders (${reminderDays} ${reminderDays === 1 ? 'day' : 'days'} before due date)`}
          >
            {urgentCount > 0 ? <BellRing className="w-4 h-4" /> : <Bell className="w-4 h-4" />}
            {urgentCount > 0 && (
              <span className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-rose-500 text-white text-[10px] font-black flex items-center justify-center shadow">
                {urgentCount}
              </span>
            )}
          </button>

          {isBellOpen && (
            <div className="absolute right-0 mt-2 w-96 max-w-[92vw] bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl overflow-hidden z-50">
              <div className="px-4 py-3 bg-slate-800/70 border-b border-slate-800 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <h4 className="text-xs font-bold text-white uppercase tracking-wider">
                      Payment Reminders ({reminderDays}-Day Alert)
                    </h4>
                    <p className="text-[11px] text-slate-400">
                      Cards due within the next {reminderDays} {reminderDays === 1 ? 'day' : 'days'}
                    </p>
                  </div>
                  {cards.length > 0 && (
                    <button
                      type="button"
                      onClick={() => downloadPaymentReminderICS(cards, reminderDays)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[10px] font-semibold text-blue-300 transition"
                      title={`Export all card due dates with ${reminderDays}-day calendar alarms (.ics)`}
                    >
                      <CalendarPlus className="w-3 h-3" />
                      <span>All .ics</span>
                    </button>
                  )}
                </div>

                {/* Customizable Reminder Lead Time Picker */}
                {onUpdateReminderDays && (
                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-700/60">
                    <span className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider shrink-0">
                      Alert Before:
                    </span>
                    <div className="flex items-center gap-1 flex-wrap justify-end">
                      {[1, 3, 5, 7, 10, 14].map((d) => (
                        <button
                          key={d}
                          type="button"
                          disabled={isSavingDays}
                          onClick={() => applyReminderDays(d)}
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold transition ${
                            reminderDays === d
                              ? 'bg-amber-500 text-slate-950'
                              : 'bg-slate-900 hover:bg-slate-700 text-slate-300 border border-slate-700'
                          }`}
                        >
                          {d}d
                        </button>
                      ))}
                      <input
                        type="number"
                        min={1}
                        max={30}
                        value={customDaysInput}
                        onChange={(e) => setCustomDaysInput(e.target.value)}
                        onBlur={() => {
                          if (Number(customDaysInput) !== reminderDays) {
                            applyReminderDays(customDaysInput);
                          }
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.preventDefault();
                            applyReminderDays(customDaysInput);
                          }
                        }}
                        className="w-11 bg-slate-950 border border-slate-700 rounded px-1.5 py-0.5 text-[10px] font-mono text-white text-center focus:outline-none focus:border-amber-400"
                        title="Custom days (1–30)"
                      />
                    </div>
                  </div>
                )}
              </div>

              <div className="max-h-80 overflow-y-auto divide-y divide-slate-800">
                {reminders.length === 0 ? (
                  <div className="p-6 text-center space-y-1.5">
                    <CheckCircle2 className="w-6 h-6 text-emerald-400 mx-auto" />
                    <p className="text-xs font-semibold text-slate-200">
                      No payments due in the next {reminderDays} {reminderDays === 1 ? 'day' : 'days'}
                    </p>
                    <p className="text-[11px] text-slate-400">
                      You will be alerted automatically when any card is within {reminderDays}{' '}
                      {reminderDays === 1 ? 'day' : 'days'} of its due date.
                    </p>
                  </div>
                ) : (
                  reminders.map((r) => {
                    const countdownText =
                      r.daysLeft < 0
                        ? `${Math.abs(r.daysLeft)}d overdue`
                        : r.daysLeft === 0
                        ? 'Due Today'
                        : r.daysLeft === 1
                        ? 'Due Tomorrow'
                        : `Due in ${r.daysLeft} days`;

                    return (
                      <div key={r.cycleKey} className="p-3.5 hover:bg-slate-800/40 transition space-y-2">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedCardId(r.cardId);
                                setIsBellOpen(false);
                              }}
                              className="text-xs font-bold text-white hover:text-blue-400 transition text-left truncate block"
                            >
                              {r.bank} - {r.cardName} <span className="text-slate-400 font-mono">(*{r.last4})</span>
                            </button>
                            <div className="flex items-center gap-1.5 mt-1">
                              <span
                                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-bold border ${
                                  r.daysLeft <= 0
                                    ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
                                    : 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                                }`}
                              >
                                <AlertTriangle className="w-2.5 h-2.5" />
                                {countdownText}
                              </span>
                              <span className="text-[11px] text-slate-400 font-mono">
                                {r.dueDateFormatted}
                              </span>
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <span className="block text-[9px] uppercase font-bold text-slate-400">
                              Total Due
                            </span>
                            <span className="text-xs font-mono font-black text-white">
                              {formatAed(r.amountDue, hideAmounts)}
                            </span>
                          </div>
                        </div>

                        <div className="flex items-center justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => downloadPaymentReminderICS([r], reminderDays)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[10px] font-semibold text-slate-300 hover:text-white transition"
                            title={`Add ${reminderDays}-day reminder to your calendar (.ics)`}
                          >
                            <CalendarPlus className="w-3 h-3 text-blue-400" />
                            <span>Add to Calendar</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => onMarkReminderPaid && onMarkReminderPaid(r.cardId, r.dueDate)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/30 text-[10px] font-bold text-emerald-300 transition"
                          >
                            <CheckCircle2 className="w-3 h-3" />
                            <span>Mark Paid</span>
                          </button>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>

              {/* Desktop Notification Permission Footer */}
              {'Notification' in window && (
                <div className="px-4 py-2.5 bg-slate-950/70 border-t border-slate-800 flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-slate-400">Desktop notifications:</span>
                  {notificationPermission === 'granted' ? (
                    <span className="text-emerald-400 font-semibold flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Enabled
                    </span>
                  ) : notificationPermission === 'denied' ? (
                    <span className="text-rose-400 font-semibold">Blocked in browser</span>
                  ) : (
                    <button
                      type="button"
                      onClick={onRequestNotificationPermission}
                      className="px-2.5 py-1 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-semibold text-[10px] transition"
                    >
                      Enable Desktop Alerts
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Quick Action: Import Statement (hidden on mobile where Bottom Nav has Import) */}
        <button
          onClick={onOpenImport}
          aria-label="Import Statement"
          className="hidden sm:flex items-center gap-1.5 min-h-[40px] px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-500/20 transition active:scale-95 whitespace-nowrap"
        >
          <UploadCloud className="w-4 h-4 shrink-0" />
          <span>Import Statement</span>
        </button>

        {/* Quick Action: Add Card */}
        <button
          onClick={onOpenAddCard}
          aria-label="Add Card"
          className="flex items-center justify-center gap-1.5 min-w-[40px] min-h-[40px] px-2.5 sm:px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition active:scale-95 whitespace-nowrap"
        >
          <Plus className="w-4 h-4 text-blue-400 shrink-0" />
          <span className="hidden sm:inline">Add Card</span>
        </button>
      </div>
    </header>
  );
}
