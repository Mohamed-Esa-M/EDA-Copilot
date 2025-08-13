// src/contexts/userPreferencesContext.jsx
import React, { createContext, useContext, useState } from 'react';
import { saveUserPreferences, getUserPreferences, saveSidebarState, getSidebarState } from '../utils/storageUtils';

const UserPreferencesContext = createContext({
  preferences: {},
  updatePreferences: () => {},
  sidebarCollapsed: false,
  setSidebarCollapsed: () => {},
});

export function UserPreferencesProvider({ children }) {
  const [preferences, setPreferences] = useState(() => getUserPreferences());
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => getSidebarState());

  const updatePreferences = (newPreferences) => {
    const updatedPrefs = { ...preferences, ...newPreferences };
    setPreferences(updatedPrefs);
    saveUserPreferences(updatedPrefs);
  };

  const handleSetSidebarCollapsed = (collapsed) => {
    setSidebarCollapsed(collapsed);
    saveSidebarState(collapsed);
  };

  const value = {
    preferences,
    updatePreferences,
    sidebarCollapsed,
    setSidebarCollapsed: handleSetSidebarCollapsed,
  };

  return (
    <UserPreferencesContext.Provider value={value}>
      {children}
    </UserPreferencesContext.Provider>
  );
}

export const useUserPreferences = () => {
  const context = useContext(UserPreferencesContext);
  if (context === undefined)
    throw new Error('useUserPreferences must be used within a UserPreferencesProvider');
  return context;
};
