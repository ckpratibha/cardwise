import React, { useState, useEffect } from 'react';
import { X, Flag, ShieldCheck, CheckCircle2, AlertCircle } from 'lucide-react';
import { api } from '../services/api';

const ISSUE_TYPES = [
  { value: 'missing_transactions', label: 'Missing transactions' },
  { value: 'wrong_amount', label: 'Wrong amount or Debit/Credit sign' },
  { value: 'wrong_due_date', label: 'Wrong Due Date or Total Payment Due' },
  { value: 'missed_installment', label: 'Missed Installment / EMI plan' },
  { value: 'missed_finance_charge', label: 'Missed Finance Charge / Interest / VAT' },
  { value: 'wrong_bank_match', label: 'Matched to the wrong card' },
  { value: 'other', label: 'Other layout / formatting issue' },
];

export default function ReportParsingIssueModal({ isOpen, onClose, context = {} }) {
  const [bankName, setBankName] = useState('');
  const [issueType, setIssueType] = useState('missing_transactions');
  const [notes, setNotes] = useState('');
  const [includeMetadata, setIncludeMetadata] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [status, setStatus] = useState({ type: '', message: '' });

  useEffect(() => {
    if (isOpen) {
      setBankName(context.bankName || '');
      setIssueType(context.issueType || 'missing_transactions');
      setNotes('');
      setStatus({ type: '', message: '' });
    }
  }, [isOpen, context.bankName, context.issueType]);

  if (!isOpen) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setStatus({ type: '', message: '' });
    if (notes.trim().length < 3) {
      setStatus({ type: 'error', message: 'Please describe briefly what looked wrong.' });
      return;
    }
    setIsSubmitting(true);
    try {
      await api.submitParsingIssue({
        card_id: context.cardId || null,
        bank_name: bankName.trim() || 'Unknown',
        filename: context.filename || '',
        detected_format: context.detectedFormat || 'pdf',
        issue_type: issueType,
        notes: notes.trim(),
        sample_context: includeMetadata ? context.sampleContext || '' : null,
      });
      setStatus({
        type: 'success',
        message: 'Thanks! Your PII-redacted parsing report has been logged so we can improve support for this bank layout.',
      });
      setNotes('');
    } catch (err) {
      setStatus({ type: 'error', message: err.message || 'Could not submit report.' });
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-300">
              <Flag className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white">Report Parsing Issue</h3>
              <p className="text-[11px] text-slate-400">
                Help improve UAE bank statement accuracy
              </p>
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

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          {status.message && (
            <div
              className={`flex items-start gap-2 p-3 rounded-xl text-xs border ${
                status.type === 'success'
                  ? 'bg-emerald-950/40 border-emerald-500/35 text-emerald-300'
                  : 'bg-red-950/40 border-red-500/35 text-red-300'
              }`}
            >
              {status.type === 'success' ? (
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              ) : (
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              )}
              <span>{status.message}</span>
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1">
              Bank / Card Issuer
            </label>
            <input
              type="text"
              required
              value={bankName}
              onChange={(e) => setBankName(e.target.value)}
              placeholder="e.g. Emirates NBD, DIB, ADCB, HSBC, CBD, RAKBANK"
              className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1">
              What Looked Wrong?
            </label>
            <select
              value={issueType}
              onChange={(e) => setIssueType(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white focus:outline-none focus:border-blue-500"
            >
              {ISSUE_TYPES.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1">
              Details
            </label>
            <textarea
              rows={3}
              required
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="e.g. Page 2 installment plan was skipped, or Total Payment Due picked up Total Outstanding instead."
              className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-blue-500 resize-none"
            />
          </div>

          <label className="flex items-start gap-2 text-[11px] text-slate-400 cursor-pointer">
            <input
              type="checkbox"
              checked={includeMetadata}
              onChange={(e) => setIncludeMetadata(e.target.checked)}
              className="mt-0.5 rounded border-slate-700 bg-slate-950 text-blue-600"
            />
            <span>
              Attach anonymized summary diagnostics (detected format, row count, headers). No raw PDF or passwords are ever attached.
            </span>
          </label>

          <div className="flex items-center gap-2 p-2.5 rounded-lg bg-emerald-950/25 border border-emerald-500/25 text-[11px] text-emerald-300">
            <ShieldCheck className="w-4 h-4 shrink-0" />
            <span>Card numbers, IBANs, and emails are automatically redacted server-side.</span>
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-300 transition"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="px-4 py-2 rounded-xl bg-amber-600 hover:bg-amber-500 disabled:opacity-60 text-white text-xs font-semibold transition"
            >
              {isSubmitting ? 'Submitting...' : 'Submit Report'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
