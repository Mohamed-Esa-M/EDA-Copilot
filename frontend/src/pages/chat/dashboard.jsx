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
import { toast } from 'react-toastify';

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

const DashboardContent = ({ sessionId, chatId }) => {
  const { user, logout } = useAuth();
  const { sidebarCollapsed, setSidebarCollapsed } = useUserPreferences();
  const navigate = useNavigate();
  const { 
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

  const [activeView, setActiveView] = useState('chat');
  const [inputMessage, setInputMessage] = useState('');
  const [selectedModel, setSelectedModel] = useState('mistral');
  const [apiKeys, setApiKeys] = useState({ openai: '', google: '', anthropic: '' });
  const [isCreatingChat, setIsCreatingChat] = useState(false);
  const [isDialogOpen, setIsDialogOpen] = useState(false);
  const [newChatTitle, setNewChatTitle] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingMessage, setStreamingMessage] = useState('');
  const [currentAbortController, setCurrentAbortController] = useState(null);

  useEffect(() => {
    if (user && sessionId) {
      console.log('dashboard.jsx: Fetching chat history for session:', sessionId);
      fetchChatHistory().catch((error) => console.error('dashboard.jsx: Fetch chat history error:', error));
    }
  }, [user, sessionId, fetchChatHistory]);

  useEffect(() => {
    if (user && sessionId && chatId && chatHistory.length > 0) {
      const chat = chatHistory.find(c => c.chat_id === chatId);
      if (chat) {
        const targetSessionId = chat.session_id || sessionId;
        console.log('dashboard.jsx: Fetching messages for chat:', chatId, 'with session:', targetSessionId);
        getChatMessages(chatId, targetSessionId).catch((error) => console.error('dashboard.jsx: Fetch messages error:', error));
      } else {
        console.warn('dashboard.jsx: Chat not found in history:', chatId, 'Available chats:', chatHistory.map(c => c.chat_id));
      }
    }
  }, [user, sessionId, chatId, chatHistory, getChatMessages]);

  useEffect(() => {
    const loadApiKeys = () => {
      const savedKeys = {
        openai: localStorage.getItem('apiKey_openai') || '',
        google: localStorage.getItem('apiKey_google') || '',
        anthropic: localStorage.getItem('apiKey_anthropic') || ''
      };
      setApiKeys(savedKeys);
      console.log('dashboard.jsx: Loaded API keys', { savedKeys });
    };
    loadApiKeys();
  }, []);

  const validateSession = () => {
    if (!user || !sessionId) {
      console.error('dashboard.jsx: Session validation failed', {
        user: user ? { username: user.username, session_id: user.session_id } : null,
        sessionId
      });
      throw new Error('Session validation failed. Please log in again.');
    }
    return true;
  };

  const handleLogout = async () => {
    try {
      console.log('dashboard.jsx: Initiating logout');
      await logout();
      navigate('/auth/login', { replace: true });
    } catch (error) {
      console.error('dashboard.jsx: Logout failed:', error.message);
      toast.error('Failed to log out. Please try again.');
    }
  };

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
      toast.error(`Failed to start new chat: ${error.message}`);
    } finally {
      setIsCreatingChat(false);
    }
  };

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
      toast.error(`Failed to start chat and send message: ${error.message}`);
      setIsCreatingChat(false);
    }
  };

  const handleSelectChat = async (selectedChatId) => {
    try {
      validateSession();
      const chat = chatHistory.find(c => c.chat_id === selectedChatId);
      if (!chat) {
        console.error('dashboard.jsx: Chat not found in history:', selectedChatId);
        toast.error('Chat not found. Please try another chat.');
        return;
      }
      
      const targetSessionId = chat.session_id || sessionId;
      if (!targetSessionId) {
        console.error('dashboard.jsx: No valid session ID found for chat:', selectedChatId);
        toast.error('Invalid session. Please refresh and try again.');
        return;
      }
      
      console.log('dashboard.jsx: Selecting chat:', selectedChatId, 'with session:', targetSessionId);
      await getChatMessages(selectedChatId, targetSessionId);
      setActiveView('chat');
      setInputMessage('');
      navigate(`/${targetSessionId}/chat/${selectedChatId}`);
    } catch (error) {
      console.error('dashboard.jsx: Failed to fetch messages:', {
        message: error.message,
        response: error.response
      });
      toast.error('Failed to load chat messages. Please try again.');
    }
  };

  const handleSendMessage = async (chatId, messageData) => {
    if (!messageData.message_text.trim() || loading || !chatId) return;

    try {
      validateSession();
      const chat = chatHistory.find((c) => c.chat_id === chatId);
      const targetSessionId = chat ? chat.session_id || sessionId : sessionId;
      setIsStreaming(true);
      setStreamingMessage('');
      setIsCreatingChat(true);

      const userMessage = { 
        message_id: `user-${Date.now()}`, 
        message_role: 'user', 
        message_text: messageData.message_text 
      };
      setMessages((prev) => [...prev, userMessage]);
      setInputMessage('');

      let accumulatedMessage = '';
      let finalMessageId = null;
      let wasAborted = false;

      const abortController = new AbortController();
      setCurrentAbortController(abortController);

      await chatService.sendMessageStream(
        targetSessionId,
        chatId,
        {
          message_text: messageData.message_text,
          model_name: selectedModel,
        },
        abortController.signal,
        (chunk) => {
          if (chunk.stopped) {
            wasAborted = true;
            return;
          }
          if (chunk.message_id) {
            finalMessageId = chunk.message_id;
          }
          if (chunk.message_text) {
            accumulatedMessage += chunk.message_text;
            setStreamingMessage(accumulatedMessage);
          }
        },
        async () => {
          // Add the partial/complete message
          if (accumulatedMessage.trim()) {
            setMessages((prev) => [
              ...prev,
              {
                message_id: finalMessageId || `assistant-${Date.now()}`,
                message_role: 'assistant',
                message_text: accumulatedMessage,
              }
            ]);
          }
          
          // Add stop message if aborted
          if (wasAborted) {
            setMessages((prev) => [
              ...prev,
              {
                message_id: `stopped-${Date.now()}`,
                message_role: 'system',
                message_text: '⏹️ Response stopped by user',
              }
            ]);
          }
          
          setIsStreaming(false);
          setStreamingMessage('');
          setIsCreatingChat(false);
          setCurrentAbortController(null);
        },
        (error) => {
          if (error.name === 'AbortError') {
            // Handle abort - partial message already added above
            console.log('Request aborted by user');
          } else {
            setMessages((prev) => [
              ...prev,
              {
                message_id: `error-${Date.now()}`,
                message_role: 'assistant',
                message_text: `Error: ${error.message}`,
              }
            ]);
          }
          setIsStreaming(false);
          setStreamingMessage('');
          setIsCreatingChat(false);
          setCurrentAbortController(null);
        }
      );
    } catch (error) {
      console.error('dashboard.jsx: Failed to send message:', {
        message: error.message,
        response: error.response,
      });
      setMessages((prev) => [
        ...prev,
        {
          message_id: `error-${Date.now()}`,
          message_role: 'assistant',
          message_text: `Error: ${error.message}`,
        },
      ]);
      setIsStreaming(false);
      setStreamingMessage('');
      setIsCreatingChat(false);
      setCurrentAbortController(null);
    }
  };

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      console.log('dashboard.jsx: Handling key press for message:', inputMessage);
      if (!chatId) {
        handleNewChatAndSendMessage(inputMessage);
      } else {
        handleSendMessage(chatId, {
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

  const handleRefreshModels = async () => {
    try {
      validateSession();
      console.log('dashboard.jsx: Refreshing available models');
      await getAvailableModels(sessionId);
    } catch (error) {
      console.error('dashboard.jsx: Failed to refresh models:', error);
      toast.error('Failed to refresh models. Please try again.');
    }
  };

  const handleStopRequest = () => {
    console.log('dashboard.jsx: handleStopRequest triggered');
    if (currentAbortController) {
      currentAbortController.abort();
      setCurrentAbortController(null);
    }
    setIsStreaming(false);
    setStreamingMessage('');  
    setIsCreatingChat(false);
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

      <div className="flex-1 flex overflow-hidden">
        <ChatSidebar
          collapsed={sidebarCollapsed}
          onNewChat={() => setIsDialogOpen(true)}
          onSelectChat={handleSelectChat}
          onOpenSettings={handleOpenSettings}
          selectedChatId={chatId}
          activeView={activeView}
          chatHistory={chatHistory}
        />

        <main className="flex-1 relative overflow-hidden">
          {activeView === 'settings' ? (
            <ChatSettings
              onBack={handleBackToChat}
              apiKeys={apiKeys}
              setApiKeys={setApiKeys}
            />
          ) : !chatId ? (
            <ChatWelcome onNewChat={() => setIsDialogOpen(true)} />
          ) : (
            <div className="h-full flex flex-col relative">
              {error && (
                <Alert variant="destructive" className="m-4 mb-0 flex-shrink-0 z-10">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}

              <div className="flex-1 overflow-hidden relative">
                <ChatMessages
                  messages={messages}
                  isLoading={loading}
                  user={user}
                  isStreaming={isStreaming}
                  streamingMessage={streamingMessage}
                  className="h-full"
                />
              </div>

              <div className="absolute bottom-0 left-0 right-0 z-30">
                <ChatInput
                  message={inputMessage}
                  setMessage={setInputMessage}
                  onSend={() => {
                    console.log('dashboard.jsx: Sending message from ChatInput');
                    if (!chatId) {
                      handleNewChatAndSendMessage(inputMessage);
                    } else {
                      handleSendMessage(chatId, {
                        message_text: inputMessage,
                        message_role: 'user',
                      });
                    }
                  }}
                  onKeyPress={handleKeyPress}
                  isLoading={false}
                  isRequestActive={isStreaming || isCreatingChat}
                  onStopRequest={handleStopRequest}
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

const Dashboard = () => {
  const { sessionId, chatId } = useParams();
  return (
    <ErrorBoundary>
      <ChatProvider sessionId={sessionId}>
        <DashboardContent sessionId={sessionId} chatId={chatId} />
      </ChatProvider>
    </ErrorBoundary>
  );
};

export default Dashboard;