import React, { useState, useEffect, useRef } from 'react';
import {
  CreditCard,
  ArrowRight,
  ShieldCheck,
  Mail,
  BellRing,
  CalendarClock,
  Percent,
  Sparkles,
  Check,
  Lock,
  FileCheck2,
  KeyRound,
  Layers,
  Tag,
  CheckCircle2,
  Menu,
  X,
  UploadCloud,
  ClipboardCheck,
  LineChart,
  ChevronDown,
  PlayCircle,
  Building2,
  HelpCircle,
  MessageSquare,
  FileSpreadsheet,
  BarChart3,
  Calculator,
} from 'lucide-react';
import LegalModal from '../components/LegalModal';
import { FREE_TOOLS } from '../data/freeTools';
import { computeDemoScopeMetrics } from '../data/demoData';
import { trackConversionEvent } from '../utils/analytics';

const HERO_DEMO_METRICS = computeDemoScopeMetrics('all');

const UAE_BANKS = [
  {
    code: 'ADCB',
    name: 'ADCB',
    fullName: 'Abu Dhabi Commercial Bank',
    category: 'Conventional',
    accent: 'from-rose-500/20 to-red-600/10 border-rose-500/30 text-rose-300',
  },
  {
    code: 'HSBC',
    name: 'HSBC UAE',
    fullName: 'HSBC Bank Middle East',
    category: 'Conventional',
    accent: 'from-red-500/20 to-rose-600/10 border-red-500/30 text-red-300',
  },
  {
    code: 'FAB',
    name: 'FAB',
    fullName: 'First Abu Dhabi Bank',
    category: 'Conventional',
    accent: 'from-blue-500/20 to-indigo-600/10 border-blue-500/30 text-blue-300',
  },
  {
    code: 'ENBD',
    name: 'Emirates NBD',
    fullName: 'Emirates NBD & Liv. Cards',
    category: 'Conventional',
    accent: 'from-amber-500/20 to-blue-600/10 border-amber-500/30 text-amber-300',
  },
  {
    code: 'EI',
    name: 'Emirates Islamic',
    fullName: 'Emirates Islamic Bank',
    category: 'Islamic',
    accent: 'from-emerald-500/20 to-teal-600/10 border-emerald-500/30 text-emerald-300',
  },
  {
    code: 'DIB',
    name: 'Dubai Islamic Bank',
    fullName: 'DIB Al Islami Cards',
    category: 'Islamic',
    accent: 'from-teal-500/20 to-emerald-600/10 border-teal-500/30 text-teal-300',
  },
  {
    code: 'MSQ',
    name: 'Mashreq',
    fullName: 'Mashreq Bank & Neo',
    category: 'Conventional',
    accent: 'from-orange-500/20 to-amber-600/10 border-orange-500/30 text-orange-300',
  },
  {
    code: 'SCB',
    name: 'Standard Chartered',
    fullName: 'Standard Chartered UAE',
    category: 'Conventional',
    accent: 'from-cyan-500/20 to-blue-600/10 border-cyan-500/30 text-cyan-300',
  },
  {
    code: 'AJM',
    name: 'Ajman Bank',
    fullName: 'Ajman Bank ULTRACASH',
    category: 'Islamic',
    accent: 'from-sky-500/20 to-blue-600/10 border-sky-500/30 text-sky-300',
  },
  {
    code: 'CBD',
    name: 'CBD',
    fullName: 'Commercial Bank of Dubai',
    category: 'Conventional',
    accent: 'from-indigo-500/20 to-blue-600/10 border-indigo-500/30 text-indigo-300',
  },
  {
    code: 'RAK',
    name: 'RAKBANK',
    fullName: 'National Bank of Ras Al Khaimah',
    category: 'Conventional',
    accent: 'from-red-500/20 to-amber-600/10 border-red-500/30 text-amber-200',
  },
];

const HOW_IT_WORKS_STEPS = [
  {
    step: '01',
    icon: UploadCloud,
    color: 'text-blue-400',
    bg: 'bg-blue-500/15 border-blue-500/30',
    title: 'Upload your statement',
    desc: 'Upload a monthly PDF, CSV, or Excel statement from any of the 11 supported UAE banks — including password-protected PDFs — or forward statements to your private CardWise inbox.',
  },
  {
    step: '02',
    icon: ClipboardCheck,
    color: 'text-indigo-400',
    bg: 'bg-indigo-500/15 border-indigo-500/30',
    title: 'Review your transactions',
    desc: 'Every parsed statement opens in a Review Queue first. Inspect auto-categorized merchants, EMI installment lines, finance charges, and your Total Payment Due before committing.',
  },
  {
    step: '03',
    icon: LineChart,
    color: 'text-emerald-400',
    bg: 'bg-emerald-500/15 border-emerald-500/30',
    title: 'Discover spending and saving insights',
    desc: 'Track monthly AED spending trends, upcoming payment reminders, active EMI progress, and hidden interest or add-on bank fees across all your UAE cards in one place.',
  },
];

const FEATURES = [
  {
    icon: Mail,
    color: 'text-blue-400',
    bg: 'bg-blue-500/15 border-blue-500/30',
    title: 'Auto-Forward or 1-Click Inbox Sync',
    desc: 'Forward bank PDFs to your private CardWise address or run read-only IMAP sync. Every statement lands in your Review Queue first — never committed blindly.',
  },
  {
    icon: CalendarClock,
    color: 'text-purple-400',
    bg: 'bg-purple-500/15 border-purple-500/30',
    title: 'Installment Plans & EMI Tracker',
    desc: 'Separates CIP, EPP, FlexiPay, Smart Pay, Personal Payment Plans, and Balance Transfers from everyday spending with automatic (X/Y) progress badges.',
  },
  {
    icon: Percent,
    color: 'text-rose-400',
    bg: 'bg-rose-500/15 border-rose-500/30',
    title: 'True Finance & Charges Audit',
    desc: 'Highlights retail interest, Credit Shield, Murabaha profit, late fees, FX markups, and 5% VAT — reconciled directly against your statement summary.',
  },
  {
    icon: BellRing,
    color: 'text-amber-400',
    bg: 'bg-amber-500/15 border-amber-500/30',
    title: 'Customizable Payment Reminders',
    desc: 'Set advance alerts from 1 to 30 days before each card due date (default 7 days) via in-app banners, desktop notifications, and a private .ics calendar feed.',
  },
  {
    icon: Tag,
    color: 'text-emerald-400',
    bg: 'bg-emerald-500/15 border-emerald-500/30',
    title: 'Custom Categories & AED Budgets',
    desc: 'Auto-categorizes common UAE merchants (ENOC, ADNOC, Salik, DEWA, School Fees) and lets you build custom categories, icons, rules, and monthly AED budgets.',
  },
  {
    icon: ShieldCheck,
    color: 'text-cyan-400',
    bg: 'bg-cyan-500/15 border-cyan-500/30',
    title: 'Privacy-First & UAE PDPL Aligned',
    desc: 'No bank portal passwords or OTPs required. Manual PDFs are parsed in memory, staged email PDFs are shredded after commit, and you can export or erase your data anytime.',
  },
];

const FAQ_ITEMS = [
  {
    id: 'banks',
    question: 'Which UAE banks are supported?',
    answer:
      'CardWise includes dedicated parsers for 11 UAE banks: ADCB, HSBC UAE, FAB (First Abu Dhabi Bank), Emirates NBD, Emirates Islamic, Dubai Islamic Bank (DIB), Mashreq, Standard Chartered UAE, Ajman Bank, Commercial Bank of Dubai (CBD), and RAKBANK. Both PDF statements and CSV/Excel exports are supported. If your bank updates its statement layout, you can flag it directly in-app using the PII-redacted Report Parsing Issue tool.',
  },
  {
    id: 'passwords',
    question: 'How does CardWise handle password-protected PDF statements?',
    answer:
      'Most UAE banks encrypt monthly e-statements with a password. When you upload or review a locked PDF, CardWise prompts for the unlock password to parse the statement. You can optionally save that password per card — saved PDF passwords are encrypted at rest with Fernet authenticated encryption (AES-128-CBC + HMAC-SHA256) and are never returned to your browser or included in data exports. You may also untick "Save password" to unlock one statement at a time.',
  },
  {
    id: 'pdf-retention',
    question: 'How long are my uploaded PDF statements kept?',
    answer:
      'Manual uploads are parsed directly in server memory and are never written to disk. For statements sent via Auto-Forward or read-only IMAP sync, the raw PDF is temporarily staged only while it awaits your review in the Review Queue. The moment you approve (commit) or dismiss a pending statement — or delete your account — CardWise overwrites the temporary file with random bytes and permanently deletes it from disk.',
  },
  {
    id: 'privacy',
    question: 'How is my financial data kept private?',
    answer:
      'CardWise is built around UAE Personal Data Protection Law (Federal Decree-Law No. 45/2021) principles. We never ask for your online banking username, password, OTP, full 16-digit card number, CVV, or PIN. Every card, transaction, rule, and budget is strictly isolated by authenticated user account. Account passwords use PBKDF2-HMAC-SHA256 hashing (310,000 iterations) with httpOnly signed session cookies. We never sell or share your financial data, and product funnel analytics never include transaction details, filenames, PDF passwords, or financial amounts.',
  },
  {
    id: 'plans',
    question: 'What is included in the Free plan versus CardWise Pro?',
    answer:
      'The Free plan is AED 0 forever and supports up to 5 active credit cards with manual PDF, CSV, and Excel imports across all 11 UAE banks, spending dashboard, custom categories and rules, EMI and finance charge visibility, All-Time analytics, and in-app payment reminders. CardWise Pro is AED 15/month or AED 100/year (~AED 8.33/month, saving 44%) and unlocks unlimited credit cards, automatic email-forwarding inbox, 1-click read-only IMAP sync, a private .ics calendar reminder feed, and priority bank parser updates.',
  },
  {
    id: 'accuracy',
    question: 'How accurate is the statement parsing?',
    answer:
      'CardWise uses bank-specific parsing rules tuned for UAE statement quirks — including day-first dates, trailing minus and CR credits, multi-line CIP/EPP installments, HSBC glyph encoding, ADCB summary blocks, and Islamic finance fees. Because banks can change PDF formatting without notice, every import goes through a mandatory Review Queue where you can inspect, edit, or deselect any line item and confirm the Total Payment Due before committing. Always verify your official bank statement before paying your bank.',
  },
  {
    id: 'account-deletion',
    question: 'Can I export my data and delete my account?',
    answer:
      'Yes. Inside Account & Privacy, you can download a complete JSON backup of your cards, transactions, custom categories, budgets, and rules (or export transactions as CSV) at any time. To leave CardWise, choose Delete Account and confirm with your password — this immediately and permanently deletes your account, all database records, encrypted secrets, and shreds any staged pending files.',
  },
  {
    id: 'cancellation',
    question: 'How do I cancel a CardWise Pro subscription?',
    answer:
      'CardWise Pro subscriptions are billed through Stripe and can be canceled anytime with no lock-in. Open Plans & Billing inside CardWise and click Manage Subscription to open the Stripe Customer Billing Portal. Canceling stops future renewals immediately while preserving your Pro access through the end of the current paid period.',
  },
];

const CURRENT_YEAR = new Date().getFullYear();

const NAV_LINKS = [
  { href: '#how-it-works', label: 'How It Works' },
  { href: '#banks', label: 'Supported Banks' },
  { href: '#security', label: 'Security' },
  { href: '#pricing', label: 'Pricing' },
  { href: '#faq', label: 'FAQ' },
];

export default function LandingPage({ onSignIn, onGetStarted, onExploreDemo, onOpenFreeTool }) {
  const [billingInterval, setBillingInterval] = useState('yearly'); // 'monthly' | 'yearly'
  const [legalTab, setLegalTab] = useState(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [freeToolsOpen, setFreeToolsOpen] = useState(false);
  const freeToolsRef = useRef(null);
  const [openFaqId, setOpenFaqId] = useState('banks');
  const [supportModalTab, setSupportModalTab] = useState(null); // 'help' | 'contact' | null
  const pricingSectionRef = useRef(null);

  // Privacy-conscious pricing_viewed tracking once pricing section enters viewport
  useEffect(() => {
    const el = pricingSectionRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          trackConversionEvent('pricing_viewed', {
            source: 'landing_pricing',
            oncePerSession: true,
          });
          observer.disconnect();
        }
      },
      { threshold: 0.25 }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const onOutside = (e) => {
      if (freeToolsRef.current && !freeToolsRef.current.contains(e.target)) {
        setFreeToolsOpen(false);
      }
    };
    document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, []);

  const handleOpenTool = (path = '/bank-statement-to-excel') => {
    setFreeToolsOpen(false);
    setMobileMenuOpen(false);
    if (onOpenFreeTool) {
      onOpenFreeTool(path);
    } else if (typeof window !== 'undefined') {
      window.location.href = path;
    }
  };

  const handleStartFree = (source, planInterval = null) => {
    setMobileMenuOpen(false);
    trackConversionEvent('registration_started', { source, planInterval });
    onGetStarted();
  };

  const handleOpenDemo = (source) => {
    setMobileMenuOpen(false);
    trackConversionEvent('demo_opened', { source, oncePerSession: true });
    if (onExploreDemo) {
      onExploreDemo();
    }
  };

  return (
    <div className="min-h-screen bg-[#0b0f19] text-slate-100 overflow-x-hidden selection:bg-blue-500/30">
      {/* Subtle Ambient Background Glow */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden" aria-hidden="true">
        <div className="absolute -top-40 left-1/4 w-[32rem] h-[32rem] rounded-full bg-blue-600/10 blur-3xl" />
        <div className="absolute top-1/3 right-0 w-[26rem] h-[26rem] rounded-full bg-indigo-600/10 blur-3xl" />
      </div>

      {/* Compact Sticky Navigation Header */}
      <header className="sticky top-0 z-40 bg-[#0b0f19]/90 backdrop-blur-md border-b border-slate-800/80">
        <div className="max-w-6xl mx-auto px-3 sm:px-6 h-16 flex items-center justify-between gap-2">
          {/* Brand Logo */}
          <a href="#top" className="flex items-center gap-2.5 shrink-0 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center text-white shadow-lg shadow-blue-500/30 shrink-0">
              <CreditCard className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <span className="text-base font-bold text-white tracking-tight block leading-none whitespace-nowrap">
                CardWise
              </span>
              <span className="text-[10px] text-slate-400 font-medium hidden sm:block whitespace-nowrap">
                UAE Credit Card Manager
              </span>
            </div>
          </a>

          {/* Desktop Navigation */}
          <nav
            aria-label="Primary navigation"
            className="hidden lg:flex items-center gap-6 text-xs font-semibold text-slate-300"
          >
            {NAV_LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                className="hover:text-white transition whitespace-nowrap py-2"
              >
                {link.label}
              </a>
            ))}
            {/* Reusable Free Tools Dropdown */}
            <div className="relative" ref={freeToolsRef}>
              <button
                type="button"
                onClick={() => setFreeToolsOpen((v) => !v)}
                aria-expanded={freeToolsOpen}
                className="inline-flex items-center gap-1 text-emerald-300 hover:text-emerald-200 transition whitespace-nowrap py-2 font-semibold"
              >
                <span>Free Tools</span>
                <ChevronDown className={`w-3.5 h-3.5 transition-transform ${freeToolsOpen ? 'rotate-180' : ''}`} />
              </button>
              {freeToolsOpen && (
                <div className="absolute right-0 top-full mt-2 w-80 rounded-2xl bg-slate-900 border border-slate-700/90 shadow-2xl p-2 z-50">
                  {FREE_TOOLS.map((tool) => (
                    <a
                      key={tool.id}
                      href={tool.path}
                      onClick={(e) => {
                        e.preventDefault();
                        handleOpenTool(tool.path);
                      }}
                      className="flex items-start gap-3 p-3 rounded-xl hover:bg-slate-800/80 transition"
                    >
                      <div className="w-9 h-9 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0 mt-0.5">
                        <FileSpreadsheet className="w-4 h-4" />
                      </div>
                      <div className="min-w-0 text-left">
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
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={() => handleOpenDemo('landing_nav')}
              className="text-blue-300 hover:text-blue-200 transition whitespace-nowrap py-2 font-semibold"
            >
              Live Demo
            </button>
          </nav>

          {/* Right Action Controls */}
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={onSignIn}
              className="hidden sm:inline-flex items-center justify-center min-h-[40px] px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:text-white hover:bg-slate-800/80 transition whitespace-nowrap"
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => handleStartFree('landing_nav_create_account')}
              className="hidden md:inline-flex items-center justify-center min-h-[40px] px-3 py-2 rounded-xl border border-slate-700 hover:border-blue-500/50 text-xs font-semibold text-slate-200 hover:text-white hover:bg-slate-800/80 transition whitespace-nowrap"
            >
              Create Free Account
            </button>
            <button
              type="button"
              onClick={() => handleOpenTool('/bank-statement-analyser')}
              className="inline-flex items-center justify-center gap-1.5 min-h-[40px] px-3.5 sm:px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-600/30 transition active:scale-95 whitespace-nowrap"
            >
              <span className="sm:hidden">Analyse Free</span>
              <span className="hidden sm:inline">Analyse My Statement Free</span>
              <ArrowRight className="w-3.5 h-3.5 shrink-0" />
            </button>

            {/* Mobile Hamburger Toggle */}
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-expanded={mobileMenuOpen}
              aria-controls="mobile-nav-drawer"
              aria-label={mobileMenuOpen ? 'Close navigation menu' : 'Open navigation menu'}
              className="lg:hidden inline-flex items-center justify-center min-w-[44px] min-h-[44px] rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-200 transition shrink-0"
            >
              {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {mobileMenuOpen && (
          <div
            id="mobile-nav-drawer"
            className="lg:hidden border-t border-slate-800 bg-[#0b0f19]/98 px-4 py-4 space-y-2 shadow-2xl"
          >
            <nav aria-label="Mobile navigation" className="flex flex-col space-y-1">
              {NAV_LINKS.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  onClick={() => setMobileMenuOpen(false)}
                  className="min-h-[44px] px-3 rounded-xl flex items-center text-sm font-semibold text-slate-200 hover:bg-slate-800/80 hover:text-white transition whitespace-nowrap"
                >
                  {link.label}
                </a>
              ))}
              {FREE_TOOLS.map((tool) => (
                <a
                  key={tool.id}
                  href={tool.path}
                  onClick={(e) => {
                    e.preventDefault();
                    handleOpenTool(tool.path);
                  }}
                  className="min-h-[44px] px-3 rounded-xl flex items-center gap-2 text-sm font-semibold text-emerald-300 hover:bg-emerald-500/10 transition text-left whitespace-nowrap"
                >
                  <FileSpreadsheet className="w-4 h-4 shrink-0" />
                  <span>Free Tools: {tool.name}</span>
                </a>
              ))}
              <button
                type="button"
                onClick={() => handleOpenDemo('landing_mobile_nav')}
                className="min-h-[44px] px-3 rounded-xl flex items-center gap-2 text-sm font-semibold text-blue-300 hover:bg-blue-500/10 transition text-left whitespace-nowrap"
              >
                <PlayCircle className="w-4 h-4 shrink-0" />
                <span>Explore Live Demo</span>
              </button>
            </nav>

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
                onClick={() => handleStartFree('landing_mobile_nav_register')}
                className="w-full min-h-[44px] px-4 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-sm font-semibold text-white transition whitespace-nowrap"
              >
                Create Free Account
              </button>
              <button
                type="button"
                onClick={() => handleOpenTool('/bank-statement-analyser')}
                className="w-full min-h-[44px] px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-sm font-bold text-white shadow-lg shadow-blue-600/25 transition whitespace-nowrap"
              >
                Analyse My Statement Free
              </button>
            </div>
          </div>
        )}
      </header>

      {/* Hero Section */}
      <section id="top" className="relative pt-10 pb-14 sm:pt-16 sm:pb-22 px-4 sm:px-6">
        <div className="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          {/* Left Copy */}
          <div className="lg:col-span-6 space-y-5 sm:space-y-6">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-blue-500/10 border border-blue-500/30 text-blue-300 text-xs font-semibold">
              <Sparkles className="w-3.5 h-3.5 shrink-0" />
              <span>Built for UAE Credit Cards • 11 Verified Banks</span>
            </div>

            <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-[1.12]">
              Where is your money going?{' '}
              <span className="block mt-1 bg-gradient-to-r from-blue-400 via-indigo-400 to-emerald-400 bg-clip-text text-transparent">
                Find out in seconds.
              </span>
            </h1>

            <p className="text-sm sm:text-base text-slate-300 leading-relaxed max-w-xl">
              Upload your UAE credit card statements and discover where you spend, what your bank
              charges you, and where you could save money.
            </p>

            {/* Primary & Secondary CTAs */}
            <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-3 pt-1">
              <a
                href="/bank-statement-analyser"
                onClick={(e) => {
                  e.preventDefault();
                  handleOpenTool('/bank-statement-analyser');
                }}
                className="inline-flex items-center justify-center gap-2 min-h-[48px] px-6 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold shadow-xl shadow-blue-600/30 transition active:scale-95 whitespace-nowrap"
              >
                <span>Analyse My Statement Free</span>
                <ArrowRight className="w-4 h-4 shrink-0" />
              </a>
              <button
                type="button"
                onClick={() => handleStartFree('landing_hero')}
                className="inline-flex items-center justify-center gap-2 min-h-[48px] px-5 py-3 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 hover:border-blue-500/50 text-slate-100 text-sm font-semibold transition active:scale-95 whitespace-nowrap"
              >
                <span>Create Free Account</span>
              </button>
              <button
                type="button"
                onClick={() => handleOpenDemo('landing_hero')}
                className="inline-flex items-center justify-center gap-2 min-h-[48px] px-4 py-3 rounded-xl bg-slate-950/70 hover:bg-slate-900 border border-slate-800 hover:border-blue-500/40 text-blue-300 text-sm font-semibold transition active:scale-95 whitespace-nowrap"
              >
                <PlayCircle className="w-4 h-4 text-blue-400 shrink-0" />
                <span>Explore Live Demo</span>
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-slate-400 pt-1">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" /> Free for up to 5 cards
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" /> No bank login credentials
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" /> Demo needs no sign-up
              </span>
            </div>
          </div>

          {/* Right Live-Style Dashboard Preview Card */}
          <div className="lg:col-span-6">
            <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-4 sm:p-5 shadow-2xl space-y-4">
              {/* Mock Window Header */}
              <div className="flex items-center justify-between gap-2 pb-3 border-b border-slate-800">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="w-2.5 h-2.5 rounded-full bg-rose-500/70 shrink-0" />
                  <span className="w-2.5 h-2.5 rounded-full bg-amber-500/70 shrink-0" />
                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-500/70 shrink-0" />
                  <span className="text-[11px] font-mono text-slate-400 ml-1 truncate">
                    CardWise • Sample Overview
                  </span>
                </div>
                <span className="px-2 py-0.5 rounded-full bg-blue-500/15 border border-blue-500/30 text-blue-300 text-[10px] font-bold whitespace-nowrap shrink-0">
                  Sample Data
                </span>
              </div>

              {/* KPI Row (100% synthetic sample figures synced with /demo) */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                  <span className="text-[10px] uppercase font-bold text-slate-400 block">
                    Monthly Spend
                  </span>
                  <span className="text-base font-mono font-black text-white mt-1 block tabular-nums whitespace-nowrap">
                    AED {HERO_DEMO_METRICS.kpis.monthlySpend.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </span>
                  <span className="text-[10px] text-emerald-400 font-semibold">3 sample cards</span>
                </div>
                <div className="p-3 rounded-xl bg-rose-950/25 border border-rose-500/30">
                  <span className="text-[10px] uppercase font-bold text-rose-300 block">
                    Finance &amp; Charges
                  </span>
                  <span className="text-base font-mono font-black text-rose-300 mt-1 block tabular-nums whitespace-nowrap">
                    AED {HERO_DEMO_METRICS.kpis.financeTotal.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </span>
                  <span className="text-[10px] text-slate-400">Interest, fees &amp; VAT</span>
                </div>
                <div className="p-3 rounded-xl bg-purple-950/25 border border-purple-500/30">
                  <span className="text-[10px] uppercase font-bold text-purple-300 block">
                    Active EMIs
                  </span>
                  <span className="text-base font-mono font-black text-purple-200 mt-1 block tabular-nums whitespace-nowrap">
                    AED {HERO_DEMO_METRICS.kpis.emiMonthly.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </span>
                  <span className="text-[10px] text-purple-300/80">3 monthly plans</span>
                </div>
              </div>

              {/* Card Payment Due Banner Preview */}
              <div className="rounded-xl bg-gradient-to-r from-blue-950/70 to-indigo-950/60 border border-blue-500/30 p-3.5 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <span className="text-[10px] uppercase font-bold text-amber-300 block">
                      Payment Due • In 4d
                    </span>
                    <span className="font-bold text-white">ADCB Sample Card (*4821)</span>
                  </div>
                  <div className="sm:text-right">
                    <span className="text-[10px] uppercase font-bold text-emerald-300 block">
                      Total Payment Due
                    </span>
                    <span className="font-mono font-black text-white tabular-nums whitespace-nowrap">
                      AED {HERO_DEMO_METRICS.cards[0].statement_total_due.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    </span>
                  </div>
                </div>
                <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                  <div className="h-full w-2/3 rounded-full bg-gradient-to-r from-blue-500 to-indigo-400" />
                </div>
              </div>

              {/* EMI Progress Snippet */}
              <div className="rounded-xl bg-slate-950/70 border border-slate-800 divide-y divide-slate-800/80 text-xs">
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="px-1.5 py-0.5 rounded bg-purple-500/20 border border-purple-500/30 text-purple-300 text-[10px] font-mono font-bold shrink-0">
                      EMI 4/12
                    </span>
                    <span className="text-slate-200 truncate">MacBook Air 0% Smart Pay</span>
                  </div>
                  <span className="font-mono font-bold text-purple-300 shrink-0 whitespace-nowrap">
                    AED 450.00
                  </span>
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="px-1.5 py-0.5 rounded bg-purple-500/20 border border-purple-500/30 text-purple-300 text-[10px] font-mono font-bold shrink-0">
                      EMI 7/12
                    </span>
                    <span className="text-slate-200 truncate">IKEA Dubai Easy Payment Plan</span>
                  </div>
                  <span className="font-mono font-bold text-purple-300 shrink-0 whitespace-nowrap">
                    AED 325.00
                  </span>
                </div>
              </div>

              <button
                type="button"
                onClick={() => handleOpenDemo('landing_hero')}
                className="w-full min-h-[44px] rounded-xl bg-slate-800/90 hover:bg-slate-800 border border-slate-700 hover:border-blue-500/40 text-xs font-semibold text-blue-300 hover:text-blue-200 flex items-center justify-center gap-2 transition"
              >
                <PlayCircle className="w-4 h-4 shrink-0" />
                <span>Open Full Interactive Demo Dashboard</span>
                <ArrowRight className="w-3.5 h-3.5 shrink-0" />
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Prominent Free Public Tools Strip (Directly Below Hero — No Registration Required) */}
      <section
        id="free-tools"
        aria-label="Free UAE personal finance tools"
        className="py-10 sm:py-14 px-4 sm:px-6 border-t border-slate-800/80 bg-gradient-to-b from-slate-900/50 to-transparent"
      >
        <div className="max-w-6xl mx-auto space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
            <div className="space-y-1.5">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-[11px] font-bold uppercase tracking-wider">
                Free Tools • No Sign-Up Required
              </span>
              <h2 className="text-xl sm:text-2xl font-extrabold text-white tracking-tight">
                Try CardWise Free Tools Instantly
              </h2>
            </div>
            <a
              href="/free-tools"
              onClick={(e) => {
                e.preventDefault();
                handleOpenTool('/free-tools');
              }}
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-400 hover:text-emerald-300 whitespace-nowrap"
            >
              <span>View All Free Tools</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </a>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 sm:gap-5">
            <a
              href="/bank-statement-to-excel"
              onClick={(e) => {
                e.preventDefault();
                handleOpenTool('/bank-statement-to-excel');
              }}
              className="group p-5 rounded-2xl bg-slate-900/90 hover:bg-slate-900 border border-slate-800 hover:border-emerald-500/50 shadow-xl transition flex flex-col justify-between gap-4"
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="w-11 h-11 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400">
                    <FileSpreadsheet className="w-5 h-5" />
                  </div>
                  <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[10px] font-bold uppercase">
                    Free
                  </span>
                </div>
                <div>
                  <h3 className="text-base font-bold text-white group-hover:text-emerald-300 transition">
                    PDF Bank Statement to Excel
                  </h3>
                  <p className="text-xs text-slate-400 mt-1.5 leading-relaxed">
                    Convert UAE bank account and credit card PDF statements into clean, reconciled
                    Excel (.xlsx) and CSV files in seconds.
                  </p>
                </div>
              </div>
              <span className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-400 group-hover:translate-x-0.5 transition">
                <span>Convert PDF Free</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </span>
            </a>

            <a
              href="/bank-statement-analyser"
              onClick={(e) => {
                e.preventDefault();
                handleOpenTool('/bank-statement-analyser');
              }}
              className="group p-5 rounded-2xl bg-slate-900/90 hover:bg-slate-900 border border-blue-500/35 hover:border-blue-400/60 shadow-xl transition flex flex-col justify-between gap-4"
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="w-11 h-11 rounded-xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-blue-400">
                    <BarChart3 className="w-5 h-5" />
                  </div>
                  <span className="px-2 py-0.5 rounded-full bg-blue-500/15 border border-blue-500/30 text-blue-300 text-[10px] font-bold uppercase">
                    Most Popular
                  </span>
                </div>
                <div>
                  <h3 className="text-base font-bold text-white group-hover:text-blue-300 transition">
                    Free Bank Statement Analyser
                  </h3>
                  <p className="text-xs text-slate-400 mt-1.5 leading-relaxed">
                    Upload PDF, Excel, or CSV statements to uncover spending categories, top
                    merchants, bank charges, and savings insights without signing up.
                  </p>
                </div>
              </div>
              <span className="inline-flex items-center gap-1.5 text-xs font-bold text-blue-400 group-hover:translate-x-0.5 transition">
                <span>Analyse Statement Free</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </span>
            </a>

            <a
              href="/uae-salary-savings-calculator"
              onClick={(e) => {
                e.preventDefault();
                handleOpenTool('/uae-salary-savings-calculator');
              }}
              className="group p-5 rounded-2xl bg-slate-900/90 hover:bg-slate-900 border border-slate-800 hover:border-teal-500/50 shadow-xl transition flex flex-col justify-between gap-4"
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="w-11 h-11 rounded-xl bg-teal-500/15 border border-teal-500/30 flex items-center justify-center text-teal-400">
                    <Calculator className="w-5 h-5" />
                  </div>
                  <span className="px-2 py-0.5 rounded-full bg-teal-500/15 border border-teal-500/30 text-teal-300 text-[10px] font-bold uppercase">
                    100% Local
                  </span>
                </div>
                <div>
                  <h3 className="text-base font-bold text-white group-hover:text-teal-300 transition">
                    UAE Salary &amp; Savings Calculator
                  </h3>
                  <p className="text-xs text-slate-400 mt-1.5 leading-relaxed">
                    Plan your UAE monthly budget, rent cheques, emergency fund, remittances, and
                    5-year savings projections in AED.
                  </p>
                </div>
              </div>
              <span className="inline-flex items-center gap-1.5 text-xs font-bold text-teal-400 group-hover:translate-x-0.5 transition">
                <span>Calculate Savings Free</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </span>
            </a>
          </div>
        </div>
      </section>

      {/* Three-Step How It Works Section */}
      <section
        id="how-it-works"
        className="py-14 sm:py-20 px-4 sm:px-6 border-t border-slate-800/80 bg-slate-900/25"
      >
        <div className="max-w-6xl mx-auto space-y-10">
          <div className="text-center max-w-2xl mx-auto space-y-2.5">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-blue-500/10 border border-blue-500/25 text-blue-300 text-[11px] font-bold uppercase tracking-wider">
              How It Works
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
              From raw bank PDF to clear AED insights in 3 steps
            </h2>
            <p className="text-sm text-slate-400">
              No bank portal credentials, no manual spreadsheets, and full review before anything is
              saved.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {HOW_IT_WORKS_STEPS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.step}
                  className="p-6 rounded-2xl bg-slate-900/85 border border-slate-800 relative flex flex-col justify-between space-y-4"
                >
                  <div className="space-y-4">
                    <div className="flex items-center justify-between">
                      <div
                        className={`w-11 h-11 rounded-xl border flex items-center justify-center ${item.bg}`}
                      >
                        <Icon className={`w-5 h-5 ${item.color}`} />
                      </div>
                      <span className="text-xs font-mono font-bold text-slate-500">
                        STEP {item.step}
                      </span>
                    </div>
                    <h3 className="text-base sm:text-lg font-bold text-white">{item.title}</h3>
                    <p className="text-xs sm:text-sm text-slate-400 leading-relaxed">{item.desc}</p>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
            <button
              type="button"
              onClick={() => handleStartFree('landing_how_it_works')}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs sm:text-sm font-bold shadow-lg shadow-blue-600/25 transition whitespace-nowrap"
            >
              <span>Analyse My Statement Free</span>
              <ArrowRight className="w-4 h-4 shrink-0" />
            </button>
            <button
              type="button"
              onClick={() => handleOpenDemo('landing_how_it_works')}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 min-h-[44px] px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs sm:text-sm font-semibold transition whitespace-nowrap"
            >
              <PlayCircle className="w-4 h-4 text-blue-400 shrink-0" />
              <span>Try Interactive Demo First</span>
            </button>
          </div>
        </div>
      </section>

      {/* Supported 11 Verified UAE Banks Responsive Grid */}
      <section
        id="banks"
        className="py-14 sm:py-20 border-y border-slate-800/80 bg-[#0b0f19] px-4 sm:px-6"
      >
        <div className="max-w-6xl mx-auto space-y-8">
          <div className="text-center max-w-2xl mx-auto space-y-2.5">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-slate-800/90 border border-slate-700 text-slate-300 text-[11px] font-bold uppercase tracking-wider">
              <Building2 className="w-3.5 h-3.5 text-blue-400" />
              11 Verified UAE Banks
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
              Dedicated parsers for major UAE credit card issuers
            </h2>
            <p className="text-sm text-slate-400">
              Supports password-protected PDF, CSV, and Excel statements across conventional and
              Islamic UAE credit cards.
            </p>
          </div>

          <div className="grid grid-cols-1 xs:grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 sm:gap-4">
            {UAE_BANKS.map((bank) => (
              <div
                key={bank.code}
                className="p-4 rounded-2xl bg-slate-900/85 border border-slate-800 hover:border-slate-700 transition flex items-start gap-3"
              >
                <div
                  className={`w-10 h-10 rounded-xl bg-gradient-to-br border flex items-center justify-center font-mono text-[11px] font-black shrink-0 ${bank.accent}`}
                >
                  {bank.code}
                </div>
                <div className="min-w-0">
                  <h3 className="text-sm font-bold text-white leading-tight truncate">
                    {bank.name}
                  </h3>
                  <p className="text-[11px] text-slate-400 mt-0.5 truncate">{bank.fullName}</p>
                  <span className="inline-block mt-1.5 px-2 py-0.5 rounded-md bg-slate-950 border border-slate-800 text-[10px] font-semibold text-slate-300">
                    {bank.category} • PDF / CSV / XLSX
                  </span>
                </div>
              </div>
            ))}
          </div>

          <p className="text-center text-[11px] text-slate-500 max-w-2xl mx-auto">
            CardWise is an independent personal finance tool and is not affiliated with, endorsed
            by, or partnered with any bank listed above. All bank names and trademarks belong to
            their respective owners.
          </p>
        </div>
      </section>

      {/* Features Grid */}
      <section id="features" className="py-14 sm:py-20 px-4 sm:px-6">
        <div className="max-w-6xl mx-auto space-y-10">
          <div className="text-center max-w-2xl mx-auto space-y-2.5">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
              Built for how UAE credit cards actually work
            </h2>
            <p className="text-sm text-slate-400">
              Conventional &amp; Islamic cards, multi-line CIP/EPP installments, password-locked PDFs,
              and Total Payment Due vs. Total Outstanding handled out of the box.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {FEATURES.map((feat) => {
              const Icon = feat.icon;
              return (
                <div
                  key={feat.title}
                  className="p-6 rounded-2xl bg-slate-900/80 border border-slate-800 hover:border-slate-700 transition space-y-3"
                >
                  <div
                    className={`w-10 h-10 rounded-xl border flex items-center justify-center ${feat.bg}`}
                  >
                    <Icon className={`w-5 h-5 ${feat.color}`} />
                  </div>
                  <h3 className="text-base font-bold text-white">{feat.title}</h3>
                  <p className="text-xs sm:text-sm text-slate-400 leading-relaxed">{feat.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Security & UAE PDPL Highlight Band (Audited against actual codebase) */}
      <section id="security" className="py-12 sm:py-16 px-4 sm:px-6">
        <div className="max-w-6xl mx-auto rounded-3xl bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950/40 border border-slate-800 p-6 sm:p-10">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
            <div className="lg:col-span-5 space-y-3">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[11px] font-bold">
                <Lock className="w-3 h-3" /> Privacy-First Architecture
              </span>
              <h2 className="text-2xl font-extrabold text-white tracking-tight">
                Your bank statements are never kept permanently.
              </h2>
              <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
                Designed around UAE Personal Data Protection Law (Federal Decree-Law No. 45/2021)
                principles. CardWise never asks for online banking logins, OTPs, full 16-digit card
                numbers, or CVV codes.
              </p>
              <button
                type="button"
                onClick={() => setLegalTab('security')}
                className="inline-flex items-center gap-1.5 min-h-[40px] text-xs font-semibold text-blue-400 hover:text-blue-300 transition pt-1"
              >
                <span>Read full security architecture details</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              <div className="p-4 rounded-2xl bg-slate-950/70 border border-slate-800 space-y-1.5">
                <FileCheck2 className="w-5 h-5 text-emerald-400" />
                <h3 className="text-xs font-bold text-white">In-Memory &amp; Shredded PDFs</h3>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Manual PDF uploads are parsed in memory without disk storage. Email-staged PDFs
                  are overwritten with random bytes and deleted once approved or dismissed.
                </p>
              </div>
              <div className="p-4 rounded-2xl bg-slate-950/70 border border-slate-800 space-y-1.5">
                <KeyRound className="w-5 h-5 text-blue-400" />
                <h3 className="text-xs font-bold text-white">Encrypted Secrets</h3>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Optional saved PDF passwords and IMAP App Passwords are encrypted at rest with
                  Fernet (AES-128-CBC + HMAC-SHA256) and never sent back to the browser.
                </p>
              </div>
              <div className="p-4 rounded-2xl bg-slate-950/70 border border-slate-800 space-y-1.5">
                <Layers className="w-5 h-5 text-purple-400" />
                <h3 className="text-xs font-bold text-white">1-Click Export &amp; Erase</h3>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Export your complete financial data as JSON or CSV anytime, or permanently delete
                  your account and all records with password confirmation.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Pricing Section (AED — Existing prices preserved) */}
      <section id="pricing" ref={pricingSectionRef} className="py-14 sm:py-20 px-4 sm:px-6">
        <div className="max-w-4xl mx-auto space-y-8">
          <div className="text-center space-y-3">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
              Simple, transparent UAE pricing
            </h2>
            <p className="text-sm text-slate-400">
              Start free with up to 5 cards. Upgrade only when you want unlimited cards and
              automated email syncing.
            </p>

            {/* Billing Interval Toggle */}
            <div className="inline-flex items-center p-1 rounded-xl bg-slate-900 border border-slate-800 mt-2">
              <button
                type="button"
                onClick={() => setBillingInterval('monthly')}
                className={`min-h-[40px] px-4 py-1.5 rounded-lg text-xs font-semibold transition whitespace-nowrap ${
                  billingInterval === 'monthly'
                    ? 'bg-slate-800 text-white'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Monthly
              </button>
              <button
                type="button"
                onClick={() => setBillingInterval('yearly')}
                className={`min-h-[40px] px-4 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 whitespace-nowrap ${
                  billingInterval === 'yearly'
                    ? 'bg-blue-600 text-white shadow'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <span>Yearly</span>
                <span className="px-1.5 py-0.5 rounded bg-emerald-400/20 text-emerald-200 text-[10px] font-bold">
                  Save 44%
                </span>
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Free Plan */}
            <div className="p-6 sm:p-7 rounded-2xl bg-slate-900/80 border border-slate-800 flex flex-col justify-between space-y-6">
              <div className="space-y-4">
                <div>
                  <h3 className="text-lg font-bold text-white">Free</h3>
                  <p className="text-xs text-slate-400">
                    Great for everyday UAE credit card tracking
                  </p>
                </div>
                <div className="flex items-baseline gap-1.5">
                  <span className="text-3xl font-black font-mono text-white tabular-nums whitespace-nowrap">
                    AED 0
                  </span>
                  <span className="text-xs text-slate-400">/ forever</span>
                </div>
                <ul className="space-y-2.5 text-xs text-slate-300 pt-2">
                  {[
                    'Up to 5 active UAE credit cards',
                    'Manual PDF, CSV & Excel statement import (11 UAE banks)',
                    'Dashboard, custom categories, rules & All-Time analytics',
                    'EMI progress & Finance Charges visibility + payment reminders',
                    'Fernet-encrypted PDF passwords & automatic PDF shredding',
                  ].map((item) => (
                    <li key={item} className="flex items-start gap-2">
                      <Check className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <button
                type="button"
                onClick={() => handleStartFree('landing_pricing', 'free')}
                className="w-full min-h-[44px] py-2.5 px-4 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-white text-xs font-bold transition whitespace-nowrap"
              >
                Analyse My Statement Free
              </button>
            </div>

            {/* Pro Plan */}
            <div className="p-6 sm:p-7 rounded-2xl bg-gradient-to-b from-blue-950/50 to-slate-900 border border-blue-500/40 shadow-2xl shadow-blue-900/20 flex flex-col justify-between space-y-6 relative">
              <span className="absolute -top-3 right-6 px-3 py-1 rounded-full bg-blue-600 text-white text-[10px] font-bold uppercase tracking-wider shadow">
                Most Popular
              </span>
              <div className="space-y-4">
                <div>
                  <h3 className="text-lg font-bold text-white">CardWise Pro</h3>
                  <p className="text-xs text-blue-200/75">
                    For multi-card power users across the UAE
                  </p>
                </div>
                <div className="flex items-baseline gap-1.5 flex-wrap">
                  <span className="text-3xl font-black font-mono text-white tabular-nums whitespace-nowrap">
                    {billingInterval === 'yearly' ? 'AED 100' : 'AED 15'}
                  </span>
                  <span className="text-xs text-slate-400 whitespace-nowrap">
                    {billingInterval === 'yearly' ? '/ year (~AED 8.33/mo)' : '/ month'}
                  </span>
                </div>
                <ul className="space-y-2.5 text-xs text-slate-200 pt-2">
                  {[
                    'Unlimited UAE & international credit cards',
                    'Automatic email-forwarding inbox + 1-click read-only IMAP sync',
                    'Private customizable Calendar Reminder Feed (.ics)',
                    'Full Installment Plans (EMI/CIP/EPP) & Finance Charges audit',
                    '1-click full JSON & CSV export + priority bank parser updates',
                  ].map((item) => (
                    <li key={item} className="flex items-start gap-2">
                      <Check className="w-4 h-4 text-blue-400 shrink-0 mt-0.5" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <button
                type="button"
                onClick={() => handleStartFree('landing_pricing', billingInterval)}
                className="w-full min-h-[44px] py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold shadow-lg shadow-blue-600/30 transition whitespace-nowrap"
              >
                {billingInterval === 'yearly'
                  ? 'Start with CardWise Pro — AED 100/yr'
                  : 'Start with CardWise Pro — AED 15/mo'}
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Comprehensive FAQ Section */}
      <section
        id="faq"
        className="py-14 sm:py-20 px-4 sm:px-6 border-t border-slate-800/80 bg-slate-900/20"
      >
        <div className="max-w-4xl mx-auto space-y-8">
          <div className="text-center space-y-2.5">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-slate-800 border border-slate-700 text-slate-300 text-[11px] font-bold uppercase tracking-wider">
              <HelpCircle className="w-3.5 h-3.5 text-blue-400" />
              Frequently Asked Questions
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
              Clear answers about privacy, statements &amp; plans
            </h2>
            <p className="text-sm text-slate-400">
              Everything you should know before uploading your first UAE credit card statement.
            </p>
          </div>

          <div className="space-y-3">
            {FAQ_ITEMS.map((item) => {
              const isOpen = openFaqId === item.id;
              return (
                <div
                  key={item.id}
                  className={`rounded-2xl border transition ${
                    isOpen
                      ? 'bg-slate-900/95 border-blue-500/40'
                      : 'bg-slate-900/60 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    aria-controls={`faq-panel-${item.id}`}
                    onClick={() => setOpenFaqId(isOpen ? null : item.id)}
                    className="w-full min-h-[52px] px-5 py-4 flex items-center justify-between gap-4 text-left"
                  >
                    <span className="text-sm font-bold text-white leading-snug">
                      {item.question}
                    </span>
                    <ChevronDown
                      className={`w-4 h-4 text-slate-400 shrink-0 transition-transform duration-200 ${
                        isOpen ? 'rotate-180 text-blue-400' : ''
                      }`}
                    />
                  </button>
                  {isOpen && (
                    <div
                      id={`faq-panel-${item.id}`}
                      className="px-5 pb-5 text-xs sm:text-sm text-slate-300 leading-relaxed border-t border-slate-800/80 pt-3.5"
                    >
                      {item.answer}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Professional Multi-Column Footer */}
      <footer className="border-t border-slate-800/80 bg-[#080b13] pt-12 pb-10 px-4 sm:px-6 text-xs text-slate-400">
        <div className="max-w-6xl mx-auto space-y-10">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-8">
            {/* Brand Column */}
            <div className="lg:col-span-5 space-y-3">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center text-white shadow-lg shadow-blue-500/25">
                  <CreditCard className="w-4 h-4" />
                </div>
                <span className="text-base font-bold text-white tracking-tight">CardWise</span>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed max-w-sm">
                UAE credit card statement analyser &amp; expense tracker built for AED balances,
                installment plans (EMIs), finance charges, and payment due reminders.
              </p>
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <a
                  href="/bank-statement-analyser"
                  onClick={(e) => {
                    e.preventDefault();
                    handleOpenTool('/bank-statement-analyser');
                  }}
                  className="inline-flex items-center min-h-[40px] px-3.5 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition whitespace-nowrap"
                >
                  Analyse My Statement Free
                </a>
                <button
                  type="button"
                  onClick={() => handleStartFree('landing_footer')}
                  className="min-h-[40px] px-3.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-semibold transition whitespace-nowrap"
                >
                  Create Free Account
                </button>
                <button
                  type="button"
                  onClick={() => handleOpenDemo('landing_footer')}
                  className="min-h-[40px] px-3.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 text-xs font-semibold transition whitespace-nowrap"
                >
                  Live Demo
                </button>
              </div>
            </div>

            {/* Product Links */}
            <div className="lg:col-span-2 space-y-3">
              <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
                Product
              </h3>
              <ul className="space-y-2">
                <li>
                  <a href="#banks" className="hover:text-white transition inline-block py-0.5">
                    Supported Banks
                  </a>
                </li>
                <li>
                  <a href="#pricing" className="hover:text-white transition inline-block py-0.5">
                    Pricing
                  </a>
                </li>
                <li>
                  <a
                    href="#how-it-works"
                    className="hover:text-white transition inline-block py-0.5"
                  >
                    How It Works
                  </a>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => handleOpenDemo('landing_footer')}
                    className="hover:text-white transition py-0.5 text-left"
                  >
                    Explore Live Demo
                  </button>
                </li>
                {FREE_TOOLS.map((tool) => (
                  <li key={tool.id}>
                    <a
                      href={tool.path}
                      onClick={(e) => {
                        e.preventDefault();
                        handleOpenTool(tool.path);
                      }}
                      className="text-emerald-400 hover:text-emerald-300 transition inline-block py-0.5 font-medium"
                    >
                      Free {tool.name}
                    </a>
                  </li>
                ))}
              </ul>
            </div>

            {/* Support Links */}
            <div className="lg:col-span-2 space-y-3">
              <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
                Support
              </h3>
              <ul className="space-y-2">
                <li>
                  <button
                    type="button"
                    onClick={() => setSupportModalTab('help')}
                    className="hover:text-white transition py-0.5 text-left"
                  >
                    Help Centre
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setSupportModalTab('contact')}
                    className="hover:text-white transition py-0.5 text-left"
                  >
                    Contact
                  </button>
                </li>
                <li>
                  <a href="#faq" className="hover:text-white transition inline-block py-0.5">
                    FAQ
                  </a>
                </li>
              </ul>
            </div>

            {/* Legal & Security Links */}
            <div className="lg:col-span-3 space-y-3">
              <h3 className="text-[11px] font-bold uppercase tracking-wider text-slate-300">
                Legal &amp; Security
              </h3>
              <ul className="space-y-2">
                <li>
                  <button
                    type="button"
                    onClick={() => setLegalTab('privacy')}
                    className="hover:text-white transition py-0.5 text-left"
                  >
                    Privacy Policy
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setLegalTab('terms')}
                    className="hover:text-white transition py-0.5 text-left"
                  >
                    Terms of Service
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => setLegalTab('security')}
                    className="hover:text-white transition py-0.5 text-left"
                  >
                    Security
                  </button>
                </li>
              </ul>
            </div>
          </div>

          <div className="pt-6 border-t border-slate-800/80 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 text-[11px] text-slate-500">
            <p>
              © {CURRENT_YEAR} CardWise. Independent personal expense tool — not a bank
              or regulated financial advisor.
            </p>
            <p>Currency: AED • Aligned with UAE PDPL principles</p>
          </div>
        </div>
      </footer>

      {/* UAE PDPL Privacy, Security & Terms Modal */}
      <LegalModal
        isOpen={Boolean(legalTab)}
        initialTab={legalTab || 'privacy'}
        onClose={() => setLegalTab(null)}
      />

      {/* Help Centre & Contact Modal */}
      {supportModalTab && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="support-modal-title"
        >
          <div className="w-full max-w-lg bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden max-h-[88vh] flex flex-col">
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-800">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-blue-500/15 border border-blue-500/30 text-blue-400">
                  {supportModalTab === 'contact' ? (
                    <MessageSquare className="w-4 h-4" />
                  ) : (
                    <HelpCircle className="w-4 h-4" />
                  )}
                </div>
                <h2 id="support-modal-title" className="text-base font-bold text-white">
                  {supportModalTab === 'contact' ? 'Contact CardWise' : 'CardWise Help Centre'}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setSupportModalTab(null)}
                aria-label="Close modal"
                className="min-w-[40px] min-h-[40px] flex items-center justify-center rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="px-5 pt-3 flex items-center gap-2 border-b border-slate-800 pb-3">
              <button
                type="button"
                onClick={() => setSupportModalTab('help')}
                className={`min-h-[38px] px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  supportModalTab === 'help'
                    ? 'bg-blue-600 text-white'
                    : 'bg-slate-950 text-slate-400 hover:text-white border border-slate-800'
                }`}
              >
                Help Centre
              </button>
              <button
                type="button"
                onClick={() => setSupportModalTab('contact')}
                className={`min-h-[38px] px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  supportModalTab === 'contact'
                    ? 'bg-blue-600 text-white'
                    : 'bg-slate-950 text-slate-400 hover:text-white border border-slate-800'
                }`}
              >
                Contact Support
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-4 text-xs text-slate-300 leading-relaxed">
              {supportModalTab === 'help' ? (
                <>
                  <div className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 space-y-1">
                    <h3 className="font-bold text-white">1. Importing a UAE Bank Statement</h3>
                    <p className="text-slate-400">
                      Add your card under <em>My Cards</em> (only nickname, bank, and last 4 digits),
                      then open <em>Import Statement</em> and upload your monthly PDF, CSV, or Excel
                      file. If the PDF is password-protected, enter the unlock password when prompted.
                    </p>
                  </div>
                  <div className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 space-y-1">
                    <h3 className="font-bold text-white">2. Reviewing Before Committing</h3>
                    <p className="text-slate-400">
                      Inspect parsed transactions, EMIs, finance charges, and the detected Total
                      Payment Due in the Review Queue. Changing a merchant&apos;s category teaches
                      CardWise a rule for future statements.
                    </p>
                  </div>
                  <div className="p-3.5 rounded-xl bg-slate-950/70 border border-slate-800 space-y-1">
                    <h3 className="font-bold text-white">3. Reporting a Statement Layout Change</h3>
                    <p className="text-slate-400">
                      If a UAE bank changes its PDF format, click <em>Report Parsing Issue</em>{' '}
                      inside the Import page. CardWise automatically strips card numbers, IBANs, and
                      emails before storing your diagnostic note.
                    </p>
                  </div>
                  <div className="pt-1">
                    <a
                      href="#faq"
                      onClick={() => setSupportModalTab(null)}
                      className="inline-flex items-center gap-1.5 text-blue-400 hover:text-blue-300 font-semibold"
                    >
                      <span>Browse all Frequently Asked Questions</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </a>
                  </div>
                </>
              ) : (
                <>
                  <p>
                    Need help with a UAE bank statement parser, billing, or a data privacy request?
                    Reach our team directly:
                  </p>
                  <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2">
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="text-slate-400">General &amp; Parser Support</span>
                      <a
                        href="mailto:support@cardwise.ae"
                        className="font-mono font-bold text-blue-400 hover:text-blue-300 underline"
                      >
                        support@cardwise.ae
                      </a>
                    </div>
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="text-slate-400">Privacy &amp; UAE PDPL Requests</span>
                      <a
                        href="mailto:privacy@cardwise.ae"
                        className="font-mono font-bold text-blue-400 hover:text-blue-300 underline"
                      >
                        privacy@cardwise.ae
                      </a>
                    </div>
                  </div>
                  <p className="text-[11px] text-amber-200/85 bg-amber-950/30 border border-amber-500/30 rounded-xl p-3">
                    Security reminder: Please never email unredacted bank statements, PDF passwords,
                    or card numbers. Use the in-app PII-redacted issue reporter for statement
                    formatting feedback.
                  </p>
                </>
              )}
            </div>

            <div className="px-5 py-3.5 border-t border-slate-800 flex justify-end bg-slate-950/60">
              <button
                type="button"
                onClick={() => setSupportModalTab(null)}
                className="min-h-[40px] px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white transition"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
