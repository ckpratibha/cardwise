/**
 * Payment due reminder utilities for CardWise.
 * Triggers reminders starting 7 days before a card's payment due date,
 * supports marking a cycle as paid, browser desktop notifications, and .ics calendar export.
 */

export const DEFAULT_REMINDER_DAYS = 7;

const PAID_STORAGE_KEY = 'cardwise_paid_due_cycles';
const NOTIFIED_STORAGE_KEY = 'cardwise_notified_today';

export function getDaysUntilDue(isoDate) {
  if (!isoDate) return null;
  const parts = String(isoDate).split('-');
  if (parts.length !== 3) return null;
  const today = new Date();
  const todayMidnight = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const dueMidnight = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  if (Number.isNaN(dueMidnight.getTime())) return null;
  return Math.round((dueMidnight - todayMidnight) / (1000 * 60 * 60 * 24));
}

export function formatShortDueDate(isoDate) {
  if (!isoDate) return 'Not set';
  const parts = String(isoDate).split('-');
  if (parts.length !== 3) return isoDate;
  const dt = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  if (Number.isNaN(dt.getTime())) return isoDate;
  return dt.toLocaleDateString('en-US', {
    month: 'short',
    day: '2-digit',
    year: 'numeric',
  });
}

export function getPaidCycleKeys() {
  try {
    const raw = localStorage.getItem(PAID_STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function getReminderCycleKey(cardId, dueDate) {
  return `${cardId}_${dueDate}`;
}

export function markReminderCyclePaid(cardId, dueDate) {
  const paid = getPaidCycleKeys();
  paid[getReminderCycleKey(cardId, dueDate)] = new Date().toISOString();
  try {
    localStorage.setItem(PAID_STORAGE_KEY, JSON.stringify(paid));
  } catch {
    // ignore storage errors
  }
  return paid;
}

export function unmarkReminderCyclePaid(cardId, dueDate) {
  const paid = getPaidCycleKeys();
  delete paid[getReminderCycleKey(cardId, dueDate)];
  try {
    localStorage.setItem(PAID_STORAGE_KEY, JSON.stringify(paid));
  } catch {
    // ignore storage errors
  }
  return paid;
}

/**
 * Returns cards whose payment due date is within `windowDays` (default 7 days)
 * or overdue, excluding cycles already marked paid by the user.
 */
export function getUpcomingPaymentReminders(cards = [], windowDays = DEFAULT_REMINDER_DAYS, paidMap = null) {
  const paid = paidMap || getPaidCycleKeys();
  const reminders = [];

  for (const card of cards) {
    if (card.is_active === false) continue;
    const dueDate = card.next_due_date || card.statement_due_date;
    if (!dueDate) continue;

    const daysLeft = getDaysUntilDue(dueDate);
    if (daysLeft === null || daysLeft > windowDays) continue;

    const cycleKey = getReminderCycleKey(card.id, dueDate);
    if (paid[cycleKey]) continue;

    const amountDue =
      card.amount_due_to_avoid_interest !== undefined && card.amount_due_to_avoid_interest !== null
        ? Number(card.amount_due_to_avoid_interest)
        : Number(card.current_balance || 0);

    let urgency = 'upcoming'; // 1..7 days
    if (daysLeft < 0) urgency = 'overdue';
    else if (daysLeft === 0) urgency = 'due_today';
    else if (daysLeft <= 2) urgency = 'urgent';

    reminders.push({
      card,
      cardId: card.id,
      cardName: card.name,
      bank: card.bank,
      last4: card.last4,
      dueDate,
      dueDateFormatted: formatShortDueDate(dueDate),
      daysLeft,
      amountDue,
      minDue: card.statement_min_due,
      urgency,
      cycleKey,
    });
  }

  // Sort by soonest due date first, then highest amount due
  reminders.sort((a, b) => {
    if (a.daysLeft !== b.daysLeft) return a.daysLeft - b.daysLeft;
    return b.amountDue - a.amountDue;
  });

  return reminders;
}

/**
 * Sends browser desktop notifications (once per day per card) if permission is granted.
 */
export function fireDesktopPaymentNotifications(reminders = []) {
  if (typeof window === 'undefined' || !('Notification' in window)) return;
  if (Notification.permission !== 'granted') return;

  const todayStr = new Date().toISOString().slice(0, 10);
  let notified = {};
  try {
    notified = JSON.parse(localStorage.getItem(NOTIFIED_STORAGE_KEY) || '{}');
  } catch {
    notified = {};
  }

  let changed = false;
  for (const r of reminders) {
    const key = `${todayStr}_${r.cycleKey}`;
    if (notified[key]) continue;

    const whenText =
      r.daysLeft < 0
        ? `Overdue by ${Math.abs(r.daysLeft)} day(s)`
        : r.daysLeft === 0
        ? 'Due TODAY'
        : r.daysLeft === 1
        ? 'Due tomorrow'
        : `Due in ${r.daysLeft} days`;

    const amtText =
      r.amountDue > 0
        ? `Total Payment Due: AED ${r.amountDue.toLocaleString('en-US', { minimumFractionDigits: 2 })}`
        : 'Verify statement balance before due date';

    try {
      new Notification(`CardWise Payment Reminder — ${r.bank} ${r.cardName} (*${r.last4})`, {
        body: `${whenText} (${r.dueDateFormatted}). ${amtText}`,
      });
      notified[key] = true;
      changed = true;
    } catch {
      // ignore Notification errors
    }
  }

  if (changed) {
    try {
      localStorage.setItem(NOTIFIED_STORAGE_KEY, JSON.stringify(notified));
    } catch {
      // ignore storage errors
    }
  }
}

/**
 * Generates and downloads a standard .ics calendar file with a customizable advance reminder alarm
 * so Outlook / Google Calendar / Apple Calendar / Windows Calendar notify even when CardWise is closed.
 */
export function downloadPaymentReminderICS(cardsOrReminders = [], reminderDays = DEFAULT_REMINDER_DAYS) {
  const leadDays = Math.max(1, Math.min(30, Number(reminderDays) || DEFAULT_REMINDER_DAYS));
  const items = cardsOrReminders.filter((item) => {
    const due = item.dueDate || item.next_due_date || item.statement_due_date;
    return Boolean(due);
  });
  if (items.length === 0) return;

  const formatICSDate = (isoDate) => String(isoDate).replace(/-/g, '');
  const nowStamp = new Date().toISOString().replace(/[-:]/g, '').split('.')[0] + 'Z';

  const events = items.map((item) => {
    const dueDate = item.dueDate || item.next_due_date || item.statement_due_date;
    const bank = item.bank || item.card?.bank || '';
    const name = item.cardName || item.name || item.card?.name || 'Credit Card';
    const last4 = item.last4 || item.card?.last4 || '';
    const amountDue =
      item.amountDue !== undefined
        ? Number(item.amountDue)
        : Number(item.amount_due_to_avoid_interest ?? item.current_balance ?? 0);
    const id = item.cardId || item.id || name;

    const dtStart = formatICSDate(dueDate);
    // Next day for all-day DTEND
    const parts = String(dueDate).split('-').map(Number);
    const endDt = new Date(parts[0], parts[1] - 1, parts[2] + 1);
    const dtEnd = `${endDt.getFullYear()}${String(endDt.getMonth() + 1).padStart(2, '0')}${String(
      endDt.getDate()
    ).padStart(2, '0')}`;

    const dayLabel = leadDays === 1 ? '1 day' : `${leadDays} days`;
    const summary = `Credit Card Payment Due: ${bank} ${name} (*${last4})`;
    const description = `Total Payment Due: AED ${amountDue.toLocaleString('en-US', {
      minimumFractionDigits: 2,
    })}. Reminder set ${dayLabel} prior via CardWise.`;

    const alarms = [
      'BEGIN:VALARM',
      'ACTION:DISPLAY',
      `DESCRIPTION:${summary} is due in ${dayLabel} (${description})`,
      `TRIGGER:-P${leadDays}D`,
      'END:VALARM',
    ];
    if (leadDays !== 1) {
      alarms.push(
        'BEGIN:VALARM',
        'ACTION:DISPLAY',
        `DESCRIPTION:${summary} is due tomorrow`,
        'TRIGGER:-P1D',
        'END:VALARM'
      );
    }

    return [
      'BEGIN:VEVENT',
      `UID:cardwise-due-${id}-${dtStart}@cardwise.local`,
      `DTSTAMP:${nowStamp}`,
      `DTSTART;VALUE=DATE:${dtStart}`,
      `DTEND;VALUE=DATE:${dtEnd}`,
      `SUMMARY:${summary}`,
      `DESCRIPTION:${description}`,
      ...alarms,
      'END:VEVENT',
    ].join('\r\n');
  });

  const icsContent = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//CardWise//Payment Due Reminders//EN',
    'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH',
    ...events,
    'END:VCALENDAR',
  ].join('\r\n');

  const blob = new Blob([icsContent], { type: 'text/calendar;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = items.length === 1
    ? `cardwise_payment_reminder_${items[0].last4 || 'card'}.ics`
    : 'cardwise_all_payment_reminders.ics';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
