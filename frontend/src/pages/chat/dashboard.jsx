import React, { useState, useEffect } from 'react';
import { useAuth } from '../../contexts/authContext';
import { useUserPreferences } from '../../contexts/userPreferencesContext';
import { useParams, useNavigate } from 'react-router-dom';
import { Alert, AlertDescription } from '../../components/ui/alert';
import { ThemeToggle } from '../../components/ui/themeToggle';
import { Button } from '../../components/ui/button';
import { LogOut, User, Menu } from 'lucide-react';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  DropdownMenuSeparator,
} from '../../components/ui/dropdown-menu';
import { useChat } from '../../contexts/chatContext';
import { chatService } from '../../services/chatService';
import ChatSidebar from '../../components/chat/chatSidebar';
import ChatMessages from '../../components/chat/chatMessages';
import ChatInput from '../../components/chat/chatInput';
import ChatSettings from '../../components/chat/chatSettings';

const Dashboard = ({ initialChatId }) => {
  const { user, logout } = useAuth();
  const { sidebarCollapsed, setSidebarCollapsed } = useUserPreferences();
  const { sessionId } = useParams();
  const navigate = useNavigate();
  const { currentChatId, messages, loading, error, startNewChat, sendMessage, getChatMessages, fetchChatHistory } = useChat();
  
  // Local state
  const [activeView, setActiveView] = useState('chat');
  const [inputMessage, setInputMessage] = useState('');
  const [selectedModel, setSelectedModel] = useState('mistral'); // Default to local model
  const [apiKeys, setApiKeys] = useState({ openai: '', google: '', anthropic: '' });
  const [isCreatingChat, setIsCreatingChat] = useState(false);
  const [availableModels, setAvailableModels] = useState([]);

  // Load API keys from localStorage
  useEffect(() => {
    const loadApiKeys = () => {
      const savedKeys = {
        openai: localStorage.getItem('apiKey_openai') || '',
        google: localStorage.getItem('apiKey_google') || '',
        anthropic: localStorage.getItem('apiKey_anthropic') || ''
      };
      setApiKeys(savedKeys);
    };
    loadApiKeys();
  }, []);

  // Fetch available models on mount
  useEffect(() => {
    const fetchModels = async () => {
      if (!user || !sessionId) return;
      
      try {
        console.log('Fetching models for session:', sessionId);
        const response = await chatService.getAvailableModels(sessionId);
        const models = response.data || [];
        console.log('Dashboard received models:', models);
        setAvailableModels(models);
        
        // Set default model to first available local model if current model doesn't exist
        if (models.length > 0) {
          const currentModelExists = models.some(m => m.id === selectedModel);
          if (!currentModelExists) {
            const localModel = models.find(m => m.provider === 'ollama');
            if (localModel) {
              console.log('Setting default model to:', localModel.id);
              setSelectedModel(localModel.id);
            }
          }
        }
      } catch (error) {
        console.error('Failed to fetch models in Dashboard:', error);
      }
    };

    fetchModels();
  }, [user, sessionId]);

  // Fetch chat history and messages when chatId is available
  useEffect(() => {
    if (user && sessionId === user.session_id) {
      fetchChatHistory().catch((error) => console.error('Fetch chat history error:', error));
      if (currentChatId) {
        getChatMessages(currentChatId).catch((error) => console.error('Fetch messages error:', error));
      }
    }
  }, [user, sessionId, currentChatId, fetchChatHistory, getChatMessages]);

  // Handle model refresh
  const handleRefreshModels = async () => {
    if (!user || !sessionId) return;
    try {
      const response = await chatService.getAvailableModels(sessionId);
      const models = response.data || [];
      console.log('Dashboard refreshed models:', models);
      setAvailableModels(models);
      if (models.length > 0) {
        const currentModelExists = models.some(m => m.id === selectedModel);
        if (!currentModelExists) {
          const localModel = models.find(m => m.provider === 'ollama');
          if (localModel) {
            console.log('Setting default model to:', localModel.id);
            setSelectedModel(localModel.id);
          }
        }
      }
    } catch (error) {
      console.error('Failed to refresh models in Dashboard:', error);
    }
  };

  // Handle logout
  const handleLogout = async () => {
    try {
      await logout();
      navigate('/auth/login', { replace: true });
    } catch (error) {
      console.error('Logout failed:', error.message);
      alert('Failed to log out. Please try again.');
    }
  };

  const handleNewChatAndSendMessage = async (prompt) => {
    if (isCreatingChat || loading) return;
    setIsCreatingChat(true);
    try {
      // Create chat with title as first 10 words of prompt
      const words = prompt.trim().split(/\s+/);
      const title = words.slice(0, 10).join(' ') || 'New Conversation';
      const chatResponse = await startNewChat({ title });
      const newChatId = chatResponse.chat_id;

      // Send the initial message
      await sendMessage(newChatId, {
        message_text: prompt,
        message_role: 'user',
      });

      // Navigate to the new chat and fetch messages
      navigate(`/${sessionId}/chat/${newChatId}`);
      await getChatMessages(newChatId);
      setInputMessage('');
    } catch (error) {
      console.error('Failed to start chat and send message:', error.message);
      alert('Failed to start chat and send message. Please try again.');
    } finally {
      setIsCreatingChat(false);
    }
  };

  const handleSelectChat = async (chatId) => {
    try {
      await getChatMessages(chatId);
      setActiveView('chat');
      setInputMessage('');
      navigate(`/${sessionId}/chat/${chatId}`);
    } catch (error) {
      console.error('Failed to fetch messages:', error.message);
      alert('Failed to load chat messages. Please try again.');
    }
  };

  const handleSendMessage = async (chatId, messageData) => {
    if (!messageData.message_text.trim() || loading || !chatId) return;
    try {
      await sendMessage(chatId, messageData);
      await getChatMessages(chatId); // Refresh messages after sending
      setInputMessage('');
    } catch (error) {
      console.error('Failed to send message:', error.message);
      alert('Failed to send message. Please try again.');
    }
  };

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!currentChatId) {
        handleNewChatAndSendMessage(inputMessage);
      } else {
        handleSendMessage(currentChatId, {
          message_text: inputMessage,
          message_role: 'user',
        });
      }
    }
  };

  const handleOpenSettings = () => {
    setActiveView('settings');
  };

  const handleBackToChat = () => {
    setActiveView('chat');
    // Reload API keys in case they were updated
    const updatedKeys = {
      openai: localStorage.getItem('apiKey_openai') || '',
      google: localStorage.getItem('apiKey_google') || '',
      anthropic: localStorage.getItem('apiKey_anthropic') || ''
    };
    setApiKeys(updatedKeys);
  };

  const handleModelChange = (modelId) => {
    console.log('Dashboard: Model changed to:', modelId);
    setSelectedModel(modelId);
  };

  const getModelProvider = (modelId) => {
    // Check if it's a local Ollama model first
    const localModel = availableModels.find(m => m.id === modelId && m.provider === 'ollama');
    if (localModel) {
      return null; // No API key required for local models
    }

    // Check external providers
    const modelMap = {
      'gpt-4o': 'openai',
      'gpt-4-turbo': 'openai',
      'gpt-4': 'openai',
      'gpt-3.5-turbo': 'openai',
      'gemini-pro': 'google',
      'gemini-flash': 'google',
      'gemini-ultra': 'google',
      'claude-3-opus': 'anthropic',
      'claude-3-sonnet': 'anthropic',
      'claude-3-haiku': 'anthropic',
      'claude-2': 'anthropic',
    };
    return modelMap[modelId] || null;
  };

  const hasRequiredApiKey = () => {
    const provider = getModelProvider(selectedModel);
    return !provider || apiKeys[provider];
  };

  return (
    <div className="h-screen flex flex-col overflow-hidden">
      {/* Header */}
      <header className="flex-shrink-0 h-16 border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/60 z-20">
        <div className="h-full flex items-center justify-between px-4">
          <div className="flex items-center">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
              className="h-10 w-10 rounded-lg"
              title="Toggle sidebar"
            >
              <Menu className="h-5 w-5" />
            </Button>
          </div>
          <div className="flex items-center gap-3">
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-10 px-3 rounded-lg flex items-center gap-2"
                  title="Profile & Settings"
                >
                  <User className="h-4 w-4" />
                  <span className="hidden sm:inline-block">{user?.username || 'User'}</span>
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuItem onClick={handleOpenSettings}>
                  <User className="h-4 w-4 mr-2" />
                  Profile
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={handleLogout}>
                  <LogOut className="h-4 w-4 mr-2" />
                  Logout
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <ThemeToggle />
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <div className="flex-1 flex overflow-hidden">
        {/* Sidebar */}
        <ChatSidebar
          collapsed={sidebarCollapsed}
          onNewChat={handleNewChatAndSendMessage}
          onSelectChat={handleSelectChat}
          onOpenSettings={handleOpenSettings}
          selectedChatId={currentChatId}
          activeView={activeView}
        />

        {/* Main Chat Area - Full height container */}
        <main className="flex-1 relative overflow-hidden">
          {activeView === 'settings' ? (
            <ChatSettings
              onBack={handleBackToChat}
              apiKeys={apiKeys}
              setApiKeys={setApiKeys}
            />
          ) : (
            <div className="h-full flex flex-col relative">
              {/* Error Alert - Fixed position */}
              {error && (
                <Alert variant="destructive" className="m-4 mb-0 flex-shrink-0 z-10">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}

              {/* Chat Messages - Takes remaining space */}
              <div className="flex-1 overflow-hidden relative">
                {currentChatId ? (
                  <ChatMessages
                    messages={messages}
                    isLoading={loading}
                    user={user}
                    className="h-full"
                  />
                ) : (
                  <div className="h-full flex items-center justify-center">
                    <div className="text-center space-y-4 max-w-md">
                      <h2 className="text-2xl font-semibold text-muted-foreground">
                        Copilot
                      </h2>
                      <p className="text-muted-foreground">
                        Start a new conversation by typing a message below or select an existing chat from the sidebar.
                      </p>
                     
                    </div>
                  </div>
                )}

                {/* Chat Input Overlay - Absolute positioned at bottom */}
                <div className="absolute bottom-0 left-0 right-0 z-30">
                  <ChatInput
                    message={inputMessage}
                    setMessage={setInputMessage}
                    onSend={() => {
                      if (!currentChatId) {
                        handleNewChatAndSendMessage(inputMessage);
                      } else {
                        handleSendMessage(currentChatId, {
                          message_text: inputMessage,
                          message_role: 'user',
                        });
                      }
                    }}
                    onKeyPress={handleKeyPress}
                    isLoading={isCreatingChat || loading}
                    selectedModel={selectedModel}
                    onModelChange={handleModelChange}
                    onOpenSettings={handleOpenSettings}
                    hasApiKey={hasRequiredApiKey()}
                    availableModels={availableModels}
                    onRefreshModels={handleRefreshModels}
                  />
                </div>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
};

export default Dashboard;