// src/components/layout/layout.jsx
import React from 'react';
import { useAuth } from '../../contexts/authContext';
import { useUserPreferences } from '../../contexts/userPreferencesContext';
import { ThemeToggle } from '../ui/themeToggle';
import { Button } from '../ui/button';
import { LogOut, User, Settings, Home } from 'lucide-react';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  DropdownMenuSeparator,
} from '../ui/dropdown-menu';
import { Link, useLocation } from 'react-router-dom';
import { APP_NAME } from '../../utils/constant';

export const Layout = ({ children }) => {
  const { user, logout, logoutAll, isAuthenticated } = useAuth();
  const { sidebarCollapsed, setSidebarCollapsed } = useUserPreferences();
  const location = useLocation();
  
  const isAuthPage = location.pathname.startsWith('/auth') || location.pathname === '/reset';
  const isDashboard = location.pathname === '/dashboard';

  const handleLogout = async () => {
    try {
      await logout();
    } catch (error) {
      console.error('Logout error:', error);
    }
  };

  const handleLogoutAll = async () => {
    try {
      await logoutAll();
    } catch (error) {
      console.error('Logout all error:', error);
    }
  };

  return (
    <div className="min-h-screen bg-background">
      {/* ✅ Only show navbar for non-auth and non-dashboard pages */}
      {!isAuthPage && !isDashboard && (
        <header className="fixed top-0 left-0 right-0 z-50 border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/60">
          <div className="container mx-auto px-4 h-16 flex items-center justify-between">
            <div className="flex items-center space-x-4">
              <Link to="/" className="font-bold text-xl">
                Copilot
              </Link>
            </div>
            
            <div className="flex items-center space-x-4">
              {isAuthenticated && user ? (
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button variant="ghost" size="sm">
                      <User className="h-4 w-4 mr-2" />
                      {user.username}
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="w-56">
                    <DropdownMenuItem asChild>
                      <Link to="/dashboard" className="flex items-center">
                        <Home className="h-4 w-4 mr-2" />
                        Dashboard
                      </Link>
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem onClick={handleLogout}>
                      <LogOut className="h-4 w-4 mr-2" />
                      Logout
                    </DropdownMenuItem>
                    <DropdownMenuItem onClick={handleLogoutAll}>
                      <LogOut className="h-4 w-4 mr-2" />
                      Logout All Devices
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              ) : (
                <div className="flex space-x-2">
                  <Button variant="ghost" size="sm" asChild>
                    <Link to="/auth/login">Sign In</Link>
                  </Button>
                  <Button size="sm" asChild>
                    <Link to="/auth/register">Sign Up</Link>
                  </Button>
                </div>
              )}
              <ThemeToggle />
            </div>
          </div>
        </header>
      )}
      
      {/* ✅ Dashboard gets full screen treatment with no navbar */}
      {isDashboard && isAuthenticated ? (
        <div className="h-screen">
          {children}
        </div>
      ) : (
        <div className={`flex ${!isAuthPage && !isDashboard ? 'pt-16' : ''}`}>
          {/* Regular sidebar for non-dashboard, non-auth pages */}
          {isAuthenticated && !isAuthPage && !isDashboard && (
            <aside
              className={`fixed top-16 left-0 h-[calc(100vh-4rem)] bg-muted/30 border-r transition-all duration-300 z-40 ${
                sidebarCollapsed ? 'w-16' : 'w-64'
              }`}
            >
              <nav className="p-4 space-y-2">
                <Button asChild variant="ghost" className="w-full justify-start">
                  <Link to="/dashboard">
                    <Home className="h-4 w-4" />
                    {!sidebarCollapsed && <span className="ml-2">Dashboard</span>}
                  </Link>
                </Button>
              </nav>
            </aside>
          )}
          
          <main 
            className={`flex-1 ${
              isAuthPage 
                ? '' 
                : isAuthenticated && !isDashboard
                  ? `${sidebarCollapsed ? 'ml-16' : 'ml-64'} p-8 transition-all duration-300` 
                  : !isDashboard ? 'p-8' : ''
            }`}
          >
            {children}
          </main>
        </div>
      )}
    </div>
  );
};
