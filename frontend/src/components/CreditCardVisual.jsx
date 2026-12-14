import React from 'react';
import { Wifi, CreditCard as CardIcon } from 'lucide-react';

export default function CreditCardVisual({ card, onClick, isSelected = false }) {
  const {
    name,
    bank,
    last4,
    card_type = 'Visa',
    color = 'linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%)',
    credit_limit = 5000,
    current_balance = 0,
    utilization_percentage = 0,
    payment_due_day = 25,
  } = card || {};

  const availableCredit = Math.max(0, credit_limit - current_balance);

  return (
    <div
      onClick={onClick}
      className={`relative w-80 h-48 rounded-2xl p-5 text-white shadow-xl transition-all duration-300 cursor-pointer overflow-hidden select-none flex flex-col justify-between border ${
        isSelected
          ? 'ring-4 ring-blue-500 ring-offset-2 ring-offset-slate-900 scale-102 border-white/40'
          : 'border-white/10 hover:scale-102 hover:shadow-2xl'
      }`}
      style={{ background: color }}
    >
      {/* Decorative background glow circles */}
      <div className="absolute -right-12 -top-12 w-40 h-40 bg-white/10 rounded-full blur-2xl pointer-events-none" />
      <div className="absolute -left-12 -bottom-12 w-40 h-40 bg-black/20 rounded-full blur-2xl pointer-events-none" />

      {/* Top row: Bank & Wireless / Network */}
      <div className="flex items-center justify-between z-10">
        <div>
          <span className="text-xs uppercase tracking-wider text-white/70 font-semibold">{bank}</span>
          <h3 className="font-bold text-lg text-white leading-tight drop-shadow-sm">{name}</h3>
        </div>
        <div className="flex items-center gap-2">
          <Wifi className="w-5 h-5 text-white/80 rotate-90" />
          <span className="font-black italic text-lg tracking-wider text-white/90">{card_type}</span>
        </div>
      </div>

      {/* Middle row: EMV Chip & Masked Digits */}
      <div className="flex items-center justify-between z-10 my-1">
        {/* EMV Chip representation */}
        <div className="w-10 h-7 rounded bg-amber-300/80 border border-amber-400/90 shadow-inner flex flex-col justify-around p-1">
          <div className="w-full h-0.5 bg-amber-600/40 rounded" />
          <div className="w-full h-0.5 bg-amber-600/40 rounded" />
        </div>
        <div className="font-mono text-base tracking-widest text-white/90">
          •••• •••• •••• <span className="font-bold text-white">{last4}</span>
        </div>
      </div>

      {/* Bottom row: Balances & Utilization */}
      <div className="z-10 pt-2 border-t border-white/15">
        <div className="flex items-end justify-between text-xs mb-1.5">
          <div>
            <span className="text-white/60 block text-[10px] uppercase tracking-wider">Balance / Limit</span>
            <span className="font-bold text-sm text-white">
              AED {Number(current_balance).toLocaleString('en-US', { minimumFractionDigits: 2 })}
              <span className="text-white/60 font-normal text-xs"> / AED {Number(credit_limit).toLocaleString('en-US')}</span>
            </span>
          </div>
          <div className="text-right">
            <span className="text-white/60 block text-[10px] uppercase tracking-wider">Utilization</span>
            <span
              className={`font-bold text-xs px-1.5 py-0.5 rounded ${
                utilization_percentage > 70
                  ? 'bg-red-500/80 text-white'
                  : utilization_percentage > 30
                  ? 'bg-amber-500/80 text-white'
                  : 'bg-emerald-500/80 text-white'
              }`}
            >
              {utilization_percentage}%
            </span>
          </div>
        </div>

        {/* Progress bar */}
        <div className="w-full bg-black/30 rounded-full h-1.5 overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-500 ${
              utilization_percentage > 70
                ? 'bg-red-400'
                : utilization_percentage > 30
                ? 'bg-amber-300'
                : 'bg-emerald-400'
            }`}
            style={{ width: `${Math.min(100, utilization_percentage)}%` }}
          />
        </div>
      </div>
    </div>
  );
}
