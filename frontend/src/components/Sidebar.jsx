import React from 'react';
import {
  LayoutDashboard,
  CreditCard,
  UploadCloud,
  Receipt,
  Landmark,
  PieChart,
  Sliders,
  ShieldCheck,
  LogOut,
  UserCog,
  Crown,
} from 'lucide-react';

export default function Sidebar({
  activeTab,
  setActiveTab,
  pendingCount = 0,
  user = null,
  onOpenAccount,
  onOpenPricing,
  onOpenLegal,
  onSignOut,
}) {
  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'cards', label: 'My Cards', icon: CreditCard },
    {
      id: 'import',
      label: 'Import Statement',
      icon: UploadCloud,
      badge: pendingCount > 0 ? `${pendingCount} Pending` : null,
      badgeUrgent: pendingCount > 0,
    },
    { id: 'transactions', label: 'Transactions', icon: Receipt },
    { id: 'finance', label: 'Finance & Charges', icon: Landmark },
    { id: 'analytics', label: 'Analytics & Trends', icon: PieChart },
    { id: 'rules', label: 'Rules & Budgets', icon: Sliders },
  ];

  const initial = (user?.full_name || user?.email || 'U').charAt(0).toUpperCase();

  return (
    <aside className="w-64 bg-slate-900 border-r border-slate-800 flex flex-col justify-between shrink-0 min-h-screen">
      <div>
        {/* App Logo */}
        <div className="h-16 flex items-center px-6 gap-3 border-b border-slate-800">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center text-white shadow-lg shadow-blue-500/30">
            <CreditCard className="w-5 h-5" />
          </div>
          <div>
            <h1 className="font-bold text-white text-base leading-none">CardWise</h1>
            <span className="text-[11px] text-slate-400 font-medium tracking-wide">
              Credit Card Manager
            </span>
          </div>
        </div>

        {/* Navigation Links */}
        <div className="p-4 space-y-1.5">
          <div className="px-3 py-2 text-[10px] font-bold uppercase tracking-wider text-slate-500">
            Navigation
          </div>
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all ${
                  isActive
                    ? 'bg-blue-600 text-white shadow-lg shadow-blue-600/30'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
                }`}
              >
                <div className="flex items-center gap-3">
                  <Icon className={`w-4 h-4 ${isActive ? 'text-white' : 'text-slate-400'}`} />
                  <span>{item.label}</span>
                </div>
                {item.badge && (
                  <span
                    className={`text-[10px] uppercase font-bold px-1.5 py-0.5 rounded border ${
                      item.badgeUrgent
                        ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                        : 'bg-indigo-500/20 text-indigo-300 border-indigo-500/30'
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Bottom Account + Security Section */}
      <div className="p-4 space-y-3">
        {user && (
          <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-600 to-indigo-600 flex items-center justify-center text-xs font-bold text-white shrink-0">
                {initial}
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5">
                  <span className="text-xs font-semibold text-white truncate">
                    {user.full_name || 'Account'}
                  </span>
                  <span
                    className={`px-1.5 py-0.2 rounded text-[9px] font-bold uppercase shrink-0 ${
                      user.plan_tier === 'pro'
                        ? 'bg-amber-500/20 text-amber-300 border border-amber-500/35'
                        : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    {user.plan_tier === 'pro' ? 'Pro' : 'Free'}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400 truncate">{user.email}</div>
              </div>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={onOpenAccount}
                className="flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-slate-800/80 hover:bg-slate-800 text-[11px] font-semibold text-slate-200 transition"
              >
                <UserCog className="w-3.5 h-3.5" />
                <span>Account</span>
              </button>
              <button
                type="button"
                onClick={onOpenPricing}
                title="Plans & Billing"
                className="flex items-center justify-center gap-1 py-1.5 px-2 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/30 text-[11px] font-semibold text-amber-300 transition"
              >
                <Crown className="w-3.5 h-3.5" />
                <span>{user.plan_tier === 'pro' ? 'Plan' : 'Pro'}</span>
              </button>
              <button
                type="button"
                onClick={onSignOut}
                title="Sign Out"
                className="p-1.5 rounded-lg bg-slate-800/80 hover:bg-red-950/60 hover:text-red-300 text-slate-400 transition"
              >
                <LogOut className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

        <div className="p-3.5 rounded-xl bg-slate-950/60 border border-slate-800/80 space-y-1.5">
          <div className="flex items-center gap-2 text-emerald-400 text-xs font-semibold">
            <ShieldCheck className="w-4 h-4" />
            <span>Encrypted &amp; Private</span>
          </div>
          <p className="text-[11px] text-slate-400 leading-relaxed">
            Isolated per account with Fernet-encrypted secrets &amp; PDF shredding.
          </p>
          <div className="flex items-center gap-2 pt-0.5 text-[10px] text-slate-500">
            <button
              type="button"
              onClick={() => onOpenLegal && onOpenLegal('privacy')}
              className="hover:text-slate-300 underline"
            >
              Privacy (PDPL)
            </button>
            <span>•</span>
            <button
              type="button"
              onClick={() => onOpenLegal && onOpenLegal('terms')}
              className="hover:text-slate-300 underline"
            >
              Terms
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}
