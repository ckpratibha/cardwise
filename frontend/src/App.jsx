import React, { useState, useEffect, useCallback } from 'react';
import { api, setUnauthorizedListener } from './services/api';
import Sidebar from './components/Sidebar';
import Navbar from './components/Navbar';
import MobileBottomNav from './components/MobileBottomNav';
import AddCardModal from './components/AddCardModal';
import AccountSecurityModal from './components/AccountSecurityModal';
import PricingModal from './components/PricingModal';
import LegalModal from './components/LegalModal';
import {
  loadSavedDateRange,
  saveDateRangePref,
  loadPrivacyHidden,
  savePrivacyHidden,
} from './utils/dateRange';

import AuthPage from './pages/AuthPage';
import LandingPage from './pages/LandingPage';
import DemoDashboard from './pages/DemoDashboard';
import BankStatementConverter from './pages/BankStatementConverter';
import BankStatementAnalyser from './pages/BankStatementAnalyser';
import UaeSalarySavingsCalculator from './pages/UaeSalarySavingsCalculator';
import FreeToolsHub from './pages/FreeToolsHub';
import { CONVERTER_SEO, ANALYSER_SEO, SALARY_CALC_SEO, FREE_TOOLS_HUB_SEO, buildCanonicalUrl } from './data/freeTools';
import Dashboard from './pages/Dashboard';
import { trackConversionEvent } from './utils/analytics';
import Cards from './pages/Cards';
import ImportStatement from './pages/ImportStatement';
import Transactions from './pages/Transactions';
import FinanceCharges from './pages/FinanceCharges';
import SavingsInsights from './pages/SavingsInsights';
import CashbackOptimiser from './pages/CashbackOptimiser';
import Analytics from './pages/Analytics';
import RulesSettings from './pages/RulesSettings';
import AdminRewardRulesPanel from './components/AdminRewardRulesPanel';
import {
  DEFAULT_REMINDER_DAYS,
  getPaidCycleKeys,
  getUpcomingPaymentReminders,
  markReminderCyclePaid,
  fireDesktopPaymentNotifications,
} from './utils/reminders';

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [publicToolRoute, setPublicToolRoute] = useState(() => {
    if (typeof window !== 'undefined') {
      const p = window.location.pathname;
      if (
        p === '/bank-statement-to-excel' ||
        p === '/bank-statement-analyser' ||
        p === '/uae-salary-savings-calculator' ||
        p === '/free-tools'
      ) {
        return p;
      }
    }
    return null;
  });
  const [handoffConverterSessionId, setHandoffConverterSessionId] = useState(null);
  const [unauthView, setUnauthView] = useState(() => {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      if (params.get('reset_token')) return 'reset';
      if (window.location.pathname === '/demo' || params.get('demo') === '1') return 'demo';
    }
    return 'landing'; // 'landing' | 'demo' | 'login' | 'register' | 'reset'
  });
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [initialResetToken, setInitialResetToken] = useState(() => {
    if (typeof window !== 'undefined') {
      return new URLSearchParams(window.location.search).get('reset_token') || '';
    }
    return '';
  });
  const [isAccountModalOpen, setIsAccountModalOpen] = useState(false);
  const [isPricingModalOpen, setIsPricingModalOpen] = useState(false);
  const [legalModalTab, setLegalModalTab] = useState(null);

  const [activeTab, setActiveTab] = useState('dashboard');
  const [cards, setCards] = useState([]);
  const [cardsLoaded, setCardsLoaded] = useState(false);
  const [categories, setCategories] = useState([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [selectedCardId, setSelectedCardId] = useState(null);
  const [financeNav, setFinanceNav] = useState(null); // one-shot deep link into Balances & Bank Charges
  const [dateRange, setDateRange] = useState(() => loadSavedDateRange());
  const [hideAmounts, setHideAmounts] = useState(() => loadPrivacyHidden());
  const [txDrilldown, setTxDrilldown] = useState(null);
  const [paidCycles, setPaidCycles] = useState(() => getPaidCycleKeys());
  const [notificationPermission, setNotificationPermission] = useState(() =>
    typeof window !== 'undefined' && 'Notification' in window ? Notification.permission : 'unsupported'
  );

  // Modals state
  const [isAddCardOpen, setIsAddCardOpen] = useState(false);
  const [editingCard, setEditingCard] = useState(null);

  const resetUserState = useCallback(() => {
    setUser(null);
    setCards([]);
    setCardsLoaded(false);
    setCategories([]);
    setPendingCount(0);
    setSelectedCardId(null);
    setActiveTab('dashboard');
    setIsAccountModalOpen(false);
  }, []);

  useEffect(() => {
    setUnauthorizedListener(() => {
      resetUserState();
    });
    api
      .getMe()
      .then((me) => {
        setUser(me);
      })
      .catch(() => {
        setUser(null);
      })
      .finally(() => {
        setAuthChecked(true);
      });
    return () => setUnauthorizedListener(null);
  }, [resetUserState]);

  const reminderDays = Number(user?.reminder_days_before || DEFAULT_REMINDER_DAYS);
  const inAppRemindersEnabled = user?.in_app_reminders_enabled !== false;
  const upcomingReminders = inAppRemindersEnabled
    ? getUpcomingPaymentReminders(cards, reminderDays, paidCycles)
    : [];

  const handleUpdateReminderDays = async (days, opts = {}) => {
    const clamped = Math.max(1, Math.min(30, parseInt(days, 10) || DEFAULT_REMINDER_DAYS));
    if (opts?.skipApi) {
      setUser((prev) => (prev ? { ...prev, reminder_days_before: clamped } : prev));
      return;
    }
    const updatedUser = await api.updatePreferences({ reminder_days_before: clamped });
    setUser(updatedUser);
    return updatedUser;
  };

  useEffect(() => {
    if (user && upcomingReminders.length > 0 && notificationPermission === 'granted') {
      fireDesktopPaymentNotifications(upcomingReminders);
    }
  }, [user, cards, paidCycles, reminderDays, notificationPermission]);

  const handleMarkReminderPaid = (cardId, dueDate) => {
    const next = markReminderCyclePaid(cardId, dueDate);
    setPaidCycles({ ...next });
  };

  const handleRequestNotificationPermission = async () => {
    if (typeof window === 'undefined' || !('Notification' in window)) return;
    try {
      const perm = await Notification.requestPermission();
      setNotificationPermission(perm);
      if (perm === 'granted') {
        fireDesktopPaymentNotifications(upcomingReminders);
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (user) {
      loadInitialData();
    }
  }, [user]);

  const handleDateRangeChange = useCallback((nextRange) => {
    setDateRange(nextRange);
    saveDateRangePref(nextRange);
  }, []);

  const handleToggleHideAmounts = useCallback(() => {
    setHideAmounts((prev) => {
      const next = !prev;
      savePrivacyHidden(next);
      return next;
    });
  }, []);

  const handleInspectTransactions = useCallback((filter = {}) => {
    setTxDrilldown(filter);
    setActiveTab('transactions');
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const handleResize = () => {
      if (window.innerWidth >= 1024) {
        setMobileSidebarOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') setMobileSidebarOpen(false);
    };
    window.addEventListener('resize', handleResize);
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('resize', handleResize);
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, []);

  const handleSignOut = async () => {
    await api.logout().catch(() => {});
    resetUserState();
  };

  const loadInitialData = async () => {
    try {
      const [cardsData, categoriesData, pendingData] = await Promise.all([
        api.getCards(),
        api.getCategories(),
        api.getPendingStatements().catch(() => []),
      ]);
      setCards(cardsData);
      setCategories(categoriesData);
      setPendingCount(Array.isArray(pendingData) ? pendingData.length : 0);
      setCardsLoaded(true);
    } catch (err) {
      console.error('Failed to load initial data:', err);
    }
  };

  const handleSaveCard = async (formData) => {
    try {
      if (editingCard) {
        await api.updateCard(editingCard.id, formData);
      } else {
        await api.createCard(formData);
      }
      setIsAddCardOpen(false);
      setEditingCard(null);
      loadInitialData();
    } catch (err) {
      if (String(err.message || '').includes('Free plan supports')) {
        setIsAddCardOpen(false);
        setIsPricingModalOpen(true);
      } else {
        alert(err.message || 'Failed to save card');
      }
    }
  };

  const handleDeleteCard = async (id, name) => {
    if (!window.confirm(`Are you sure you want to delete ${name}? All associated transactions will be deleted.`)) {
      return;
    }
    try {
      await api.deleteCard(id);
      if (selectedCardId === id) setSelectedCardId(null);
      loadInitialData();
    } catch (err) {
      alert(err.message || 'Failed to delete card');
    }
  };

  const handleEditCard = (card) => {
    setEditingCard(card);
    setIsAddCardOpen(true);
  };

  const navigateUnauthView = useCallback((nextView) => {
    setPublicToolRoute(null);
    setUnauthView(nextView);
    if (typeof window !== 'undefined') {
      if (window.history?.pushState) {
        const targetPath = nextView === 'demo' ? '/demo' : '/';
        if (window.location.pathname !== targetPath || window.location.search.includes('demo=')) {
          window.history.pushState({}, '', targetPath);
        }
      }
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  }, []);

  const openPublicTool = useCallback((path = '/free-tools', opts = {}) => {
    const normalized = path || '/free-tools';
    if (opts?.handoffConverterSessionId) {
      setHandoffConverterSessionId(opts.handoffConverterSessionId);
    } else if (normalized !== '/bank-statement-analyser') {
      setHandoffConverterSessionId(null);
    }
    setPublicToolRoute(normalized);
    if (typeof window !== 'undefined') {
      if (window.history?.pushState && window.location.pathname !== normalized) {
        window.history.pushState({}, '', normalized);
      }
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  }, []);

  const closePublicToolToDashboard = useCallback(() => {
    setPublicToolRoute(null);
    if (typeof window !== 'undefined') {
      if (window.history?.pushState && window.location.pathname !== '/') {
        window.history.pushState({}, '', '/');
      }
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onPopState = () => {
      const p = window.location.pathname;
      if (
        p === '/bank-statement-to-excel' ||
        p === '/bank-statement-analyser' ||
        p === '/uae-salary-savings-calculator' ||
        p === '/free-tools'
      ) {
        setPublicToolRoute(p);
      } else if (p === '/demo') {
        setPublicToolRoute(null);
        setUnauthView('demo');
      } else {
        setPublicToolRoute(null);
        setUnauthView('landing');
      }
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  useEffect(() => {
    if (typeof document === 'undefined') return;
    const setMeta = (selector, attr, val) => {
      const el = document.querySelector(selector);
      if (el && val) el.setAttribute(attr, val);
    };
    if (publicToolRoute === '/bank-statement-to-excel') {
      document.title = CONVERTER_SEO.title;
      setMeta('meta[name="description"]', 'content', CONVERTER_SEO.description);
      setMeta('link[rel="canonical"]', 'href', CONVERTER_SEO.canonicalUrl);
      setMeta('meta[property="og:url"]', 'content', CONVERTER_SEO.canonicalUrl);
      setMeta('meta[property="og:title"]', 'content', CONVERTER_SEO.title);
      setMeta('meta[property="og:description"]', 'content', CONVERTER_SEO.description);
    } else if (publicToolRoute === '/bank-statement-analyser') {
      document.title = ANALYSER_SEO.title;
      setMeta('meta[name="description"]', 'content', ANALYSER_SEO.description);
      setMeta('link[rel="canonical"]', 'href', ANALYSER_SEO.canonicalUrl);
      setMeta('meta[property="og:url"]', 'content', ANALYSER_SEO.canonicalUrl);
      setMeta('meta[property="og:title"]', 'content', ANALYSER_SEO.title);
      setMeta('meta[property="og:description"]', 'content', ANALYSER_SEO.description);
    } else if (publicToolRoute === '/uae-salary-savings-calculator') {
      document.title = SALARY_CALC_SEO.title;
      setMeta('meta[name="description"]', 'content', SALARY_CALC_SEO.description);
      setMeta('link[rel="canonical"]', 'href', SALARY_CALC_SEO.canonicalUrl);
      setMeta('meta[property="og:url"]', 'content', SALARY_CALC_SEO.canonicalUrl);
      setMeta('meta[property="og:title"]', 'content', SALARY_CALC_SEO.title);
      setMeta('meta[property="og:description"]', 'content', SALARY_CALC_SEO.description);
    } else if (publicToolRoute === '/free-tools') {
      document.title = FREE_TOOLS_HUB_SEO.title;
      setMeta('meta[name="description"]', 'content', FREE_TOOLS_HUB_SEO.description);
      setMeta('link[rel="canonical"]', 'href', FREE_TOOLS_HUB_SEO.canonicalUrl);
      setMeta('meta[property="og:url"]', 'content', FREE_TOOLS_HUB_SEO.canonicalUrl);
      setMeta('meta[property="og:title"]', 'content', FREE_TOOLS_HUB_SEO.title);
      setMeta('meta[property="og:description"]', 'content', FREE_TOOLS_HUB_SEO.description);
    } else if (user) {
      document.title = 'CardWise | UAE Credit Card Dashboard';
    } else if (unauthView === 'demo') {
      document.title = 'Live Demo | CardWise — UAE Credit Card Statement Analyser';
      trackConversionEvent('demo_opened', { source: 'web', oncePerSession: true });
    } else if (unauthView === 'register') {
      document.title = 'Create Free Account | CardWise';
    } else if (unauthView === 'login' || unauthView === 'reset') {
      document.title = 'Sign In | CardWise';
    } else {
      document.title = 'CardWise | UAE Credit Card Statement Analyser & Expense Tracker';
      setMeta(
        'meta[name="description"]',
        'content',
        'Upload your UAE credit card statements from 11 supported banks and discover where you spend, what your bank charges you in interest and fees, active EMIs, and upcoming payment dates in AED.'
      );
      setMeta('link[rel="canonical"]', 'href', buildCanonicalUrl(unauthView === 'demo' ? '/demo' : '/'));
    }
  }, [user, unauthView, publicToolRoute]);

  if (!authChecked) {
    return (
      <div className="min-h-screen bg-[#0b0f19] text-slate-300 flex items-center justify-center">
        <div className="text-center space-y-2">
          <div className="w-8 h-8 border-2 border-blue-500 border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-xs text-slate-400">Verifying your CardWise session...</p>
        </div>
      </div>
    );
  }

  // Public Free Tools work independently of authentication (accessible signed out OR signed in)
  if (publicToolRoute === '/bank-statement-to-excel' && !initialResetToken) {
    return (
      <BankStatementConverter
        user={user}
        cards={cards}
        onNavigateHome={() => (user ? closePublicToolToDashboard() : navigateUnauthView('landing'))}
        onOpenTool={(p, opts) => openPublicTool(p, opts)}
        onAnalyseSession={(converterSid) =>
          openPublicTool('/bank-statement-analyser', { handoffConverterSessionId: converterSid })
        }
        onExploreDemo={() => navigateUnauthView('demo')}
        onSignIn={() => navigateUnauthView('login')}
        onGetStarted={() => navigateUnauthView('register')}
        onBackToDashboard={closePublicToolToDashboard}
        onImportedToAccount={loadInitialData}
      />
    );
  }

  if (publicToolRoute === '/bank-statement-analyser' && !initialResetToken) {
    return (
      <BankStatementAnalyser
        user={user}
        cards={cards}
        handoffConverterSessionId={handoffConverterSessionId}
        onClearHandoff={() => setHandoffConverterSessionId(null)}
        onNavigateHome={() => (user ? closePublicToolToDashboard() : navigateUnauthView('landing'))}
        onOpenTool={(p, opts) => openPublicTool(p, opts)}
        onExploreDemo={() => navigateUnauthView('demo')}
        onSignIn={() => navigateUnauthView('login')}
        onGetStarted={() => navigateUnauthView('register')}
        onBackToDashboard={closePublicToolToDashboard}
        onImportedToAccount={loadInitialData}
      />
    );
  }

  if (publicToolRoute === '/uae-salary-savings-calculator' && !initialResetToken) {
    return (
      <UaeSalarySavingsCalculator
        user={user}
        onNavigateHome={() => (user ? closePublicToolToDashboard() : navigateUnauthView('landing'))}
        onOpenTool={(p, opts) => openPublicTool(p, opts)}
        onExploreDemo={() => navigateUnauthView('demo')}
        onSignIn={() => navigateUnauthView('login')}
        onGetStarted={() => navigateUnauthView('register')}
        onBackToDashboard={closePublicToolToDashboard}
      />
    );
  }

  if (publicToolRoute === '/free-tools' && !initialResetToken) {
    return (
      <FreeToolsHub
        user={user}
        onNavigateHome={() => (user ? closePublicToolToDashboard() : navigateUnauthView('landing'))}
        onOpenTool={(p, opts) => openPublicTool(p, opts)}
        onExploreDemo={() => navigateUnauthView('demo')}
        onSignIn={() => navigateUnauthView('login')}
        onGetStarted={() => navigateUnauthView('register')}
        onBackToDashboard={closePublicToolToDashboard}
      />
    );
  }

  if (!user) {
    if (unauthView === 'demo' && !initialResetToken) {
      return (
        <DemoDashboard
          onBackToHome={() => navigateUnauthView('landing')}
          onStartFree={() => navigateUnauthView('register')}
          onSignIn={() => navigateUnauthView('login')}
          onOpenFreeTool={(path) => openPublicTool(path)}
        />
      );
    }
    if (unauthView === 'landing' && !initialResetToken) {
      return (
        <LandingPage
          onSignIn={() => navigateUnauthView('login')}
          onGetStarted={() => navigateUnauthView('register')}
          onExploreDemo={() => navigateUnauthView('demo')}
          onOpenFreeTool={(path) => openPublicTool(path)}
        />
      );
    }
    return (
      <AuthPage
        initialMode={unauthView === 'register' ? 'register' : unauthView === 'reset' ? 'reset' : 'login'}
        initialResetToken={initialResetToken}
        onBackToHome={() => {
          setInitialResetToken('');
          navigateUnauthView('landing');
        }}
        onAuthenticated={(authedUser) => {
          setInitialResetToken('');
          setUser(authedUser);
        }}
      />
    );
  }

  return (
    <div className="flex h-screen overflow-hidden bg-slate-950 text-slate-100 font-sans">
      {/* Left Sidebar (Desktop static + Mobile slide-over drawer) */}
      <Sidebar
        activeTab={activeTab}
        setActiveTab={(tab) => {
          setActiveTab(tab);
          setMobileSidebarOpen(false);
        }}
        pendingCount={pendingCount}
        user={user}
        onOpenAccount={() => {
          setMobileSidebarOpen(false);
          setIsAccountModalOpen(true);
        }}
        onOpenPricing={() => {
          setMobileSidebarOpen(false);
          setIsPricingModalOpen(true);
        }}
        onOpenLegal={(t) => {
          setMobileSidebarOpen(false);
          setLegalModalTab(t);
        }}
        onSignOut={handleSignOut}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
      />

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* Top Navbar */}
        <Navbar
          cards={cards}
          cardsLoaded={cardsLoaded}
          selectedCardId={selectedCardId}
          setSelectedCardId={setSelectedCardId}
          onOpenImport={() => setActiveTab('import')}
          onOpenAddCard={() => {
            setEditingCard(null);
            setIsAddCardOpen(true);
          }}
          onToggleMobileMenu={() => setMobileSidebarOpen((v) => !v)}
          activeTab={activeTab}
          reminders={upcomingReminders}
          reminderDays={reminderDays}
          onUpdateReminderDays={handleUpdateReminderDays}
          onMarkReminderPaid={handleMarkReminderPaid}
          notificationPermission={notificationPermission}
          onRequestNotificationPermission={handleRequestNotificationPermission}
          hideAmounts={hideAmounts}
          onToggleHideAmounts={handleToggleHideAmounts}
        />

        {/* Mobile Card Selector Bar (visible < md when multiple cards exist) */}
        {cards.length > 1 && (
          <div className="md:hidden px-3 py-2 bg-slate-900/90 border-b border-slate-800 flex items-center gap-2">
            <label htmlFor="mobile-card-select" className="text-[11px] font-semibold text-slate-400 shrink-0">
              Card:
            </label>
            <select
              id="mobile-card-select"
              value={selectedCardId || ''}
              onChange={(e) => setSelectedCardId(e.target.value ? Number(e.target.value) : null)}
              className="flex-1 min-w-0 min-h-[36px] bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1 text-xs font-semibold text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <option value="">All Cards ({cards.length})</option>
              {cards.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.bank} - {c.name} (*{c.last4})
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Page Content Body (extra bottom padding on mobile for Bottom Nav) */}
        <main className="flex-1 overflow-y-auto p-3.5 sm:p-6 md:p-8 pb-24 lg:pb-8 bg-[#0b0f19]">
          {activeTab === 'dashboard' && (
            <Dashboard
              user={user}
              cards={cards}
              categories={categories}
              selectedCardId={selectedCardId}
              setSelectedCardId={setSelectedCardId}
              dateRange={dateRange}
              onChangeDateRange={handleDateRangeChange}
              hideAmounts={hideAmounts}
              onToggleHideAmounts={handleToggleHideAmounts}
              onInspectTransactions={handleInspectTransactions}
              onOpenImport={() => setActiveTab('import')}
              onOpenFinanceCharges={(nav) => {
                setFinanceNav(nav || null);
                setActiveTab('finance');
              }}
              onOpenAddCard={() => {
                setEditingCard(null);
                setIsAddCardOpen(true);
              }}
              setActiveTab={setActiveTab}
              reminders={upcomingReminders}
              reminderDays={reminderDays}
              onMarkReminderPaid={handleMarkReminderPaid}
              notificationPermission={notificationPermission}
              onRequestNotificationPermission={handleRequestNotificationPermission}
            />
          )}

          {activeTab === 'cards' && (
            <Cards
              cards={cards}
              categories={categories}
              hideAmounts={hideAmounts}
              onOpenAddCard={() => {
                setEditingCard(null);
                setIsAddCardOpen(true);
              }}
              onEditCard={handleEditCard}
              onDeleteCard={handleDeleteCard}
              onSelectCard={(id) => {
                setSelectedCardId(id);
                setActiveTab('transactions');
              }}
              onOpenImportForCard={(cardId) => {
                setSelectedCardId(cardId);
                setActiveTab('import');
              }}
              onOpenCashback={() => setActiveTab('cashback')}
              onCardsUpdated={loadInitialData}
            />
          )}

          {activeTab === 'import' && (
            <ImportStatement
              cards={cards}
              categories={categories}
              initialCardId={selectedCardId}
              onImportSuccess={() => {
                loadInitialData();
              }}
              onCategoriesUpdated={loadInitialData}
              onNavigateDashboard={() => setActiveTab('dashboard')}
              onNavigateTransactions={(cardId) => {
                if (cardId) setSelectedCardId(cardId);
                setActiveTab('transactions');
              }}
              onOpenAccountSettings={() => setIsAccountModalOpen(true)}
              onOpenFreeConverter={() => openPublicTool('/bank-statement-to-excel')}
            />
          )}

          {activeTab === 'transactions' && (
            <Transactions
              cards={cards}
              categories={categories}
              selectedCardId={selectedCardId}
              setSelectedCardId={setSelectedCardId}
              initialFilter={txDrilldown}
              onClearInitialFilter={() => setTxDrilldown(null)}
              hideAmounts={hideAmounts}
              onOpenAccountDataManagement={() => setIsAccountModalOpen(true)}
              onDataChanged={loadInitialData}
            />
          )}

          {activeTab === 'finance' && (
            <FinanceCharges
              cards={cards}
              selectedCardId={selectedCardId}
              setSelectedCardId={setSelectedCardId}
              hideAmounts={hideAmounts}
              onEditCard={handleEditCard}
              onInspectTransactions={handleInspectTransactions}
              setActiveTab={setActiveTab}
              onCardsUpdated={loadInitialData}
              initialNav={financeNav}
              onNavConsumed={() => setFinanceNav(null)}
            />
          )}

          {activeTab === 'insights' && (
            <SavingsInsights
              selectedCardId={selectedCardId}
              onOpenImport={() => setActiveTab('import')}
              onOpenAnalytics={() => setActiveTab('analytics')}
              onOpenBudgets={() => setActiveTab('rules')}
            />
          )}

          {activeTab === 'cashback' && (
            <CashbackOptimiser
              user={user}
              onOpenPricing={() => setIsPricingModalOpen(true)}
              onOpenImport={() => setActiveTab('import')}
              onCardsUpdated={loadInitialData}
            />
          )}

          {activeTab === 'admin_rewards' && (
            user?.is_admin ? (
              <div className="max-w-6xl mx-auto space-y-6">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <h1 className="text-2xl font-bold text-white">UAE Reward Rules Administration</h1>
                    <p className="text-sm text-slate-400 mt-1">
                      Authorised administrator area. All updates are validated and enforced server-side.
                    </p>
                  </div>
                </div>
                <AdminRewardRulesPanel onRulesChanged={loadInitialData} />
              </div>
            ) : (
              <div className="max-w-xl mx-auto my-12 rounded-2xl bg-slate-900 border border-rose-500/30 p-6 text-center space-y-3">
                <h2 className="text-xl font-bold text-white">Administrator Access Required</h2>
                <p className="text-base text-slate-300">
                  Only authorised CardWise administrators can manage verified UAE card reward rules.
                </p>
              </div>
            )
          )}

          {activeTab === 'analytics' && (
            <Analytics
              user={user}
              cards={cards}
              categories={categories}
              selectedCardId={selectedCardId}
              setSelectedCardId={setSelectedCardId}
              dateRange={dateRange}
              onChangeDateRange={handleDateRangeChange}
              hideAmounts={hideAmounts}
              onInspectTransactions={handleInspectTransactions}
              setActiveTab={setActiveTab}
              onCategoriesUpdated={loadInitialData}
            />
          )}

          {activeTab === 'rules' && (
            <RulesSettings
              user={user}
              cards={cards}
              categories={categories}
              selectedCardId={selectedCardId}
              hideAmounts={hideAmounts}
              onCategoriesUpdated={loadInitialData}
              reminderDays={reminderDays}
              onUpdateReminderDays={handleUpdateReminderDays}
              onPreferencesUpdated={(updatedUser) => {
                if (updatedUser) setUser(updatedUser);
              }}
              onOpenAccountSettings={() => setIsAccountModalOpen(true)}
              onInspectTransactions={handleInspectTransactions}
              setActiveTab={setActiveTab}
            />
          )}
        </main>

        {/* Mobile Bottom Navigation Bar */}
        <MobileBottomNav
          activeTab={activeTab}
          setActiveTab={(tab) => {
            setActiveTab(tab);
            setMobileSidebarOpen(false);
          }}
          onOpenMore={() => setMobileSidebarOpen(true)}
          pendingCount={pendingCount}
        />
      </div>

      {/* Add / Edit Card Modal */}
      <AddCardModal
        isOpen={isAddCardOpen}
        onClose={() => {
          setIsAddCardOpen(false);
          setEditingCard(null);
        }}
        onSave={handleSaveCard}
        editCard={editingCard}
        existingCards={cards}
      />

      {/* Account & Privacy Modal (includes Protected Data Management & Bulk Deletion) */}
      <AccountSecurityModal
        isOpen={isAccountModalOpen}
        onClose={() => setIsAccountModalOpen(false)}
        user={user}
        cards={cards}
        onDataChanged={loadInitialData}
        onSignedOut={resetUserState}
      />

      {/* Plans & Billing Modal */}
      <PricingModal
        isOpen={isPricingModalOpen}
        onClose={() => setIsPricingModalOpen(false)}
      />

      {/* UAE PDPL Privacy, Security & Terms Modal */}
      <LegalModal
        isOpen={Boolean(legalModalTab)}
        initialTab={legalModalTab || 'privacy'}
        onClose={() => setLegalModalTab(null)}
      />
    </div>
  );
}
