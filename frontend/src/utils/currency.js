/**
 * Currency and formatting utilities for CardWise.
 * Configured for UAE Dirhams (AED).
 */

export const CURRENCY_SYMBOL = 'AED ';

export const formatCurrency = (amount, options = {}) => {
  const num = typeof amount === 'number' ? amount : parseFloat(amount) || 0;
  const formatted = num.toLocaleString('en-US', {
    minimumFractionDigits: options.minimumFractionDigits ?? 2,
    maximumFractionDigits: options.maximumFractionDigits ?? 2,
  });
  return `AED ${formatted}`;
};
