import React, { useEffect, useState } from 'react';
import {
  Mail,
  Copy,
  Check,
  UserPlus,
  RefreshCw,
  ArrowRight,
  ArrowLeft,
  ExternalLink,
  CheckCircle2,
  Clock,
  AlertCircle,
  Smartphone,
  ShieldCheck,
  PlayCircle,
  X,
} from 'lucide-react';
import { api } from '../services/api';

const VERIFICATION_BADGE = {
  not_started: {
    label: 'Setup incomplete',
    cls: 'bg-slate-800 text-slate-300 border-slate-700',
  },
  waiting: {
    label: 'Waiting for verification',
    cls: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
  },
  verification_received: {
    label: 'Verification received',
    cls: 'bg-blue-500/15 text-blue-300 border-blue-500/35',
  },
  verified: {
    label: 'Address verified',
    cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
  },
};

export default function ImportEmailTab({ onCheckStatements, onOpenAccountSettings }) {
  const [status, setStatus] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [method, setMethod] = useState('manual'); // 'manual' | 'automatic'
  const [wizardStep, setWizardStep] = useState(1); // 1 | 2 | 3
  const [provider, setProvider] = useState('gmail'); // 'gmail' | 'outlook' | 'other'
  const [copiedKey, setCopiedKey] = useState('');
  const [isChecking, setIsChecking] = useState(false);
  const [checkNote, setCheckNote] = useState('');
  const [error, setError] = useState('');
  const [showVideo, setShowVideo] = useState(false);
  const [isMobileDevice, setIsMobileDevice] = useState(false);

  const loadStatus = async () => {
    try {
      const data = await api.getInboundStatus();
      setStatus(data);
    } catch (err) {
      setError(err.message || 'Could not load your CardWise email details.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadStatus();
    const detectMobile = () => {
      const narrow = window.innerWidth < 768;
      const uaMobile = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || '');
      setIsMobileDevice(narrow || uaMobile);
    };
    detectMobile();
    window.addEventListener('resize', detectMobile);
    return () => window.removeEventListener('resize', detectMobile);
  }, []);

  const copyText = (key, text) => {
    if (!text) return;
    navigator.clipboard?.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(''), 2200);
  };

  const handleCheckForStatements = async () => {
    setIsChecking(true);
    setCheckNote('');
    setError('');
    try {
      const [freshStatus] = await Promise.all([
        api.getInboundStatus(),
        onCheckStatements ? onCheckStatements() : Promise.resolve(),
      ]);
      setStatus(freshStatus);
      if (freshStatus.waiting_count > 0) {
        setCheckNote(
          `Found ${freshStatus.waiting_count} ${
            freshStatus.waiting_count === 1 ? 'statement' : 'statements'
          } waiting for your review above.`
        );
      } else {
        setCheckNote('No new emailed statements yet. Forward a bank statement email and check again in a minute.');
      }
    } catch (err) {
      setError(err.message || 'Could not check for new statements right now.');
    } finally {
      setIsChecking(false);
    }
  };

  const handleSaveToContacts = () => {
    const a = document.createElement('a');
    a.href = api.getVcardDownloadUrl();
    a.download = 'CardWise_Statements.vcf';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  const handleCopyAndOpenGmail = async () => {
    if (!status?.forwarding_address) return;
    copyText('gmail_addr', status.forwarding_address);
    try {
      const res = await api.startForwardingVerification();
      setStatus((prev) => ({
        ...prev,
        verification_status: res.verification_status,
        setup_mode: res.setup_mode,
      }));
    } catch {
      // Non-fatal
    }
    window.open('https://mail.google.com/mail/u/0/#settings/fwdandpop', '_blank', 'noopener,noreferrer');
  };

  const handleConfirmVerified = async () => {
    setError('');
    try {
      const res = await api.confirmForwardingVerification();
      setStatus((prev) => ({
        ...prev,
        verification_status: res.verification_status,
        verified_at: res.verified_at,
        verification_code: null,
        verification_url: null,
      }));
      setWizardStep(3);
    } catch (err) {
      setError(
        err.message ||
          'We have not received a verification message from Gmail yet. Add your CardWise email in Gmail first, then refresh.'
      );
    }
  };

  if (isLoading) {
    return (
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-8 text-center text-[15px] text-slate-400">
        Loading your CardWise email details...
      </div>
    );
  }

  if (!status?.inbound_operational) {
    return (
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6 sm:p-8 text-center space-y-3">
        <div className="w-12 h-12 rounded-2xl bg-slate-800 text-slate-300 flex items-center justify-center mx-auto">
          <Mail className="w-6 h-6" />
        </div>
        <h2 className="text-[20px] font-bold text-white">Email import is currently unavailable</h2>
        <p className="text-[15px] text-slate-400 max-w-md mx-auto">
          You can still upload PDF, Excel, or CSV statements anytime from the Upload Statement tab.
        </p>
      </div>
    );
  }

  const verState = status.verification_status || 'not_started';
  const verBadge = VERIFICATION_BADGE[verState] || VERIFICATION_BADGE.not_started;

  return (
    <div className="space-y-6">
      {/* Intro & Optional Mode Chooser (Never shows both instruction sets at once) */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl p-5 sm:p-6 shadow-lg space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-[20px] font-bold text-white">Import by Email</h2>
              <span className="text-[12px] font-semibold px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
                Optional
              </span>
            </div>
            <p className="text-[15px] text-slate-400 mt-1">
              Forward your bank statement emails to your private CardWise email address. Nothing is imported until you review and confirm it.
            </p>
          </div>
        </div>

        {/* Two Primary Methods */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <button
            type="button"
            onClick={() => {
              setMethod('manual');
              setError('');
            }}
            className={`text-left rounded-2xl p-4 border transition ${
              method === 'manual'
                ? 'bg-blue-600/15 border-blue-500 ring-1 ring-blue-500/40'
                : 'bg-slate-950/60 border-slate-800 hover:border-slate-700'
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[16px] font-bold text-white">Forward Manually</span>
              <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                Simplest
              </span>
            </div>
            <p className="text-[14px] text-slate-400 mt-1">
              Forward any bank statement email from your phone or computer whenever it arrives. No setup required.
            </p>
          </button>

          <button
            type="button"
            onClick={() => {
              setMethod('automatic');
              setError('');
            }}
            className={`text-left rounded-2xl p-4 border transition ${
              method === 'automatic'
                ? 'bg-blue-600/15 border-blue-500 ring-1 ring-blue-500/40'
                : 'bg-slate-950/60 border-slate-800 hover:border-slate-700'
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[16px] font-bold text-white">Forward Automatically</span>
              {verState === 'verified' && (
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                  Address verified
                </span>
              )}
            </div>
            <p className="text-[14px] text-slate-400 mt-1">
              Set up a one-time rule on your computer so future bank statements arrive in CardWise automatically.
            </p>
          </button>
        </div>

        {error && (
          <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-[14px] flex items-start gap-2.5">
            <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        {checkNote && (
          <div className="p-3.5 rounded-xl bg-blue-500/10 border border-blue-500/30 text-blue-100 text-[14px] flex items-start gap-2.5">
            <CheckCircle2 className="w-5 h-5 text-blue-400 shrink-0 mt-0.5" />
            <span>{checkNote}</span>
          </div>
        )}

        {/* ============================================================
            METHOD A: FORWARD MANUALLY (DEFAULT)
           ============================================================ */}
        {method === 'manual' && (
          <div className="space-y-5 pt-2 border-t border-slate-800">
            <div className="rounded-2xl bg-slate-950/80 border border-slate-800 p-4 sm:p-5 space-y-3">
              <span className="text-[13px] font-semibold text-slate-400 block">
                Your CardWise email address (private to your account)
              </span>
              <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                <div className="flex-1 min-w-0 bg-slate-900 border border-slate-700 rounded-xl px-4 py-3 text-[15px] font-semibold text-white break-all select-all">
                  {status.forwarding_address}
                </div>
              </div>
              <div className="flex flex-wrap gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={() => copyText('manual_addr', status.forwarding_address)}
                  className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold transition"
                >
                  {copiedKey === 'manual_addr' ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                  <span>{copiedKey === 'manual_addr' ? 'Email Copied' : 'Copy Email Address'}</span>
                </button>
                <button
                  type="button"
                  onClick={handleSaveToContacts}
                  className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-white text-[14px] font-semibold transition"
                >
                  <UserPlus className="w-4 h-4 text-emerald-400" />
                  <span>Save CardWise to Contacts</span>
                </button>
                <button
                  type="button"
                  disabled={isChecking}
                  onClick={handleCheckForStatements}
                  className="inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[14px] font-semibold transition disabled:opacity-50"
                >
                  <RefreshCw className={`w-4 h-4 ${isChecking ? 'animate-spin' : ''}`} />
                  <span>{isChecking ? 'Checking...' : 'Check for Statements'}</span>
                </button>
              </div>
            </div>

            {/* 3 Simple Steps */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {[
                { num: '1', text: 'Open your bank statement email.' },
                { num: '2', text: 'Tap Forward.' },
                { num: '3', text: 'Paste your CardWise address and send.' },
              ].map((step) => (
                <div
                  key={step.num}
                  className="rounded-xl bg-slate-950/60 border border-slate-800 p-4 flex items-start gap-3"
                >
                  <span className="w-7 h-7 rounded-full bg-blue-600/20 border border-blue-500/40 text-blue-300 text-[14px] font-bold flex items-center justify-center shrink-0">
                    {step.num}
                  </span>
                  <p className="text-[15px] text-slate-200 font-medium pt-0.5">{step.text}</p>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 text-[14px] text-slate-400">
              <span>We will notify you when your statement arrives.</span>
              {status.has_received_real_forward ? (
                <span className="inline-flex items-center gap-1.5 text-emerald-300 font-medium">
                  <CheckCircle2 className="w-4 h-4" />
                  {status.forwarded_total} {status.forwarded_total === 1 ? 'statement' : 'statements'} received by email
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-slate-400">
                  <Clock className="w-4 h-4" />
                  Waiting for your first forwarded statement
                </span>
              )}
            </div>
          </div>
        )}

        {/* ============================================================
            METHOD B: FORWARD AUTOMATICALLY (STEP-BY-STEP WIZARD)
           ============================================================ */}
        {method === 'automatic' && (
          <div className="space-y-5 pt-2 border-t border-slate-800">
            {isMobileDevice ? (
              <div className="rounded-2xl bg-amber-500/10 border border-amber-500/30 p-5 space-y-4">
                <div className="flex items-start gap-3">
                  <Smartphone className="w-6 h-6 text-amber-300 shrink-0 mt-0.5" />
                  <div className="space-y-1">
                    <h3 className="text-[17px] font-bold text-white">Best set up on a computer</h3>
                    <p className="text-[15px] text-amber-100/90 leading-relaxed">
                      Automatic forwarding is easier to set up on a computer. You can forward statements manually from your phone right now.
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2.5">
                  <button
                    type="button"
                    onClick={() => setMethod('manual')}
                    className="min-h-[44px] px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold transition"
                  >
                    Forward Manually
                  </button>
                  <button
                    type="button"
                    onClick={() => setMethod('manual')}
                    className="min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[14px] font-semibold transition"
                  >
                    Set Up Later
                  </button>
                </div>
              </div>
            ) : (
              <>
                {/* Wizard Step Progress Indicator */}
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2 text-[13px] font-semibold text-slate-400">
                    <span className="text-white">Step {wizardStep} of 3</span>
                    <span>•</span>
                    <span>
                      {wizardStep === 1
                        ? 'Choose your email provider'
                        : wizardStep === 2
                        ? 'Verify your CardWise address'
                        : 'Forward bank statements only'}
                    </span>
                  </div>
                  <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[12px] font-semibold border ${verBadge.cls}`}>
                    {verBadge.label}
                  </span>
                </div>

                {/* STEP 1: CHOOSE PROVIDER */}
                {wizardStep === 1 && (
                  <div className="space-y-4">
                    <h3 className="text-[18px] font-bold text-white">Which email provider do you use?</h3>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      {[
                        { id: 'gmail', title: 'Gmail', desc: 'Personal Gmail on desktop browser' },
                        { id: 'outlook', title: 'Outlook / Hotmail', desc: 'Personal Outlook.com webmail' },
                        { id: 'other', title: 'Other email providers', desc: 'iCloud, Yahoo, or work email' },
                      ].map((p) => (
                        <button
                          key={p.id}
                          type="button"
                          onClick={() => setProvider(p.id)}
                          className={`text-left rounded-xl p-4 border transition ${
                            provider === p.id
                              ? 'bg-blue-600/15 border-blue-500 text-white'
                              : 'bg-slate-950/60 border-slate-800 text-slate-300 hover:border-slate-700'
                          }`}
                        >
                          <div className="text-[16px] font-bold text-white">{p.title}</div>
                          <div className="text-[13px] text-slate-400 mt-1">{p.desc}</div>
                        </button>
                      ))}
                    </div>

                    {provider === 'other' ? (
                      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-3">
                        <p className="text-[14px] text-slate-300 leading-relaxed">
                          Some email providers (including many work or corporate accounts and Apple iCloud Mail) restrict automatic forwarding or require an administrator to approve external rules.
                        </p>
                        <p className="text-[14px] text-slate-400">
                          The quickest and safest option is to forward each monthly bank statement manually to your CardWise address.
                        </p>
                        <button
                          type="button"
                          onClick={() => setMethod('manual')}
                          className="inline-flex items-center gap-2 min-h-[42px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold transition"
                        >
                          <span>Use Forward Manually</span>
                          <ArrowRight className="w-4 h-4" />
                        </button>
                      </div>
                    ) : (
                      <div className="flex justify-end">
                        <button
                          type="button"
                          onClick={() => setWizardStep(2)}
                          className="inline-flex items-center gap-2 min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold transition"
                        >
                          <span>Continue</span>
                          <ArrowRight className="w-4 h-4" />
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {/* STEP 2: ADD & VERIFY CARDWISE ADDRESS */}
                {wizardStep === 2 && (
                  <div className="space-y-4">
                    {provider === 'gmail' ? (
                      <>
                        <h3 className="text-[18px] font-bold text-white">Add your CardWise email in Gmail</h3>
                        <ol className="space-y-2.5 text-[15px] text-slate-200 list-decimal list-inside">
                          <li>Click <strong>Copy Address &amp; Open Gmail Settings</strong> below.</li>
                          <li>In Gmail, click <strong>Add a forwarding address</strong>, paste your CardWise email, and click <strong>Next</strong> then <strong>Proceed</strong>.</li>
                          <li>Gmail will send a verification email to CardWise — click <strong>Check Verification Status</strong> below once sent.</li>
                        </ol>

                        <div className="flex flex-wrap gap-2.5 pt-1">
                          <button
                            type="button"
                            onClick={handleCopyAndOpenGmail}
                            className="inline-flex items-center gap-2 min-h-[44px] px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold transition"
                          >
                            <ExternalLink className="w-4 h-4" />
                            <span>
                              {copiedKey === 'gmail_addr'
                                ? 'Copied! Opening Gmail Settings...'
                                : 'Copy Address & Open Gmail Settings'}
                            </span>
                          </button>
                          <button
                            type="button"
                            onClick={loadStatus}
                            className="inline-flex items-center gap-2 min-h-[44px] px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[14px] font-semibold transition"
                          >
                            <RefreshCw className="w-4 h-4" />
                            <span>Check Verification Status</span>
                          </button>
                        </div>

                        {/* Show verification details ONLY when genuinely received for this user */}
                        {verState === 'verification_received' && (
                          <div className="rounded-2xl bg-blue-500/10 border border-blue-500/35 p-4 space-y-3">
                            <div className="flex items-center gap-2 text-blue-200 font-bold text-[15px]">
                              <CheckCircle2 className="w-5 h-5 text-blue-400" />
                              <span>Verification email received from Gmail</span>
                            </div>
                            <p className="text-[14px] text-slate-300">
                              Click the official Gmail confirmation link below (or paste the code into Gmail) to authorise forwarding. CardWise never approves forwarding without your action.
                            </p>
                            {status.verification_code && (
                              <div className="flex items-center gap-2">
                                <span className="text-[13px] text-slate-400">Confirmation code:</span>
                                <code className="px-3 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[15px] font-bold text-blue-300">
                                  {status.verification_code}
                                </code>
                                <button
                                  type="button"
                                  onClick={() => copyText('ver_code', status.verification_code)}
                                  className="text-[13px] font-semibold text-blue-400 hover:text-blue-300"
                                >
                                  {copiedKey === 'ver_code' ? 'Copied' : 'Copy'}
                                </button>
                              </div>
                            )}
                            <div className="flex flex-wrap gap-2.5 pt-1">
                              {status.verification_url && (
                                <a
                                  href={status.verification_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1.5 min-h-[42px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold transition"
                                >
                                  <ExternalLink className="w-4 h-4" />
                                  <span>Open Gmail Confirmation Link</span>
                                </a>
                              )}
                              <button
                                type="button"
                                onClick={handleConfirmVerified}
                                className="inline-flex items-center gap-1.5 min-h-[42px] px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-[14px] font-semibold transition"
                              >
                                <Check className="w-4 h-4" />
                                <span>I&apos;ve Confirmed It in Gmail</span>
                              </button>
                            </div>
                          </div>
                        )}

                        {verState === 'waiting' && (
                          <p className="text-[14px] text-amber-200/90">
                            Waiting for Gmail&apos;s verification message. It usually arrives within 30 seconds after you click Proceed in Gmail.
                          </p>
                        )}
                      </>
                    ) : (
                      <>
                        <h3 className="text-[18px] font-bold text-white">Copy your CardWise email for Outlook.com</h3>
                        <p className="text-[14px] text-slate-300">
                          Personal Outlook.com accounts let you create a forwarding rule directly for specific bank senders (work Microsoft 365 accounts may require IT administrator approval).
                        </p>
                        <div className="flex flex-wrap items-center gap-2.5">
                          <div className="flex-1 min-w-[220px] bg-slate-950 border border-slate-700 rounded-xl px-4 py-2.5 text-[14px] font-semibold text-white break-all">
                            {status.forwarding_address}
                          </div>
                          <button
                            type="button"
                            onClick={() => copyText('outlook_addr', status.forwarding_address)}
                            className="inline-flex items-center gap-2 min-h-[44px] px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold"
                          >
                            {copiedKey === 'outlook_addr' ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                            <span>{copiedKey === 'outlook_addr' ? 'Copied' : 'Copy Address'}</span>
                          </button>
                        </div>
                      </>
                    )}

                    <div className="flex items-center justify-between pt-2 border-t border-slate-800">
                      <button
                        type="button"
                        onClick={() => setWizardStep(1)}
                        className="inline-flex items-center gap-1.5 min-h-[42px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[14px] font-semibold"
                      >
                        <ArrowLeft className="w-4 h-4" />
                        <span>Back</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setWizardStep(3)}
                        className="inline-flex items-center gap-1.5 min-h-[42px] px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-[14px] font-semibold"
                      >
                        <span>Next: Forward Bank Statements Only</span>
                        <ArrowRight className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                )}

                {/* STEP 3: FILTER BANK STATEMENTS ONLY */}
                {wizardStep === 3 && (
                  <div className="space-y-4">
                    <h3 className="text-[18px] font-bold text-white">
                      Forward only your bank statement emails
                    </h3>
                    <p className="text-[14px] text-slate-400">
                      Never forward your entire inbox. Create a simple rule for each bank so only statement emails are sent to CardWise.
                    </p>

                    {provider === 'gmail' ? (
                      <ol className="space-y-2.5 text-[15px] text-slate-200 list-decimal list-inside bg-slate-950/60 border border-slate-800 rounded-xl p-4 sm:p-5">
                        <li>Open an existing bank credit card statement email in Gmail on your computer.</li>
                        <li>Click the three dots (<strong>⋮</strong>) at the top right of the message and choose <strong>Filter messages like these</strong>.</li>
                        <li>Confirm the bank sender address is filled in.</li>
                        <li>In <strong>Subject</strong>, type <strong className="text-white">Statement</strong> (or the subject your bank uses).</li>
                        <li>Tick <strong>Has attachment</strong> and click <strong>Create filter</strong>.</li>
                        <li>Tick <strong>Forward it to</strong>, choose your verified CardWise address, and click <strong>Create filter</strong>.</li>
                      </ol>
                    ) : (
                      <ol className="space-y-2.5 text-[15px] text-slate-200 list-decimal list-inside bg-slate-950/60 border border-slate-800 rounded-xl p-4 sm:p-5">
                        <li>Open Outlook.com on a computer and go to <strong>Settings &gt; Mail &gt; Rules</strong>.</li>
                        <li>Click <strong>Add new rule</strong> and give it a name like <strong>Bank Statements to CardWise</strong>.</li>
                        <li>Add conditions: <strong>From</strong> (your bank&apos;s statement email), <strong>Subject includes</strong> &quot;Statement&quot;, and <strong>Has attachment</strong>.</li>
                        <li>Under <strong>Add an action</strong>, choose <strong>Forward to</strong> and paste your CardWise email address.</li>
                        <li>Click <strong>Save</strong>.</li>
                      </ol>
                    )}

                    <div className="flex flex-wrap items-center gap-3">
                      {provider === 'gmail' && status.has_setup_video && (
                        <button
                          type="button"
                          onClick={() => setShowVideo(true)}
                          className="inline-flex items-center gap-2 min-h-[42px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[14px] font-semibold transition"
                        >
                          <PlayCircle className="w-4 h-4 text-blue-400" />
                          <span>Watch 30-Second Walkthrough</span>
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={isChecking}
                        onClick={handleCheckForStatements}
                        className="inline-flex items-center gap-2 min-h-[42px] px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-[14px] font-semibold transition"
                      >
                        <RefreshCw className={`w-4 h-4 ${isChecking ? 'animate-spin' : ''}`} />
                        <span>Check for Statements</span>
                      </button>
                    </div>

                    <div className="flex items-center justify-between pt-2 border-t border-slate-800">
                      <button
                        type="button"
                        onClick={() => setWizardStep(2)}
                        className="inline-flex items-center gap-1.5 min-h-[42px] px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-[14px] font-semibold"
                      >
                        <ArrowLeft className="w-4 h-4" />
                        <span>Back</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setMethod('manual')}
                        className="text-[14px] font-semibold text-blue-400 hover:text-blue-300"
                      >
                        Switch to Forward Manually
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </div>

      {/* Honest Privacy & Protected Settings Footer */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-2xl p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-[13px] text-slate-400">
        <div className="flex items-start gap-2.5">
          <ShieldCheck className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
          <p className="leading-relaxed">
            <strong className="text-slate-200">How your emailed statements are handled:</strong> Attachments sent to your CardWise address are isolated to your account and held temporarily until you review them. They are permanently deleted immediately when you confirm or dismiss them (or automatically after 7 days).
          </p>
        </div>
        {onOpenAccountSettings && (
          <button
            type="button"
            onClick={onOpenAccountSettings}
            className="text-[13px] font-semibold text-blue-400 hover:text-blue-300 whitespace-nowrap shrink-0"
          >
            Manage address in Account Settings
          </button>
        )}
      </div>

      {/* Single Optional Video Modal (shown ONLY if asset genuinely exists) */}
      {showVideo && status.has_setup_video && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl max-w-3xl w-full overflow-hidden shadow-2xl">
            <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-800">
              <h3 className="text-[16px] font-bold text-white">Gmail Automatic Forwarding Walkthrough</h3>
              <button
                type="button"
                onClick={() => setShowVideo(false)}
                aria-label="Close video"
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="bg-black">
              <video
                src="/tutorials/gmail-autoforward-setup.webm"
                controls
                autoPlay
                className="w-full max-h-[70vh]"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
