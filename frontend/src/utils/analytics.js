/**
 * CardWise — Privacy-Conscious Conversion Analytics Helper.
 *
 * Strictly allowlisted funnel events only:
 *   - demo_opened
 *   - registration_started
 *   - registration_completed (also recorded server-side)
 *   - first_statement_import (recorded server-side)
 *   - pricing_viewed
 *   - pro_upgrade_completed (recorded server-side)
 *
 * Never sends PII, emails, transaction details, filenames, PDF passwords,
 * or financial amounts.
 */

const ALLOWED_EVENTS = new Set([
  'demo_opened',
  'registration_started',
  'registration_completed',
  'first_statement_import',
  'pricing_viewed',
  'pro_upgrade_completed',
  'converter_page_visited',
  'converter_started',
  'converter_succeeded',
  'converter_failed',
  'converter_excel_downloaded',
  'converter_csv_downloaded',
  'converter_sample_used',
  'converter_signup_clicked',
  'analyser_page_visited',
  'analyser_started',
  'analyser_succeeded',
  'analyser_failed',
  'analyser_sample_used',
  'analyser_from_converter',
  'analyser_pdf_downloaded',
  'analyser_excel_downloaded',
  'analyser_share_downloaded',
  'analyser_signup_clicked',
  'salary_calc_page_visited',
  'salary_calc_sample_used',
  'salary_calc_pdf_downloaded',
  'salary_calc_excel_downloaded',
  'salary_calc_share_downloaded',
  'salary_calc_signup_clicked',
]);

const ALLOWED_SOURCES = new Set([
  'web',
  'landing_hero',
  'landing_nav',
  'landing_mobile_nav',
  'landing_how_it_works',
  'landing_pricing',
  'landing_footer',
  'demo_banner',
  'demo_cta',
  'pricing_modal',
  'auth_form',
  'converter_tool',
  'converter_post_download',
  'analyser_tool',
  'analyser_post_report',
  'salary_calculator',
  'free_tools_hub',
  'import_page_link',
  'free_tools_nav',
]);

const ALLOWED_INTERVALS = new Set(['free', 'monthly', 'yearly']);

const SESSION_KEY = 'cardwise_anon_funnel_sid';
const DEDUPE_PREFIX = 'cardwise_funnel_seen_';

function getViewportBucket() {
  if (typeof window === 'undefined') return 'desktop';
  const w = window.innerWidth || 1280;
  if (w < 768) return 'mobile';
  if (w < 1024) return 'tablet';
  return 'desktop';
}

function getEphemeralSessionId() {
  if (typeof window === 'undefined') return null;
  try {
    let existing = window.sessionStorage.getItem(SESSION_KEY);
    if (!existing) {
      const rand = Math.random().toString(36).slice(2) + Date.now().toString(36);
      existing = `cw_${rand.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 24)}`;
      window.sessionStorage.setItem(SESSION_KEY, existing);
    }
    return existing;
  } catch {
    return null;
  }
}

export function trackConversionEvent(eventName, { source = 'web', planInterval = null, oncePerSession = false } = {}) {
  if (!ALLOWED_EVENTS.has(eventName)) return;

  if (oncePerSession && typeof window !== 'undefined') {
    try {
      const key = `${DEDUPE_PREFIX}${eventName}`;
      if (window.sessionStorage.getItem(key)) return;
      window.sessionStorage.setItem(key, '1');
    } catch {
      // ignore storage failures in private mode
    }
  }

  const payload = {
    event_name: eventName,
    source: ALLOWED_SOURCES.has(source) ? source : 'web',
    viewport_bucket: getViewportBucket(),
  };

  if (planInterval && ALLOWED_INTERVALS.has(planInterval)) {
    payload.plan_interval = planInterval;
  }

  const sid = getEphemeralSessionId();
  if (sid && sid.length >= 8) {
    payload.session_id = sid;
  }

  const body = JSON.stringify(payload);

  try {
    if (typeof navigator !== 'undefined' && typeof navigator.sendBeacon === 'function') {
      const blob = new Blob([body], { type: 'application/json' });
      const queued = navigator.sendBeacon('/api/telemetry/event', blob);
      if (queued) return;
    }
    fetch('/api/telemetry/event', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    }).catch(() => {});
  } catch {
    // Telemetry is strictly best-effort and must never interrupt user flows
  }
}
