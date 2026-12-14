/**
 * Utilities for identifying and formatting installment / EMI transactions
 * so they can be displayed in a dedicated section separate from regular spend.
 */

const INSTALLMENT_REGEX =
  /\b(installments?|instalments?|emi|epp|flexipay)\b|easy\s+payment\s+plan|personal\s+payment\s+plan|credit\s+card\s+loan|balance\s+transfer|smart\s+pay|smart\s+cash|quick\s+cash|cash\s+on\s+call|cash\s+loan|cbd\s+easy\s+pay|salam\s+finance|0%\s*ipp|\bipp\s*\(\d{1,2}\s*\/\s*\d{1,2}\)|loan\s+on\s+(?:card|phone)|\b(?:qc|bt|loc)\s+\d{1,2}\s*m\b|\b\d{1,2}\s*m\s*@\s*\d+(?:\.\d+)?%/i;

const NON_INSTALLMENT_TRANSFER_REGEX = /\b(inward|outward)\s+ipp\b/i;

/**
 * Returns true if a transaction description represents an installment / EMI charge.
 * Uses word boundaries for short acronyms (EMI, EPP) to avoid false matches
 * such as "EMIRATES", excludes UAE Instant Payment Platform ("Inward IPP") transfers,
 * and recognizes UAE bank installment plans such as FAB Quick Cash ("QC 12 M @ 0.39%").
 */
export function isInstallmentTransaction(description = '') {
  if (!description) return false;
  const text = String(description);
  if (NON_INSTALLMENT_TRANSFER_REGEX.test(text)) return false;
  return INSTALLMENT_REGEX.test(text);
}

/**
 * Extracts installment progress such as "(10/12)" / "10 of 12" or tenure like "12 M @ 0.39%".
 * Returns { current, total, label } or null.
 */
export function extractInstallmentProgress(description = '') {
  if (!description) return null;
  const text = String(description);
  const match = text.match(/(?:\(|\b)(\d{1,2})(?:st|nd|rd|th)?\s*(?:\/|of)\s*(\d{1,2})(?:\)|\b)/i);
  if (match) {
    const current = parseInt(match[1], 10);
    const total = parseInt(match[2], 10);
    if (current > 0 && total > 1 && current <= total && total <= 60) {
      return { current, total, label: `${current}/${total}` };
    }
  }
  const tenureMatch = text.match(/\b(\d{1,2})\s*M(?:\s*@\s*(\d+(?:\.\d+)?%))?/i);
  if (tenureMatch && isInstallmentTransaction(text)) {
    const months = parseInt(tenureMatch[1], 10);
    if (months >= 2 && months <= 60) {
      const rate = tenureMatch[2] ? ` @ ${tenureMatch[2]}` : '';
      return { current: null, total: months, label: `${months}M${rate}` };
    }
  }
  return null;
}
