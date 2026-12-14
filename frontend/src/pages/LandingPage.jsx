import React, { useState } from 'react';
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
} from 'lucide-react';
import LegalModal from '../components/LegalModal';

const UAE_BANKS = [
  'ADCB',
  'HSBC UAE',
  'FAB',
  'Emirates NBD',
  'Emirates Islamic',
  'Dubai Islamic Bank',
  'Mashreq',
  'Standard Chartered',
  'Ajman Bank',
  'CBD',
  'RAKBANK',
];

const FEATURES = [
  {
    icon: Mail,
    color: 'text-blue-400',
    bg: 'bg-blue-500/15 border-blue-500/30',
    title: 'Auto-Forward or 1-Click Inbox Sync',
    desc: 'Forward bank PDFs to your private CardWise inbox or run read-only IMAP sync. Every statement lands in a Review Queue first — never committed blindly.',
  },
  {
    icon: CalendarClock,
    color: 'text-purple-400',
    bg: 'bg-purple-500/15 border-purple-500/30',
    title: 'Installment Plans & EMI Tracker',
    desc: 'Separates CIP, EPP, FlexiPay, Personal Payment Plans, and Balance Transfers from everyday spending with automatic (X/Y) progress badges.',
  },
  {
    icon: Percent,
    color: 'text-rose-400',
    bg: 'bg-rose-500/15 border-rose-500/30',
    title: 'True Finance & Charges Audit',
    desc: 'Spots unitemized interest, Credit Shield, Murabaha profit, late fees, and VAT — reconciled directly against your statement summary to the fils.',
  },
  {
    icon: BellRing,
    color: 'text-amber-400',
    bg: 'bg-amber-500/15 border-amber-500/30',
    title: 'Customizable Payment Reminders',
    desc: 'Get alerted 1 to 30 days before every card due date (default 7 days) via in-app alerts, desktop notifications, and a private Google/Apple/Outlook .ics feed.',
  },
  {
    icon: Tag,
    color: 'text-emerald-400',
    bg: 'bg-emerald-500/15 border-emerald-500/30',
    title: 'Custom Categories & AED Budgets',
    desc: 'Auto-categorizes UAE merchants (ENOC, ADNOC, Salik, DEWA, School Fees) and lets you create custom categories with icons, colors, and merchant rules.',
  },
  {
    icon: ShieldCheck,
    color: 'text-cyan-400',
    bg: 'bg-cyan-500/15 border-cyan-500/30',
    title: 'Zero-PDF Storage & UAE PDPL Ready',
    desc: 'Saved PDF passwords are encrypted with Fernet AES, uploaded PDFs are shredded immediately after commit, and you can export or hard-delete your data anytime.',
  },
];

export default function LandingPage({ onSignIn, onGetStarted }) {
  const [billingInterval, setBillingInterval] = useState('yearly'); // 'monthly' | 'yearly'
  const [legalTab, setLegalTab] = useState(null);

  return (
    <div className="min-h-screen bg-[#0b0f19] text-slate-100 selection:bg-blue-500/30">
      {/* Subtle Ambient Background Glow */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-40 left-1/4 w-[36rem] h-[36rem] rounded-full bg-blue-600/10 blur-3xl" />
        <div className="absolute top-1/3 right-1/6 w-[28rem] h-[28rem] rounded-full bg-indigo-600/10 blur-3xl" />
      </div>

      {/* Top Navigation */}
      <header className="sticky top-0 z-40 bg-[#0b0f19]/85 backdrop-blur-md border-b border-slate-800/80">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center text-white shadow-lg shadow-blue-500/30">
              <CreditCard className="w-5 h-5" />
            </div>
            <div>
              <span className="text-base font-bold text-white tracking-tight block leading-none">
                CardWise
              </span>
              <span className="text-[10px] text-slate-400 font-medium">UAE Credit Card Manager</span>
            </div>
          </div>

          <nav className="hidden md:flex items-center gap-7 text-xs font-semibold text-slate-300">
            <a href="#banks" className="hover:text-white transition">
              UAE Banks
            </a>
            <a href="#features" className="hover:text-white transition">
              Features
            </a>
            <a href="#security" className="hover:text-white transition">
              Security
            </a>
            <a href="#pricing" className="hover:text-white transition">
              Pricing (AED)
            </a>
          </nav>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onSignIn}
              className="px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-200 hover:text-white hover:bg-slate-800/80 transition"
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={onGetStarted}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-600/30 transition active:scale-95"
            >
              <span>Get Started Free</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative pt-14 pb-16 sm:pt-20 sm:pb-24 px-4 sm:px-6">
        <div className="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          {/* Left Copy */}
          <div className="lg:col-span-6 space-y-6">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-500/10 border border-blue-500/30 text-blue-300 text-xs font-semibold">
              <Sparkles className="w-3.5 h-3.5" />
              <span>Built specifically for UAE Credit Cards (11 Major Banks)</span>
            </div>

            <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-[1.12]">
              Every UAE Credit Card.{' '}
              <span className="bg-gradient-to-r from-blue-400 via-indigo-400 to-emerald-400 bg-clip-text text-transparent">
                One Clear Dashboard.
              </span>
            </h1>

            <p className="text-sm sm:text-base text-slate-300 leading-relaxed max-w-xl">
              Stop guessing what&apos;s due across ADCB, HSBC, FAB, Emirates NBD, Mashreq, and Islamic
              cards. CardWise parses your password-protected e-statements in seconds, separates EMIs
              from regular spend, tracks every fils of finance charges, and reminds you before due
              dates.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                type="button"
                onClick={onGetStarted}
                className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-bold shadow-xl shadow-blue-600/30 transition active:scale-95"
              >
                <span>Start Free — Up to 5 Cards Forever</span>
                <ArrowRight className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={onSignIn}
                className="px-5 py-3 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-sm font-semibold transition"
              >
                Sign In
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-slate-400 pt-2">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> No bank login credentials
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> PDFs shredded after import
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> 100% AED native
              </span>
            </div>
          </div>

          {/* Right Live-Style Dashboard Preview Card */}
          <div className="lg:col-span-6">
            <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-5 shadow-2xl space-y-4">
              {/* Mock Window Header */}
              <div className="flex items-center justify-between pb-3 border-b border-slate-800">
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full bg-rose-500/70" />
                  <span className="w-2.5 h-2.5 rounded-full bg-amber-500/70" />
                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-500/70" />
                  <span className="text-[11px] font-mono text-slate-400 ml-2">
                    CardWise • Financial Overview
                  </span>
                </div>
                <span className="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 text-[10px] font-bold">
                  2 Due Soon
                </span>
              </div>

              {/* KPI Row (100% synthetic demo figures) */}
              <div className="grid grid-cols-3 gap-2.5">
                <div className="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
                  <span className="text-[10px] uppercase font-bold text-slate-400 block">
                    Current Balance
                  </span>
                  <span className="text-sm sm:text-base font-mono font-black text-white mt-1 block">
                    AED 8,400.00
                  </span>
                  <span className="text-[10px] text-emerald-400 font-semibold">16.8% Utilized</span>
                </div>
                <div className="p-3 rounded-xl bg-rose-950/25 border border-rose-500/30">
                  <span className="text-[10px] uppercase font-bold text-rose-300 block">
                    Finance &amp; Charges
                  </span>
                  <span className="text-sm sm:text-base font-mono font-black text-rose-300 mt-1 block">
                    AED 75.00
                  </span>
                  <span className="text-[10px] text-slate-400">Interest &amp; fees</span>
                </div>
                <div className="p-3 rounded-xl bg-purple-950/25 border border-purple-500/30">
                  <span className="text-[10px] uppercase font-bold text-purple-300 block">
                    Active EMIs
                  </span>
                  <span className="text-sm sm:text-base font-mono font-black text-purple-200 mt-1 block">
                    AED 750.00
                  </span>
                  <span className="text-[10px] text-purple-300/80">2 monthly plans</span>
                </div>
              </div>

              {/* Card Payment Due Banner Preview */}
              <div className="rounded-xl bg-gradient-to-r from-blue-950/70 to-indigo-950/60 border border-blue-500/30 p-3.5 space-y-2.5">
                <div className="flex items-center justify-between text-xs">
                  <div>
                    <span className="text-[10px] uppercase font-bold text-amber-300 block">
                      Payment Due • In 5d
                    </span>
                    <span className="font-bold text-white">UAE Demo Bank (*1234)</span>
                  </div>
                  <div className="text-right">
                    <span className="text-[10px] uppercase font-bold text-emerald-300 block">
                      Total Payment Due
                    </span>
                    <span className="font-mono font-black text-white">AED 2,450.00</span>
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
                      EMI 3/12
                    </span>
                    <span className="text-slate-200 truncate">Laptop 0% Installment Plan</span>
                  </div>
                  <span className="font-mono font-bold text-purple-300 shrink-0">AED 450.00</span>
                </div>
                <div className="px-3.5 py-2.5 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="px-1.5 py-0.5 rounded bg-purple-500/20 border border-purple-500/30 text-purple-300 text-[10px] font-mono font-bold shrink-0">
                      EMI 2/6
                    </span>
                    <span className="text-slate-200 truncate">Electronics Easy Pay Plan</span>
                  </div>
                  <span className="font-mono font-bold text-purple-300 shrink-0">AED 300.00</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Supported UAE Banks Strip */}
      <section id="banks" className="py-10 border-y border-slate-800/80 bg-slate-900/30 px-4 sm:px-6">
        <div className="max-w-6xl mx-auto space-y-5">
          <p className="text-center text-xs font-bold uppercase tracking-widest text-slate-400">
            Dedicated PDF &amp; Statement Parsers for 11 Major UAE Banks
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2.5">
            {UAE_BANKS.map((bank) => (
              <span
                key={bank}
                className="px-3.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs font-semibold text-slate-200"
              >
                {bank}
              </span>
            ))}
          </div>
        </div>
      </section>

      {/* Features Grid */}
      <section id="features" className="py-16 sm:py-20 px-4 sm:px-6">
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
                  <div className={`w-10 h-10 rounded-xl border flex items-center justify-center ${feat.bg}`}>
                    <Icon className={`w-5 h-5 ${feat.color}`} />
                  </div>
                  <h3 className="text-base font-bold text-white">{feat.title}</h3>
                  <p className="text-xs text-slate-400 leading-relaxed">{feat.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Security & UAE PDPL Highlight Band */}
      <section id="security" className="py-14 px-4 sm:px-6">
        <div className="max-w-6xl mx-auto rounded-3xl bg-gradient-to-br from-slate-900 via-slate-900 to-blue-950/40 border border-slate-800 p-7 sm:p-10">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
            <div className="lg:col-span-5 space-y-3">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[11px] font-bold">
                <Lock className="w-3 h-3" /> Privacy-First Architecture
              </span>
              <h2 className="text-2xl font-extrabold text-white tracking-tight">
                Your bank statements are never stored permanently.
              </h2>
              <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
                Designed around the UAE Personal Data Protection Law (PDPL). CardWise never asks for
                your bank portal password or OTP — only the monthly PDF statements you choose to share.
              </p>
            </div>
            <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              <div className="p-4 rounded-2xl bg-slate-950/70 border border-slate-800 space-y-1.5">
                <FileCheck2 className="w-5 h-5 text-emerald-400" />
                <h4 className="text-xs font-bold text-white">Instant PDF Shredding</h4>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Temporary PDFs are overwritten and deleted the moment you approve or dismiss an import.
                </p>
              </div>
              <div className="p-4 rounded-2xl bg-slate-950/70 border border-slate-800 space-y-1.5">
                <KeyRound className="w-5 h-5 text-blue-400" />
                <h4 className="text-xs font-bold text-white">Encrypted Secrets</h4>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Saved PDF unlock passwords use Fernet AES encryption at rest and are never returned to the browser.
                </p>
              </div>
              <div className="p-4 rounded-2xl bg-slate-950/70 border border-slate-800 space-y-1.5">
                <Layers className="w-5 h-5 text-purple-400" />
                <h4 className="text-xs font-bold text-white">1-Click Export &amp; Erase</h4>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Download your full financial JSON backup or permanently delete your account &amp; data anytime.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Pricing Section (AED) */}
      <section id="pricing" className="py-16 sm:py-20 px-4 sm:px-6">
        <div className="max-w-4xl mx-auto space-y-8">
          <div className="text-center space-y-3">
            <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
              Simple, transparent UAE pricing
            </h2>
            <p className="text-sm text-slate-400">
              Start free with up to 5 cards. Upgrade only when you want unlimited cards and automated email syncing.
            </p>

            {/* Billing Interval Toggle */}
            <div className="inline-flex items-center p-1 rounded-xl bg-slate-900 border border-slate-800 mt-2">
              <button
                type="button"
                onClick={() => setBillingInterval('monthly')}
                className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition ${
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
                className={`px-4 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 ${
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
            <div className="p-7 rounded-2xl bg-slate-900/80 border border-slate-800 flex flex-col justify-between space-y-6">
              <div className="space-y-4">
                <div>
                  <h3 className="text-lg font-bold text-white">Free</h3>
                  <p className="text-xs text-slate-400">Great for everyday UAE credit card tracking</p>
                </div>
                <div className="flex items-baseline gap-1">
                  <span className="text-3xl font-black font-mono text-white">AED 0</span>
                  <span className="text-xs text-slate-400">/ forever</span>
                </div>
                <ul className="space-y-2.5 text-xs text-slate-300 pt-2">
                  {[
                    'Up to 5 active UAE credit cards',
                    'Manual PDF, CSV & Excel statement import (11 UAE banks)',
                    'Dashboard, custom categories, rules & All-Time analytics',
                    'Fernet-encrypted PDF passwords & instant PDF shredding',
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
                onClick={onGetStarted}
                className="w-full py-2.5 px-4 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-white text-xs font-bold transition"
              >
                Create Free Account
              </button>
            </div>

            {/* Pro Plan */}
            <div className="p-7 rounded-2xl bg-gradient-to-b from-blue-950/50 to-slate-900 border border-blue-500/40 shadow-2xl shadow-blue-900/20 flex flex-col justify-between space-y-6 relative">
              <span className="absolute -top-3 right-6 px-3 py-1 rounded-full bg-blue-600 text-white text-[10px] font-bold uppercase tracking-wider shadow">
                Most Popular
              </span>
              <div className="space-y-4">
                <div>
                  <h3 className="text-lg font-bold text-white">CardWise Pro</h3>
                  <p className="text-xs text-blue-200/75">For multi-card power users across the UAE</p>
                </div>
                <div className="flex items-baseline gap-1.5">
                  <span className="text-3xl font-black font-mono text-white">
                    {billingInterval === 'yearly' ? 'AED 100' : 'AED 15'}
                  </span>
                  <span className="text-xs text-slate-400">
                    {billingInterval === 'yearly' ? '/ year (~AED 8.33/mo)' : '/ month'}
                  </span>
                </div>
                <ul className="space-y-2.5 text-xs text-slate-200 pt-2">
                  {[
                    'Unlimited UAE & international credit cards',
                    'Automatic email-forwarding inbox + 1-click IMAP sync',
                    'Private customizable Calendar Reminder Feed (.ics)',
                    'Full EMI / Installment Plans & Finance Charges tracker',
                    '1-click full JSON & CSV export + priority bank parser fixes',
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
                onClick={onGetStarted}
                className="w-full py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold shadow-lg shadow-blue-600/30 transition"
              >
                Get Started with CardWise
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-slate-800/80 py-8 px-4 sm:px-6 text-xs text-slate-500">
        <div className="max-w-6xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center gap-2">
            <CreditCard className="w-4 h-4 text-blue-400" />
            <span className="font-semibold text-slate-300">CardWise</span>
            <span>• Built for UAE Credit Card Holders</span>
          </div>
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => setLegalTab('privacy')}
              className="hover:text-slate-200 underline underline-offset-2"
            >
              Privacy Policy (UAE PDPL)
            </button>
            <button
              type="button"
              onClick={() => setLegalTab('security')}
              className="hover:text-slate-200 underline underline-offset-2"
            >
              Security Guarantee
            </button>
            <button
              type="button"
              onClick={() => setLegalTab('terms')}
              className="hover:text-slate-200 underline underline-offset-2"
            >
              Terms of Service
            </button>
          </div>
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
