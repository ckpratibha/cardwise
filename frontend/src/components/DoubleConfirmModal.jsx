import React, { useState, useEffect } from 'react';
import { AlertTriangle, Trash2, X, ShieldAlert } from 'lucide-react';

/**
 * Reusable 2-step double confirmation modal for destructive delete operations.
 * Requires the user to explicitly confirm twice before executing the deletion.
 */
export default function DoubleConfirmModal({
  isOpen,
  title,
  description,
  finalWarning,
  confirmLabel = 'Yes, Permanently Delete',
  isProcessing = false,
  onCancel,
  onConfirm,
}) {
  const [step, setStep] = useState(1);

  useEffect(() => {
    if (isOpen) {
      setStep(1);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm">
      <div className="bg-slate-900 border border-red-500/40 rounded-2xl max-w-md w-full p-6 shadow-2xl space-y-5">
        {/* Top bar */}
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div
              className={`w-10 h-10 rounded-xl flex items-center justify-center border ${
                step === 1
                  ? 'bg-amber-500/15 border-amber-500/30 text-amber-400'
                  : 'bg-red-500/20 border-red-500/40 text-red-400'
              }`}
            >
              {step === 1 ? (
                <AlertTriangle className="w-5 h-5" />
              ) : (
                <ShieldAlert className="w-5 h-5" />
              )}
            </div>
            <div>
              <span
                className={`text-[10px] font-bold uppercase tracking-wider block ${
                  step === 1 ? 'text-amber-400' : 'text-red-400'
                }`}
              >
                Confirmation {step} of 2
              </span>
              <h3 className="text-base font-bold text-white">{title}</h3>
            </div>
          </div>
          <button
            type="button"
            disabled={isProcessing}
            onClick={onCancel}
            className="text-slate-400 hover:text-white p-1 rounded-lg hover:bg-slate-800 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Step Indicator Bar */}
        <div className="grid grid-cols-2 gap-2">
          <div className="h-1.5 rounded-full bg-amber-500" />
          <div
            className={`h-1.5 rounded-full transition-colors ${
              step === 2 ? 'bg-red-500' : 'bg-slate-800'
            }`}
          />
        </div>

        {/* Message Body */}
        {step === 1 ? (
          <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-slate-200 leading-relaxed space-y-2">
            <p>{description}</p>
            <p className="text-amber-300 font-semibold">
              Click "Continue" to proceed to the second and final confirmation.
            </p>
          </div>
        ) : (
          <div className="p-4 rounded-xl bg-red-500/15 border border-red-500/35 text-xs text-red-100 leading-relaxed space-y-2">
            <p className="font-bold text-red-300 uppercase tracking-wide text-[11px]">
              Final Warning — This Action Cannot Be Undone
            </p>
            <p>{finalWarning || description}</p>
          </div>
        )}

        {/* Actions */}
        <div className="flex items-center justify-end gap-3 pt-1">
          <button
            type="button"
            disabled={isProcessing}
            onClick={onCancel}
            className="px-4 py-2 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800 text-xs font-semibold transition"
          >
            Cancel
          </button>

          {step === 1 ? (
            <button
              type="button"
              onClick={() => setStep(2)}
              className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-amber-600 hover:bg-amber-500 text-white font-bold text-xs shadow-lg shadow-amber-600/20 transition"
            >
              <span>Continue (1/2)</span>
            </button>
          ) : (
            <button
              type="button"
              disabled={isProcessing}
              onClick={onConfirm}
              className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-red-600 hover:bg-red-500 text-white font-bold text-xs shadow-lg shadow-red-600/30 transition disabled:opacity-50"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>{isProcessing ? 'Deleting...' : confirmLabel}</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
