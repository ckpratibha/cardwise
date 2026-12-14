import React, { useEffect, useRef, useState } from 'react';
import {
  Mail,
  Copy,
  Check,
  RefreshCw,
  ChevronDown,
  ChevronUp,
  Sparkles,
  CalendarClock,
  UploadCloud,
  AlertCircle,
  CheckCircle2,
} from 'lucide-react';
import { api } from '../services/api';

export default function EmailForwardingCard({ cards = [], onStaged }) {
  const [status, setStatus] = useState(null);
  const [isExpanded, setIsExpanded] = useState(false);
  const [copiedKey, setCopiedKey] = useState('');
  const [isRotating, setIsRotating] = useState(false);
  const [isTesting, setIsTesting] = useState(false);
  const [testFeedback, setTestFeedback] = useState({ type: '', message: '' });
  const testFileInputRef = useRef(null);

  useEffect(() => {
    api
      .getInboundStatus()
      .then((data) => setStatus(data))
      .catch(() => {});
  }, []);

  if (!status) return null;

  const copyText = (key, text) => {
    if (!text) return;
    navigator.clipboard?.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(''), 2000);
  };

  const handleRotate = async () => {
    if (
      !window.confirm(
        'Generate a new private forwarding address? Your old forwarding address and calendar feed URL will immediately stop working.'
      )
    ) {
      return;
    }
    setIsRotating(true);
    try {
      const res = await api.rotateForwardingAddress();
      setStatus((prev) => ({
        ...prev,
        forwarding_address: res.forwarding_address,
        calendar_feed_url: res.calendar_feed_url,
      }));
      setTestFeedback({ type: 'success', message: 'Generated a fresh private forwarding address & calendar feed.' });
    } catch (err) {
      setTestFeedback({ type: 'error', message: err.message || 'Failed to rotate address' });
    } finally {
      setIsRotating(false);
    }
  };

  const handleTestForwardFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setIsTesting(true);
    setTestFeedback({ type: '', message: '' });
    try {
      const staged = await api.testInboundForward(file, {
        emailSender: 'estatement@bank.example',
        emailSubject: `Forwarded Statement — ${file.name}`,
      });
      setTestFeedback({
        type: 'success',
        message: `Staged "${staged.filename}" into your Pending Review Queue (${staged.status.replace('_', ' ')}).`,
      });
      if (onStaged) onStaged(staged);
    } catch (err) {
      setTestFeedback({ type: 'error', message: err.message || 'Failed to stage forwarded file' });
    } finally {
      setIsTesting(false);
      if (testFileInputRef.current) testFileInputRef.current.value = '';
    }
  };

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl space-y-4">
      {/* Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="p-2 rounded-xl bg-blue-500/15 border border-blue-500/30 text-blue-300 shrink-0">
            <Mail className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold text-white">Auto-Forward Statements by Email</h2>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wide bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                Gmail • Outlook • iCloud
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              Forward bank e-statements to your private CardWise inbox — auto-matched, decrypted, and staged in your Review Queue.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setIsExpanded((v) => !v)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 transition"
        >
          <span>{isExpanded ? 'Hide Setup Guide' : '60-Sec Setup & Calendar Feed'}</span>
          {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
        </button>
      </div>

      {/* Private Forwarding Address Bar */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 p-3 rounded-xl bg-slate-950/80 border border-slate-800">
        <div className="flex-1 min-w-0">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 mb-0.5">
            Your Private Statement Inbox
          </div>
          <code className="text-xs sm:text-sm font-mono text-blue-300 break-all">
            {status.forwarding_address}
          </code>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => copyText('addr', status.forwarding_address)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition"
          >
            {copiedKey === 'addr' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
            <span>{copiedKey === 'addr' ? 'Copied' : 'Copy Address'}</span>
          </button>
          <button
            type="button"
            onClick={handleRotate}
            disabled={isRotating}
            title="Generate a new private forwarding address"
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-semibold transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isRotating ? 'animate-spin' : ''}`} />
            <span className="hidden sm:inline">Rotate</span>
          </button>
        </div>
      </div>

      {testFeedback.message && (
        <div
          className={`flex items-center gap-2 p-3 rounded-xl text-xs border ${
            testFeedback.type === 'success'
              ? 'bg-emerald-950/40 border-emerald-500/35 text-emerald-300'
              : 'bg-red-950/40 border-red-500/35 text-red-300'
          }`}
        >
          {testFeedback.type === 'success' ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertCircle className="w-4 h-4 shrink-0" />
          )}
          <span>{testFeedback.message}</span>
        </div>
      )}

      {/* Expandable 60-Second Setup Guide + Test Forward + Calendar Feed */}
      {isExpanded && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-1">
          {/* Step-by-step Gmail / Outlook filter */}
          <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-3">
            <div className="flex items-center gap-2 text-xs font-bold text-white">
              <Sparkles className="w-4 h-4 text-amber-400" />
              <span>60-Second Gmail Auto-Forward Setup</span>
            </div>
            <ol className="text-xs text-slate-400 space-y-1.5 list-decimal list-inside">
              <li>
                In Gmail → <strong className="text-slate-200">Settings → Forwarding &amp; POP/IMAP</strong>, add your private CardWise inbox above as a forwarding address.
              </li>
              <li>
                Open <strong className="text-slate-200">Filters &amp; Blocked Addresses → Create a new filter</strong> and paste the UAE bank filter below into <em>Has the words</em>.
              </li>
              <li>
                Choose <strong className="text-slate-200">Forward it to</strong> your CardWise address — new bank PDFs will land in your Review Queue automatically!
              </li>
            </ol>

            <div className="p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  UAE Bank Statement Gmail Filter
                </span>
                <button
                  type="button"
                  onClick={() => copyText('filter', status.gmail_filter_query)}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-400 hover:text-blue-300"
                >
                  {copiedKey === 'filter' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                  <span>{copiedKey === 'filter' ? 'Copied' : 'Copy Filter'}</span>
                </button>
              </div>
              <code className="block text-[11px] font-mono text-slate-300 break-words leading-relaxed">
                {status.gmail_filter_query}
              </code>
            </div>
          </div>

          {/* Right Column: Private Calendar Feed + Test Forward Locally */}
          <div className="space-y-4">
            <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-2.5">
              <div className="flex items-center gap-2 text-xs font-bold text-white">
                <CalendarClock className="w-4 h-4 text-emerald-400" />
                <span>Private Calendar Reminder Feed (7-Day Alerts)</span>
              </div>
              <p className="text-xs text-slate-400">
                Subscribe once in <strong className="text-slate-200">Google Calendar</strong> (<em>Other calendars → From URL</em>) or <strong className="text-slate-200">Apple Calendar</strong> — all card payment due reminders stay synced automatically with zero OAuth.
              </p>
              <div className="flex items-center gap-2 p-2 rounded-lg bg-slate-900 border border-slate-800">
                <code className="text-[11px] font-mono text-emerald-300 truncate flex-1">
                  {status.calendar_feed_url}
                </code>
                <button
                  type="button"
                  onClick={() => copyText('cal', status.calendar_feed_url)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/35 text-emerald-300 text-[11px] font-semibold shrink-0"
                >
                  {copiedKey === 'cal' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                  <span>{copiedKey === 'cal' ? 'Copied' : 'Copy .ics URL'}</span>
                </button>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-3">
              <div>
                <h3 className="text-xs font-bold text-white">Test Inbound Forwarding Locally</h3>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Simulate forwarding a statement PDF/CSV through the inbound webhook directly into your Review Queue.
                </p>
              </div>
              <input
                ref={testFileInputRef}
                type="file"
                accept=".pdf,.csv,.xlsx,.xls"
                onChange={handleTestForwardFile}
                className="hidden"
              />
              <button
                type="button"
                disabled={isTesting}
                onClick={() => testFileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white text-xs font-semibold shrink-0 transition"
              >
                <UploadCloud className="w-3.5 h-3.5" />
                <span>{isTesting ? 'Staging...' : 'Test Forward'}</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
