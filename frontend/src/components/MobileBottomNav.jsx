import React from 'react';
import {
  Home,
  CreditCard,
  UploadCloud,
  Sparkles,
  MoreHorizontal,
} from 'lucide-react';

/**
 * Responsive mobile bottom navigation bar (< lg / < 1024px).
 * Provides 5 accessible touch-friendly destinations: Home, Cards, Import, Insights, More.
 */
export default function MobileBottomNav({
  activeTab,
  setActiveTab,
  onOpenMore,
  pendingCount = 0,
}) {
  const moreTabs = new Set(['transactions', 'finance', 'cashback', 'analytics', 'rules']);

  const items = [
    { id: 'dashboard', label: 'Home', icon: Home, active: activeTab === 'dashboard' },
    { id: 'cards', label: 'Cards', icon: CreditCard, active: activeTab === 'cards' },
    {
      id: 'import',
      label: 'Import',
      icon: UploadCloud,
      active: activeTab === 'import',
      badge: pendingCount > 0 ? pendingCount : null,
    },
    { id: 'insights', label: 'Insights', icon: Sparkles, active: activeTab === 'insights' },
    { id: 'more', label: 'More', icon: MoreHorizontal, active: moreTabs.has(activeTab) },
  ];

  return (
    <nav
      aria-label="Mobile bottom navigation"
      className="lg:hidden fixed bottom-0 inset-x-0 z-40 bg-slate-900/95 backdrop-blur-md border-t border-slate-800 px-1 pt-1 pb-[max(0.35rem,env(safe-area-inset-bottom))]"
    >
      <div className="grid grid-cols-5 gap-0.5 max-w-md mx-auto">
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                if (item.id === 'more') {
                  onOpenMore && onOpenMore();
                } else {
                  setActiveTab(item.id);
                }
              }}
              aria-current={item.active ? 'page' : undefined}
              className={`relative min-h-[48px] flex flex-col items-center justify-center gap-0.5 rounded-xl px-1 py-1 text-[10px] font-semibold transition active:scale-95 ${
                item.active
                  ? 'text-blue-400 bg-blue-500/10'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <span className="relative">
                <Icon className="w-5 h-5" />
                {item.badge ? (
                  <span className="absolute -top-1.5 -right-2.5 min-w-[16px] h-4 px-1 rounded-full bg-amber-500 text-slate-950 text-[9px] font-black flex items-center justify-center">
                    {item.badge}
                  </span>
                ) : null}
              </span>
              <span className="leading-none truncate max-w-full">{item.label}</span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
