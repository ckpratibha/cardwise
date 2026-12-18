import React, { useState, useEffect } from 'react';
import { Calendar, ChevronLeft, ChevronRight } from 'lucide-react';
import { api } from '../services/api';
import { formatAed } from '../utils/dateRange';

const WEEKDAY_HEADERS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function shiftMonthKey(monthKey, delta) {
  if (!monthKey || monthKey.length !== 7) return '';
  const y = parseInt(monthKey.slice(0, 4), 10);
  const m = parseInt(monthKey.slice(5, 7), 10) - 1;
  const dt = new Date(Date.UTC(y, m + delta, 1));
  return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, '0')}`;
}

export default function SpendingCalendarHeatmap({
  selectedCardId,
  spendingAttribute = 'all',
  hideAmounts = false,
  onSelectDate,
}) {
  const [monthKey, setMonthKey] = useState('');
  const [weekendMode, setWeekendMode] = useState('sat_sun');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    api
      .getAnalyticsCalendarHeatmap({
        month: monthKey || '',
        card_id: selectedCardId || '',
        weekend_mode: weekendMode,
        spending_attribute: spendingAttribute,
      })
      .then((res) => {
        if (cancelled) return;
        setData(res);
        if (!monthKey && res.month_key) setMonthKey(res.month_key);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Could not load spending calendar');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [monthKey, selectedCardId, weekendMode, spendingAttribute]);

  const firstWeekdayOffset = data?.days?.[0]?.weekday ?? 0;

  const cellTone = (day) => {
    if (day.status === 'future_date') return 'bg-slate-950/30 border-slate-800/40 text-slate-600';
    if (day.status === 'missing_statement_data')
      return 'bg-slate-950/70 border-dashed border-slate-700/80 text-slate-500';
    if (day.status === 'confirmed_no_spending')
      return 'bg-slate-900 border-slate-800 text-slate-300';
    if (day.intensity >= 4) return 'bg-blue-600/80 border-blue-400 text-white';
    if (day.intensity === 3) return 'bg-blue-600/50 border-blue-500/70 text-white';
    if (day.intensity === 2) return 'bg-blue-500/25 border-blue-500/50 text-blue-100';
    return 'bg-blue-500/15 border-blue-500/30 text-blue-100';
  };

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Calendar className="w-5 h-5 text-blue-400 shrink-0" />
          <div>
            <h3 className="text-lg font-bold text-white">Daily Spending Calendar</h3>
            <p className="text-xs sm:text-sm text-slate-400">
              UAE timezone (Asia/Dubai) · Click any day to inspect transactions
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl bg-slate-950 border border-slate-800 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setWeekendMode('sat_sun')}
              className={`px-2.5 py-1.5 rounded-lg font-semibold transition ${
                weekendMode === 'sat_sun' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              Sat–Sun Weekend
            </button>
            <button
              type="button"
              onClick={() => setWeekendMode('fri_sat')}
              className={`px-2.5 py-1.5 rounded-lg font-semibold transition ${
                weekendMode === 'fri_sat' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              Fri–Sat Weekend
            </button>
          </div>

          <div className="inline-flex items-center gap-1 bg-slate-950 border border-slate-800 rounded-xl px-1.5 py-1">
            <button
              type="button"
              onClick={() => data?.month_key && setMonthKey(shiftMonthKey(data.month_key, -1))}
              aria-label="Previous month"
              className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <span className="text-sm font-semibold text-white px-2 min-w-[116px] text-center">
              {data?.month_label || 'Loading...'}
            </span>
            <button
              type="button"
              onClick={() => data?.month_key && setMonthKey(shiftMonthKey(data.month_key, 1))}
              aria-label="Next month"
              className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {loading ? (
        <div className="h-56 rounded-xl bg-slate-800/70 animate-pulse" />
      ) : error ? (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-200">
          {error}
        </div>
      ) : data ? (
        <>
          {/* Summary Stats */}
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3">
              <div className="text-xs text-slate-400">Highest Spending Day</div>
              <div className="text-base font-bold text-white mt-0.5">
                {data.summary.highest_spending_day
                  ? formatAed(data.summary.highest_spending_day.amount_aed, hideAmounts)
                  : 'No spend'}
              </div>
              <div className="text-xs text-slate-400">
                {data.summary.highest_spending_day?.date || '—'}
              </div>
            </div>

            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3">
              <div className="text-xs text-slate-400">Average Daily Spend</div>
              <div className="text-base font-bold text-white mt-0.5">
                {data.summary.covered_days_count > 0
                  ? formatAed(data.summary.average_daily_spending_aed, hideAmounts)
                  : 'Unavailable'}
              </div>
              <div className="text-xs text-slate-400">
                Across {data.summary.covered_days_count} covered days
              </div>
            </div>

            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3">
              <div className="text-xs text-slate-400">Zero-Spend Days</div>
              <div className="text-base font-bold text-emerald-300 mt-0.5">
                {data.summary.days_without_recorded_purchases}
              </div>
              <div className="text-xs text-slate-400">Confirmed days</div>
            </div>

            <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3">
              <div className="text-xs text-slate-400">Largest Purchase</div>
              <div className="text-base font-bold text-white mt-0.5">
                {data.summary.largest_purchase
                  ? formatAed(data.summary.largest_purchase.amount_aed, hideAmounts)
                  : 'None'}
              </div>
              <div className="text-xs text-slate-400 truncate">
                {data.summary.largest_purchase?.merchant || '—'}
              </div>
            </div>

            <div className="col-span-2 lg:col-span-1 rounded-xl bg-slate-950/70 border border-slate-800 p-3">
              <div className="text-xs text-slate-400">Weekday vs Weekend / Day</div>
              <div className="text-sm font-bold text-white mt-0.5">
                {formatAed(data.summary.weekday_average_per_day_aed, hideAmounts, { decimals: 0 })}{' '}
                <span className="text-slate-500 font-normal">vs</span>{' '}
                {formatAed(data.summary.weekend_average_per_day_aed, hideAmounts, { decimals: 0 })}
              </div>
              <div className="text-xs text-slate-400">Avg per applicable day</div>
            </div>
          </div>

          {/* Calendar Grid */}
          <div className="grid grid-cols-7 gap-1.5">
            {WEEKDAY_HEADERS.map((h) => (
              <div key={h} className="text-center text-xs font-semibold text-slate-400 py-1">
                {h}
              </div>
            ))}
            {Array.from({ length: firstWeekdayOffset }).map((_, i) => (
              <div key={`pad-${i}`} className="h-14 sm:h-16" />
            ))}
            {data.days.map((d) => {
              const clickable = d.status !== 'future_date' && d.status !== 'missing_statement_data';
              return (
                <button
                  key={d.date}
                  type="button"
                  disabled={!clickable}
                  onClick={() => clickable && onSelectDate && onSelectDate(d.date)}
                  title={`${d.date}: ${
                    d.status === 'missing_statement_data'
                      ? 'Missing statement data'
                      : d.status === 'future_date'
                      ? 'Future date'
                      : formatAed(d.amount_aed, hideAmounts)
                  }`}
                  className={`h-14 sm:h-16 rounded-xl border p-1.5 flex flex-col justify-between text-left transition ${cellTone(
                    d
                  )} ${clickable ? 'hover:ring-2 hover:ring-blue-400 cursor-pointer' : 'cursor-default'}`}
                >
                  <span className="text-[11px] font-bold">{d.day}</span>
                  <span className="text-[10px] sm:text-xs font-semibold truncate">
                    {d.status === 'missing_statement_data'
                      ? 'No data'
                      : d.status === 'future_date'
                      ? ''
                      : d.amount_aed > 0
                      ? hideAmounts
                        ? '•••'
                        : `${Math.round(d.amount_aed).toLocaleString()}`
                      : '0'}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Accessible Legend */}
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400 pt-1">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded bg-blue-600/80 border border-blue-400 inline-block" />
              Higher spending
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded bg-slate-900 border border-slate-700 inline-block" />
              Confirmed AED 0
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded bg-slate-950 border border-dashed border-slate-600 inline-block" />
              Missing statement data
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded bg-slate-950/30 border border-slate-800 inline-block" />
              Future date
            </span>
          </div>
        </>
      ) : null}
    </div>
  );
}
