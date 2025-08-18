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
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '../../components/ui/dialog';
import { Input } from '../../components/ui/input';
import { ChatProvider, useChat } from '../../contexts/chatContext';
import ChatSidebar from '../../components/chat/chatSidebar';
import ChatMessages from '../../components/chat/chatMessages';
import ChatSettings from '../../components/chat/chatSettings';
import ChatWelcome from '../../components/chat/chatWelcome';
import ChatInput from '../../components/chat/chatInput';
import { chatService } from '../../services/chatService';

// Error Boundary Component
class ErrorBoundary extends React.Component {
  state = { hasError: false, error: null };

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="p-4">
          <h2 className="text-lg font-semibold">Something went wrong.</h2>
          <p className="text-sm text-muted-foreground">{this.state.error?.message || 'Unknown error'}</p>
          <Button onClick={() => window.location.reload()} className="mt-2">
            Reload
          </Button>
        </div>
      );
    }
    return this.props.children;
  }
}

const DashboardContent = ({ initialChatId, sessionId }) => {
  const { user, logout } = useAuth();
  const { sidebarCollapsed, setSidebarCollapsed } = useUserPreferences();
  const navigate = useNavigate();
  const { 
    currentChatId, 
    setMessages, 
    messages, 
    chatHistory, 
    loading, 
    error, 
    startNewChat, 
    getChatMessages, 
    fetchChatHistory,
    getAvailableModels,
    availableModels 
  } = useChat();

  // Local state
  const [activeView, setActiveView] = useState('chat');
  const [inputMessage, setInputMessage] = useState('');
  const [selectedModel, setSelectedModel] = useState('mistral');
  const [apiKeys, setApiKeys] = useState({ openai: '', google: '', anthropic: '' });
  const [isCreatingChat, setIsCreatingChat] = useState(false);
  const [isDialogOpen, setIsDialogOpen] = useState(false);
  const [newChatTitle, setNewChatTitle] = useState('');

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

  // Fetch chat history and messages when chatId is available
  useEffect(() => {
    if (user && sessionId === user.session_id) {
      console.log('dashboard.jsx: Fetching chat history for session:', sessionId);
      fetchChatHistory().catch((error) => console.error('dashboard.jsx: Fetch chat history error:', error));
      if (currentChatId) {
        console.log('dashboard.jsx: Fetching messages for chat:', currentChatId);
        getChatMessages(currentChatId).catch((error) => console.error('dashboard.jsx: Fetch messages error:', error));
      }
    }
  }, [user, sessionId, currentChatId, fetchChatHistory, getChatMessages]);

  // Validate session ownership before any chat operations
  const validateSession = () => {
    if (!user || !sessionId || user.session_id !== sessionId) {
      console.error('dashboard.jsx: Session validation failed', {
        user: user ? { username: user.username, session_id: user.session_id } : null,
        sessionId,
        match: user?.session_id === sessionId
      });
      throw new Error('Session validation failed. Please log in again.');
    }
    return true;
  };

  // Handle logout
  const handleLogout = async () => {
    try {
      console.log('dashboard.jsx: Initiating logout');
      await logout();
      navigate('/auth/login', { replace: true });
    } catch (error) {
      console.error('dashboard.jsx: Logout failed:', error.message);
      alert('Failed to log out. Please try again.');
    }
  };

  // Handle new chat creation
  const handleNewChat = async () => {
    if (isCreatingChat) return;
    
    try {
      validateSession();
      setIsCreatingChat(true);
      
      const title = newChatTitle.trim() || 'New Conversation';
      console.log('dashboard.jsx: Starting new chat with title:', title);
      
      const chatResponse = await startNewChat({ title, model_name: selectedModel });
      const newChatId = chatResponse.chat_id;
      
      console.log('dashboard.jsx: New chat created:', newChatId);
      navigate(`/${sessionId}/chat/${newChatId}`);
      setIsDialogOpen(false);
      setNewChatTitle('');
    } catch (error) {
      console.error('dashboard.jsx: Failed to start new chat:', {
        message: error.message,
        response: error.response
      });
      alert(`Failed to start new chat: ${error.message}`);
    } finally {
      setIsCreatingChat(false);
    }
  };

  // Handle new chat and send message with streaming
  const handleNewChatAndSendMessage = async (prompt) => {
    if (isCreatingChat || loading) return;
    
    try {
      validateSession();
      setIsCreatingChat(true);
      
      const words = prompt.trim().split(/\s+/);
      const title = words.slice(0, 10).join(' ') || 'New Conversation';
      
      console.log('dashboard.jsx: Starting new chat and sending message', { title, prompt });
      
      const chatResponse = await startNewChat({ title, model_name: selectedModel });
      const newChatId = chatResponse.chat_id;
      
      console.log('dashboard.jsx: New chat created:', newChatId);
      navigate(`/${sessionId}/chat/${newChatId}`);
      
      await handleSendMessage(newChatId, {
        message_text: prompt,
        message_role: 'user',
      });
    } catch (error) {
      console.error('dashboard.jsx: Failed to start chat and send message:', {
        message: error.message,
        response: error.response
      });
      alert(`Failed to start chat and send message: ${error.message}`);
      setIsCreatingChat(false);
    }
  };

  const handleSelectChat = async (chatId) => {
    try {
      validateSession();
      console.log('dashboard.jsx: Selecting chat:', chatId);
      await getChatMessages(chatId);
      setActiveView('chat');
      setInputMessage('');
      navigate(`/${sessionId}/chat/${chatId}`);
    } catch (error) {
      console.error('dashboard.jsx: Failed to fetch messages:', {
        message: error.message,
        response: error.response
      });
      alert('Failed to load chat messages. Please try again.');
    }
  };

  // Handle sending message with streaming
  const handleSendMessage = async (chatId, messageData) => {
    if (!messageData.message_text.trim() || loading || !chatId) return;

    try {
      validateSession();
    } catch (error) {
      alert(error.message);
      navigate('/auth/login', { replace: true });
      return;
    }

    setIsCreatingChat(true);
    const userMessage = { 
      role: 'user', 
      content: messageData.message_text,
      id: `user-${Date.now()}`
    };

    // Add user message immediately
    setMessages(prev => [...prev, userMessage]);
    setInputMessage('');

    // Create assistant message placeholder
    const assistantMessageId = `assistant-${Date.now()}`;
    const assistantMessage = { 
      id: assistantMessageId, 
      role: 'assistant', 
      content: '', 
      isStreaming: true 
    };
    setMessages(prev => [...prev, assistantMessage]);

    try {
      await chatService.sendMessageStream(
        sessionId,
        chatId,
        {
          message_text: messageData.message_text,
          model_name: selectedModel,
        },
        // onChunk callback
        (chunk) => {
          if (chunk.message_text) {
            setMessages(prev => 
              prev.map(msg => 
                msg.id === assistantMessageId 
                  ? { ...msg, content: msg.content + chunk.message_text }
                  : msg
              )
            );
          }
        },
        // onComplete callback
        async () => {
          setMessages(prev => 
            prev.map(msg => 
              msg.id === assistantMessageId 
                ? { ...msg, isStreaming: false }
                : msg
            )
          );
          // Refresh messages from server to get proper IDs
          setTimeout(() => {
            getChatMessages(chatId).catch(console.error);
          }, 500);
          setIsCreatingChat(false);
        },
        // onError callback
        (error) => {
          console.error('dashboard.jsx: Streaming error:', error);
          let errorMessage = 'Sorry, there was an error processing your message.';
          
          // Handle specific error cases
          if (error.message?.includes('403') || error.message?.includes('Forbidden')) {
            errorMessage = 'Access denied. Please check your session and try logging in again.';
          } else if (error.message?.includes('network') || error.message?.includes('fetch')) {
            errorMessage = 'Network error. Please check your connection and try again.';
          }
          
          setMessages(prev => 
            prev.map(msg => 
              msg.id === assistantMessageId 
                ? { 
                    ...msg, 
                    content: errorMessage, 
                    isStreaming: false,
                    isError: true 
                  }
                : msg
            )
          );
          setIsCreatingChat(false);
        }
      );
    } catch (error) {
      console.error('dashboard.jsx: Failed to send message:', {
        message: error.message,
        response: error.response
      });
      
      let errorMessage = 'Sorry, there was an error processing your message.';
      if (error.message?.includes('403') || error.message?.includes('Forbidden')) {
        errorMessage = 'Access denied. Please refresh the page and try again.';
      }
      
      setMessages(prev => 
        prev.map(msg => 
          msg.id === assistantMessageId 
            ? { 
                ...msg, 
                content: errorMessage, 
                isStreaming: false,
                isError: true 
              }
            : msg
        )
      );
      setIsCreatingChat(false);
    }
  };

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      console.log('dashboard.jsx: Handling key press for message:', inputMessage);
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
    console.log('dashboard.jsx: Opening settings');
    setActiveView('settings');
  };

  const handleBackToChat = () => {
    console.log('dashboard.jsx: Returning to chat view');
    setActiveView('chat');
    const updatedKeys = {
      openai: localStorage.getItem('apiKey_openai') || '',
      google: localStorage.getItem('apiKey_google') || '',
      anthropic: localStorage.getItem('apiKey_anthropic') || ''
    };
    setApiKeys(updatedKeys);
  };

  const handleModelChange = (modelId) => {
    console.log('dashboard.jsx: Model changed to:', modelId);
    setSelectedModel(modelId);
  };

  // Handle model refresh
  const handleRefreshModels = async () => {
    try {
      validateSession();
      console.log('dashboard.jsx: Refreshing available models');
      await getAvailableModels(sessionId);
    } catch (error) {
      console.error('dashboard.jsx: Failed to refresh models:', error);
    }
  };

  const getModelProvider = (modelId) => {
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
          onNewChat={() => setIsDialogOpen(true)}
          onSelectChat={handleSelectChat}
          onOpenSettings={handleOpenSettings}
          selectedChatId={currentChatId}
          activeView={activeView}
          chatHistory={chatHistory}
        />

        {/* Main Chat Area */}
        <main className="flex-1 relative overflow-hidden">
          {activeView === 'settings' ? (
            <ChatSettings
              onBack={handleBackToChat}
              apiKeys={apiKeys}
              setApiKeys={setApiKeys}
            />
          ) : !currentChatId ? (
            <ChatWelcome onNewChat={() => setIsDialogOpen(true)} />
          ) : (
            <div className="h-full flex flex-col relative">
              {/* Error Alert */}
              {error && (
                <Alert variant="destructive" className="m-4 mb-0 flex-shrink-0 z-10">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}

              {/* Chat Messages */}
              <div className="flex-1 overflow-hidden relative">
                <ChatMessages
                  messages={messages}
                  isLoading={loading}
                  user={user}
                  className="h-full"
                />
              </div>

              {/* Chat Input */}
              <div className="absolute bottom-0 left-0 right-0 z-30">
                <ChatInput
                  message={inputMessage}
                  setMessage={setInputMessage}
                  onSend={() => {
                    console.log('dashboard.jsx: Sending message from ChatInput');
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
                  availableModels={availableModels || []}
                  onRefreshModels={handleRefreshModels}
                />
              </div>
            </div>
          )}
        </main>
      </div>

      {/* New Chat Dialog */}
      <Dialog open={isDialogOpen} onOpenChange={setIsDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Start New Conversation</DialogTitle>
            <DialogDescription>
              Enter a title for your new conversation or leave it blank to use the default title.
            </DialogDescription>
          </DialogHeader>
          <div className="py-4">
            <Input
              value={newChatTitle}
              onChange={(e) => setNewChatTitle(e.target.value)}
              placeholder="Enter conversation title..."
              className="w-full"
            />
          </div>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setIsDialogOpen(false)}
            >
              Cancel
            </Button>
            <Button
              onClick={handleNewChat}
              disabled={isCreatingChat}
            >
              {isCreatingChat ? 'Creating...' : 'Create'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};

const Dashboard = ({ initialChatId }) => {
  const { sessionId } = useParams();
  return (
    <ErrorBoundary>
      <ChatProvider sessionId={sessionId}>
        <DashboardContent initialChatId={initialChatId} sessionId={sessionId} />
      </ChatProvider>
    </ErrorBoundary>
  );
};

export default Dashboard;