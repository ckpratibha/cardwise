import React, { useState, useEffect } from 'react';
import { X, ShieldCheck, FileText, Lock } from 'lucide-react';

export default function LegalModal({ isOpen, onClose, initialTab = 'privacy' }) {
  const [tab, setTab] = useState(initialTab);

  useEffect(() => {
    if (isOpen) setTab(initialTab);
  }, [isOpen, initialTab]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden max-h-[88vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-emerald-400">
              <ShieldCheck className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">CardWise Privacy, Security &amp; Terms</h2>
              <p className="text-[11px] text-slate-400">Aligned with UAE Federal Decree-Law No. 45/2021 (PDPL)</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Tabs */}
        <div className="px-6 pt-4 flex flex-wrap items-center gap-2 border-b border-slate-800 pb-3">
          {[
            { id: 'privacy', label: 'Privacy Policy (UAE PDPL)', icon: ShieldCheck },
            { id: 'security', label: 'Security & PDF Handling', icon: Lock },
            { id: 'terms', label: 'Terms of Service', icon: FileText },
          ].map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-1.5 min-h-[38px] px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  active
                    ? 'bg-blue-600 text-white shadow'
                    : 'bg-slate-950 text-slate-400 hover:text-slate-200 border border-slate-800'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>

        {/* Body */}
        <div className="p-6 overflow-y-auto space-y-4 text-xs text-slate-300 leading-relaxed">
          {tab === 'privacy' && (
            <>
              <h3 className="text-sm font-bold text-white">1. Data We Collect (Strict Minimization)</h3>
              <p>
                CardWise collects only the minimum information required to organize your credit card statements:
                your account email, display name, card metadata (nickname, bank name, last 4 digits, credit limit,
                and due dates), and parsed transaction line items.
              </p>
              <p className="text-emerald-300 font-medium">
                We NEVER ask for or store your online banking username/password, full 16-digit card numbers, CVV/CVC
                codes, or PINs.
              </p>

              <h3 className="text-sm font-bold text-white">2. How Your Statements Are Processed</h3>
              <p>
                Manually uploaded PDF, CSV, and Excel statements are parsed directly in server memory and are never
                written to disk. Auto-forwarded or read-only IMAP synced PDF statements are temporarily staged in your
                private Review Queue solely so you can unlock and verify them; once you commit or dismiss a statement
                (or delete your account), the raw PDF file is overwritten with random bytes and permanently deleted from disk.
              </p>

              <h3 className="text-sm font-bold text-white">3. Your Rights Under UAE PDPL</h3>
              <ul className="list-disc list-inside space-y-1 text-slate-400">
                <li>
                  <strong className="text-slate-200">Right to Access &amp; Portability:</strong> Export 100% of your
                  cards, transactions, budgets, and rules anytime via <em>Account &amp; Privacy → Export JSON</em> or CSV.
                </li>
                <li>
                  <strong className="text-slate-200">Right to Erasure:</strong> Permanently delete your account,
                  all transactions, encrypted passwords, and staged files in 1 click via <em>Account &amp; Privacy → Delete Account</em>.
                </li>
                <li>
                  <strong className="text-slate-200">Right to Revoke Ingestion:</strong> Rotate your private forwarding
                  address or disconnect read-only IMAP sync at any time to immediately stop ingestion.
                </li>
                <li>
                  <strong className="text-slate-200">Zero Data Selling:</strong> We never sell, rent, or share your
                  transaction history with advertisers, lenders, or data brokers.
                </li>
              </ul>
            </>
          )}

          {tab === 'security' && (
            <>
              <h3 className="text-sm font-bold text-white">Defense-in-Depth Architecture</h3>
              <ul className="list-disc list-inside space-y-2 text-slate-400">
                <li>
                  <strong className="text-slate-200">Strict Tenant Isolation:</strong> Every card, transaction, rule,
                  budget, and pending statement is scoped by authenticated <code className="text-blue-300">user_id</code>{' '}
                  across all API endpoints.
                </li>
                <li>
                  <strong className="text-slate-200">Authenticated Secret Encryption:</strong> Optional saved PDF
                  passwords and IMAP App Passwords are encrypted at rest with Fernet (AES-128-CBC + HMAC-SHA256) and are
                  never returned in API responses or JSON exports.
                </li>
                <li>
                  <strong className="text-slate-200">Secure Sessions:</strong> Account passwords are hashed with
                  PBKDF2-HMAC-SHA256 (310,000 iterations + unique random salt). Sessions use <code className="text-blue-300">httpOnly</code>{' '}
                  signed JWT cookies with rate-limited login endpoints.
                </li>
                <li>
                  <strong className="text-slate-200">Parse-and-Shred:</strong> Staged PDFs are overwritten with random
                  bytes and removed from disk immediately upon commit or dismiss.
                </li>
                <li>
                  <strong className="text-slate-200">PII-Redacted Diagnostics:</strong> Optional parsing issue reports
                  automatically strip 12–19 digit numbers, IBANs, and email addresses server-side before saving.
                </li>
              </ul>
            </>
          )}

          {tab === 'terms' && (
            <>
              <h3 className="text-sm font-bold text-white">1. Informational Analytics Tool Only</h3>
              <p>
                CardWise is a personal expense-tracking and statement-parsing tool designed to help you organize credit
                card statements, installment plans, finance charges, and payment due reminders. CardWise is{' '}
                <strong className="text-white">not a bank, licensed financial institution, payment processor, or
                regulated financial advisor</strong>.
              </p>

              <h3 className="text-sm font-bold text-white">2. User Verification Responsibility</h3>
              <p>
                Because bank PDF layouts may change without notice, all parsed statements pass through a manual Review
                Queue before committing. You are responsible for verifying your official bank statement, payment due
                date, and Total Amount Due before making payments to your bank.
              </p>

              <h3 className="text-sm font-bold text-white">3. Subscriptions &amp; Cancellation</h3>
              <p>
                Free accounts include up to 5 active credit cards. CardWise Pro subscriptions (AED 15/month or AED
                100/year) renew automatically until canceled via the Stripe Customer Billing Portal; canceling stops
                future renewals immediately while preserving access through the end of the billing period.
              </p>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 flex justify-end bg-slate-950/60">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white transition"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
