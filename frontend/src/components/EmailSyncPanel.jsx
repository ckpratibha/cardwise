import React, { useEffect, useState } from 'react';
import {
  MailCheck,
  RefreshCw,
  Settings2,
  Unplug,
  Lock,
  ExternalLink,
  CheckCircle2,
  AlertCircle,
  Eye,
  EyeOff,
  Inbox,
} from 'lucide-react';
import { api } from '../services/api';

const PROVIDERS = [
  { id: 'gmail', label: 'Gmail', host: 'imap.gmail.com', port: 993 },
  { id: 'outlook', label: 'Outlook', host: 'outlook.office365.com', port: 993 },
  { id: 'icloud', label: 'iCloud', host: 'imap.mail.me.com', port: 993 },
  { id: 'yahoo', label: 'Yahoo', host: 'imap.mail.yahoo.com', port: 993 },
  { id: 'custom', label: 'Custom IMAP', host: '', port: 993 },
];

export default function EmailSyncPanel({ onSynced }) {
  const [config, setConfig] = useState(null);
  const [showSetup, setShowSetup] = useState(false);

  // Connection form state
  const [provider, setProvider] = useState('gmail');
  const [imapHost, setImapHost] = useState('imap.gmail.com');
  const [imapPort, setImapPort] = useState(993);
  const [imapEmail, setImapEmail] = useState('');
  const [imapPassword, setImapPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  // Sync run state
  const [days, setDays] = useState(30);
  const [isSyncing, setIsSyncing] = useState(false);
  const [feedback, setFeedback] = useState({ type: '', message: '' });

  useEffect(() => {
    api
      .getEmailSyncConfig()
      .then((data) => {
        setConfig(data);
        setImapHost(data.imap_host || 'imap.gmail.com');
        setImapPort(data.imap_port || 993);
        setImapEmail(data.imap_email || '');
        const matched = PROVIDERS.find((p) => p.host && p.host === data.imap_host);
        setProvider(matched ? matched.id : 'custom');
      })
      .catch(() => {});
  }, []);

  if (!config) return null;

  const handleSelectProvider = (p) => {
    setProvider(p.id);
    if (p.host) {
      setImapHost(p.host);
      setImapPort(p.port);
    }
  };

  const handleSaveConfig = async (e) => {
    e.preventDefault();
    setFeedback({ type: '', message: '' });
    if (!imapEmail.trim() || !imapPassword.trim() || !imapHost.trim()) {
      setFeedback({ type: 'error', message: 'Please fill in your email, IMAP host, and App Password.' });
      return;
    }
    setIsSaving(true);
    try {
      const updated = await api.saveEmailSyncConfig({
        imap_host: imapHost.trim(),
        imap_port: Number(imapPort) || 993,
        imap_email: imapEmail.trim(),
        imap_password: imapPassword,
      });
      setConfig(updated);
      setImapPassword('');
      setShowSetup(false);
      setFeedback({
        type: 'success',
        message: `Connected read-only to ${updated.imap_email}! Click "Sync Email Now" anytime to pull new bank PDFs.`,
      });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Could not verify IMAP login.' });
    } finally {
      setIsSaving(false);
    }
  };

  const handleDisconnect = async () => {
    if (!window.confirm('Disconnect email sync and permanently delete your saved App Password?')) return;
    setFeedback({ type: '', message: '' });
    try {
      await api.disconnectEmailSync();
      setConfig((prev) => ({ ...prev, connected: false }));
      setShowSetup(false);
      setFeedback({ type: 'success', message: 'Disconnected email sync and erased saved credentials.' });
    } catch (err) {
      setFeedback({ type: 'error', message: err.message || 'Failed to disconnect email sync.' });
    }
  };

  const handleSyncNow = async () => {
    setIsSyncing(true);
    setFeedback({ type: '', message: '' });
    try {
      const res = await api.runEmailSync({ days: Number(days), skip_already_imported: true });
      setConfig((prev) => ({ ...prev, last_sync_at: res.last_sync_at }));
      if (res.staged_count > 0) {
        setFeedback({
          type: 'success',
          message: `Synced ${res.scanned_emails} emails — staged ${res.staged_count} new statement${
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
      if (onSynced) onSynced(res);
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
    <div className="bg-slate-900 border border-blue-500/35 rounded-2xl p-5 shadow-xl space-y-4">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="p-2.5 rounded-xl bg-blue-500/15 border border-blue-500/30 text-blue-300 shrink-0">
            {config.connected ? <MailCheck className="w-5 h-5" /> : <Inbox className="w-5 h-5" />}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-bold text-white">Sync Statements from Email</h2>
              {config.connected ? (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wide bg-emerald-500/15 text-emerald-300 border border-emerald-500/35">
                  Connected • Read-Only
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wide bg-slate-800 text-slate-300 border border-slate-700">
                  1-Click Manual Sync
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              {config.connected
                ? `${config.imap_email} (${config.imap_host}) • ${formatLastSync(config.last_sync_at)}`
                : 'Connect Gmail (App Password), Outlook, or iCloud once to pull new UAE bank PDF statements straight into your Review Queue.'}
            </p>
          </div>
        </div>

        {/* Action Controls */}
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {config.connected ? (
            <>
              <select
                value={days}
                onChange={(e) => setDays(Number(e.target.value))}
                disabled={isSyncing}
                className="px-2.5 py-2 rounded-xl bg-slate-950 border border-slate-700 text-xs font-medium text-slate-200 focus:outline-none focus:border-blue-500"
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
                onClick={() => setShowSetup((s) => !s)}
                title="Edit email connection"
                className="p-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 transition"
              >
                <Settings2 className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={handleDisconnect}
                title="Disconnect & delete saved App Password"
                className="p-2 rounded-xl bg-slate-800 hover:bg-red-950/60 border border-slate-700 hover:border-red-500/40 text-slate-400 hover:text-red-300 transition"
              >
                <Unplug className="w-4 h-4" />
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => setShowSetup((s) => !s)}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-600/25 transition"
            >
              <Lock className="w-3.5 h-3.5" />
              <span>{showSetup ? 'Hide Connection Form' : 'Connect Email to Enable Manual Sync'}</span>
            </button>
          )}
        </div>
      </div>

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

      {/* Connection Setup Form */}
      {showSetup && (
        <form
          onSubmit={handleSaveConfig}
          className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 space-y-4"
        >
          {/* Provider Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            {PROVIDERS.map((p) => (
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
                1. Make sure 2-Step Verification is enabled on your Google Account. 2. Open App Passwords, name it{' '}
                <strong className="text-slate-200">CardWise</strong>, and paste the 16-character password below. CardWise encrypts it with Fernet and connects strictly in{' '}
                <strong className="text-slate-200">read-only</strong> mode (never marks emails read or deletes anything).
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
              onClick={() => setShowSetup(false)}
              className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-300 transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSaving}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs font-semibold transition"
            >
              <Lock className="w-3.5 h-3.5" />
              <span>{isSaving ? 'Verifying Login...' : 'Test & Save Encrypted Connection'}</span>
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
