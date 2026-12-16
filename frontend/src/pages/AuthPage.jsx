import React, { useState, useEffect } from 'react';
import {
  CreditCard,
  Lock,
  Mail,
  User,
  Eye,
  EyeOff,
  ShieldCheck,
  AlertCircle,
  ArrowRight,
  ArrowLeft,
  KeyRound,
  FileCheck2,
  CheckCircle2,
  ExternalLink,
} from 'lucide-react';
import { api } from '../services/api';
import LegalModal from '../components/LegalModal';
import { trackConversionEvent } from '../utils/analytics';

export default function AuthPage({
  onAuthenticated,
  initialMode = 'login',
  initialResetToken = '',
  onBackToHome = null,
}) {
  const [mode, setMode] = useState(initialResetToken ? 'reset' : initialMode); // 'login' | 'register' | 'forgot' | 'reset'
  const [legalTab, setLegalTab] = useState(null); // 'privacy' | 'terms' | 'security' | null
  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [resetToken, setResetToken] = useState(initialResetToken || '');
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [infoMessage, setInfoMessage] = useState('');
  const [devResetUrl, setDevResetUrl] = useState('');

  useEffect(() => {
    if (initialResetToken) {
      setResetToken(initialResetToken);
      setMode('reset');
    } else if (initialMode) {
      setMode(initialMode);
    }
  }, [initialMode, initialResetToken]);

  const switchMode = (nextMode) => {
    if (nextMode === 'register' && mode !== 'register') {
      trackConversionEvent('registration_started', { source: 'auth_form' });
    }
    setMode(nextMode);
    setError('');
    setInfoMessage('');
    setDevResetUrl('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setInfoMessage('');
    setDevResetUrl('');

    if (mode === 'forgot') {
      if (!email.trim()) {
        setError('Please enter your account email address.');
        return;
      }
      setIsSubmitting(true);
      try {
        const res = await api.forgotPassword(email.trim());
        setInfoMessage(res.message || 'If an account exists for that email, a reset link has been sent.');
        if (res.dev_reset_url) {
          setDevResetUrl(res.dev_reset_url);
        }
      } catch (err) {
        setError(err.message || 'Could not process password reset request.');
      } finally {
        setIsSubmitting(false);
      }
      return;
    }

    if (mode === 'reset') {
      if (!resetToken.trim()) {
        setError('Reset token is missing. Please request a fresh password reset link.');
        return;
      }
      if (password.length < 8) {
        setError('New password must be at least 8 characters long.');
        return;
      }
      if (password !== confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
      setIsSubmitting(true);
      try {
        const res = await api.resetPassword(resetToken.trim(), password);
        // Clean reset_token from URL bar
        if (typeof window !== 'undefined' && window.history?.replaceState) {
          const cleanUrl = new URL(window.location.href);
          cleanUrl.searchParams.delete('reset_token');
          window.history.replaceState({}, '', cleanUrl.pathname + cleanUrl.search);
        }
        setPassword('');
        setConfirmPassword('');
        setResetToken('');
        setMode('login');
        setInfoMessage(res.message || 'Password updated! Sign in with your new password.');
      } catch (err) {
        setError(err.message || 'Invalid or expired reset link.');
      } finally {
        setIsSubmitting(false);
      }
      return;
    }

    if (!email.trim() || !password) {
      setError('Please enter your email and password.');
      return;
    }
    if (mode === 'register' && password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }

    setIsSubmitting(true);
    try {
      const user =
        mode === 'register'
          ? await api.register({ email: email.trim(), password, full_name: fullName.trim() })
          : await api.login({ email: email.trim(), password });
      onAuthenticated(user);
    } catch (err) {
      setError(err.message || 'Authentication failed. Please try again.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0b0f19] text-slate-100 flex items-center justify-center p-4">
      <div className="w-full max-w-md space-y-6">
        {onBackToHome && (
          <div>
            <button
              type="button"
              onClick={onBackToHome}
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-400 hover:text-white transition"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to CardWise</span>
            </button>
          </div>
        )}

        {/* Brand Header */}
        <div className="text-center space-y-2">
          <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-blue-600 to-indigo-500 flex items-center justify-center text-white shadow-xl shadow-blue-500/30 mx-auto">
            <CreditCard className="w-6 h-6" />
          </div>
          <h1 className="text-2xl font-bold text-white tracking-tight">CardWise</h1>
          <p className="text-sm text-slate-400">
            Smart UAE credit card tracking, EMI monitoring &amp; finance-charge alerts
          </p>
        </div>

        {/* Auth Card */}
        <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-6 sm:p-7 shadow-2xl space-y-5">
          {/* Mode Tabs (only for login / register) */}
          {(mode === 'login' || mode === 'register') && (
            <div className="grid grid-cols-2 p-1 rounded-xl bg-slate-950 border border-slate-800">
              <button
                type="button"
                onClick={() => switchMode('login')}
                className={`py-2 rounded-lg text-xs font-semibold transition ${
                  mode === 'login'
                    ? 'bg-blue-600 text-white shadow'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => switchMode('register')}
                className={`py-2 rounded-lg text-xs font-semibold transition ${
                  mode === 'register'
                    ? 'bg-blue-600 text-white shadow'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Create Account
              </button>
            </div>
          )}

          {/* Header for Forgot / Reset Modes */}
          {mode === 'forgot' && (
            <div className="space-y-1">
              <h2 className="text-base font-bold text-white">Reset your password</h2>
              <p className="text-xs text-slate-400">
                Enter your CardWise email and we&apos;ll send a secure, single-use reset link valid for 30 minutes.
              </p>
            </div>
          )}

          {mode === 'reset' && (
            <div className="space-y-1">
              <h2 className="text-base font-bold text-white">Choose a new password</h2>
              <p className="text-xs text-slate-400">
                Enter a strong password (minimum 8 characters) to regain access to your account.
              </p>
            </div>
          )}

          {error && (
            <div className="flex items-start gap-2.5 p-3 rounded-xl bg-red-950/50 border border-red-500/40 text-red-200 text-xs">
              <AlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {infoMessage && (
            <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-500/40 text-emerald-200 text-xs space-y-2">
              <div className="flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>{infoMessage}</span>
              </div>
              {devResetUrl && (
                <div className="pt-2 border-t border-emerald-500/20 space-y-1.5">
                  <p className="text-[11px] text-amber-200">
                    Local Dev Mode (no Resend/SMTP configured): click below to test reset directly.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      try {
                        const parsed = new URL(devResetUrl);
                        const tok = parsed.searchParams.get('reset_token') || '';
                        setResetToken(tok);
                        setMode('reset');
                        setInfoMessage('');
                        setDevResetUrl('');
                      } catch {
                        window.location.href = devResetUrl;
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-semibold transition"
                  >
                    <ExternalLink className="w-3 h-3" />
                    <span>Open Password Reset Form</span>
                  </button>
                </div>
              )}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === 'register' && (
              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                  Full Name
                </label>
                <div className="relative">
                  <User className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Your name"
                    className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
                  />
                </div>
              </div>
            )}

            {mode !== 'reset' && (
              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                  Email Address
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
                  />
                </div>
              </div>
            )}

            {mode !== 'forgot' && (
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="block text-xs font-semibold text-slate-300">
                    {mode === 'reset' ? 'New Password' : 'Password'}
                  </label>
                  {mode === 'login' && (
                    <button
                      type="button"
                      onClick={() => switchMode('forgot')}
                      className="text-[11px] font-semibold text-blue-400 hover:text-blue-300 transition"
                    >
                      Forgot password?
                    </button>
                  )}
                </div>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={mode === 'login' ? 'Enter your password' : 'At least 8 characters'}
                    className="w-full pl-10 pr-10 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((s) => !s)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
                    aria-label="Toggle password visibility"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            )}

            {mode === 'reset' && (
              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                  Confirm New Password
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-enter your new password"
                    className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-blue-500"
                  />
                </div>
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-sm font-semibold shadow-lg shadow-blue-600/30 transition active:scale-[0.99]"
            >
              <span>
                {isSubmitting
                  ? mode === 'register'
                    ? 'Creating account...'
                    : mode === 'forgot'
                    ? 'Sending reset link...'
                    : mode === 'reset'
                    ? 'Updating password...'
                    : 'Signing in...'
                  : mode === 'register'
                  ? 'Create CardWise Account'
                  : mode === 'forgot'
                  ? 'Send Reset Link'
                  : mode === 'reset'
                  ? 'Update Password'
                  : 'Sign In to CardWise'}
              </span>
              <ArrowRight className="w-4 h-4" />
            </button>

            {(mode === 'forgot' || mode === 'reset') && (
              <button
                type="button"
                onClick={() => switchMode('login')}
                className="w-full text-center text-xs font-semibold text-slate-400 hover:text-white pt-1 transition"
              >
                Back to Sign In
              </button>
            )}
          </form>
        </div>

        {/* Security Assurance Strip */}
        <div className="grid grid-cols-3 gap-2.5 text-center">
          <div className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800/80">
            <ShieldCheck className="w-4 h-4 text-emerald-400 mx-auto mb-1" />
            <div className="text-[11px] font-semibold text-slate-300">Tenant Isolated</div>
            <div className="text-[10px] text-slate-500">Private per account</div>
          </div>
          <div className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800/80">
            <KeyRound className="w-4 h-4 text-blue-400 mx-auto mb-1" />
            <div className="text-[11px] font-semibold text-slate-300">Encrypted Secrets</div>
            <div className="text-[10px] text-slate-500">Fernet at rest</div>
          </div>
          <div className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800/80">
            <FileCheck2 className="w-4 h-4 text-purple-400 mx-auto mb-1" />
            <div className="text-[11px] font-semibold text-slate-300">PDF Shredding</div>
            <div className="text-[10px] text-slate-500">Deleted on commit</div>
          </div>
        </div>

        {/* UAE PDPL Privacy & Terms Footer */}
        <div className="text-center text-[11px] text-slate-500 space-x-3">
          <button
            type="button"
            onClick={() => setLegalTab('privacy')}
            className="hover:text-slate-300 underline underline-offset-2"
          >
            Privacy Policy (UAE PDPL)
          </button>
          <span>•</span>
          <button
            type="button"
            onClick={() => setLegalTab('security')}
            className="hover:text-slate-300 underline underline-offset-2"
          >
            Security Guarantee
          </button>
          <span>•</span>
          <button
            type="button"
            onClick={() => setLegalTab('terms')}
            className="hover:text-slate-300 underline underline-offset-2"
          >
            Terms of Service
          </button>
        </div>
      </div>

      <LegalModal
        isOpen={Boolean(legalTab)}
        initialTab={legalTab || 'privacy'}
        onClose={() => setLegalTab(null)}
      />
    </div>
  );
}
