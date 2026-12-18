import React, { useState } from 'react';
import {
  X,
  ShieldCheck,
  Download,
  KeyRound,
  Trash2,
  LogOut,
  CheckCircle2,
  AlertCircle,
  Mail,
  Copy,
  Database,
} from 'lucide-react';
import { api } from '../services/api';
import DoubleConfirmModal from './DoubleConfirmModal';

export default function AccountSecurityModal({
  isOpen,
  onClose,
  user,
  cards = [],
  onDataChanged,
  onSignedOut,
}) {
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [pwStatus, setPwStatus] = useState({ type: '', message: '' });
  const [isUpdatingPw, setIsUpdatingPw] = useState(false);

  const [isExporting, setIsExporting] = useState(false);
  const [copiedForward, setCopiedForward] = useState(false);
  const [forwardingAddr, setForwardingAddr] = useState(user?.forwarding_address || '');
  const [isRotatingAddress, setIsRotatingAddress] = useState(false);
  const [rotateConfirmOpen, setRotateConfirmOpen] = useState(false);
  const [rotateStatus, setRotateStatus] = useState('');

  React.useEffect(() => {
    if (user?.forwarding_address) setForwardingAddr(user.forwarding_address);
  }, [user?.forwarding_address]);

  // 2-step permanent account deletion
  const [deleteStep, setDeleteStep] = useState(0); // 0 = closed, 1 = confirm warning, 2 = password confirm
  const [deletePassword, setDeletePassword] = useState('');
  const [deleteError, setDeleteError] = useState('');
  const [isDeleting, setIsDeleting] = useState(false);

  // Protected Data Management: bulk clear transactions
  const [clearCardId, setClearCardId] = useState('');
  const [clearConfirmOpen, setClearConfirmOpen] = useState(false);
  const [isClearingTx, setIsClearingTx] = useState(false);
  const [clearStatus, setClearStatus] = useState('');

  if (!isOpen || !user) return null;

  const handleChangePassword = async (e) => {
    e.preventDefault();
    setPwStatus({ type: '', message: '' });
    if (newPassword.length < 8) {
      setPwStatus({ type: 'error', message: 'New password must be at least 8 characters.' });
      return;
    }
    setIsUpdatingPw(true);
    try {
      await api.changePassword(currentPassword, newPassword);
      setCurrentPassword('');
      setNewPassword('');
      setPwStatus({ type: 'success', message: 'Account password updated successfully.' });
    } catch (err) {
      setPwStatus({ type: 'error', message: err.message || 'Failed to update password.' });
    } finally {
      setIsUpdatingPw(false);
    }
  };

  const handleExport = async () => {
    setIsExporting(true);
    try {
      const payload = await api.exportAccountData();
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      const today = new Date().toISOString().slice(0, 10);
      a.href = url;
      a.download = `cardwise-export-${today}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      alert(err.message || 'Failed to export account data');
    } finally {
      setIsExporting(false);
    }
  };

  const handleDeleteAccount = async (e) => {
    e.preventDefault();
    setDeleteError('');
    if (!deletePassword) {
      setDeleteError('Please enter your account password to confirm permanent deletion.');
      return;
    }
    setIsDeleting(true);
    try {
      await api.deleteAccount(deletePassword);
      onClose();
      onSignedOut();
    } catch (err) {
      setDeleteError(err.message || 'Failed to delete account');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleConfirmClearTransactions = async () => {
    setIsClearingTx(true);
    setClearStatus('');
    try {
      await api.clearAllTransactions(clearCardId ? Number(clearCardId) : null);
      setClearConfirmOpen(false);
      setClearStatus(
        clearCardId
          ? 'All transactions and statement imports for the selected card were deleted.'
          : 'All transactions and statement imports across your cards were deleted.'
      );
      if (onDataChanged) await onDataChanged();
    } catch (err) {
      alert(err.message || 'Failed to clear transactions');
    } finally {
      setIsClearingTx(false);
    }
  };

  const selectedClearCard = cards.find((c) => Number(c.id) === Number(clearCardId));

  const handleCopyForwarding = () => {
    const addr = forwardingAddr || user.forwarding_address;
    if (!addr) return;
    navigator.clipboard?.writeText(addr);
    setCopiedForward(true);
    setTimeout(() => setCopiedForward(false), 2000);
  };

  const handleConfirmRotateAddress = async () => {
    setIsRotatingAddress(true);
    setRotateStatus('');
    try {
      const res = await api.rotateForwardingAddress();
      if (res.forwarding_address) setForwardingAddr(res.forwarding_address);
      setRotateConfirmOpen(false);
      setRotateStatus(
        'Generated a new private CardWise email address and calendar link. Update any forwarding rules or calendar subscriptions that used the old address.'
      );
      if (onDataChanged) await onDataChanged();
    } catch (err) {
      alert(err.message || 'Could not regenerate forwarding address.');
    } finally {
      setIsRotatingAddress(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-emerald-500/15 border border-emerald-500/30 text-emerald-400">
              <ShieldCheck className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">Account &amp; Privacy</h2>
              <p className="text-xs text-slate-400">{user.email}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-6 space-y-6 overflow-y-auto">
          {/* Private CardWise Email & Protected Address Regeneration */}
          {(forwardingAddr || user.forwarding_address) && (
            <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-blue-300">
                  <Mail className="w-3.5 h-3.5" />
                  <span>Your Private CardWise Email</span>
                </div>
                <button
                  type="button"
                  onClick={() => setRotateConfirmOpen(true)}
                  className="text-[11px] font-semibold text-amber-300 hover:text-amber-200 transition"
                >
                  Regenerate Address
                </button>
              </div>
              <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900 border border-slate-800">
                <code className="text-xs text-slate-200 truncate">{forwardingAddr || user.forwarding_address}</code>
                <button
                  type="button"
                  onClick={handleCopyForwarding}
                  className="flex items-center gap-1 text-[11px] font-semibold text-blue-400 hover:text-blue-300 shrink-0"
                >
                  <Copy className="w-3.5 h-3.5" />
                  <span>{copiedForward ? 'Copied' : 'Copy'}</span>
                </button>
              </div>
              <p className="text-[11px] text-slate-400 leading-relaxed">
                Keep this address private. Regenerating it immediately disables your old address and calendar subscription link, which will stop any existing automatic forwarding rules until you update them.
              </p>
              {rotateStatus && (
                <p className="text-[11px] text-emerald-300">{rotateStatus}</p>
              )}
              {rotateConfirmOpen && (
                <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 space-y-2.5">
                  <p className="text-[12px] text-amber-100">
                    Regenerating your address will immediately break any Gmail/Outlook auto-forwarding rules and calendar subscriptions using your old link. Continue?
                  </p>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={isRotatingAddress}
                      onClick={handleConfirmRotateAddress}
                      className="px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-[12px] font-bold transition disabled:opacity-50"
                    >
                      {isRotatingAddress ? 'Regenerating...' : 'Yes, Regenerate Address'}
                    </button>
                    <button
                      type="button"
                      onClick={() => setRotateConfirmOpen(false)}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[12px] font-semibold"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Export All Data */}
          <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 flex items-center justify-between gap-4">
            <div>
              <h3 className="text-sm font-semibold text-white">Export All My Data</h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Download a complete JSON backup of your cards, transactions, budgets &amp; rules (never includes PDF passwords).
              </p>
            </div>
            <button
              type="button"
              onClick={handleExport}
              disabled={isExporting}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-100 text-xs font-semibold shrink-0 transition"
            >
              <Download className="w-3.5 h-3.5" />
              <span>{isExporting ? 'Exporting...' : 'Export JSON'}</span>
            </button>
          </div>

          {/* Change Password */}
          <form onSubmit={handleChangePassword} className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <KeyRound className="w-4 h-4 text-blue-400" />
              <span>Change Account Password</span>
            </div>
            {pwStatus.message && (
              <div
                className={`flex items-center gap-2 p-2.5 rounded-lg text-xs border ${
                  pwStatus.type === 'success'
                    ? 'bg-emerald-950/40 border-emerald-500/40 text-emerald-300'
                    : 'bg-red-950/40 border-red-500/40 text-red-300'
                }`}
              >
                {pwStatus.type === 'success' ? (
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                ) : (
                  <AlertCircle className="w-4 h-4 shrink-0" />
                )}
                <span>{pwStatus.message}</span>
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <input
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="Current password"
                className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
              />
              <input
                type="password"
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="New password (8+ chars)"
                className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
              />
            </div>
            <button
              type="submit"
              disabled={isUpdatingPw}
              className="px-3.5 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs font-semibold transition"
            >
              {isUpdatingPw ? 'Updating...' : 'Update Password'}
            </button>
          </form>

          {/* Protected Data Management: Bulk Transaction Deletion (Moved out of everyday ledger toolbar) */}
          <div className="p-4 rounded-xl bg-amber-950/15 border border-amber-500/30 space-y-3">
            <div className="flex items-start gap-2.5">
              <Database className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <h3 className="text-sm font-semibold text-white">Protected Data Management</h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Bulk-clear imported transactions and statement records for a single card or all cards. Requires explicit two-step confirmation.
                </p>
              </div>
            </div>
            {clearStatus && (
              <div className="p-2.5 rounded-lg bg-emerald-950/40 border border-emerald-500/35 text-xs text-emerald-300">
                {clearStatus}
              </div>
            )}
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
              <select
                value={clearCardId}
                onChange={(e) => setClearCardId(e.target.value)}
                className="flex-1 min-h-[38px] bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:border-amber-400"
              >
                <option value="">All Credit Cards ({cards.length})</option>
                {cards.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.bank} - {c.name} (*{c.last4})
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => setClearConfirmOpen(true)}
                className="inline-flex items-center justify-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-lg bg-red-500/15 hover:bg-red-500/25 border border-red-500/40 text-red-300 text-xs font-semibold shrink-0 transition"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Delete All Transactions</span>
              </button>
            </div>
          </div>

          {/* Danger Zone: Delete Account */}
          <div className="p-4 rounded-xl bg-red-950/20 border border-red-500/30 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-red-300 flex items-center gap-1.5">
                  <Trash2 className="w-4 h-4" />
                  <span>Delete Account &amp; All Data</span>
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Permanently deletes your account, cards, transactions, rules, and shreds any staged PDFs.
                </p>
              </div>
              {deleteStep === 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setDeleteStep(1);
                    setDeleteError('');
                  }}
                  className="px-3 py-1.5 rounded-lg bg-red-500/15 hover:bg-red-500/25 border border-red-500/40 text-red-300 text-xs font-semibold shrink-0 transition"
                >
                  Delete Account
                </button>
              )}
            </div>

            {deleteStep === 1 && (
              <div className="p-3 rounded-lg bg-red-950/50 border border-red-500/40 space-y-2.5">
                <p className="text-xs text-red-200 font-medium">
                  Step 1 of 2: Are you sure? This permanently erases all your cards and transactions and cannot be undone.
                </p>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setDeleteStep(2)}
                    className="px-3 py-1.5 rounded-lg bg-red-600 hover:bg-red-500 text-white text-xs font-semibold"
                  >
                    Continue to Final Confirmation
                  </button>
                  <button
                    type="button"
                    onClick={() => setDeleteStep(0)}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300 text-xs font-semibold"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {deleteStep === 2 && (
              <form onSubmit={handleDeleteAccount} className="p-3 rounded-lg bg-red-950/50 border border-red-500/40 space-y-2.5">
                <p className="text-xs text-red-200 font-medium">
                  Step 2 of 2: Enter your account password to permanently delete everything.
                </p>
                {deleteError && <p className="text-xs text-red-300">{deleteError}</p>}
                <input
                  type="password"
                  required
                  value={deletePassword}
                  onChange={(e) => setDeletePassword(e.target.value)}
                  placeholder="Enter your password to confirm"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-red-500/40 text-xs text-white placeholder-slate-500 focus:outline-none"
                />
                <div className="flex items-center gap-2">
                  <button
                    type="submit"
                    disabled={isDeleting}
                    className="px-3 py-1.5 rounded-lg bg-red-600 hover:bg-red-500 disabled:opacity-60 text-white text-xs font-semibold"
                  >
                    {isDeleting ? 'Deleting...' : 'Yes, Permanently Delete Everything'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setDeleteStep(0);
                      setDeletePassword('');
                      setDeleteError('');
                    }}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300 text-xs font-semibold"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 flex items-center justify-between bg-slate-950/60">
          <button
            type="button"
            onClick={async () => {
              await api.logout().catch(() => {});
              onClose();
              onSignedOut();
            }}
            className="flex items-center gap-1.5 text-xs font-semibold text-slate-300 hover:text-white transition"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Sign Out</span>
          </button>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white transition"
          >
            Done
          </button>
        </div>
      </div>
      <DoubleConfirmModal
        isOpen={clearConfirmOpen}
        title={
          selectedClearCard
            ? `Delete All Transactions for ${selectedClearCard.name}?`
            : 'Delete ALL Transactions?'
        }
        description={
          selectedClearCard
            ? `You are about to permanently delete all imported transactions and statement import history for ${selectedClearCard.bank} - ${selectedClearCard.name} (*${selectedClearCard.last4}).`
            : 'You are about to permanently delete all imported transactions and statement import history across ALL your credit cards.'
        }
        finalWarning="Final confirmation: This permanently erases the selected transaction ledger and statement history and cannot be undone."
        confirmLabel="Yes, Permanently Delete Transactions"
        isProcessing={isClearingTx}
        onCancel={() => setClearConfirmOpen(false)}
        onConfirm={handleConfirmClearTransactions}
      />
    </div>
  );
}
