import React, { useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, useParams, useNavigate } from 'react-router-dom';
import { ThemeProvider } from './contexts/themeContext';
import { UserPreferencesProvider } from './contexts/userPreferencesContext';
import { AuthProvider } from './contexts/authContext';
import { ChatProvider } from './contexts/chatContext';
import { ProtectedRoute } from './components/auth/protectedRoute';
import { Layout } from './components/layout/layout';
import { Toaster } from './components/ui/toaster';
import { useAuth } from './contexts/authContext';

// Pages
import Home from './pages/home';
import Login from './pages/auth/login';
import Register from './pages/auth/register';
import ForgotPassword from './pages/auth/forgotPassword';
import ResetPassword from './pages/auth/resetPassword';
import Dashboard from './pages/chat/dashboard';
import Profile from './pages/chat/profile';
import Sessions from './pages/chat/sessions';
import NotFound from './pages/notFound';

const DashboardWithChatProvider = () => {
  const { sessionId, chatId } = useParams();
  const { user, loading: authLoading } = useAuth();
  const navigate = useNavigate();

  useEffect(() => {
    if (authLoading) return;
    if (!user) {
      navigate('/auth/login');
    } else if (!sessionId) {
      navigate(`/${user.session_id}/chat`);
    } else if (user.session_id !== sessionId) {
      navigate(`/${user.session_id}/chat${chatId ? `/${chatId}` : ''}`);
    }
  }, [user, sessionId, chatId, navigate, authLoading]);

  if (authLoading) return null;

  return (
    <ChatProvider sessionId={user?.session_id || null}>
      <Dashboard initialChatId={chatId} />
    </ChatProvider>
  );
};

// Create a separate component for routes that need router context
const AppRoutes = () => {
  return (
    <Layout>
      <Routes>
        {/* Public Routes */}
        <Route path="/" element={<Home />} />
        <Route path="/auth/login" element={<Login />} />
        <Route path="/auth/register" element={<Register />} />
        <Route path="/auth/forgotPassword" element={<ForgotPassword />} />
        <Route path="/auth/reset" element={<ResetPassword />} />

        {/* Protected Routes */}
        <Route
          path="/:sessionId/chat"
          element={
            <ProtectedRoute>
              <DashboardWithChatProvider />
            </ProtectedRoute>
          }
        />
        <Route
          path="/:sessionId/chat/:chatId"
          element={
            <ProtectedRoute>
              <DashboardWithChatProvider />
            </ProtectedRoute>
          }
        />
        <Route
          path="/profile"
          element={
            <ProtectedRoute>
              <Profile />
            </ProtectedRoute>
          }
        />
        <Route
          path="/sessions"
          element={
            <ProtectedRoute>
              <Sessions />
            </ProtectedRoute>
          }
        />

        {/* 404 Route */}
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Layout>
  );
};

function App() {
  return (
    <ThemeProvider>
      <UserPreferencesProvider>
        <Router>
          <AuthProvider>
            <AppRoutes />
            <Toaster />
          </AuthProvider>
        </Router>
      </UserPreferencesProvider>
    </ThemeProvider>
  );
}

export default App;