/**
 * CardWise — Reusable Public Free Tools Registry.
 * Add future public standalone tools here so navigation menus, footers,
 * the Free Tools hub (/free-tools), and cross-tool cards stay consistent.
 */

export const FREE_TOOLS = [
  {
    id: 'uae-salary-savings-calculator',
    name: 'UAE Salary & Savings Calculator',
    shortName: 'Salary & Savings Calculator',
    path: '/uae-salary-savings-calculator',
    badge: 'Free',
    description:
      'Enter your UAE salary and monthly expenses to plan your budget, simulate what-if scenarios, calculate rent cheques, and project 5-year savings.',
    available: true,
  },
  {
    id: 'pdf-bank-statement-to-excel',
    name: 'PDF Bank Statement to Excel',
    shortName: 'PDF to Excel Converter',
    path: '/bank-statement-to-excel',
    badge: 'Free',
    description:
      'Convert UAE bank account and credit card PDF statements into clean, reconciled Excel (.xlsx) or CSV spreadsheets without signing up.',
    available: true,
  },
  {
    id: 'bank-statement-analyser',
    name: 'Bank Statement Expense Analyser',
    shortName: 'Expense Analyser',
    path: '/bank-statement-analyser',
    badge: 'Free',
    description:
      'Upload your PDF, Excel, or CSV statement to discover spending categories, top merchants, bank charges, and savings scenarios without signing up.',
    available: true,
  },
];

const DEFAULT_PUBLIC_ORIGIN = 'https://cardwise-production-b72411c3.up.railway.app';

export function getPublicSiteOrigin() {
  try {
    if (typeof import.meta !== 'undefined' && import.meta.env?.VITE_PUBLIC_SITE_URL) {
      return String(import.meta.env.VITE_PUBLIC_SITE_URL).replace(/\/+$/, '');
    }
  } catch {
    // ignore in Node test runner
  }
  if (typeof window !== 'undefined' && window.location?.origin) {
    const orig = window.location.origin;
    if (!orig.includes('127.0.0.1') && !orig.includes('localhost')) {
      return orig.replace(/\/+$/, '');
    }
  }
  return DEFAULT_PUBLIC_ORIGIN;
}

export function buildCanonicalUrl(path = '/') {
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  return `${getPublicSiteOrigin()}${cleanPath}`;
}

export const CONVERTER_SEO = {
  path: '/bank-statement-to-excel',
  get canonicalUrl() {
    return buildCanonicalUrl('/bank-statement-to-excel');
  },
  title: 'Free PDF Bank Statement to Excel Converter UAE | CardWise',
  description:
    'Convert supported UAE bank and credit card statement PDFs to Excel or CSV for free. Organised transactions and expense categories. No registration required.',
};

export const ANALYSER_SEO = {
  path: '/bank-statement-analyser',
  get canonicalUrl() {
    return buildCanonicalUrl('/bank-statement-analyser');
  },
  title: 'Free Bank Statement Analyser UAE | Expense Tracker & Spending Report | CardWise',
  description:
    'Upload your bank or credit card statement and discover your spending categories, top merchants and bank charges. Free analysis without registration.',
};

export const SALARY_CALC_SEO = {
  path: '/uae-salary-savings-calculator',
  get canonicalUrl() {
    return buildCanonicalUrl('/uae-salary-savings-calculator');
  },
  title: 'UAE Salary & Savings Calculator | Dubai Monthly Budget Calculator',
  description:
    'Calculate your monthly expenses, savings and future financial goals in the UAE. Free salary, rent and budget calculator for UAE residents.',
};

export const FREE_TOOLS_HUB_SEO = {
  path: '/free-tools',
  get canonicalUrl() {
    return buildCanonicalUrl('/free-tools');
  },
  title: 'Free UAE Personal Finance Tools | CardWise',
  description:
    'Free UAE financial tools with no registration required: UAE Salary & Savings Calculator, PDF Bank Statement to Excel Converter, and Bank Statement Expense Analyser.',
};
