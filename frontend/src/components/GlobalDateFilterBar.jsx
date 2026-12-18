import React from 'react';
import { Calendar, RotateCcw } from 'lucide-react';
import { GLOBAL_DATE_PRESETS } from '../utils/dateRange';

/**
 * Global Date Selector shared across Dashboard and Analytics.
 * Supports: This Month (default), Last Month, Last 3 Months, Last 6 Months,
 * This Year, All Time, and Custom Range.
 */
export default function GlobalDateFilterBar({
  dateRange,
  onChangeDateRange,
  periodLabel = '',
  isPartialPeriod = false,
  compact = false,
}) {
  const preset = dateRange?.preset || 'this_month';
  const startDate = dateRange?.startDate || '';
  const endDate = dateRange?.endDate || '';

  const selectPreset = (presetId) => {
    if (presetId === 'custom') {
      onChangeDateRange({ preset: 'custom', startDate, endDate });
    } else {
      onChangeDateRange({ preset: presetId, startDate: '', endDate: '' });
    }
  };

  return (
    <div className={`bg-slate-900 border border-slate-800 rounded-2xl ${compact ? 'p-3' : 'p-4'} shadow-lg space-y-2.5`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400 mr-1">
            <Calendar className="w-3.5 h-3.5 text-blue-400 shrink-0" />
            <span className="hidden sm:inline">Period:</span>
          </span>
          {GLOBAL_DATE_PRESETS.map((p) => {
            const active = preset === p.id;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => selectPreset(p.id)}
                className={`min-h-[34px] px-2.5 sm:px-3 py-1 rounded-lg text-xs font-semibold transition whitespace-nowrap ${
                  active
                    ? 'bg-blue-600 text-white shadow-md shadow-blue-600/25'
                    : 'bg-slate-800/80 text-slate-300 hover:bg-slate-700 hover:text-white border border-slate-700/70'
                }`}
              >
                <span className="sm:hidden">{p.shortLabel}</span>
                <span className="hidden sm:inline">{p.label}</span>
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {periodLabel && (
            <span className="text-[11px] font-mono text-slate-300 bg-slate-950/70 border border-slate-800 px-2.5 py-1 rounded-lg">
              {periodLabel}
            </span>
          )}
          {isPartialPeriod && (
            <span
              className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 whitespace-nowrap"
              title="Selected range includes an incomplete/in-progress calendar month"
            >
              Partial Period
            </span>
          )}
          {preset !== 'this_month' && (
            <button
              type="button"
              onClick={() => selectPreset('this_month')}
              className="inline-flex items-center gap-1 min-h-[30px] px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white text-[11px] font-semibold border border-slate-700 transition"
              title="Reset to This Month"
            >
              <RotateCcw className="w-3 h-3" />
              <span>This Month</span>
            </button>
          )}
        </div>
      </div>

      {preset === 'custom' && (
        <div className="flex flex-wrap items-center gap-2.5 pt-2 border-t border-slate-800/80">
          <div className="flex items-center gap-1.5">
            <label className="text-[11px] font-semibold text-slate-400">From</label>
            <input
              type="date"
              value={startDate}
              max={endDate || undefined}
              onChange={(e) =>
                onChangeDateRange({ preset: 'custom', startDate: e.target.value, endDate })
              }
              className="min-h-[36px] bg-slate-800 border border-slate-700 focus:border-blue-500 rounded-lg px-2.5 py-1 text-xs text-white font-mono focus:outline-none"
            />
          </div>
          <div className="flex items-center gap-1.5">
            <label className="text-[11px] font-semibold text-slate-400">To</label>
            <input
              type="date"
              value={endDate}
              min={startDate || undefined}
              onChange={(e) =>
                onChangeDateRange({ preset: 'custom', startDate, endDate: e.target.value })
              }
              className="min-h-[36px] bg-slate-800 border border-slate-700 focus:border-blue-500 rounded-lg px-2.5 py-1 text-xs text-white font-mono focus:outline-none"
            />
          </div>
        </div>
      )}
    </div>
  );
}
