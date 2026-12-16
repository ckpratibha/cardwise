const API_BASE = '/api';

let unauthorizedListener = null;

export function setUnauthorizedListener(fn) {
  unauthorizedListener = fn;
}

async function apiFetch(path, options = {}, { skipAuthRedirect = false } = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    ...options,
  });

  if (res.status === 401 && !skipAuthRedirect && unauthorizedListener) {
    unauthorizedListener();
  }
  return res;
}

async function parseErrorDetail(res, fallbackMsg) {
  try {
    const err = await res.json();
    return err.detail || fallbackMsg;
  } catch {
    return fallbackMsg;
  }
}

export const api = {
  // --- AUTH & ACCOUNT ---
  getMe: async () => {
    const res = await apiFetch('/auth/me', {}, { skipAuthRedirect: true });
    if (res.status === 401) return null;
    if (!res.ok) throw new Error('Failed to verify session');
    return res.json();
  },
  register: async ({ email, password, full_name }) => {
    const res = await apiFetch(
      '/auth/register',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password, full_name }),
      },
      { skipAuthRedirect: true }
    );
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to create account'));
    return res.json();
  },
  login: async ({ email, password }) => {
    const res = await apiFetch(
      '/auth/login',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      },
      { skipAuthRedirect: true }
    );
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Invalid email or password'));
    return res.json();
  },
  logout: async () => {
    const res = await apiFetch('/auth/logout', { method: 'POST' }, { skipAuthRedirect: true });
    if (!res.ok) throw new Error('Failed to sign out');
    return res.json();
  },
  changePassword: async (current_password, new_password) => {
    const res = await apiFetch('/auth/password', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ current_password, new_password }),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to update password'));
    return res.json();
  },
  forgotPassword: async (email) => {
    const res = await apiFetch(
      '/auth/forgot-password',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
      },
      { skipAuthRedirect: true }
    );
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Could not request password reset'));
    return res.json();
  },
  resetPassword: async (token, new_password) => {
    const res = await apiFetch(
      '/auth/reset-password',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token, new_password }),
      },
      { skipAuthRedirect: true }
    );
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Could not reset password'));
    return res.json();
  },
  updatePreferences: async ({ reminder_days_before }) => {
    const res = await apiFetch('/auth/preferences', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reminder_days_before: Number(reminder_days_before) }),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to save preferences'));
    return res.json();
  },
  exportAccountData: async () => {
    const res = await apiFetch('/account/export');
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to export account data'));
    return res.json();
  },
  deleteAccount: async (password) => {
    const res = await apiFetch('/account', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password }),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to delete account'));
    return res.json();
  },

  // --- INBOUND EMAIL AUTO-FORWARD & CALENDAR FEED (PHASE 2) ---
  getInboundStatus: async () => {
    const res = await apiFetch('/inbound/status');
    if (!res.ok) throw new Error('Failed to load email forwarding settings');
    return res.json();
  },
  rotateForwardingAddress: async () => {
    const res = await apiFetch('/inbound/rotate-address', { method: 'POST' });
    if (!res.ok) throw new Error('Failed to rotate forwarding address');
    return res.json();
  },
  testInboundForward: async (file, { emailSender, emailSubject, cardId } = {}) => {
    const formData = new FormData();
    formData.append('file', file);
    if (emailSender) formData.append('email_sender', emailSender);
    if (emailSubject) formData.append('email_subject', emailSubject);
    if (cardId) formData.append('card_id', cardId);
    const res = await apiFetch('/inbound/test-forward', {
      method: 'POST',
      body: formData,
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to test email forwarding'));
    return res.json();
  },

  // --- DIRECT IMAP EMAIL SYNC ("SYNC EMAIL NOW") ---
  getEmailSyncConfig: async () => {
    const res = await apiFetch('/email-sync/config');
    if (!res.ok) throw new Error('Failed to load email sync configuration');
    return res.json();
  },
  saveEmailSyncConfig: async ({ imap_host, imap_port, imap_email, imap_password }) => {
    const res = await apiFetch(
      '/email-sync/config',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ imap_host, imap_port, imap_email, imap_password }),
      },
      { skipAuthRedirect: true }
    );
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to verify IMAP login'));
    return res.json();
  },
  disconnectEmailSync: async () => {
    const res = await apiFetch('/email-sync/config', { method: 'DELETE' });
    if (!res.ok) throw new Error('Failed to disconnect email sync');
    return res.json();
  },
  runEmailSync: async ({ days = 30, skip_already_imported = true, include_unmatched = false } = {}) => {
    const res = await apiFetch(
      '/email-sync/run',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ days, skip_already_imported, include_unmatched }),
      },
      { skipAuthRedirect: true }
    );
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to sync statements from email'));
    return res.json();
  },

  // --- PARSING ISSUE REPORTS (PHASE 3) ---
  submitParsingIssue: async (payload) => {
    const res = await apiFetch('/issues/parsing', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to submit parsing issue report'));
    return res.json();
  },
  getParsingIssues: async () => {
    const res = await apiFetch('/issues/parsing');
    if (!res.ok) throw new Error('Failed to fetch parsing issue reports');
    return res.json();
  },

  // --- BILLING & SUBSCRIPTION PLANS (PHASE 4) ---
  getBillingPlans: async () => {
    const res = await apiFetch('/billing/plans', {}, { skipAuthRedirect: true });
    if (!res.ok) throw new Error('Failed to load subscription plans');
    return res.json();
  },
  getBillingStatus: async () => {
    const res = await apiFetch('/billing/status');
    if (!res.ok) throw new Error('Failed to load billing status');
    return res.json();
  },
  createBillingCheckout: async (interval = 'yearly') => {
    const res = await apiFetch('/billing/checkout', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ interval }),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to start checkout'));
    return res.json();
  },
  createBillingPortal: async () => {
    const res = await apiFetch('/billing/portal', { method: 'POST' });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to open billing portal'));
    return res.json();
  },

  // --- CARDS ---
  getCards: async () => {
    const res = await apiFetch('/cards');
    if (!res.ok) throw new Error('Failed to fetch cards');
    return res.json();
  },
  getCard: async (id) => {
    const res = await apiFetch(`/cards/${id}`);
    if (!res.ok) throw new Error('Failed to fetch card');
    return res.json();
  },
  createCard: async (data) => {
    const res = await apiFetch('/cards', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to create card'));
    return res.json();
  },
  updateCard: async (id, data) => {
    const res = await apiFetch(`/cards/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to update card'));
    return res.json();
  },
  deleteCard: async (id) => {
    const res = await apiFetch(`/cards/${id}`, { method: 'DELETE' });
    if (!res.ok) throw new Error('Failed to delete card');
    return res.json();
  },

  // --- CATEGORIES ---
  getCategories: async () => {
    const res = await apiFetch('/categories');
    if (!res.ok) throw new Error('Failed to fetch categories');
    return res.json();
  },
  createCategory: async (data) => {
    const res = await apiFetch('/categories', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to create category'));
    return res.json();
  },
  updateCategory: async (id, data) => {
    const res = await apiFetch(`/categories/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error('Failed to update category');
    return res.json();
  },
  deleteCategory: async (id) => {
    const res = await apiFetch(`/categories/${id}`, { method: 'DELETE' });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to delete category'));
    return res.json();
  },

  // --- RULES ---
  getRules: async () => {
    const res = await apiFetch('/rules');
    if (!res.ok) throw new Error('Failed to fetch rules');
    return res.json();
  },
  createRule: async (data) => {
    const res = await apiFetch('/rules', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to create rule'));
    return res.json();
  },
  updateRule: async (id, data) => {
    const res = await apiFetch(`/rules/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error('Failed to update rule');
    return res.json();
  },
  deleteRule: async (id) => {
    const res = await apiFetch(`/rules/${id}`, { method: 'DELETE' });
    if (!res.ok) throw new Error('Failed to delete rule');
    return res.json();
  },

  // --- STATEMENTS ---
  previewStatement: async (cardId, file, password = null, savePassword = true) => {
    const formData = new FormData();
    formData.append('card_id', cardId);
    formData.append('file', file);
    if (password) {
      formData.append('password', password);
      formData.append('save_password', savePassword ? 'true' : 'false');
    }

    // skipAuthRedirect because PDF password-required errors also use HTTP 401
    const res = await apiFetch(
      '/statements/preview',
      { method: 'POST', body: formData },
      { skipAuthRedirect: true }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const detail = err.detail || 'Failed to preview statement';
      if (
        res.status === 401 &&
        !String(detail).includes('PASSWORD') &&
        unauthorizedListener
      ) {
        unauthorizedListener();
      }
      const errorObj = new Error(detail);
      errorObj.status = res.status;
      errorObj.detail = detail;
      throw errorObj;
    }
    return res.json();
  },
  commitStatement: async (data) => {
    const res = await apiFetch('/statements/commit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to commit statement import'));
    return res.json();
  },
  getStatementsHistory: async (cardId = null) => {
    const path = cardId ? `/statements?card_id=${cardId}` : '/statements';
    const res = await apiFetch(path);
    if (!res.ok) throw new Error('Failed to fetch statement imports');
    return res.json();
  },
  deleteStatement: async (id) => {
    const res = await apiFetch(`/statements/${id}`, { method: 'DELETE' });
    if (!res.ok) throw new Error('Failed to delete statement');
    return res.json();
  },
  getPendingStatements: async () => {
    const res = await apiFetch('/statements/pending');
    if (!res.ok) throw new Error('Failed to fetch pending statements');
    return res.json();
  },
  previewPendingStatement: async (pendingId, cardId = null, password = null, savePassword = true) => {
    const formData = new FormData();
    if (cardId) formData.append('card_id', cardId);
    if (password) {
      formData.append('password', password);
      formData.append('save_password', savePassword ? 'true' : 'false');
    }
    const res = await apiFetch(
      `/statements/pending/${pendingId}/preview`,
      { method: 'POST', body: formData },
      { skipAuthRedirect: true }
    );
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const detail = err.detail || 'Failed to preview pending statement';
      if (
        res.status === 401 &&
        !String(detail).includes('PASSWORD') &&
        unauthorizedListener
      ) {
        unauthorizedListener();
      }
      const errorObj = new Error(detail);
      errorObj.status = res.status;
      errorObj.detail = detail;
      throw errorObj;
    }
    return res.json();
  },
  dismissPendingStatement: async (pendingId) => {
    const res = await apiFetch(`/statements/pending/${pendingId}`, { method: 'DELETE' });
    if (!res.ok) throw new Error('Failed to dismiss pending statement');
    return res.json();
  },

  // --- TRANSACTIONS ---
  getTransactions: async (params = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, val]) => {
      if (val !== null && val !== undefined && val !== '') {
        query.append(key, val);
      }
    });
    const res = await apiFetch(`/transactions?${query.toString()}`);
    if (!res.ok) throw new Error('Failed to fetch transactions');
    return res.json();
  },
  updateTransaction: async (id, data) => {
    const res = await apiFetch(`/transactions/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error('Failed to update transaction');
    return res.json();
  },
  bulkUpdateTransactions: async (data) => {
    const res = await apiFetch('/transactions/bulk-update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error('Failed to bulk update transactions');
    return res.json();
  },
  deleteTransaction: async (id) => {
    const res = await apiFetch(`/transactions/${id}`, { method: 'DELETE' });
    if (!res.ok) throw new Error('Failed to delete transaction');
    return res.json();
  },
  bulkDeleteTransactions: async (transactionIds) => {
    const res = await apiFetch('/transactions/bulk-delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ transaction_ids: transactionIds }),
    });
    if (!res.ok) throw new Error('Failed to delete selected transactions');
    return res.json();
  },
  clearAllTransactions: async (cardId = null) => {
    const path = cardId
      ? `/transactions/clear/all?card_id=${cardId}`
      : '/transactions/clear/all';
    const res = await apiFetch(path, { method: 'DELETE' });
    if (!res.ok) throw new Error('Failed to delete all transactions');
    return res.json();
  },
  exportCsvUrl: (params = {}) => {
    const query = new URLSearchParams(params).toString();
    return `${API_BASE}/transactions/export/csv${query ? '?' + query : ''}`;
  },

  // --- ANALYTICS ---
  getSummary: async (cardId = null) => {
    const path = cardId ? `/analytics/summary?card_id=${cardId}` : '/analytics/summary';
    const res = await apiFetch(path);
    if (!res.ok) throw new Error('Failed to fetch summary');
    return res.json();
  },
  getCategoryBreakdown: async (params = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== null && v !== undefined && v !== '') query.append(k, v);
    });
    const queryString = query.toString();
    const res = await apiFetch(`/analytics/category-breakdown${queryString ? '?' + queryString : ''}`);
    if (!res.ok) throw new Error('Failed to fetch category breakdown');
    return res.json();
  },
  getDateBounds: async (cardId = null) => {
    const path = cardId ? `/analytics/date-bounds?card_id=${cardId}` : '/analytics/date-bounds';
    const res = await apiFetch(path);
    if (!res.ok) throw new Error('Failed to fetch date bounds');
    return res.json();
  },
  getMonthlyTrends: async (cardId = null, months = null, startDate = null, endDate = null) => {
    const query = new URLSearchParams();
    if (cardId) query.append('card_id', cardId);
    if (months) query.append('months', months);
    if (startDate) query.append('start_date', startDate);
    if (endDate) query.append('end_date', endDate);
    const qs = query.toString();
    const res = await apiFetch(`/analytics/monthly-trends${qs ? '?' + qs : ''}`);
    if (!res.ok) throw new Error('Failed to fetch monthly trends');
    return res.json();
  },
  getCardsComparison: async (startDate = null, endDate = null) => {
    const query = new URLSearchParams();
    if (startDate) query.append('start_date', startDate);
    if (endDate) query.append('end_date', endDate);
    const qs = query.toString();
    const res = await apiFetch(`/analytics/cards-comparison${qs ? '?' + qs : ''}`);
    if (!res.ok) throw new Error('Failed to fetch cards comparison');
    return res.json();
  },
  getTopMerchants: async (cardId = null, limit = 10, startDate = null, endDate = null) => {
    const query = new URLSearchParams();
    if (cardId) query.append('card_id', cardId);
    if (limit) query.append('limit', limit);
    if (startDate) query.append('start_date', startDate);
    if (endDate) query.append('end_date', endDate);
    const qs = query.toString();
    const res = await apiFetch(`/analytics/top-merchants${qs ? '?' + qs : ''}`);
    if (!res.ok) throw new Error('Failed to fetch top merchants');
    return res.json();
  },

  // --- PHASE 2: SAVINGS & INSIGHTS ---
  getSavingsInsights: async ({ cardId = null, months = 6, month = null } = {}) => {
    const query = new URLSearchParams();
    if (cardId) query.append('card_id', cardId);
    if (months) query.append('months', months);
    if (month) query.append('month', month);
    const qs = query.toString();
    const res = await apiFetch(`/insights/overview${qs ? '?' + qs : ''}`);
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to load Savings & Insights'));
    return res.json();
  },
  updateSubscriptionOverride: async (payload) => {
    const res = await apiFetch('/insights/subscriptions', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to save subscription preference'));
    return res.json();
  },
  resetSubscriptionOverride: async (merchantKey) => {
    const res = await apiFetch(`/insights/subscriptions/${encodeURIComponent(merchantKey)}`, {
      method: 'DELETE',
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to reset subscription override'));
    return res.json();
  },
  saveSavingsTarget: async (payload) => {
    const res = await apiFetch('/insights/savings-target', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to save savings target'));
    return res.json();
  },
  deleteSavingsTarget: async () => {
    const res = await apiFetch('/insights/savings-target', { method: 'DELETE' });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to remove savings target'));
    return res.json();
  },

  // --- PREMIUM: CASHBACK OPTIMISER & ADMIN RULES ---
  getCashbackCatalog: async () => {
    const res = await apiFetch('/cashback/catalog');
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to load UAE card catalog'));
    return res.json();
  },
  linkCardRewardProduct: async (cardId, rewardProductId) => {
    const res = await apiFetch(`/cashback/card-links/${cardId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reward_product_id: rewardProductId ? Number(rewardProductId) : null }),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to link card product'));
    return res.json();
  },
  getCashbackOverview: async (month = null) => {
    const path = month ? `/cashback/overview?month=${encodeURIComponent(month)}` : '/cashback/overview';
    const res = await apiFetch(path);
    if (!res.ok) {
      const detail = await parseErrorDetail(res, 'Failed to load Cashback Optimiser');
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return res.json();
  },
  recommendCardForPurchase: async (payload) => {
    const res = await apiFetch('/cashback/recommend', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const detail = await parseErrorDetail(res, 'Failed to calculate recommendation');
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return res.json();
  },
  adminGetRewardProducts: async () => {
    const res = await apiFetch('/cashback/admin/products');
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to load admin reward rules'));
    return res.json();
  },
  adminCreateRewardProduct: async (payload) => {
    const res = await apiFetch('/cashback/admin/products', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to create reward product'));
    return res.json();
  },
  adminUpdateRewardProduct: async (productId, payload) => {
    const res = await apiFetch(`/cashback/admin/products/${productId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to update reward product'));
    return res.json();
  },
  adminDeleteRewardProduct: async (productId) => {
    const res = await apiFetch(`/cashback/admin/products/${productId}`, { method: 'DELETE' });
    if (!res.ok) throw new Error(await parseErrorDetail(res, 'Failed to delete reward product'));
    return res.json();
  },
};
