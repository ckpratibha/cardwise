import React, { useEffect, useState } from 'react';
import {
  BellRing,
  Mail,
  Calendar,
  CheckCircle2,
  Copy,
  Check,
  ExternalLink,
  Download,
  ShieldCheck,
  AlertCircle,
  AlertTriangle,
  Eye,
  EyeOff,
  Send,
} from 'lucide-react';
import { api } from '../services/api';

const PRESET_DAYS = [1, 3, 7, 10];

function buildGoogleCalendarSingleEventUrl(ob, reminderDays) {
  if (!ob?.statement_due_date) return 'https://calendar.google.com/calendar/u/0/r/eventedit';
  const due = new Date(`${ob.statement_due_date}T00:00:00`);
  if (Number.isNaN(due.getTime())) return 'https://calendar.google.com/calendar/u/0/r/eventedit';
  const rem = new Date(due);
  rem.setDate(rem.getDate() - Math.max(1, Math.min(30, Number(reminderDays || 7))));
  const next = new Date(rem);
  next.setDate(next.getDate() + 1);
  const fmt = (d) =>
    `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
  const cardLabel =
    ob.bank && !String(ob.card_name || '').toLowerCase().includes(ob.bank.toLowerCase())
      ? `${ob.bank} ${ob.card_name}`
      : ob.card_name || ob.bank || 'Credit Card';
  const title = `CardWise Payment Reminder - ${cardLabel} (ending ${ob.last4})`;
  const details = `Payment due on ${ob.statement_due_date} (UAE time). Open CardWise to review details.`;
  const params = new URLSearchParams({
    action: 'TEMPLATE',
    text: title,
    dates: `${fmt(rem)}/${fmt(next)}`,
    details,
    ctz: 'Asia/Dubai',
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

function formatReadableDate(iso) {
  if (!iso) return '—';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

function ToggleSwitch({ checked, onChange, label, disabled = false }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50 ${
        checked ? 'bg-blue-600' : 'bg-slate-700'
      }`}
    >
      <span
        className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
          checked ? 'translate-x-6' : 'translate-x-1'
        }`}
      />
    </button>
  );
}

export default function PaymentRemindersSection({
  user,
  reminderDays = 7,
  onUpdateReminderDays,
  onPreferencesUpdated,
  onOpenAccountSettings,
}) {
  const [remStatus, setRemStatus] = useState(null);
  const [inboundStatus, setInboundStatus] = useState(null);
  const [masterEnabled, setMasterEnabled] = useState(true);
  const [leadDays, setLeadDays] = useState(reminderDays);
  const [selectedDaysList, setSelectedDaysList] = useState([reminderDays]);
  const [showCustomInput, setShowCustomInput] = useState(!PRESET_DAYS.includes(reminderDays));
  const [customDaysInput, setCustomDaysInput] = useState(String(reminderDays));

  const [inAppEnabled, setInAppEnabled] = useState(user?.in_app_reminders_enabled ?? true);
  const [emailEnabled, setEmailEnabled] = useState(user?.email_reminders_enabled ?? false);
  const [calendarEnabled, setCalendarEnabled] = useState(user?.calendar_reminders_enabled ?? false);
  const [calendarProvider, setCalendarProvider] = useState(user?.preferred_calendar_provider || '');
  const [calendarMode, setCalendarMode] = useState('subscribe');
  const [selectedCardId, setSelectedCardId] = useState('');
  const [showRawUrl, setShowRawUrl] = useState(false);

  const [isSaving, setIsSaving] = useState(false);
  const [savedToast, setSavedToast] = useState('');
  const [copiedKey, setCopiedKey] = useState('');
  const [isSendingEmail, setIsSendingEmail] = useState(false);
  const [emailDispatchMsg, setEmailDispatchMsg] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    Promise.all([
      api.getRemindersStatus().catch(() => null),
      api.getInboundStatus().catch(() => null),
    ]).then(([rs, inb]) => {
      if (!active) return;
      if (rs) {
        setRemStatus(rs);
        setMasterEnabled(rs.reminders_master_enabled ?? true);
        const ld = rs.reminder_days_before ?? reminderDays;
        setLeadDays(ld);
        setSelectedDaysList(rs.reminder_days_list?.length ? rs.reminder_days_list : [ld]);
        setShowCustomInput(!PRESET_DAYS.includes(ld));
        setCustomDaysInput(String(ld));
        setInAppEnabled(Boolean(rs.in_app_reminders_enabled));
        setEmailEnabled(Boolean(rs.email_reminders_enabled));
        setCalendarEnabled(Boolean(rs.calendar_reminders_enabled));
        setCalendarProvider(rs.preferred_calendar_provider || '');
        if (rs.obligations?.length > 0) {
          setSelectedCardId(String(rs.obligations[0].card_id));
        }
      }
      if (inb) setInboundStatus(inb);
    });
    return () => {
      active = false;
    };
  }, []);

  const flashSaved = (msg) => {
    setSavedToast(msg);
    setTimeout(() => setSavedToast(''), 2600);
  };

  const refreshStatus = async () => {
    const rs = await api.getRemindersStatus().catch(() => null);
    if (rs) setRemStatus(rs);
  };

  const persistUserPrefs = async (patch, successText = 'Reminder preference saved') => {
    setIsSaving(true);
    setError('');
    try {
      const updated = await api.updatePreferences(patch);
      if (patch.reminder_days_before && onUpdateReminderDays) {
        onUpdateReminderDays(patch.reminder_days_before, { skipApi: true });
      }
      if (onPreferencesUpdated) onPreferencesUpdated(updated);
      await refreshStatus();
      flashSaved(successText);
    } catch (err) {
      setError(err.message || 'Could not save reminder preference.');
    } finally {
      setIsSaving(false);
    }
  };

  const handleToggleMaster = async (nextVal) => {
    setMasterEnabled(nextVal);
    setIsSaving(true);
    setError('');
    try {
      await api.updateBudgetPreferences({ reminders_master_enabled: nextVal });
      await refreshStatus();
      flashSaved(nextVal ? 'Payment reminders turned ON' : 'Payment reminders turned OFF');
    } catch (err) {
      setError(err.message || 'Could not update reminder status');
    } finally {
      setIsSaving(false);
    }
  };

  const handleSelectPresetDays = async (days) => {
    const clamped = Math.max(1, Math.min(30, parseInt(days, 10) || 7));
    setShowCustomInput(false);
    setLeadDays(clamped);
    setSelectedDaysList([clamped]);
    setCustomDaysInput(String(clamped));
    await api.updateBudgetPreferences({ reminder_days_list: [clamped] }).catch(() => {});
    await persistUserPrefs(
      { reminder_days_before: clamped },
      `Preference saved: ${clamped} ${clamped === 1 ? 'day' : 'days'} before due date`
    );
  };

  const handleSaveCustomDays = async (e) => {
    e.preventDefault();
    const clamped = Math.max(1, Math.min(30, parseInt(customDaysInput, 10) || 7));
    setLeadDays(clamped);
    setSelectedDaysList([clamped]);
    setCustomDaysInput(String(clamped));
    await api.updateBudgetPreferences({ reminder_days_list: [clamped] }).catch(() => {});
    await persistUserPrefs(
      { reminder_days_before: clamped },
      `Preference saved: ${clamped} ${clamped === 1 ? 'day' : 'days'} before due date`
    );
  };

  const handleToggleChannel = (field, nextVal) => {
    if (field === 'in_app_reminders_enabled') setInAppEnabled(nextVal);
    if (field === 'email_reminders_enabled') setEmailEnabled(nextVal);
    if (field === 'calendar_reminders_enabled') setCalendarEnabled(nextVal);
    persistUserPrefs({ [field]: nextVal });
  };

  const handleSelectCalendarProvider = (prov) => {
    setCalendarProvider(prov);
    persistUserPrefs({ preferred_calendar_provider: prov }, 'Calendar provider saved');
  };

  const handleCopyLink = (key) => {
    const url = inboundStatus?.calendar_feed_url;
    if (!url) return;
    navigator.clipboard?.writeText(url);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(''), 2500);
  };

  const handleCopyAndOpenCalendar = (providerKey) => {
    const url = inboundStatus?.calendar_feed_url;
    if (!url) return;
    handleCopyLink(providerKey);
    if (providerKey === 'google') {
      window.open('https://calendar.google.com/calendar/u/0/r/settings/addbyurl', '_blank', 'noopener,noreferrer');
    } else if (providerKey === 'outlook') {
      window.open('https://outlook.live.com/calendar/0/addcalendar', '_blank', 'noopener,noreferrer');
    }
  };

  const handleSendDueEmailsNow = async () => {
    setIsSendingEmail(true);
    setEmailDispatchMsg('');
    setError('');
    try {
      const res = await api.dispatchDueEmailReminders();
      if (res.sent_count > 0) {
        setEmailDispatchMsg(
          res.email_delivery_configured
            ? `Sent ${res.sent_count} reminder ${res.sent_count === 1 ? 'email' : 'emails'} to ${remStatus?.masked_email || 'your email'} (amounts hidden).`
            : `Prepared ${res.sent_count} test reminder ${res.sent_count === 1 ? 'email' : 'emails'} (email delivery is not configured on this local server).`
        );
      } else if (res.skipped_duplicate_count > 0) {
        setEmailDispatchMsg('A reminder was already sent for your current upcoming payments (duplicates prevented).');
      } else {
        setEmailDispatchMsg('No unsettled cards are currently inside your reminder window.');
      }
    } catch (err) {
      setError(err.message || 'Could not send due email reminders.');
    } finally {
      setIsSendingEmail(false);
    }
  };

  const obligations = remStatus?.obligations || [];
  const nextPreview = remStatus?.next_scheduled_reminder || null;
  const selectedObligation = obligations.find((o) => String(o.card_id) === String(selectedCardId)) || obligations[0] || null;
  const calUrl = inboundStatus?.calendar_feed_url || '';
  const appleWebcalUrl = calUrl ? calUrl.replace(/^https?:\/\//i, 'webcal://') : '';

  return (
    <section id="payment-reminders" className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-xl space-y-6">
      {/* Master ON/OFF Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-800">
        <div className="flex items-start gap-3 min-w-0">
          <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-300 shrink-0">
            <BellRing className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg sm:text-xl font-bold text-white">Payment Reminders</h2>
              <span
                className={`text-xs font-bold px-2.5 py-0.5 rounded-full ${
                  masterEnabled
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                    : 'bg-slate-800 text-slate-400 border border-slate-700'
                }`}
              >
                {masterEnabled ? 'ON' : 'OFF'}
              </span>
              {savedToast && (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-blue-500/15 border border-blue-500/30 text-blue-300 text-xs font-semibold">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  {savedToast}
                </span>
              )}
            </div>
            <p className="text-sm text-slate-400 mt-0.5">
              Choose when and how CardWise reminds you before a card payment is due (UAE time). Reminders stop automatically once a payment is confirmed.
            </p>
          </div>
        </div>

        <ToggleSwitch
          checked={masterEnabled}
          onChange={handleToggleMaster}
          disabled={isSaving}
          label="Toggle all payment reminders"
        />
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-sm flex items-start gap-2">
          <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {!masterEnabled ? (
        <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-5 text-sm text-slate-400">
          Payment reminders are turned off. Turn the switch above back ON anytime to resume due-date alerts.
        </div>
      ) : (
        <>
          {/* Next Scheduled Reminder Preview */}
          <div className="rounded-2xl bg-slate-950/75 border border-slate-800 p-4 sm:p-5 space-y-2.5">
            <div className="text-xs font-bold uppercase tracking-wider text-blue-300">
              Next Scheduled Reminder Preview
            </div>
            {nextPreview ? (
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="space-y-1">
                  <div className="text-base font-bold text-white">
                    {nextPreview.card_label}{' '}
                    <span className="text-sm font-mono font-normal text-slate-400">{nextPreview.masked_last4}</span>
                  </div>
                  <div className="text-sm text-slate-300">
                    Due date: <strong>{formatReadableDate(nextPreview.due_date)}</strong> · Reminder date:{' '}
                    <strong>{formatReadableDate(nextPreview.reminder_date)}</strong>
                  </div>
                  <div className="text-xs text-slate-400">
                    Channels:{' '}
                    {nextPreview.channels?.length ? nextPreview.channels.join(', ') : 'No channel enabled yet'}
                  </div>
                </div>
                {nextPreview.needs_verification ? (
                  <div className="inline-flex items-center gap-2 px-3 py-2 rounded-xl bg-amber-500/15 border border-amber-500/30 text-xs text-amber-200 max-w-xs">
                    <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
                    <span>{nextPreview.note}</span>
                  </div>
                ) : (
                  <span className="self-start sm:self-center text-xs font-semibold px-3 py-1.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                    {nextPreview.status_label}
                  </span>
                )}
              </div>
            ) : (
              <p className="text-sm text-slate-400">
                All recorded statements are settled or have no upcoming payment due date right now.
              </p>
            )}
          </div>

          {/* 1. Reminder Timing (NO permanent duplicate custom input!) */}
          <div className="space-y-3">
            <div className="text-sm sm:text-[15px] font-semibold text-white">Remind me:</div>
            <div className="flex flex-wrap items-center gap-2">
              {PRESET_DAYS.map((d) => {
                const active = !showCustomInput && leadDays === d;
                return (
                  <button
                    key={d}
                    type="button"
                    disabled={isSaving}
                    onClick={() => handleSelectPresetDays(d)}
                    className={`min-h-[42px] px-4 py-2 rounded-xl text-sm font-semibold border transition ${
                      active
                        ? 'bg-blue-600 text-white border-blue-500 shadow-md shadow-blue-600/25'
                        : 'bg-slate-950/70 hover:bg-slate-800 text-slate-200 border-slate-700'
                    }`}
                  >
                    {d} {d === 1 ? 'day' : 'days'} before
                  </button>
                );
              })}

              <button
                type="button"
                disabled={isSaving}
                onClick={() => setShowCustomInput(true)}
                className={`min-h-[42px] px-4 py-2 rounded-xl text-sm font-semibold border transition ${
                  showCustomInput
                    ? 'bg-blue-600 text-white border-blue-500'
                    : 'bg-slate-950/70 hover:bg-slate-800 text-slate-200 border-slate-700'
                }`}
              >
                Custom
              </button>
            </div>

            {showCustomInput && (
              <form onSubmit={handleSaveCustomDays} className="flex flex-wrap items-center gap-2.5 pt-1">
                <label htmlFor="custom-rem-days" className="text-sm text-slate-300">
                  Days before due date (1–30):
                </label>
                <input
                  id="custom-rem-days"
                  type="number"
                  min={1}
                  max={30}
                  value={customDaysInput}
                  onChange={(e) => setCustomDaysInput(e.target.value)}
                  className="w-24 min-h-[40px] bg-slate-950 border border-slate-700 rounded-xl px-3 text-sm text-white text-center"
                />
                <button
                  type="submit"
                  disabled={isSaving}
                  className="min-h-[40px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold disabled:opacity-50"
                >
                  Save
                </button>
              </form>
            )}
          </div>

          {/* 2. Three Clear Notification Toggles */}
          <div className="space-y-3">
            <div className="text-sm sm:text-[15px] font-semibold text-white">How would you like to be reminded?</div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
              {/* In-App */}
              <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 flex flex-col justify-between gap-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="inline-flex items-center gap-2 text-[15px] font-bold text-white">
                      <BellRing className="w-4 h-4 text-amber-400" />
                      <span>In-app reminders</span>
                    </div>
                    <p className="text-xs sm:text-sm text-slate-400">
                      Alerts on your Dashboard and notification bell.
                    </p>
                  </div>
                  <ToggleSwitch
                    checked={inAppEnabled}
                    onChange={(v) => handleToggleChannel('in_app_reminders_enabled', v)}
                    disabled={isSaving}
                    label="Enable in-app reminders"
                  />
                </div>
                <div className="text-xs font-semibold text-emerald-400">
                  {inAppEnabled ? 'Active in CardWise' : 'Turned off'}
                </div>
              </div>

              {/* Email */}
              <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 flex flex-col justify-between gap-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="inline-flex items-center gap-2 text-[15px] font-bold text-white">
                      <Mail className="w-4 h-4 text-blue-400" />
                      <span>Email reminders</span>
                    </div>
                    <p className="text-xs sm:text-sm text-slate-400">
                      Sends to <strong className="text-slate-200">{remStatus?.masked_email || 'your account email'}</strong>. Financial amounts are hidden by default.
                    </p>
                  </div>
                  <ToggleSwitch
                    checked={emailEnabled}
                    onChange={(v) => handleToggleChannel('email_reminders_enabled', v)}
                    disabled={isSaving}
                    label="Enable email reminders"
                  />
                </div>
                {emailEnabled && (
                  <div className="space-y-1.5">
                    <button
                      type="button"
                      disabled={isSendingEmail}
                      onClick={handleSendDueEmailsNow}
                      className="min-h-[36px] px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-white inline-flex items-center gap-1.5 disabled:opacity-50"
                    >
                      <Send className="w-3.5 h-3.5 text-blue-400" />
                      <span>{isSendingEmail ? 'Checking...' : 'Check & Send Due Reminder'}</span>
                    </button>
                    {emailDispatchMsg && <p className="text-xs text-blue-300">{emailDispatchMsg}</p>}
                  </div>
                )}
              </div>

              {/* Calendar */}
              <div className="rounded-2xl bg-slate-950/70 border border-slate-800 p-4 flex flex-col justify-between gap-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="inline-flex items-center gap-2 text-[15px] font-bold text-white">
                      <Calendar className="w-4 h-4 text-emerald-400" />
                      <span>Calendar reminders</span>
                    </div>
                    <p className="text-xs sm:text-sm text-slate-400">
                      Add due dates to Google, Apple, or Outlook Calendar.
                    </p>
                  </div>
                  <ToggleSwitch
                    checked={calendarEnabled}
                    onChange={(v) => handleToggleChannel('calendar_reminders_enabled', v)}
                    disabled={isSaving}
                    label="Enable calendar reminders"
                  />
                </div>
                <div className="text-xs text-slate-400">
                  {calendarEnabled ? 'Choose your calendar provider below' : 'Turned off'}
                </div>
              </div>
            </div>
          </div>

          {/* 3. Simplified Provider-Specific Calendar Setup (Only when Calendar is ON!) */}
          {calendarEnabled && (
            <div className="rounded-2xl bg-slate-950/75 border border-slate-800 p-4 sm:p-5 space-y-4">
              <div className="space-y-2">
                <div className="text-sm font-bold text-white">Choose your calendar provider</div>
                <div className="flex flex-wrap gap-2">
                  {[
                    { id: 'google', label: 'Google Calendar' },
                    { id: 'apple', label: 'Apple Calendar' },
                    { id: 'outlook', label: 'Outlook Calendar' },
                  ].map((prov) => (
                    <button
                      key={prov.id}
                      type="button"
                      onClick={() => handleSelectCalendarProvider(prov.id)}
                      className={`min-h-[40px] px-4 py-2 rounded-xl text-sm font-semibold border transition ${
                        calendarProvider === prov.id
                          ? 'bg-emerald-600 text-white border-emerald-500'
                          : 'bg-slate-900 hover:bg-slate-800 text-slate-200 border-slate-700'
                      }`}
                    >
                      {prov.label}
                    </button>
                  ))}
                </div>
              </div>

              {calendarProvider && (
                <div className="space-y-3 pt-2 border-t border-slate-800">
                  <div className="inline-flex rounded-xl bg-slate-900 border border-slate-800 p-0.5 text-xs sm:text-sm">
                    <button
                      type="button"
                      onClick={() => setCalendarMode('subscribe')}
                      className={`px-3 py-1.5 rounded-lg font-semibold ${
                        calendarMode === 'subscribe' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      Automatic Updates
                    </button>
                    <button
                      type="button"
                      onClick={() => setCalendarMode('single')}
                      className={`px-3 py-1.5 rounded-lg font-semibold ${
                        calendarMode === 'single' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                      }`}
                    >
                      Single Card Event
                    </button>
                  </div>

                  {calendarMode === 'subscribe' ? (
                    <div className="space-y-3 text-sm text-slate-300">
                      {calendarProvider === 'google' && (
                        <>
                          <p>Copy your private link and paste it into Google Calendar under &ldquo;From URL&rdquo;.</p>
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() => handleCopyAndOpenCalendar('google')}
                              className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2"
                            >
                              {copiedKey === 'google' ? <Check className="w-4 h-4" /> : <ExternalLink className="w-4 h-4" />}
                              <span>Copy Link &amp; Open Google Calendar</span>
                            </button>
                          </div>
                        </>
                      )}
                      {calendarProvider === 'apple' && (
                        <>
                          <p>Tap below on your iPhone, iPad, or Mac to subscribe in Apple Calendar.</p>
                          <div className="flex flex-wrap gap-2">
                            {appleWebcalUrl && (
                              <a
                                href={appleWebcalUrl}
                                className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2"
                              >
                                <Calendar className="w-4 h-4" />
                                <span>Subscribe in Apple Calendar</span>
                              </a>
                            )}
                            <button
                              type="button"
                              onClick={() => handleCopyLink('apple')}
                              className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-sm font-semibold inline-flex items-center gap-2"
                            >
                              {copiedKey === 'apple' ? <Check className="w-4 h-4 text-emerald-400" /> : <Copy className="w-4 h-4" />}
                              <span>{copiedKey === 'apple' ? 'Copied' : 'Copy Link'}</span>
                            </button>
                          </div>
                        </>
                      )}
                      {calendarProvider === 'outlook' && (
                        <>
                          <p>Copy your private link and choose &ldquo;Subscribe from web&rdquo; in Outlook Calendar.</p>
                          <button
                            type="button"
                            onClick={() => handleCopyAndOpenCalendar('outlook')}
                            className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2"
                          >
                            {copiedKey === 'outlook' ? <Check className="w-4 h-4" /> : <ExternalLink className="w-4 h-4" />}
                            <span>Copy Link &amp; Open Outlook Calendar</span>
                          </button>
                        </>
                      )}

                      <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-slate-400">
                        <span className="inline-flex items-center gap-1">
                          <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                          Card balances are hidden in calendar events by default.
                        </span>
                        <button
                          type="button"
                          onClick={() => setShowRawUrl((v) => !v)}
                          className="text-blue-400 hover:text-blue-300 inline-flex items-center gap-1"
                        >
                          {showRawUrl ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                          <span>{showRawUrl ? 'Hide private link' : 'Show private link'}</span>
                        </button>
                        {onOpenAccountSettings && (
                          <button
                            type="button"
                            onClick={onOpenAccountSettings}
                            className="text-slate-300 hover:text-white underline"
                          >
                            Rotate link in Account Security
                          </button>
                        )}
                      </div>
                      {showRawUrl && calUrl && (
                        <div className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 text-xs font-mono text-slate-300 break-all">
                          {calUrl}
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="space-y-3 text-sm text-slate-300">
                      {obligations.length === 0 ? (
                        <p className="text-slate-400">No upcoming unpaid statements right now.</p>
                      ) : (
                        <>
                          <select
                            value={selectedCardId}
                            onChange={(e) => setSelectedCardId(e.target.value)}
                            className="min-h-[40px] bg-slate-900 border border-slate-700 rounded-xl px-3 text-sm text-white"
                          >
                            {obligations.map((o) => (
                              <option key={o.card_id} value={o.card_id}>
                                {o.bank} {o.card_name} (•••• {o.last4}) — Due {formatReadableDate(o.statement_due_date)}
                              </option>
                            ))}
                          </select>
                          <div className="flex flex-wrap gap-2">
                            {calendarProvider === 'google' && selectedObligation && (
                              <a
                                href={buildGoogleCalendarSingleEventUrl(selectedObligation, leadDays)}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="min-h-[40px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold inline-flex items-center gap-2"
                              >
                                <ExternalLink className="w-4 h-4" />
                                <span>Add to Google Calendar</span>
                              </a>
                            )}
                            {selectedObligation && (
                              <a
                                href={api.getSingleCardIcsUrl(selectedObligation.card_id)}
                                className="min-h-[40px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-sm font-semibold inline-flex items-center gap-2"
                              >
                                <Download className="w-4 h-4" />
                                <span>Download Calendar Invite (.ics)</span>
                              </a>
                            )}
                          </div>
                        </>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
