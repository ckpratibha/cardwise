import React, { useEffect, useState } from 'react';
import { X, Crown, Check, Sparkles, ExternalLink, AlertCircle } from 'lucide-react';
import { api } from '../services/api';
import { trackConversionEvent } from '../utils/analytics';

export default function PricingModal({ isOpen, onClose }) {
  const [interval, setInterval] = useState('yearly'); // 'monthly' | 'yearly'
  const [catalog, setCatalog] = useState(null);
  const [billingStatus, setBillingStatus] = useState(null);
  const [isLoadingAction, setIsLoadingAction] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!isOpen) return;
    setError('');
    trackConversionEvent('pricing_viewed', { source: 'pricing_modal' });
    Promise.all([
      api.getBillingPlans().catch(() => null),
      api.getBillingStatus().catch(() => null),
    ]).then(([plansData, statusData]) => {
      if (plansData) setCatalog(plansData);
      if (statusData) setBillingStatus(statusData);
    });
  }, [isOpen]);

  if (!isOpen) return null;

  const isPro = Boolean(billingStatus?.is_pro);
  const plans = catalog?.plans || [];

  const handleCheckout = async () => {
    setError('');
    setIsLoadingAction(true);
    try {
      const res = await api.createBillingCheckout(interval);
      if (res.checkout_url) {
        window.location.href = res.checkout_url;
      }
    } catch (err) {
      setError(err.message || 'Could not start Stripe checkout.');
    } finally {
      setIsLoadingAction(false);
    }
  };

  const handlePortal = async () => {
    setError('');
    setIsLoadingAction(true);
    try {
      const res = await api.createBillingPortal();
      if (res.portal_url) {
        window.location.href = res.portal_url;
      }
    } catch (err) {
      setError(err.message || 'Could not open billing portal.');
    } finally {
      setIsLoadingAction(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-300">
              <Crown className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">CardWise Plans &amp; Billing</h2>
              <p className="text-xs text-slate-400">
                Simple UAE Dirham pricing — cancel anytime with 1 click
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

        <div className="p-6 space-y-5 overflow-y-auto">
          {/* Current Status Strip */}
          {billingStatus && (
            <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl bg-slate-950/80 border border-slate-800">
              <div className="flex items-center gap-2.5">
                <span
                  className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase ${
                    isPro
                      ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                      : 'bg-slate-800 text-slate-300 border border-slate-700'
                  }`}
                >
                  {isPro ? 'CardWise Pro Active' : 'Free Plan'}
                </span>
                <span className="text-xs text-slate-400">
                  Active cards:{' '}
                  <strong className="text-white">
                    {billingStatus.active_cards}
                    {billingStatus.max_cards ? ` / ${billingStatus.max_cards}` : ' (Unlimited)'}
                  </strong>
                </span>
              </div>

              {isPro && billingStatus.has_billing_portal && (
                <button
                  type="button"
                  onClick={handlePortal}
                  disabled={isLoadingAction}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white transition"
                >
                  <span>Manage Subscription</span>
                  <ExternalLink className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          )}

          {/* Monthly / Yearly Toggle */}
          <div className="flex items-center justify-center">
            <div className="inline-flex p-1 rounded-xl bg-slate-950 border border-slate-800">
              <button
                type="button"
                onClick={() => setInterval('monthly')}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                  interval === 'monthly' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                Monthly
              </button>
              <button
                type="button"
                onClick={() => setInterval('yearly')}
                className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                  interval === 'yearly' ? 'bg-blue-600 text-white' : 'text-slate-400 hover:text-white'
                }`}
              >
                <span>Yearly</span>
                <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[10px] font-bold">
                  Save 44%
                </span>
              </button>
            </div>
          </div>

          {error && (
            <div className="flex items-start gap-2 p-3 rounded-xl bg-red-950/40 border border-red-500/35 text-xs text-red-300">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {/* Plan Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {plans.map((plan) => {
              const isProCard = plan.id === 'pro';
              const price = interval === 'yearly' ? plan.price_yearly_aed : plan.price_monthly_aed;
              const unit = interval === 'yearly' ? '/year' : '/month';
              const isCurrent = (isPro && isProCard) || (!isPro && !isProCard);

              return (
                <div
                  key={plan.id}
                  className={`rounded-2xl p-5 border flex flex-col justify-between space-y-5 ${
                    isProCard
                      ? 'bg-gradient-to-b from-blue-950/40 to-slate-950 border-blue-500/45 shadow-lg shadow-blue-950/40'
                      : 'bg-slate-950/70 border-slate-800'
                  }`}
                >
                  <div className="space-y-4">
                    <div className="flex items-center justify-between">
                      <h3 className="text-base font-bold text-white flex items-center gap-1.5">
                        {isProCard && <Sparkles className="w-4 h-4 text-amber-400" />}
                        <span>{plan.name}</span>
                      </h3>
                      {isCurrent && (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase bg-emerald-500/15 text-emerald-300 border border-emerald-500/35">
                          Current
                        </span>
                      )}
                    </div>

                    <div>
                      <span className="text-3xl font-extrabold text-white">AED {price}</span>
                      <span className="text-xs text-slate-400 ml-1">{price === 0 ? 'forever' : unit}</span>
                      {isProCard && interval === 'yearly' && (
                        <div className="text-[11px] text-emerald-400 font-medium mt-0.5">
                          Just AED 8.33 / month billed annually
                        </div>
                      )}
                    </div>

                    <ul className="space-y-2 text-xs text-slate-300">
                      {(plan.features || []).map((feat, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <Check
                            className={`w-4 h-4 shrink-0 mt-0.5 ${
                              isProCard ? 'text-blue-400' : 'text-emerald-400'
                            }`}
                          />
                          <span>{feat}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  {isProCard ? (
                    <button
                      type="button"
                      disabled={isPro || isLoadingAction}
                      onClick={handleCheckout}
                      className="w-full py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-xs font-bold shadow-lg shadow-blue-600/25 transition"
                    >
                      {isPro
                        ? 'You are on CardWise Pro'
                        : isLoadingAction
                        ? 'Opening Stripe Checkout...'
                        : `Upgrade to Pro — AED ${price}${unit}`}
                    </button>
                  ) : (
                    <div className="w-full py-2.5 px-4 rounded-xl bg-slate-900 border border-slate-800 text-center text-xs font-semibold text-slate-400">
                      {isPro ? 'Included in Pro' : 'Active Free Tier'}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
