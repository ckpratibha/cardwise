import React, { useState, useEffect, useRef, useMemo } from 'react';
import { X, Download, ShieldCheck, Share2, Lock } from 'lucide-react';
import { trackConversionEvent } from '../utils/analytics';

/**
 * Privacy-Safe "Share My Spending Summary" Modal.
 *
 * Security & Privacy by Design:
 *   - Rendered 100% locally in the browser via HTML5 Canvas (zero server upload, zero public URL).
 *   - Financial amounts, merchant names, and personal info are HIDDEN BY DEFAULT.
 *   - Requires explicit user opt-in checkboxes before adding any merchant name or AED amount.
 *   - Never publishes or shares automatically — only downloads a PNG locally to the user's device.
 */
export default function ShareSpendingSummaryModal({ isOpen, onClose, report }) {
  const canvasRef = useRef(null);

  // Safe anonymized metrics ON by default; sensitive details OFF by default!
  const [showTopCategory, setShowTopCategory] = useState(true);
  const [showCategoryPercentages, setShowCategoryPercentages] = useState(true);
  const [showFoodDeliveryCount, setShowFoodDeliveryCount] = useState(true);
  const [showMostActiveDay, setShowMostActiveDay] = useState(true);
  // Explicit opt-in required (OFF by default!)
  const [includeMerchantName, setIncludeMerchantName] = useState(false);
  const [includeAmounts, setIncludeAmounts] = useState(false);

  const summaryStats = useMemo(() => {
    if (!report) return null;
    const cats = report.categories || [];
    const topCat = cats[0] || null;
    const topFreqMerchant = (report.merchants?.most_frequent || [])[0] || null;
    const foodDeliveryCat = cats.find((c) => c.category === 'Food Delivery');
    const foodDeliveryCount = foodDeliveryCat?.transaction_count || 0;
    const dayFact = (report.facts || []).find((f) => f.id === 'top_day');
    let activeDay = '';
    if (dayFact?.text) {
      const m = dayFact.text.match(/was\s+([A-Za-z]+)/i);
      if (m) activeDay = m[1];
    }
    return {
      currency: report.currency || 'AED',
      periodLabel: report.period_label || 'Statement Period',
      topCat,
      topCats: cats.slice(0, 4),
      topFreqMerchant,
      foodDeliveryCount,
      activeDay,
    };
  }, [report]);

  useEffect(() => {
    if (!isOpen || !summaryStats || !canvasRef.current) return;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const W = 1080;
    const H = 1350;
    canvas.width = W;
    canvas.height = H;

    // Background dark navy gradient
    const bg = ctx.createLinearGradient(0, 0, W, H);
    bg.addColorStop(0, '#0b0f19');
    bg.addColorStop(0.55, '#0f172a');
    bg.addColorStop(1, '#091526');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    // Subtle decorative radial glows
    const g1 = ctx.createRadialGradient(220, 180, 20, 220, 180, 420);
    g1.addColorStop(0, 'rgba(37, 99, 235, 0.22)');
    g1.addColorStop(1, 'rgba(37, 99, 235, 0)');
    ctx.fillStyle = g1;
    ctx.fillRect(0, 0, W, H);

    const g2 = ctx.createRadialGradient(860, 1120, 20, 860, 1120, 420);
    g2.addColorStop(0, 'rgba(16, 185, 129, 0.18)');
    g2.addColorStop(1, 'rgba(16, 185, 129, 0)');
    ctx.fillStyle = g2;
    ctx.fillRect(0, 0, W, H);

    // Rounded card helper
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

    // Header badge
    drawRoundRect(72, 72, 260, 50, 25, 'rgba(16, 185, 129, 0.14)', 'rgba(16, 185, 129, 0.45)');
    ctx.fillStyle = '#6ee7b7';
    ctx.font = 'bold 22px system-ui, -apple-system, sans-serif';
    ctx.fillText('SPENDING SNAPSHOT', 98, 105);

    // Title
    ctx.fillStyle = '#ffffff';
    ctx.font = '800 58px system-ui, -apple-system, sans-serif';
    ctx.fillText('My Spending Summary', 72, 205);

    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 28px system-ui, -apple-system, sans-serif';
    ctx.fillText(summaryStats.periodLabel, 72, 255);

    let y = 310;

    // Highlight stat tiles
    const tiles = [];
    if (showTopCategory && summaryStats.topCat) {
      tiles.push({
        label: 'TOP CATEGORY',
        value: summaryStats.topCat.category,
        sub: includeAmounts
          ? `${summaryStats.currency} ${Number(summaryStats.topCat.amount).toLocaleString('en-US', { minimumFractionDigits: 2 })} (${summaryStats.topCat.share_pct}%)`
          : `${summaryStats.topCat.share_pct}% of spending`,
        accent: '#60a5fa',
      });
    }
    if (showFoodDeliveryCount && summaryStats.foodDeliveryCount > 0) {
      tiles.push({
        label: 'FOOD DELIVERY ORDERS',
        value: `${summaryStats.foodDeliveryCount} order${summaryStats.foodDeliveryCount === 1 ? '' : 's'}`,
        sub: 'During this statement period',
        accent: '#fb923c',
      });
    }
    if (showMostActiveDay && summaryStats.activeDay) {
      tiles.push({
        label: 'MOST ACTIVE SHOPPING DAY',
        value: summaryStats.activeDay,
        sub: 'Highest spending day of week',
        accent: '#34d399',
      });
    }
    if (includeMerchantName && summaryStats.topFreqMerchant) {
      tiles.push({
        label: 'FAVOURITE MERCHANT',
        value: summaryStats.topFreqMerchant.merchant,
        sub: includeAmounts
          ? `${summaryStats.topFreqMerchant.transaction_count} visits • ${summaryStats.currency} ${Number(summaryStats.topFreqMerchant.total_amount).toLocaleString('en-US', { minimumFractionDigits: 2 })}`
          : `${summaryStats.topFreqMerchant.transaction_count} visits this period`,
        accent: '#c084fc',
      });
    }

    const tileCols = tiles.length > 1 ? 2 : 1;
    const tileGap = 24;
    const tileW = (W - 144 - (tileCols - 1) * tileGap) / tileCols;
    const tileH = 175;
    tiles.slice(0, 4).forEach((t, idx) => {
      const col = idx % tileCols;
      const row = Math.floor(idx / tileCols);
      const tx = 72 + col * (tileW + tileGap);
      const ty = y + row * (tileH + tileGap);
      drawRoundRect(tx, ty, tileW, tileH, 24, 'rgba(15, 23, 42, 0.88)', 'rgba(51, 65, 85, 0.9)');
      ctx.fillStyle = t.accent;
      ctx.font = 'bold 20px system-ui, -apple-system, sans-serif';
      ctx.fillText(t.label, tx + 28, ty + 48);
      ctx.fillStyle = '#ffffff';
      ctx.font = '800 38px system-ui, -apple-system, sans-serif';
      ctx.fillText(String(t.value).slice(0, 20), tx + 28, ty + 105);
      ctx.fillStyle = '#94a3b8';
      ctx.font = '500 22px system-ui, -apple-system, sans-serif';
      ctx.fillText(String(t.sub).slice(0, 34), tx + 28, ty + 145);
    });

    if (tiles.length > 0) {
      const rowsUsed = Math.ceil(Math.min(4, tiles.length) / tileCols);
      y += rowsUsed * (tileH + tileGap) + 20;
    }

    // Category percentage bars
    if (showCategoryPercentages && summaryStats.topCats.length > 0) {
      drawRoundRect(72, y, W - 144, 370, 28, 'rgba(15, 23, 42, 0.88)', 'rgba(51, 65, 85, 0.9)');
      ctx.fillStyle = '#ffffff';
      ctx.font = 'bold 28px system-ui, -apple-system, sans-serif';
      ctx.fillText('Where My Spending Went', 108, y + 54);

      let by = y + 108;
      summaryStats.topCats.forEach((c) => {
        const pct = Math.max(0, Math.min(100, Number(c.share_pct || 0)));
        ctx.fillStyle = '#e2e8f0';
        ctx.font = '600 24px system-ui, -apple-system, sans-serif';
        ctx.fillText(c.category, 108, by);

        const rightLabel = includeAmounts
          ? `${summaryStats.currency} ${Number(c.amount).toLocaleString('en-US', { minimumFractionDigits: 0 })} (${pct.toFixed(1)}%)`
          : `${pct.toFixed(1)}%`;
        ctx.fillStyle = '#93c5fd';
        ctx.font = 'bold 24px system-ui, -apple-system, sans-serif';
        const tw = ctx.measureText(rightLabel).width;
        ctx.fillText(rightLabel, W - 108 - tw, by);

        // Bar track
        drawRoundRect(108, by + 14, W - 216, 16, 8, 'rgba(30, 41, 59, 0.95)', null);
        // Bar fill
        const barW = Math.max(18, ((W - 216) * pct) / 100);
        drawRoundRect(108, by + 14, barW, 16, 8, c.color || '#3b82f6', null);
        by += 64;
      });
    }

    // Subtle CardWise Footer Branding
    ctx.fillStyle = '#334155';
    ctx.fillRect(72, H - 120, W - 144, 2);
    ctx.fillStyle = '#ffffff';
    ctx.font = 'bold 30px system-ui, -apple-system, sans-serif';
    ctx.fillText('CardWise', 72, H - 64);
    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 22px system-ui, -apple-system, sans-serif';
    const tag = 'Free UAE Bank Statement Analyser';
    const tagW = ctx.measureText(tag).width;
    ctx.fillText(tag, W - 72 - tagW, H - 64);
  }, [
    isOpen,
    summaryStats,
    showTopCategory,
    showCategoryPercentages,
    showFoodDeliveryCount,
    showMostActiveDay,
    includeMerchantName,
    includeAmounts,
  ]);

  if (!isOpen || !report) return null;

  const handleDownloadPng = () => {
    if (!canvasRef.current) return;
    const url = canvasRef.current.toDataURL('image/png');
    const a = document.createElement('a');
    a.href = url;
    a.download = 'CardWise_Spending_Summary.png';
    document.body.appendChild(a);
    a.click();
    a.remove();
    trackConversionEvent('analyser_share_downloaded', { source: 'analyser_tool' });
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4 overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-labelledby="share-summary-title"
    >
      <div className="w-full max-w-3xl bg-slate-900 border border-slate-700 rounded-2xl shadow-2xl overflow-hidden my-auto">
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-blue-400">
              <Share2 className="w-4 h-4" />
            </div>
            <div>
              <h2 id="share-summary-title" className="text-base font-bold text-white">
                Share My Spending Summary
              </h2>
              <p className="text-[11px] text-slate-400">
                Created locally in your browser — never uploaded or published online.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close share dialog"
            className="min-w-[40px] min-h-[40px] rounded-xl flex items-center justify-center text-slate-400 hover:text-white hover:bg-slate-800"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-5 grid grid-cols-1 md:grid-cols-12 gap-5 items-start">
          {/* Privacy-First Toggles */}
          <div className="md:col-span-5 space-y-4">
            <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-[11px] text-emerald-200 flex items-start gap-2">
              <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              <span>
                Personal info, bank names, merchant names, and AED amounts are{' '}
                <strong>hidden by default</strong>. Choose only what you want on your image.
              </span>
            </div>

            <div className="space-y-2.5">
              <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                Anonymous Highlights
              </p>
              {[
                { label: 'Most frequent spending category', val: showTopCategory, set: setShowTopCategory },
                { label: 'Selected spending percentages', val: showCategoryPercentages, set: setShowCategoryPercentages },
                { label: 'Number of food delivery orders', val: showFoodDeliveryCount, set: setShowFoodDeliveryCount },
                { label: 'Most active shopping day', val: showMostActiveDay, set: setShowMostActiveDay },
              ].map((opt) => (
                <label key={opt.label} className="flex items-center gap-2.5 text-xs text-slate-200 cursor-pointer min-h-[32px]">
                  <input
                    type="checkbox"
                    checked={opt.val}
                    onChange={(e) => opt.set(e.target.checked)}
                    className="w-4 h-4 rounded border-slate-600 bg-slate-950 text-blue-600"
                  />
                  <span>{opt.label}</span>
                </label>
              ))}
            </div>

            <div className="space-y-2.5 pt-2 border-t border-slate-800">
              <p className="text-[11px] font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5" /> Optional Details (Off by Default)
              </p>
              <label className="flex items-center gap-2.5 text-xs text-slate-300 cursor-pointer min-h-[32px]">
                <input
                  type="checkbox"
                  checked={includeMerchantName}
                  onChange={(e) => setIncludeMerchantName(e.target.checked)}
                  className="w-4 h-4 rounded border-slate-600 bg-slate-950 text-amber-500"
                />
                <span>Include favourite merchant name</span>
              </label>
              <label className="flex items-center gap-2.5 text-xs text-slate-300 cursor-pointer min-h-[32px]">
                <input
                  type="checkbox"
                  checked={includeAmounts}
                  onChange={(e) => setIncludeAmounts(e.target.checked)}
                  className="w-4 h-4 rounded border-slate-600 bg-slate-950 text-amber-500"
                />
                <span>Include financial amounts ({summaryStats?.currency})</span>
              </label>
            </div>

            <button
              type="button"
              onClick={handleDownloadPng}
              className="w-full min-h-[46px] px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-sm font-bold shadow-lg shadow-emerald-600/25 transition inline-flex items-center justify-center gap-2"
            >
              <Download className="w-4 h-4 shrink-0" />
              <span>Download Image (PNG)</span>
            </button>
          </div>

          {/* Live Canvas Preview */}
          <div className="md:col-span-7 flex flex-col items-center">
            <div className="w-full max-w-[340px] rounded-2xl overflow-hidden border border-slate-700 shadow-2xl bg-slate-950">
              <canvas ref={canvasRef} className="w-full h-auto block" />
            </div>
            <p className="text-[11px] text-slate-500 mt-2 text-center">
              Formatted 1080×1350px — ready for WhatsApp &amp; Instagram Stories/Posts.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
