import React, { useState, useEffect, useRef } from 'react';
import { X, Download, Share2, ShieldCheck, Lock } from 'lucide-react';
import { trackConversionEvent } from '../utils/analytics';
import { formatAed } from '../utils/salaryCalculator';

/**
 * Privacy-Safe "Share Summary" Modal for UAE Salary & Savings Calculator.
 *
 * - Rendered 100% locally in the browser using HTML5 Canvas (zero upload, zero private URL).
 * - Hides salary, exact AED savings, and expense amounts BY DEFAULT.
 * - Requires explicit opt-in checkboxes to include any financial amounts.
 * - Supports both local PNG download and native Web Share API where supported.
 */
export default function ShareBudgetSummaryModal({ isOpen, onClose, summary, goalResult }) {
  const canvasRef = useRef(null);

  // Safe percentages ON by default; exact AED amounts OFF by default!
  const [showSavingsRate, setShowSavingsRate] = useState(true);
  const [showExpenseDistribution, setShowExpenseDistribution] = useState(true);
  const [showGoalProgress, setShowGoalProgress] = useState(true);
  const [includeAmounts, setIncludeAmounts] = useState(false); // Opt-in only!
  const [canWebShare, setCanWebShare] = useState(false);

  useEffect(() => {
    if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
      setCanWebShare(true);
    }
  }, []);

  useEffect(() => {
    if (!isOpen || !summary || !canvasRef.current) return;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const W = 1080;
    const H = 1350;
    canvas.width = W;
    canvas.height = H;

    // Dark navy CardWise gradient
    const bg = ctx.createLinearGradient(0, 0, W, H);
    bg.addColorStop(0, '#0b0f19');
    bg.addColorStop(0.55, '#0f172a');
    bg.addColorStop(1, '#081b26');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    const drawRoundRect = (x, y, w, h, r, fill, stroke) => {
      ctx.beginPath();
      ctx.roundRect(x, y, w, h, r);
      if (fill) {
        ctx.fillStyle = fill;
        ctx.fill();
      }
      if (stroke) {
        ctx.strokeStyle = stroke;
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    };

    // Pill badge
    drawRoundRect(72, 72, 340, 50, 25, 'rgba(20, 184, 166, 0.14)', 'rgba(20, 184, 166, 0.45)');
    ctx.fillStyle = '#5eead4';
    ctx.font = 'bold 21px system-ui, -apple-system, sans-serif';
    ctx.fillText('UAE SAVINGS SNAPSHOT', 102, 105);

    ctx.fillStyle = '#ffffff';
    ctx.font = '800 54px system-ui, -apple-system, sans-serif';
    ctx.fillText('My UAE Monthly Plan', 72, 198);

    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 24px system-ui, -apple-system, sans-serif';
    ctx.fillText(
      includeAmounts ? 'Personal budget summary (AED amounts included)' : 'Privacy-safe percentages only (amounts hidden)',
      72,
      244
    );

    let y = 296;

    // Savings Rate & Goal Progress tiles
    if (showSavingsRate || (showGoalProgress && goalResult?.targetAmount > 0)) {
      const tiles = [];
      if (showSavingsRate) {
        const excessLabel =
          summary.expenseExcessPct !== null && summary.expenseExcessPct !== undefined
            ? `Expenses exceed income by ${Number.isInteger(summary.expenseExcessPct) ? summary.expenseExcessPct : summary.expenseExcessPct.toFixed(1)}%`
            : `Housing & Utilities: ${summary.housingPct.toFixed(1)}%`;
        tiles.push({
          label: summary.isShortfall ? 'MONTHLY SHORTFALL' : 'TARGET SAVINGS RATE',
          value: summary.isShortfall
            ? includeAmounts
              ? `${formatAed(summary.shortfallAmount)}`
              : summary.expenseExcessPct !== null && summary.expenseExcessPct !== undefined
              ? `+${Number.isInteger(summary.expenseExcessPct) ? summary.expenseExcessPct : summary.expenseExcessPct.toFixed(1)}%`
              : 'Shortfall'
            : `${summary.savingsRatePct.toFixed(1)}%`,
          sub: includeAmounts
            ? summary.isShortfall
              ? `Annual shortfall: ${formatAed(summary.projectedAnnualShortfall)}`
              : `${formatAed(summary.monthlySurplus)}/mo potential`
            : summary.isShortfall
            ? excessLabel
            : `Housing & Utilities: ${summary.housingPct.toFixed(1)}%`,
          accent: summary.isShortfall ? '#f87171' : '#2dd4bf',
        });
      }
      if (showGoalProgress && goalResult?.targetAmount > 0) {
        tiles.push({
          label: 'SAVINGS GOAL PROGRESS',
          value: `${goalResult.progressPct.toFixed(0)}%`,
          sub: `${goalResult.name} • ${goalResult.timelineLabel}`,
          accent: '#60a5fa',
        });
      }

      const cols = tiles.length > 1 ? 2 : 1;
      const gap = 24;
      const tw = (W - 144 - (cols - 1) * gap) / cols;
      const th = 190;
      tiles.forEach((t, idx) => {
        const tx = 72 + idx * (tw + gap);
        drawRoundRect(tx, y, tw, th, 24, 'rgba(15, 23, 42, 0.9)', 'rgba(51, 65, 85, 0.9)');
        ctx.fillStyle = t.accent;
        ctx.font = 'bold 20px system-ui, -apple-system, sans-serif';
        ctx.fillText(t.label, tx + 28, tySafe(y + 48));
        ctx.fillStyle = '#ffffff';
        ctx.font = '800 50px system-ui, -apple-system, sans-serif';
        ctx.fillText(t.value, tx + 28, y + 116);
        ctx.fillStyle = '#94a3b8';
        ctx.font = '500 22px system-ui, -apple-system, sans-serif';
        ctx.fillText(String(t.sub).slice(0, 36), tx + 28, y + 158);
      });
      y += th + 32;
    }

    function tySafe(val) {
      return val;
    }

    // Expense Distribution Bars
    if (showExpenseDistribution) {
      const visibleGroups = (summary.chartGroups || []).filter((g) => g.amount > 0).slice(0, 6);
      drawRoundRect(72, y, W - 144, 520, 28, 'rgba(15, 23, 42, 0.9)', 'rgba(51, 65, 85, 0.9)');
      ctx.fillStyle = '#ffffff';
      ctx.font = 'bold 28px system-ui, -apple-system, sans-serif';
      ctx.fillText('Income Allocation Breakdown', 108, y + 54);

      let by = y + 112;
      visibleGroups.forEach((g) => {
        const pct = Math.max(0, Math.min(100, Number(g.pctOfIncome || 0)));
        ctx.fillStyle = '#e2e8f0';
        ctx.font = '600 23px system-ui, -apple-system, sans-serif';
        ctx.fillText(g.label, 108, by);

        const rLabel = includeAmounts
          ? `${formatAed(g.amount)} (${pct.toFixed(1)}%)`
          : `${pct.toFixed(1)}%`;
        ctx.fillStyle = g.key === 'remaining_savings' ? '#5eead4' : '#93c5fd';
        ctx.font = 'bold 23px system-ui, -apple-system, sans-serif';
        const rw = ctx.measureText(rLabel).width;
        ctx.fillText(rLabel, W - 108 - rw, by);

        drawRoundRect(108, by + 14, W - 216, 16, 8, 'rgba(30, 41, 59, 0.95)', null);
        drawRoundRect(108, by + 14, Math.max(18, ((W - 216) * pct) / 100), 16, 8, g.color || '#3b82f6', null);
        by += 66;
      });
    }

    // Footer with subtle CardWise branding & public calculator URL (no private data!)
    ctx.fillStyle = '#334155';
    ctx.fillRect(72, H - 124, W - 144, 2);
    ctx.fillStyle = '#ffffff';
    ctx.font = 'bold 30px system-ui, -apple-system, sans-serif';
    ctx.fillText('CardWise', 72, H - 68);
    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 20px system-ui, -apple-system, sans-serif';
    const pubUrl = 'cardwise.ae/uae-salary-savings-calculator';
    const uw = ctx.measureText(pubUrl).width;
    ctx.fillText(pubUrl, W - 72 - uw, H - 68);
  }, [isOpen, summary, goalResult, showSavingsRate, showExpenseDistribution, showGoalProgress, includeAmounts]);

  if (!isOpen || !summary) return null;

  const handleDownload = () => {
    if (!canvasRef.current) return;
    const url = canvasRef.current.toDataURL('image/png');
    const a = document.createElement('a');
    a.href = url;
    a.download = 'CardWise_UAE_Savings_Summary.png';
    document.body.appendChild(a);
    a.click();
    a.remove();
    trackConversionEvent('salary_calc_share_downloaded', { source: 'salary_calculator' });
  };

  const handleNativeShare = async () => {
    if (!canvasRef.current || !navigator.share) return;
    try {
      const blob = await new Promise((resolve) => canvasRef.current.toBlob(resolve, 'image/png'));
      if (blob && navigator.canShare && navigator.canShare({ files: [new File([blob], 'cardwise-savings.png', { type: 'image/png' })] })) {
        await navigator.share({
          title: 'My UAE Monthly Savings Plan | CardWise',
          text: 'Plan your UAE salary & monthly savings with CardWise.',
          files: [new File([blob], 'cardwise-savings.png', { type: 'image/png' })],
        });
      } else {
        await navigator.share({
          title: 'UAE Salary & Savings Calculator | CardWise',
          url: window.location.origin + '/uae-salary-savings-calculator',
        });
      }
      trackConversionEvent('salary_calc_share_downloaded', { source: 'salary_calculator' });
    } catch {
      // User cancelled native share sheet
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4 overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-labelledby="share-budget-title"
    >
      <div className="w-full max-w-3xl bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl overflow-hidden my-auto">
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-teal-500/15 border border-teal-500/30 flex items-center justify-center text-teal-300">
              <Share2 className="w-4 h-4" />
            </div>
            <div>
              <h2 id="share-budget-title" className="text-base font-bold text-white">
                Share Privacy-Safe Summary
              </h2>
              <p className="text-[11px] text-slate-400">
                Generated locally in your browser — no private link is ever created.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close share modal"
            className="min-w-[40px] min-h-[40px] rounded-xl flex items-center justify-center text-slate-400 hover:text-white hover:bg-slate-800"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-5 grid grid-cols-1 md:grid-cols-12 gap-5 items-start">
          <div className="md:col-span-5 space-y-4">
            <div className="p-3 rounded-xl bg-teal-500/10 border border-teal-500/30 text-[11px] text-teal-200 flex items-start gap-2">
              <ShieldCheck className="w-4 h-4 text-teal-400 shrink-0 mt-0.5" />
              <span>
                Your salary, exact savings, and expense amounts are <strong>hidden by default</strong>.
              </span>
            </div>

            <div className="space-y-2.5">
              <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">Included Highlights</p>
              <label className="flex items-center gap-2.5 text-xs text-slate-200 cursor-pointer min-h-[32px]">
                <input type="checkbox" checked={showSavingsRate} onChange={(e) => setShowSavingsRate(e.target.checked)} className="w-4 h-4 rounded border-slate-600 bg-slate-950 text-teal-500" />
                <span>Savings rate &amp; budget status</span>
              </label>
              <label className="flex items-center gap-2.5 text-xs text-slate-200 cursor-pointer min-h-[32px]">
                <input type="checkbox" checked={showExpenseDistribution} onChange={(e) => setShowExpenseDistribution(e.target.checked)} className="w-4 h-4 rounded border-slate-600 bg-slate-950 text-teal-500" />
                <span>Expense distribution percentages</span>
              </label>
              <label className="flex items-center gap-2.5 text-xs text-slate-200 cursor-pointer min-h-[32px]">
                <input type="checkbox" checked={showGoalProgress} onChange={(e) => setShowGoalProgress(e.target.checked)} className="w-4 h-4 rounded border-slate-600 bg-slate-950 text-teal-500" />
                <span>Savings goal progress</span>
              </label>
            </div>

            <div className="pt-2 border-t border-slate-800 space-y-2">
              <p className="text-[11px] font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5" /> Optional (Off by Default)
              </p>
              <label className="flex items-center gap-2.5 text-xs text-slate-300 cursor-pointer min-h-[32px]">
                <input type="checkbox" checked={includeAmounts} onChange={(e) => setIncludeAmounts(e.target.checked)} className="w-4 h-4 rounded border-slate-600 bg-slate-950 text-amber-500" />
                <span>Include exact AED amounts</span>
              </label>
            </div>

            <div className="space-y-2 pt-1">
              <button
                type="button"
                onClick={handleDownload}
                className="w-full min-h-[46px] px-4 py-2.5 rounded-xl bg-teal-600 hover:bg-teal-500 text-white text-sm font-bold shadow-lg transition inline-flex items-center justify-center gap-2"
              >
                <Download className="w-4 h-4 shrink-0" />
                <span>Download Image</span>
              </button>
              {canWebShare && (
                <button
                  type="button"
                  onClick={handleNativeShare}
                  className="w-full min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 text-xs font-semibold transition inline-flex items-center justify-center gap-2"
                >
                  <Share2 className="w-4 h-4 shrink-0" />
                  <span>Share via Device</span>
                </button>
              )}
            </div>
          </div>

          <div className="md:col-span-7 flex flex-col items-center">
            <div className="w-full max-w-[330px] rounded-2xl overflow-hidden border border-slate-700 shadow-2xl bg-slate-950">
              <canvas ref={canvasRef} className="w-full h-auto block" />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
