import React, { useEffect, useRef, useState } from 'react';
import {
  Mail,
  MailCheck,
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
  Settings2,
  Unplug,
  Lock,
  ExternalLink,
  Eye,
  EyeOff,
  Inbox,
  Download,
  PlayCircle,
  X,
} from 'lucide-react';
import { api } from '../services/api';

const IMAP_PROVIDERS = [
  { id: 'gmail', label: 'Gmail', host: 'imap.gmail.com', port: 993 },
  { id: 'outlook', label: 'Outlook', host: 'outlook.office365.com', port: 993 },
  { id: 'icloud', label: 'iCloud', host: 'imap.mail.me.com', port: 993 },
  { id: 'yahoo', label: 'Yahoo', host: 'imap.mail.yahoo.com', port: 993 },
  { id: 'custom', label: 'Custom IMAP', host: '', port: 993 },
];

export default function EmailIngestionCard({ onQueueUpdated }) {
  const [isExpanded, setIsExpanded] = useState(false);
  const [activeTab, setActiveTab] = useState('forward'); // 'forward' | 'imap'

  // --- Auto-Forward & Calendar state ---
  const [inboundStatus, setInboundStatus] = useState(null);
  const [showForwardGuide, setShowForwardGuide] = useState(false);
  const [showAdvancedFilter, setShowAdvancedFilter] = useState(false);
  const [showSetupVideo, setShowSetupVideo] = useState(false);
  const [copiedKey, setCopiedKey] = useState('');
  const [isRotating, setIsRotating] = useState(false);
  const [isTestingForward, setIsTestingForward] = useState(false);
  const testFileInputRef = useRef(null);
  const videoRef = useRef(null);

  const jumpToVideoSecond = (sec) => {
    if (videoRef.current) {
      videoRef.current.currentTime = sec;
      videoRef.current.play().catch(() => {});
    }
  };

  // --- Manual IMAP Sync state ---
  const [imapConfig, setImapConfig] = useState(null);
  const [showImapForm, setShowImapForm] = useState(false);
  const [provider, setProvider] = useState('gmail');
  const [imapHost, setImapHost] = useState('imap.gmail.com');
  const [imapPort, setImapPort] = useState(993);
  const [imapEmail, setImapEmail] = useState('');
  const [imapPassword, setImapPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [isSavingImap, setIsSavingImap] = useState(false);
  const [syncDays, setSyncDays] = useState(30);
  const [isSyncing, setIsSyncing] = useState(false);

  // Shared feedback banner
  const [feedback, setFeedback] = useState({ type: '', message: '' });

  useEffect(() => {
    api
      .getInboundStatus()
      .then((data) => setInboundStatus(data))
      .catch(() => {});

    api
      .getEmailSyncConfig()
      .then((data) => {
        setImapConfig(data);
        setImapHost(data.imap_host || 'imap.gmail.com');
        setImapPort(data.imap_port || 993);
        setImapEmail(data.imap_email || '');
        const matched = IMAP_PROVIDERS.find((p) => p.host && p.host === data.imap_host);
        setProvider(matched ? matched.id : 'custom');
      })
      .catch(() => {});
  }, []);

  if (!inboundStatus && !imapConfig) return null;

  const copyText = (key, text) => {
    if (!text) return;
    navigator.clipboard?.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(''), 2000);
  };

  const escapeXmlAttr = (str) =>
    String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/'/g, '&apos;')
      .replace(/"/g, '&quot;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');

  const handleDownloadGmailFilterXml = () => {
    if (!inboundStatus?.forwarding_address || !inboundStatus?.gmail_filter_query) return;
    const xml = [
      "<?xml version='1.0' encoding='UTF-8'?>",
      "<feed xmlns='http://www.w3.org/2005/Atom' xmlns:apps='http://schemas.google.com/apps/2006'>",
      '  <title>CardWise UAE Bank Statements Auto-Forward</title>',
      '  <entry>',
      "    <category term='filter'></category>",
      '    <title>Forward UAE Credit Card Statements to CardWise</title>',
      `    <apps:property name='hasTheWord' value='${escapeXmlAttr(inboundStatus.gmail_filter_query)}'/>`,
      `    <apps:property name='forwardTo' value='${escapeXmlAttr(inboundStatus.forwarding_address)}'/>`,
      "    <apps:property name='sizeOperator' value='s_sl'/>",
      "    <apps:property name='sizeUnit' value='s_smb'/>",
      '  </entry>',
      '</feed>',
    ].join('\n');

    const blob = new Blob([xml], { type: 'application/xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'cardwise-gmail-auto-forward.xml';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    setFeedback({
      type: 'success',
      message:
        'Downloaded "cardwise-gmail-auto-forward.xml"! Now click "Open Gmail Filters", click "Import filters", and pick that file.',
    });
  };

  // --- Auto-Forward handlers ---
  const handleRotate = async () => {
    if (
      !window.confirm(
        'Generate a new private forwarding address? Your old forwarding address and calendar feed URL will immediately stop working.'
      )
    ) {
      return;
    }
    setIsRotating(true);
    setFeedback({ type: '', message: '' });
    try {
      const res = await api.rotateForwardingAddress();
      setInboundStatus((prev) => ({
        ...prev,
        forwarding_address: res.forwarding_address,
        calendar_feed_url: res.calendar_feed_url,
      }));
      setFeedback({ type: 'success', message: 'Generated a fresh private forwarding address & calendar feed.' });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to rotate forwarding address.' });
    } finally {
      setIsRotating(false);
    }
  };

  const handleTestForwardFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setIsTestingForward(true);
    setFeedback({ type: '', message: '' });
    try {
      const staged = await api.testInboundForward(file, {
        emailSender: 'estatement@bank.example',
        emailSubject: `Forwarded Statement — ${file.name}`,
      });
      setFeedback({
        type: 'success',
        message: `Staged "${staged.filename}" into your Pending Review Queue (${staged.status.replace('_', ' ')}).`,
      });
      if (onQueueUpdated) onQueueUpdated();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to stage forwarded file.' });
    } finally {
      setIsTestingForward(false);
      if (testFileInputRef.current) testFileInputRef.current.value = '';
    }
  };

  // --- Manual IMAP Sync handlers ---
  const handleSelectProvider = (p) => {
    setProvider(p.id);
    if (p.host) {
      setImapHost(p.host);
      setImapPort(p.port);
    }
  };

  const handleSaveImap = async (e) => {
    e.preventDefault();
    setFeedback({ type: '', message: '' });
    if (!imapEmail.trim() || !imapPassword.trim() || !imapHost.trim()) {
      setFeedback({ type: 'error', message: 'Please fill in your email, IMAP host, and App Password.' });
      return;
    }
    setIsSavingImap(true);
    try {
      const updated = await api.saveEmailSyncConfig({
        imap_host: imapHost.trim(),
        imap_port: Number(imapPort) || 993,
        imap_email: imapEmail.trim(),
        imap_password: imapPassword,
      });
      setImapConfig(updated);
      setImapPassword('');
      setShowImapForm(false);
      setFeedback({
        type: 'success',
        message: `Connected read-only to ${updated.imap_email}! Click "Sync Email Now" anytime to pull new statements.`,
      });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Could not verify IMAP login.' });
    } finally {
      setIsSavingImap(false);
    }
  };

  const handleDisconnectImap = async () => {
    if (!window.confirm('Disconnect manual inbox sync and permanently delete your saved App Password?')) return;
    setFeedback({ type: '', message: '' });
    try {
      await api.disconnectEmailSync();
      setImapConfig((prev) => ({ ...prev, connected: false }));
      setShowImapForm(false);
      setFeedback({ type: 'success', message: 'Disconnected manual inbox sync and erased saved credentials.' });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to disconnect inbox sync.' });
    }
  };

  const handleSyncNow = async () => {
    setIsSyncing(true);
    setFeedback({ type: '', message: '' });
    try {
      const res = await api.runEmailSync({ days: Number(syncDays), skip_already_imported: true });
      setImapConfig((prev) => ({ ...prev, last_sync_at: res.last_sync_at }));
      if (res.staged_count > 0) {
        setFeedback({
          type: 'success',
          message: `Scanned ${res.scanned_emails} emails — staged ${res.staged_count} new statement${
            res.staged_count === 1 ? '' : 's'
          } into your Pending Review Queue below!`,
        });
      } else {
        const extra =
          res.already_staged_count > 0
            ? ` (${res.already_staged_count} already in your Review Queue)`
            : res.already_imported_skipped > 0
            ? ` (${res.already_imported_skipped} already imported)`
            : '';
        setFeedback({
          type: 'success',
          message: `Checked ${res.scanned_emails} recent emails — everything is up to date${extra}.`,
        });
      }
      if (onQueueUpdated) onQueueUpdated();
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to sync statements from email.' });
    } finally {
      setIsSyncing(false);
    }
  };

  const formatLastSync = (iso) => {
    if (!iso) return 'Never synced yet';
    try {
      return `Last synced ${new Date(iso).toLocaleString()}`;
    } catch {
      return '';
    }
  };

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-4 sm:p-5 shadow-xl space-y-4">
      {/* Compact 1-Line Header (Collapsed by default for simplicity) */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="p-2 rounded-xl bg-blue-500/15 border border-blue-500/30 text-blue-300 shrink-0">
            {imapConfig?.connected ? <MailCheck className="w-4 h-4" /> : <Mail className="w-4 h-4" />}
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-sm font-bold text-white">Auto-Import Statements from Email</h2>
              <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700">
                Optional
              </span>
              {imapConfig?.connected && (
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                  Inbox Connected
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400">
              Skip downloading PDFs manually — forward bank e-statements or pull them from Gmail / Outlook.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {imapConfig?.connected && (
            <button
              type="button"
              disabled={isSyncing}
              onClick={handleSyncNow}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs font-semibold shadow transition"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isSyncing ? 'animate-spin' : ''}`} />
              <span>{isSyncing ? 'Syncing...' : 'Sync Email Now'}</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setIsExpanded((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition"
          >
            <span>
              {isExpanded
                ? 'Hide Options'
                : imapConfig?.connected
                ? 'Email Settings'
                : 'Set Up Auto-Import'}
            </span>
            {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* Shared Feedback Banner */}
      {feedback.message && (
        <div
          className={`flex items-start gap-2.5 p-3 rounded-xl text-xs border ${
            feedback.type === 'success'
              ? 'bg-emerald-950/40 border-emerald-500/35 text-emerald-300'
              : 'bg-red-950/40 border-red-500/35 text-red-300'
          }`}
        >
          {feedback.type === 'success' ? (
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
          ) : (
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          )}
          <span>{feedback.message}</span>
        </div>
      )}

      {/* Expandable Body */}
      {isExpanded && (
        <div className="pt-3 border-t border-slate-800 space-y-4">
          {/* Simple 2-Tab Switcher */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div className="inline-flex p-1 rounded-xl bg-slate-950 border border-slate-800 self-start">
              <button
                type="button"
                onClick={() => {
                  setActiveTab('forward');
                  setFeedback({ type: '', message: '' });
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  activeTab === 'forward'
                    ? 'bg-blue-600 text-white shadow'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Mail className="w-3.5 h-3.5" />
                <span>Forward by Email</span>
                <span
                  className={`text-[9px] uppercase font-bold px-1.5 py-0.5 rounded ${
                    activeTab === 'forward'
                      ? 'bg-white/20 text-white'
                      : 'bg-emerald-500/15 text-emerald-300'
                  }`}
                >
                  Easiest
                </span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setActiveTab('imap');
                  setFeedback({ type: '', message: '' });
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                  activeTab === 'imap'
                    ? 'bg-blue-600 text-white shadow'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Inbox className="w-3.5 h-3.5" />
                <span>Connect Gmail / Outlook</span>
                {imapConfig?.connected && (
                  <span className="w-2 h-2 rounded-full bg-emerald-400" title="Connected" />
                )}
              </button>
            </div>
            <p className="text-[11px] text-slate-400">
              {activeTab === 'forward'
                ? 'No inbox passwords needed — just forward bank PDFs to your personal CardWise email.'
                : 'Read-only App Password sync for pulling past or new statements in 1 click.'}
            </p>
          </div>

      {/* TAB 1: AUTO-FORWARD + CALENDAR FEED */}
      {activeTab === 'forward' && inboundStatus && (
        <div className="space-y-3">
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 p-3 rounded-xl bg-slate-950/80 border border-slate-800">
            <div className="flex-1 min-w-0">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mb-0.5">
                Forward your bank statement emails to:
              </div>
              <code className="text-xs sm:text-sm font-mono text-blue-300 break-all">
                {inboundStatus.forwarding_address}
              </code>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => copyText('addr', inboundStatus.forwarding_address)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition"
              >
                {copiedKey === 'addr' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copiedKey === 'addr' ? 'Copied' : 'Copy Email'}</span>
              </button>
              <button
                type="button"
                onClick={() => setShowSetupVideo(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-300 text-xs font-semibold transition"
              >
                <PlayCircle className="w-3.5 h-3.5" />
                <span>Watch 30s Setup Video</span>
              </button>
              <button
                type="button"
                onClick={() => setShowForwardGuide((v) => !v)}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition"
              >
                <span>{showForwardGuide ? 'Hide Guide' : 'How to Set Up & Calendar'}</span>
                {showForwardGuide ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
              </button>
              <button
                type="button"
                onClick={handleRotate}
                disabled={isRotating}
                title="Generate a new private forwarding address"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800/70 hover:bg-slate-700 text-slate-400 hover:text-slate-200 text-xs font-semibold transition"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isRotating ? 'animate-spin' : ''}`} />
                <span className="hidden sm:inline">New Address</span>
              </button>
            </div>
          </div>

          {showForwardGuide && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-1">
              {/* Simple Non-Technical Gmail Setup */}
              <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-bold text-white">
                    <Sparkles className="w-4 h-4 text-amber-400" />
                    <span>Easy Setup — No Technical Knowledge Needed</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowSetupVideo(true)}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-300 text-[11px] font-semibold transition"
                  >
                    <PlayCircle className="w-3.5 h-3.5" />
                    <span>Watch 30s Setup Video</span>
                  </button>
                </div>

                {/* Zero-Setup Manual Forward Callout */}
                <div className="p-3 rounded-lg bg-emerald-950/25 border border-emerald-500/25 text-xs text-slate-300 leading-relaxed">
                  <strong className="text-emerald-300">Fastest way (0 setup):</strong> Whenever your bank
                  emails a statement, just tap <strong className="text-white">Forward</strong> in Gmail,
                  Outlook, or Apple Mail and send it to your CardWise email above.
                </div>

                {/* Optional 2-Step Automatic Gmail Setup */}
                <div className="space-y-2.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Or Make Gmail Forward Automatically (2 Simple Steps)
                  </div>

                  {/* Step 1 */}
                  <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-2">
                    <div className="text-xs text-slate-200">
                      <span className="inline-flex items-center justify-center w-4 h-4 rounded-full bg-blue-600 text-white text-[10px] font-bold mr-1.5">
                        1
                      </span>
                      <strong>Add your CardWise email to Gmail</strong> — click below, press{' '}
                      <strong className="text-white">Add a forwarding address</strong>, paste, and confirm.
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        copyText('addr', inboundStatus.forwarding_address);
                        window.open('https://mail.google.com/mail/u/0/#settings/fwdandpop', '_blank', 'noopener');
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition"
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                      <span>Copy Email &amp; Open Gmail Forwarding</span>
                    </button>
                  </div>

                  {/* Step 2 */}
                  <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-2">
                    <div className="text-xs text-slate-200">
                      <span className="inline-flex items-center justify-center w-4 h-4 rounded-full bg-blue-600 text-white text-[10px] font-bold mr-1.5">
                        2
                      </span>
                      <strong>Import our ready-made UAE banks rule</strong> — download the file below,
                      open Gmail Filters, click <strong className="text-white">Import filters</strong>, and
                      choose the file.
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={handleDownloadGmailFilterXml}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold transition"
                      >
                        <Download className="w-3.5 h-3.5" />
                        <span>Download Ready-Made Gmail Rule</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          window.open('https://mail.google.com/mail/u/0/#settings/filters', '_blank', 'noopener')
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition"
                      >
                        <ExternalLink className="w-3.5 h-3.5 text-blue-400" />
                        <span>Open Gmail Filters</span>
                      </button>
                    </div>
                  </div>
                </div>

                {/* Hidden Advanced Raw Query (for Outlook / power users only) */}
                <div>
                  <button
                    type="button"
                    onClick={() => setShowAdvancedFilter((v) => !v)}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-slate-300 transition"
                  >
                    <span>{showAdvancedFilter ? 'Hide manual filter text' : 'Need manual filter text? (Advanced)'}</span>
                    {showAdvancedFilter ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                  </button>
                  {showAdvancedFilter && (
                    <div className="mt-2 p-2.5 rounded-lg bg-slate-900 border border-slate-800 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                          UAE Bank Filter Query
                        </span>
                        <button
                          type="button"
                          onClick={() => copyText('filter', inboundStatus.gmail_filter_query)}
                          className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-400 hover:text-blue-300"
                        >
                          {copiedKey === 'filter' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                          <span>{copiedKey === 'filter' ? 'Copied' : 'Copy'}</span>
                        </button>
                      </div>
                      <code className="block text-[11px] font-mono text-slate-300 break-words leading-relaxed">
                        {inboundStatus.gmail_filter_query}
                      </code>
                    </div>
                  )}
                </div>
              </div>

              {/* Right Column: Private Calendar Feed + Test Forward Locally */}
              <div className="space-y-4">
                <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-3">
                  <div className="flex items-center gap-2 text-xs font-bold text-white">
                    <CalendarClock className="w-4 h-4 text-emerald-400" />
                    <span>Auto-Sync Payment Reminders to Calendar</span>
                  </div>
                  <p className="text-xs text-slate-400">
                    Add your card due-date reminders to <strong className="text-slate-200">Google Calendar</strong>,{' '}
                    <strong className="text-slate-200">Apple Calendar</strong>, or{' '}
                    <strong className="text-slate-200">Outlook</strong> once — updates automatically whenever
                    your reminder days or due dates change.
                  </p>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        copyText('cal', inboundStatus.calendar_feed_url);
                        window.open(
                          'https://calendar.google.com/calendar/u/0/r/settings/addbyurl',
                          '_blank',
                          'noopener'
                        );
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold transition"
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                      <span>Copy Link &amp; Open Google Calendar</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => copyText('cal', inboundStatus.calendar_feed_url)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold transition"
                    >
                      {copiedKey === 'cal' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      <span>{copiedKey === 'cal' ? 'Copied' : 'Copy Calendar Link'}</span>
                    </button>
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-3">
                  <div>
                    <h3 className="text-xs font-bold text-white">Try Forwarding with a Sample File</h3>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Pick a PDF/CSV from your device to see how emailed statements land in your Review Queue.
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
                    disabled={isTestingForward}
                    onClick={() => testFileInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white text-xs font-semibold shrink-0 transition"
                  >
                    <UploadCloud className="w-3.5 h-3.5" />
                    <span>{isTestingForward ? 'Staging...' : 'Test Now'}</span>
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: MANUAL INBOX SYNC (ENCRYPTED READ-ONLY IMAP) */}
      {activeTab === 'imap' && imapConfig && (
        <div className="space-y-3">
          {imapConfig.connected ? (
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-3.5 rounded-xl bg-slate-950/80 border border-emerald-500/25">
              <div className="space-y-0.5 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wide bg-emerald-500/15 text-emerald-300 border border-emerald-500/35">
                    Connected • Read-Only SSL
                  </span>
                  <span className="text-xs font-semibold text-white truncate">{imapConfig.imap_email}</span>
                </div>
                <p className="text-[11px] text-slate-400">
                  {imapConfig.imap_host} • {formatLastSync(imapConfig.last_sync_at)}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <select
                  value={syncDays}
                  onChange={(e) => setSyncDays(Number(e.target.value))}
                  disabled={isSyncing}
                  className="px-2.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs font-medium text-slate-200 focus:outline-none focus:border-blue-500"
                >
                  <option value={14}>Last 14 days</option>
                  <option value={30}>Last 30 days</option>
                  <option value={60}>Last 60 days</option>
                </select>
                <button
                  type="button"
                  onClick={handleSyncNow}
                  disabled={isSyncing}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs font-semibold shadow-lg shadow-blue-600/25 transition active:scale-95"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isSyncing ? 'animate-spin' : ''}`} />
                  <span>{isSyncing ? 'Syncing Inbox...' : 'Sync Email Now'}</span>
                </button>
                <button
                  type="button"
                  onClick={() => setShowImapForm((s) => !s)}
                  title="Edit IMAP connection"
                  className="p-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 transition"
                >
                  <Settings2 className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={handleDisconnectImap}
                  title="Disconnect & delete saved App Password"
                  className="p-2 rounded-xl bg-slate-800 hover:bg-red-950/60 border border-slate-700 hover:border-red-500/40 text-slate-400 hover:text-red-300 transition"
                >
                  <Unplug className="w-4 h-4" />
                </button>
              </div>
            </div>
          ) : (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl bg-slate-950/80 border border-slate-800">
              <div className="text-xs text-slate-300">
                <strong className="text-white">Optional direct inbox pull:</strong> Connect a read-only Gmail, Outlook, or iCloud App Password to pull recent statements on demand (also works locally on <code className="text-blue-300">127.0.0.1</code>).
              </div>
              <button
                type="button"
                onClick={() => setShowImapForm((s) => !s)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shrink-0 transition"
              >
                <Lock className="w-3.5 h-3.5" />
                <span>{showImapForm ? 'Hide Form' : 'Connect Inbox'}</span>
              </button>
            </div>
          )}

          {(showImapForm || !imapConfig.connected) && showImapForm && (
            <form
              onSubmit={handleSaveImap}
              className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-4"
            >
              <div className="flex flex-wrap items-center gap-1.5">
                {IMAP_PROVIDERS.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => handleSelectProvider(p)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
                      provider === p.id
                        ? 'bg-blue-600/20 border-blue-500/50 text-blue-300'
                        : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {p.label}
                  </button>
                ))}
              </div>

              {provider === 'gmail' && (
                <div className="p-3 rounded-lg bg-blue-950/25 border border-blue-500/25 text-xs text-slate-300 space-y-1">
                  <div className="font-semibold text-blue-300 flex items-center justify-between gap-2">
                    <span>How to get a Gmail App Password (30 seconds)</span>
                    <a
                      href="https://myaccount.google.com/apppasswords"
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-blue-400 hover:text-blue-300 underline"
                    >
                      <span>Open Google App Passwords</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                  <p className="text-[11px] text-slate-400">
                    Enable 2-Step Verification on Google, create an App Password named{' '}
                    <strong className="text-slate-200">CardWise</strong>, and paste the 16-character code below. Stored Fernet-encrypted; connects strictly <strong className="text-slate-200">read-only</strong>.
                  </p>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                    Email Address
                  </label>
                  <input
                    type="email"
                    required
                    value={imapEmail}
                    onChange={(e) => setImapEmail(e.target.value)}
                    placeholder="deepakpr91@gmail.com"
                    className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                    {provider === 'gmail' ? '16-Character Gmail App Password' : 'IMAP App Password'}
                  </label>
                  <div className="relative">
                    <input
                      type={showPw ? 'text' : 'password'}
                      required
                      value={imapPassword}
                      onChange={(e) => setImapPassword(e.target.value)}
                      placeholder="xxxx xxxx xxxx xxxx"
                      className="w-full pl-3 pr-9 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPw((s) => !s)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
                    >
                      {showPw ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>

                {provider === 'custom' && (
                  <>
                    <div>
                      <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                        IMAP Server Host
                      </label>
                      <input
                        type="text"
                        required
                        value={imapHost}
                        onChange={(e) => setImapHost(e.target.value)}
                        placeholder="imap.example.com"
                        className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white focus:outline-none focus:border-blue-500"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-semibold text-slate-400 mb-1">
                        SSL Port
                      </label>
                      <input
                        type="number"
                        required
                        value={imapPort}
                        onChange={(e) => setImapPort(Number(e.target.value))}
                        className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white focus:outline-none focus:border-blue-500"
                      />
                    </div>
                  </>
                )}
              </div>

              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowImapForm(false)}
                  className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-300 transition"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSavingImap}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs font-semibold transition"
                >
                  <Lock className="w-3.5 h-3.5" />
                  <span>{isSavingImap ? 'Verifying Login...' : 'Test & Save Encrypted Connection'}</span>
                </button>
              </div>
            </form>
          )}
        </div>
      )}
        </div>
      )}

      {/* 30-Second Gmail Auto-Forward & Calendar Setup Video Modal */}
      {showSetupVideo && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setShowSetupVideo(false)}
        >
          <div
            className="w-full max-w-4xl bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Modal Header */}
            <div className="flex items-center justify-between px-5 py-3.5 bg-slate-800/70 border-b border-slate-800">
              <div className="flex items-center gap-2.5">
                <div className="p-1.5 rounded-lg bg-amber-500/15 border border-amber-500/30 text-amber-300">
                  <PlayCircle className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-white">
                    30-Second Gmail Auto-Forward &amp; Calendar Setup
                  </h3>
                  <p className="text-[11px] text-slate-400">
                    Step-by-step visual guide using demo data — jump to any step below
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowSetupVideo(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
                aria-label="Close setup video"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Video Player */}
            <div className="bg-black aspect-video w-full">
              <video
                ref={videoRef}
                src="/tutorials/gmail-autoforward-setup.webm"
                controls
                autoPlay
                playsInline
                className="w-full h-full object-contain"
              >
                Your browser does not support embedded video playback.
              </video>
            </div>

            {/* Quick Chapter Jump Bar */}
            <div className="px-5 py-3 bg-slate-950/80 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Jump to:
                </span>
                {[
                  { label: '1. Gmail Forwarding (0:05)', sec: 4.6 },
                  { label: '2. Import Rule File (0:12)', sec: 12.1 },
                  { label: '3. Calendar Sync (0:20)', sec: 20.1 },
                ].map((ch) => (
                  <button
                    key={ch.label}
                    type="button"
                    onClick={() => jumpToVideoSecond(ch.sec)}
                    className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-semibold text-slate-200 transition"
                  >
                    {ch.label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                onClick={() => setShowSetupVideo(false)}
                className="px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
