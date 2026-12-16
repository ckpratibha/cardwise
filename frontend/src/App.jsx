import React, { useState, useEffect, useCallback } from 'react';
import { api, setUnauthorizedListener } from './services/api';
import Sidebar from './components/Sidebar';
import Navbar from './components/Navbar';
import AddCardModal from './components/AddCardModal';
import AccountSecurityModal from './components/AccountSecurityModal';
import PricingModal from './components/PricingModal';
import LegalModal from './components/LegalModal';

import AuthPage from './pages/AuthPage';
import LandingPage from './pages/LandingPage';
import DemoDashboard from './pages/DemoDashboard';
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
  const [categories, setCategories] = useState([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [selectedCardId, setSelectedCardId] = useState(null);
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
  const upcomingReminders = getUpcomingPaymentReminders(cards, reminderDays, paidCycles);

  const handleUpdateReminderDays = async (days) => {
    const clamped = Math.max(1, Math.min(30, parseInt(days, 10) || DEFAULT_REMINDER_DAYS));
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
    setUnauthView(nextView);
    if (typeof window !== 'undefined') {
      if (window.history?.replaceState) {
        const targetPath = nextView === 'demo' ? '/demo' : '/';
        if (window.location.pathname !== targetPath || window.location.search.includes('demo=')) {
          window.history.replaceState({}, '', targetPath);
        }
      }
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  }, []);

  useEffect(() => {
    if (typeof document === 'undefined') return;
    if (user) {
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
    }
  }, [user, unauthView]);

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

  if (!user) {
    if (unauthView === 'demo' && !initialResetToken) {
      return (
        <DemoDashboard
          onBackToHome={() => navigateUnauthView('landing')}
          onStartFree={() => navigateUnauthView('register')}
          onSignIn={() => navigateUnauthView('login')}
        />
      );
    }
    if (unauthView === 'landing' && !initialResetToken) {
      return (
        <LandingPage
          onSignIn={() => navigateUnauthView('login')}
          onGetStarted={() => navigateUnauthView('register')}
          onExploreDemo={() => navigateUnauthView('demo')}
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
        />

        {/* Page Content Body */}
        <main className="flex-1 overflow-y-auto p-4 sm:p-6 md:p-8 bg-[#0b0f19]">
          {activeTab === 'dashboard' && (
            <Dashboard
              cards={cards}
              categories={categories}
              selectedCardId={selectedCardId}
              setSelectedCardId={setSelectedCardId}
              onOpenImport={() => setActiveTab('import')}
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
            />
          )}

          {activeTab === 'transactions' && (
            <Transactions
              cards={cards}
              categories={categories}
              selectedCardId={selectedCardId}
              setSelectedCardId={setSelectedCardId}
              onDataChanged={loadInitialData}
            />
          )}

          {activeTab === 'finance' && (
            <FinanceCharges
              cards={cards}
              selectedCardId={selectedCardId}
              setSelectedCardId={setSelectedCardId}
              onEditCard={handleEditCard}
            />
          )}

          {activeTab === 'insights' && (
            <SavingsInsights
              selectedCardId={selectedCardId}
              onOpenImport={() => setActiveTab('import')}
            />
          )}

          {activeTab === 'cashback' && (
            <CashbackOptimiser
              user={user}
              onOpenPricing={() => setIsPricingModalOpen(true)}
              onCardsUpdated={loadInitialData}
            />
          )}

          {activeTab === 'analytics' && (
            <Analytics
              cards={cards}
              selectedCardId={selectedCardId}
              setSelectedCardId={setSelectedCardId}
            />
          )}

          {activeTab === 'rules' && (
            <RulesSettings
              categories={categories}
              onCategoriesUpdated={loadInitialData}
              reminderDays={reminderDays}
              onUpdateReminderDays={handleUpdateReminderDays}
            />
          )}
        </main>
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
      />

      {/* Account & Privacy Modal */}
      <AccountSecurityModal
        isOpen={isAccountModalOpen}
        onClose={() => setIsAccountModalOpen(false)}
        user={user}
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
