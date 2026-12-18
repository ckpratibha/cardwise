/**
 * Standardised frontend utilities mirroring backend `charge_taxonomy.py` for
 * identifying and classifying finance charges, Islamic Murabaha profit,
 * credit shield/Takaful, VAT, foreign currency/DCC, and bank fees.
 */

const FINANCE_CHARGE_REGEX =
  /\b(interest|finance\s+charges?|profit\s+charges?|murabaha\s+(?:finance(?:\s+payment(?:\s+due)?)?|profit|charge)|salam\s+profit|takaful|credit\s+shield|shield\s+plus|annual\s+(?:membership\s+)?fee|monthly\s+service\s+fee|late\s+(?:payment\s+)?fee|over\s*limit\s+fee|overlimit|processing\s+fee|cash\s+advance\s+fee|foreign\s+(?:currency|transaction)\s+fee|fx\s+fee|dcc\s+(?:fee|markup|trnx)|stnd\s+proc\.\s*fee\s+for\s+dcc|overdraft\s+fee|bank\s+fee|service\s+charge|installment\s+fee|penalty|vat\s+on)\b/i;

export function isFinanceChargeTransaction(tx) {
  if (!tx) return false;
  if (tx.transaction_type === 'credit') return false;
  const catName = String(tx.category_name || '').toLowerCase();
  if (catName.includes('school')) return false;
  if (catName === 'financial & fees' || catName === 'financial charges' || catName === 'bank fees') {
    return true;
  }
  return FINANCE_CHARGE_REGEX.test(String(tx.description || ''));
}

export function classifyFinanceChargeType(description = '') {
  const up = String(description || '').toUpperCase();
  if (up.includes('VAT')) {
    return { label: 'VAT & Taxes', badgeClass: 'bg-sky-500/15 text-sky-300 border-sky-500/30' };
  }
  if (up.includes('CREDIT SHIELD') || up.includes('SHIELD PLUS') || up.includes('TAKA') || up.includes('PAYMENT PROTECTION')) {
    return { label: 'Credit Shield & Takaful', badgeClass: 'bg-purple-500/15 text-purple-300 border-purple-500/30' };
  }
  if (up.includes('DCC') || up.includes('FOREIGN') || up.includes('FX FEE') || up.includes('CROSS BORDER')) {
    return { label: 'Foreign Currency & DCC', badgeClass: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30' };
  }
  if (up.includes('MURABAHA') || up.includes('SALAM PROFIT') || up.includes('PROFIT CHARGE')) {
    return { label: 'Islamic Financing Profit', badgeClass: 'bg-rose-500/15 text-rose-300 border-rose-500/30' };
  }
  if (up.includes('INTEREST') || up.includes('FINANCE CHARGE')) {
    return { label: 'Interest & Finance', badgeClass: 'bg-rose-500/15 text-rose-300 border-rose-500/30' };
  }
  if (up.includes('LATE') || up.includes('OVERLIMIT') || up.includes('OVER LIMIT') || up.includes('PENALTY')) {
    return { label: 'Late / Penalty Fee', badgeClass: 'bg-red-500/20 text-red-300 border-red-500/40' };
  }
  return { label: 'Bank & Service Fees', badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/30' };
}
