import React, { useState, useRef, useEffect } from 'react';
import {
  CreditCard,
  ChevronDown,
  FileSpreadsheet,
  Menu,
  X,
  ArrowRight,
  PlayCircle,
  LayoutDashboard,
} from 'lucide-react';
import { FREE_TOOLS } from '../data/freeTools';
import LegalModal from './LegalModal';

export default function FreeToolsLayout({
  user = null,
  onNavigateHome,
  onOpenTool,
  onExploreDemo,
  onSignIn,
  onGetStarted,
  onBackToDashboard,
  children,
}) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [toolsDropdownOpen, setToolsDropdownOpen] = useState(false);
  const [legalTab, setLegalTab] = useState(null);
  const dropdownRef = useRef(null);

  useEffect(() => {
    const handleOutside = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setToolsDropdownOpen(false);
      }
    };
    const handleEsc = (e) => {
      if (e.key === 'Escape') {
        setToolsDropdownOpen(false);
        setMobileMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    document.addEventListener('keydown', handleEsc);
    return () => {
      document.removeEventListener('mousedown', handleOutside);
      document.removeEventListener('keydown', handleEsc);
    };
  }, []);

  return (
    <div className="min-h-screen bg-[#0b0f19] text-slate-100 font-sans overflow-x-hidden flex flex-col">
      {/* Subtle Ambient Background */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden" aria-hidden="true">
        <div className="absolute -top-40 left-1/4 w-[32rem] h-[32rem] rounded-full bg-blue-600/10 blur-3xl" />
        <div className="absolute top-1/3 right-0 w-[26rem] h-[26rem] rounded-full bg-emerald-600/10 blur-3xl" />
      </div>

      {/* Compact Sticky Header */}
      <header className="sticky top-0 z-40 bg-[#0b0f19]/92 backdrop-blur-md border-b border-slate-800/80">
        <div className="max-w-6xl mx-auto px-3 sm:px-6 h-16 flex items-center justify-between gap-2">
          {/* Brand Logo */}
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              if (onNavigateHome) onNavigateHome();
            }}
            className="flex items-center gap-2.5 shrink-0 min-w-0"
          >
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center text-white shadow-lg shadow-blue-500/30 shrink-0">
              <CreditCard className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <span className="text-base font-bold text-white tracking-tight block leading-none whitespace-nowrap">
                CardWise
              </span>
              <span className="text-[10px] text-slate-400 font-medium hidden sm:block whitespace-nowrap">
                UAE Financial Tools
              </span>
            </div>
          </a>

          {/* Desktop Navigation */}
          <nav aria-label="Primary navigation" className="hidden lg:flex items-center gap-6 text-xs font-semibold text-slate-300">
            {/* Free Tools Dropdown */}
            <div className="relative" ref={dropdownRef}>
              <button
                type="button"
                onClick={() => setToolsDropdownOpen((v) => !v)}
                aria-expanded={toolsDropdownOpen}
                className="inline-flex items-center gap-1.5 text-emerald-300 hover:text-emerald-200 transition whitespace-nowrap py-2 font-semibold"
              >
                <span>Free Tools</span>
                <ChevronDown className={`w-3.5 h-3.5 transition-transform ${toolsDropdownOpen ? 'rotate-180' : ''}`} />
              </button>
              {toolsDropdownOpen && (
                <div className="absolute left-0 top-full mt-2 w-80 rounded-2xl bg-slate-900 border border-slate-700/90 shadow-2xl p-2 z-50">
                  {FREE_TOOLS.map((tool) => (
                    <a
                      key={tool.id}
                      href={tool.path}
                      onClick={(e) => {
                        e.preventDefault();
                        setToolsDropdownOpen(false);
                        if (onOpenTool) onOpenTool(tool.path);
                      }}
                      className="flex items-start gap-3 p-3 rounded-xl hover:bg-slate-800/80 transition"
                    >
                      <div className="w-9 h-9 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0 mt-0.5">
                        <FileSpreadsheet className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-bold text-white">{tool.name}</span>
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[10px] font-bold">
                            {tool.badge}
                          </span>
                        </div>
                        <p className="text-[11px] text-slate-400 mt-0.5 leading-snug">{tool.description}</p>
                      </div>
                    </a>
                  ))}
                  <div className="pt-1.5 mt-1.5 border-t border-slate-800">
                    <a
                      href="/free-tools"
                      onClick={(e) => {
                        e.preventDefault();
                        setToolsDropdownOpen(false);
                        if (onOpenTool) onOpenTool('/free-tools');
                      }}
                      className="flex items-center justify-between px-3 py-2 rounded-xl text-xs font-bold text-blue-300 hover:bg-slate-800/80 transition"
                    >
                      <span>View All Free Tools</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </a>
                  </div>
                </div>
              )}
            </div>

            <a href="#supported-banks" className="hover:text-white transition whitespace-nowrap py-2">
              Supported Banks
            </a>
            <a href="#how-it-works" className="hover:text-white transition whitespace-nowrap py-2">
              How It Works
            </a>
            <a href="#privacy" className="hover:text-white transition whitespace-nowrap py-2">
              Privacy
            </a>
            <a href="#faq" className="hover:text-white transition whitespace-nowrap py-2">
              FAQ
            </a>
            {!user && onExploreDemo && (
              <button
                type="button"
                onClick={onExploreDemo}
                className="text-blue-300 hover:text-blue-200 transition whitespace-nowrap py-2 font-semibold"
              >
                Live Demo
              </button>
            )}
          </nav>

          {/* Right Action Controls */}
          <div className="flex items-center gap-2 shrink-0">
            {user ? (
              <button
                type="button"
                onClick={onBackToDashboard}
                className="inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3.5 sm:px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-600/30 transition whitespace-nowrap"
              >
                <LayoutDashboard className="w-3.5 h-3.5 shrink-0" />
                <span>My Dashboard</span>
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={onSignIn}
                  className="hidden sm:inline-flex items-center justify-center min-h-[40px] px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:text-white hover:bg-slate-800/80 transition whitespace-nowrap"
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={onGetStarted}
                  className="inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3.5 sm:px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-600/30 transition active:scale-95 whitespace-nowrap"
                >
                  <span className="sm:hidden">Start Free</span>
                  <span className="hidden sm:inline">Analyse Free</span>
                  <ArrowRight className="w-3.5 h-3.5 shrink-0" />
                </button>
              </>
            )}

            {/* Mobile Hamburger Toggle */}
            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-expanded={mobileMenuOpen}
              aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
              className="lg:hidden inline-flex items-center justify-center min-w-[44px] min-h-[44px] rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-200 transition shrink-0"
            >
              {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {mobileMenuOpen && (
          <div className="lg:hidden border-t border-slate-800 bg-[#0b0f19]/98 px-4 py-4 space-y-2 shadow-2xl">
            <div className="px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-emerald-400">
              Free Tools
            </div>
            {FREE_TOOLS.map((tool) => (
              <a
                key={tool.id}
                href={tool.path}
                onClick={(e) => {
                  e.preventDefault();
                  setMobileMenuOpen(false);
                  if (onOpenTool) onOpenTool(tool.path);
                }}
                className="min-h-[44px] px-3 rounded-xl flex items-center gap-2 text-sm font-semibold text-emerald-300 bg-emerald-500/10 border border-emerald-500/20"
              >
                <FileSpreadsheet className="w-4 h-4 shrink-0" />
                <span>{tool.name}</span>
              </a>
            ))}
            <nav aria-label="Mobile navigation" className="flex flex-col space-y-1 pt-1">
              <a
                href="#supported-banks"
                onClick={() => setMobileMenuOpen(false)}
                className="min-h-[44px] px-3 rounded-xl flex items-center text-sm font-semibold text-slate-200 hover:bg-slate-800/80"
              >
                Supported Banks
              </a>
              <a
                href="#how-it-works"
                onClick={() => setMobileMenuOpen(false)}
                className="min-h-[44px] px-3 rounded-xl flex items-center text-sm font-semibold text-slate-200 hover:bg-slate-800/80"
              >
                How It Works
              </a>
              <a
                href="#privacy"
                onClick={() => setMobileMenuOpen(false)}
                className="min-h-[44px] px-3 rounded-xl flex items-center text-sm font-semibold text-slate-200 hover:bg-slate-800/80"
              >
                Privacy &amp; Security
              </a>
              <a
                href="#faq"
                onClick={() => setMobileMenuOpen(false)}
                className="min-h-[44px] px-3 rounded-xl flex items-center text-sm font-semibold text-slate-200 hover:bg-slate-800/80"
              >
                FAQ
              </a>
              {!user && onExploreDemo && (
                <button
                  type="button"
                  onClick={() => {
                    setMobileMenuOpen(false);
                    onExploreDemo();
                  }}
                  className="min-h-[44px] px-3 rounded-xl flex items-center gap-2 text-sm font-semibold text-blue-300 hover:bg-blue-500/10 text-left"
                >
                  <PlayCircle className="w-4 h-4 shrink-0" />
                  <span>Explore Live Demo</span>
                </button>
              )}
            </nav>

            {!user && (
              <div className="pt-3 border-t border-slate-800 flex flex-col sm:flex-row gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setMobileMenuOpen(false);
                    onSignIn();
                  }}
                  className="w-full min-h-[44px] px-4 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-sm font-semibold text-slate-200 transition whitespace-nowrap"
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMobileMenuOpen(false);
                    onGetStarted();
                  }}
                  className="w-full min-h-[44px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-sm font-bold text-white shadow-lg shadow-blue-600/25 transition whitespace-nowrap"
                >
                  Analyse My Statement Free
                </button>
              </div>
            )}
          </div>
        )}
      </header>

      {/* Main Tool Content */}
      <main className="relative flex-1">{children}</main>

      {/* Professional Footer */}
      <footer className="relative border-t border-slate-800/80 bg-[#080b14] py-12 px-4 sm:px-6 mt-16">
        <div className="max-w-6xl mx-auto grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-8">
          <div className="space-y-3">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center text-white">
                <CreditCard className="w-4 h-4" />
              </div>
              <span className="text-base font-bold text-white">CardWise</span>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed">
              UAE credit card statement analyser, expense tracker, and free PDF statement to Excel
              converter.
            </p>
            <p className="text-[11px] text-slate-500 leading-relaxed">
              CardWise is an independent financial tool and is not affiliated with or endorsed by
              any bank.
            </p>
          </div>

          <div className="space-y-2.5">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">Free Tools</h3>
            <ul className="space-y-2 text-xs text-slate-400">
              {FREE_TOOLS.map((t) => (
                <li key={t.id}>
                  <a
                    href={t.path}
                    onClick={(e) => {
                      e.preventDefault();
                      if (onOpenTool) onOpenTool(t.path);
                    }}
                    className="hover:text-white transition"
                  >
                    {t.name}
                  </a>
                </li>
              ))}
              <li>
                <a
                  href="/free-tools"
                  onClick={(e) => {
                    e.preventDefault();
                    if (onOpenTool) onOpenTool('/free-tools');
                  }}
                  className="hover:text-white transition"
                >
                  All Free Tools
                </a>
              </li>
              <li>
                <a href="#supported-banks" className="hover:text-white transition">
                  Supported Banks
                </a>
              </li>
              <li>
                <a href="#sample-output" className="hover:text-white transition">
                  Sample Excel Output
                </a>
              </li>
            </ul>
          </div>

          <div className="space-y-2.5">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">Product</h3>
            <ul className="space-y-2 text-xs text-slate-400">
              <li>
                <a
                  href="/"
                  onClick={(e) => {
                    e.preventDefault();
                    if (onNavigateHome) onNavigateHome();
                  }}
                  className="hover:text-white transition"
                >
                  CardWise Overview
                </a>
              </li>
              <li>
                <a
                  href="/#pricing"
                  onClick={(e) => {
                    e.preventDefault();
                    if (onNavigateHome) onNavigateHome();
                  }}
                  className="hover:text-white transition"
                >
                  Pricing
                </a>
              </li>
              {onExploreDemo && (
                <li>
                  <button type="button" onClick={onExploreDemo} className="hover:text-white transition">
                    Interactive Live Demo
                  </button>
                </li>
              )}
              <li>
                <a href="#faq" className="hover:text-white transition">
                  Help Centre &amp; FAQ
                </a>
              </li>
            </ul>
          </div>

          <div className="space-y-2.5">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
              Legal &amp; Support
            </h3>
            <ul className="space-y-2 text-xs text-slate-400">
              <li>
                <button
                  type="button"
                  onClick={() => setLegalTab('privacy')}
                  className="hover:text-white transition"
                >
                  Privacy Policy
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => setLegalTab('terms')}
                  className="hover:text-white transition"
                >
                  Terms of Service
                </button>
              </li>
              <li>
                <button
                  type="button"
                  onClick={() => setLegalTab('security')}
                  className="hover:text-white transition"
                >
                  Security
                </button>
              </li>
              <li>
                <a href="mailto:support@cardwise.ae" className="hover:text-white transition">
                  Contact (support@cardwise.ae)
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="max-w-6xl mx-auto mt-10 pt-6 border-t border-slate-800/70 flex flex-col sm:flex-row items-center justify-between gap-2 text-[11px] text-slate-500">
          <span>© {new Date().getFullYear()} CardWise. Built for UAE personal finance clarity.</span>
          <span>Free PDF Statement Converter • No registration required</span>
        </div>
      </footer>

      <LegalModal
        isOpen={Boolean(legalTab)}
        initialTab={legalTab || 'privacy'}
        onClose={() => setLegalTab(null)}
      />
    </div>
  );
}
