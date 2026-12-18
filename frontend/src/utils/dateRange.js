/**
 * Shared global date range state, UAE-safe ISO helpers, and privacy masking utilities.
 * Default range across CardWise is strictly "this_month" unless the customer saves another preference.
 */

export const DATE_RANGE_STORAGE_KEY = 'cardwise_global_date_pref_v1';
export const PRIVACY_HIDE_STORAGE_KEY = 'cardwise_privacy_hide_amounts_v1';

export const GLOBAL_DATE_PRESETS = [
  { id: 'this_month', label: 'This Month', shortLabel: 'This Month' },
  { id: 'last_month', label: 'Last Month', shortLabel: 'Last Month' },
  { id: 'last_3m', label: 'Last 3 Months', shortLabel: '3M' },
  { id: 'last_6m', label: 'Last 6 Months', shortLabel: '6M' },
  { id: 'last_12m', label: 'Last 12 Months', shortLabel: '12M' },
  { id: 'this_year', label: 'This Year', shortLabel: 'YTD' },
  { id: 'all_time', label: 'All Time', shortLabel: 'All Time' },
  { id: 'custom', label: 'Custom Range', shortLabel: 'Custom' },
];

export function loadSavedDateRange() {
  if (typeof window === 'undefined') {
    return { preset: 'this_month', startDate: '', endDate: '' };
  }
  try {
    const raw = window.localStorage.getItem(DATE_RANGE_STORAGE_KEY);
    if (!raw) return { preset: 'this_month', startDate: '', endDate: '' };
    const parsed = JSON.parse(raw);
    const validIds = new Set(GLOBAL_DATE_PRESETS.map((p) => p.id));
    const preset = validIds.has(parsed?.preset) ? parsed.preset : 'this_month';
    return {
      preset,
      startDate: preset === 'custom' ? String(parsed?.startDate || '') : '',
      endDate: preset === 'custom' ? String(parsed?.endDate || '') : '',
    };
  } catch {
    return { preset: 'this_month', startDate: '', endDate: '' };
  }
}

export function saveDateRangePref(range) {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(
      DATE_RANGE_STORAGE_KEY,
      JSON.stringify({
        preset: range?.preset || 'this_month',
        startDate: range?.preset === 'custom' ? range?.startDate || '' : '',
        endDate: range?.preset === 'custom' ? range?.endDate || '' : '',
      })
    );
  } catch {
    // ignore storage failures
  }
}

export function loadPrivacyHidden() {
  if (typeof window === 'undefined') return false;
  try {
    return window.localStorage.getItem(PRIVACY_HIDE_STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

export function savePrivacyHidden(hidden) {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(PRIVACY_HIDE_STORAGE_KEY, hidden ? 'true' : 'false');
  } catch {
    // ignore
  }
}

export function formatAed(amount, hideAmounts = false, { signed = false, decimals = 2 } = {}) {
  if (hideAmounts) return 'AED •••••';
  const num = Number(amount || 0);
  const absFormatted = Math.abs(num).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (num < 0) return `-AED ${absFormatted}`;
  if (signed && num > 0) return `+AED ${absFormatted}`;
  return `AED ${absFormatted}`;
}

export function formatRelativeFreshness(isoTimestamp) {
  if (!isoTimestamp) return 'No statement imported yet';
  try {
    const dt = new Date(isoTimestamp);
    if (Number.isNaN(dt.getTime())) return 'Recently imported';
    const diffMs = Date.now() - dt.getTime();
    const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));
    const dateStr = dt.toLocaleDateString('en-AE', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    });
    if (diffDays <= 0) return `Imported today (${dateStr})`;
    if (diffDays === 1) return `Imported yesterday (${dateStr})`;
    if (diffDays < 30) return `Imported ${diffDays}d ago (${dateStr})`;
    return `Last import ${dateStr}`;
  } catch {
    return 'Recently imported';
  }
}

export function buildAnalyticsQueryParams(dateRange, cardId = null) {
  const params = {};
  if (cardId) params.card_id = cardId;
  const preset = dateRange?.preset || 'this_month';
  if (preset === 'custom') {
    params.preset = 'custom';
    if (dateRange?.startDate) params.start_date = dateRange.startDate;
    if (dateRange?.endDate) params.end_date = dateRange.endDate;
  } else {
    params.preset = preset;
  }
  return params;
}
