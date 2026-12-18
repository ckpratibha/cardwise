import React from 'react';
import { Wifi } from 'lucide-react';
import { formatAed } from '../utils/dateRange';

/**
 * Clean, colourful digital-wallet virtual credit card face:
 * Shows ONLY essential card identity:
 *  - Bank & official product name (with optional secondary nickname)
 *  - Verified card network
 *  - Masked last 4 digits
 *  - Outstanding balance (or 'Awaiting Statement' when balance_known === false — NEVER fake AED 0.00!)
 */
export default function CreditCardVisual({
  card,
  onClick,
  isSelected = false,
  hideAmounts = false,
  compact = false,
}) {
  const {
    name,
    display_title,
    official_product_name,
    nickname,
    bank,
    last4,
    card_type = 'Visa',
    color = 'linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%)',
    current_balance,
    outstanding_balance_aed,
    balance_known,
    is_supplementary = false,
    card_status = 'active',
  } = card || {};

  const primaryTitle = official_product_name || name || display_title || 'Credit Card';
  const secondaryNick =
    nickname && nickname.toLowerCase() !== String(primaryTitle).toLowerCase() ? nickname : null;
  const isKnown = balance_known !== undefined ? Boolean(balance_known) : true;
  const balValue =
    outstanding_balance_aed !== undefined && outstanding_balance_aed !== null
      ? outstanding_balance_aed
      : current_balance;

  return (
    <div
      onClick={onClick}
      className={`relative w-full ${
        compact ? 'h-40 p-4' : 'h-44 sm:h-48 p-5'
      } rounded-2xl text-white shadow-xl transition-all duration-200 ${
        onClick ? 'cursor-pointer hover:shadow-2xl' : ''
      } overflow-hidden select-none flex flex-col justify-between border ${
        isSelected
          ? 'ring-2 ring-blue-400 ring-offset-2 ring-offset-slate-900 border-white/40'
          : 'border-white/15'
      } ${card_status !== 'active' ? 'opacity-75 grayscale-[30%]' : ''}`}
      style={{ background: color }}
    >
      {/* Subtle decorative glow */}
      <div className="absolute -right-12 -top-12 w-36 h-36 bg-white/10 rounded-full blur-2xl pointer-events-none" />
      <div className="absolute -left-12 -bottom-12 w-36 h-36 bg-black/25 rounded-full blur-2xl pointer-events-none" />

      {/* Top row: Bank, Product & Network */}
      <div className="flex items-start justify-between gap-2 z-10">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="text-[11px] uppercase tracking-wider text-white/80 font-semibold truncate">
              {bank}
            </span>
            {is_supplementary && (
              <span className="px-1.5 py-0.2 rounded bg-black/30 text-[10px] font-bold text-white/90 shrink-0">
                Supp
              </span>
            )}
          </div>
          <h3 className="font-bold text-[17px] sm:text-[18px] text-white leading-tight truncate drop-shadow-sm">
            {primaryTitle}
          </h3>
          {secondaryNick && (
            <span className="text-[11px] text-white/75 truncate block">{secondaryNick}</span>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <Wifi className="w-4 h-4 text-white/80 rotate-90" />
          {card_type && card_type !== 'Other' && (
            <span className="font-black italic text-[16px] tracking-wide text-white/95">
              {card_type}
            </span>
          )}
        </div>
      </div>

      {/* Middle row: EMV Chip & Masked Digits */}
      <div className="flex items-center justify-between gap-2 z-10">
        <div className="w-9 h-6 rounded bg-amber-300/85 border border-amber-400/90 shadow-inner flex flex-col justify-around p-1 shrink-0">
          <div className="w-full h-0.5 bg-amber-700/40 rounded" />
          <div className="w-full h-0.5 bg-amber-700/40 rounded" />
        </div>
        <div className="font-mono text-[14px] sm:text-[15px] tracking-widest text-white/90 truncate">
          •••• •••• •••• <span className="font-bold text-white">{last4}</span>
        </div>
      </div>

      {/* Bottom row: Clean Outstanding Balance only */}
      <div className="z-10 pt-2 border-t border-white/15 flex items-end justify-between gap-2">
        <div>
          <span className="text-[11px] uppercase tracking-wider text-white/75 font-medium block">
            Outstanding Balance
          </span>
          {isKnown && balValue !== null && balValue !== undefined ? (
            <span className="text-[20px] sm:text-[22px] font-bold text-white tabular-nums leading-tight">
              {formatAed(balValue, hideAmounts)}
            </span>
          ) : (
            <span className="text-[15px] font-semibold text-white/90">
              Awaiting Statement
            </span>
          )}
        </div>
        {card_status !== 'active' && (
          <span className="px-2 py-0.5 rounded-full text-[11px] font-bold uppercase bg-black/40 text-white/90">
            {card_status}
          </span>
        )}
      </div>
    </div>
  );
}
