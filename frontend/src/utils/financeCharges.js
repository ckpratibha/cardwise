/**
 * Utilities for identifying and classifying finance charges, interest,
 * credit shield, VAT, and bank fees across imported statements.
 */

const FINANCE_CHARGE_REGEX =
  /\b(interest|finance\s+charge|profit\s+charge|murabaha\s+(?:finance|profit)|takaful|credit\s+shield|annual\s+(?:membership\s+)?fee|monthly\s+service\s+fee|late\s+(?:payment\s+)?fee|over\s*limit\s+fee|processing\s+fee|cash\s+advance\s+fee|foreign\s+transaction\s+fee|overdraft\s+fee|bank\s+fee|service\s+charge|installment\s+fee|penalty|vat\s+on)\b/i;

export function isFinanceChargeTransaction(tx) {
  if (!tx) return false;
  if (tx.transaction_type === 'credit') return false;
  const catName = String(tx.category_name || '').toLowerCase();
  if (catName.includes('financial') || catName.includes('fees')) return true;
  return FINANCE_CHARGE_REGEX.test(String(tx.description || ''));
}

export function classifyFinanceChargeType(description = '') {
  const up = String(description || '').toUpperCase();
  if (up.includes('VAT')) {
    return { label: 'VAT & Tax', badgeClass: 'bg-sky-500/15 text-sky-300 border-sky-500/30' };
  }
  if (up.includes('CREDIT SHIELD') || up.includes('INSURANCE') || up.includes('TAKA')) {
    return { label: 'Credit Shield', badgeClass: 'bg-purple-500/15 text-purple-300 border-purple-500/30' };
  }
  if (up.includes('INTEREST') || up.includes('FINANCE') || up.includes('PROFIT') || up.includes('MURABAHA')) {
    return { label: 'Interest / Finance', badgeClass: 'bg-rose-500/15 text-rose-300 border-rose-500/30' };
  }
  if (up.includes('LATE') || up.includes('OVERLIMIT') || up.includes('OVER LIMIT') || up.includes('PENALTY')) {
    return { label: 'Late / Penalty Fee', badgeClass: 'bg-red-500/20 text-red-300 border-red-500/40' };
  }
  return { label: 'Bank / Service Fee', badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/30' };
}
