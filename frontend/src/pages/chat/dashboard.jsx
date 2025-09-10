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
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../../components/ui/dialog';
import { Input } from '../../components/ui/input';
import { ChatProvider, useChat } from '../../contexts/chatContext';
import ChatSidebar from '../../components/chat/chatSidebar';
import ChatMessages from '../../components/chat/chatMessages';
import ChatSettings from '../../components/chat/chatSettings';
import ChatWelcome from '../../components/chat/chatWelcome';
import ChatInput from '../../components/chat/chatInput';
import InterruptDialog from '../../components/upf/InterruptDialog';
import { chatService } from '../../services/chatService';
import { upfService } from '../../services/upfService';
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
          <p className="text-sm text-muted-foreground">
            {this.state.error?.message || 'Unknown error'}
          </p>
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
    availableModels,
  } = useChat();

  const [activeView, setActiveView] = useState('chat');
  const [inputMessage, setInputMessage] = useState('');
  const [selectedModel, setSelectedModel] = useState('mistral');
  const [apiKeys, setApiKeys] = useState({
    openai: '',
    google: '',
    anthropic: '',
  });
  const [isCreatingChat, setIsCreatingChat] = useState(false);
  const [isDialogOpen, setIsDialogOpen] = useState(false);
  const [newChatTitle, setNewChatTitle] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingMessage, setStreamingMessage] = useState('');
  const [currentAbortController, setCurrentAbortController] = useState(null);
  const [isInterruptDialogOpen, setIsInterruptDialogOpen] = useState(false);
  const [interruptData, setInterruptData] = useState(null);
  const [currentUpfThreadId, setCurrentUpfThreadId] = useState(null);

  // Debug dialog state changes
  useEffect(() => {
    console.log('[UPF Interrupt] Dialog open state:', isInterruptDialogOpen, 'with data:', interruptData);
  }, [isInterruptDialogOpen, interruptData]);

  // Fetch chat history
  useEffect(() => {
    if (user && sessionId) {
      console.log('[Dashboard] Fetching chat history for session:', sessionId);
      fetchChatHistory().catch((error) =>
        console.error('[Dashboard] Fetch chat history error:', error)
      );
    }
  }, [user, sessionId, fetchChatHistory]);

  // Fetch messages for current chat
  useEffect(() => {
    if (user && sessionId && chatId && chatHistory.length > 0) {
      const chat = chatHistory.find((c) => c.chat_id === chatId);
      if (chat) {
        const targetSessionId = chat.session_id || sessionId;
        console.log(
          '[Dashboard] Fetching messages for chat:',
          chatId,
          'with session:',
          targetSessionId
        );
        getChatMessages(chatId, targetSessionId).catch((error) =>
          console.error('[Dashboard] Fetch messages error:', error)
        );
      } else {
        console.warn(
          '[Dashboard] Chat not found in history:',
          chatId,
          'Available chats:',
          chatHistory.map((c) => c.chat_id)
        );
      }
    }
  }, [user, sessionId, chatId, chatHistory, getChatMessages]);

  // Load API keys
  useEffect(() => {
    const savedKeys = {
      openai: localStorage.getItem('apiKey_openai') || '',
      google: localStorage.getItem('apiKey_google') || '',
      anthropic: localStorage.getItem('apiKey_anthropic') || '',
    };
    setApiKeys(savedKeys);
    console.log('[Dashboard] Loaded API keys', { savedKeys });
  }, []);

  // Debug CORS issues
  useEffect(() => {
    console.log('[CORS Debug] Current window origin:', window.location.origin);
    console.log('[CORS Debug] Expected backend origins:', [
      'http://localhost:5173',
      'http://127.0.0.1:5173',
    ]);
  }, []);

  // SSE Subscription for UPF progress
  useEffect(() => {
    console.log('[UPF] Setting up SSE subscription...');
    const eventSource = upfService.subscribeToProgress((data) => {
      console.log('[UPF SSE] Received:', JSON.stringify(data, null, 2));

      // Handle both old and new SSE formats
      let runStatus = data.run_status;
      let threadId = data.thread_id;

      // Fallback for old format
      if (!runStatus && data.upf_progress && typeof data.upf_progress === 'string') {
        const match = data.upf_progress.match(/run_status=([a-z_]+)/);
        if (match && match[1]) {
          runStatus = match[1];
        }
      }

      console.log('[UPF SSE] Extracted run_status:', runStatus, 'thread_id:', threadId);

      // Handle restarted status
      if (runStatus === 'restarted') {
        console.log('[UPF SSE] Process restarted with new thread_id:', data.thread_id);
        setCurrentUpfThreadId(data.thread_id);
        setInterruptData({ ...data, run_status: 'issues_found', thread_id: data.thread_id });
        setIsInterruptDialogOpen(true);
        toast.warn(`Session expired. Restarted with new thread ID: ${data.thread_id}`);
        return;
      }

      // Handle fixing status
      if (runStatus === 'fixing') {
        console.log('[UPF SSE] Process is fixing issues for thread_id:', threadId);
        toast.info('Fixing UPF issues...');
        return;
      }

      // Open dialog for version_select, fix_decide, or issues_found
      if (runStatus === 'version_select' || runStatus === 'issues_found' || runStatus === 'fix_decide') {
        console.log('[UPF SSE] Interrupt detected, opening dialog with data:', data);
        setInterruptData({ ...data, run_status: runStatus, thread_id: threadId || 'unknown' });
        setIsInterruptDialogOpen(true);
        if (threadId && threadId !== 'unknown') {
          setCurrentUpfThreadId(threadId);
        }
      } else if (runStatus === 'finished' || runStatus === 'error') {
        console.log('[UPF SSE] Process finished/error, closing dialog');
        setIsInterruptDialogOpen(false);
        setInterruptData(null);
        if (runStatus === 'error') {
          toast.error(`UPF process failed: ${data.message || 'Unknown error'}`);
        }
      } else {
        console.log('[UPF SSE] Non-interrupt status received, no dialog change:', runStatus);
      }
    });

    eventSource.onerror = (err) => {
      console.error('[UPF SSE] Error:', err);
      setIsInterruptDialogOpen(false);
      setInterruptData(null);
      toast.error('UPF progress stream disconnected. Check console for CORS details.');
      console.log('[CORS Debug] SSE error details:', err);
    };

    return () => {
      console.log('[UPF SSE] Closing subscription');
      eventSource.close();
    };
  }, []);

  // Handle Interrupt Choice
  const handleInterruptChoice = async (choice) => {
    console.log('[UPF Interrupt] User choice:', choice, 'with interruptData:', JSON.stringify(interruptData, null, 2));
    
    const threadId = interruptData?.thread_id || 
                    interruptData?.data?.thread_id || 
                    interruptData?.state?.thread_id || 
                    currentUpfThreadId || 
                    `fallback-${Date.now()}`;
    
    if (!threadId || threadId === 'unknown') {
      console.error('[UPF Interrupt] Missing or invalid thread_id in interruptData:', JSON.stringify(interruptData, null, 2));
      toast.error('Cannot resume UPF: Missing thread ID');
      setIsInterruptDialogOpen(false);
      setInterruptData(null);
      return;
    }

    setCurrentUpfThreadId(threadId);
    
    try {
      const response = await upfService.resume(threadId, {
        selected_version: choice === '1.0' || choice === '2.1' || choice === '3.0' || choice === '4.0' ? choice : undefined,
        fix_choice: choice === 'fix' ? 'fix' : choice === 'skip' ? 'skip' : undefined,
      });
      console.log('[UPF Interrupt] Resume response:', response);
      if (response.run_status === 'restarted') {
        console.log('[UPF Interrupt] Process restarted with new thread_id:', response.thread_id);
        setCurrentUpfThreadId(response.thread_id);
        setInterruptData({ ...response, run_status: 'issues_found', thread_id: response.thread_id });
        setIsInterruptDialogOpen(true);
        toast.warn(`Session expired. Restarted with new thread ID: ${response.thread_id}`);
      } else if (response.run_status === 'fixing') {
        console.log('[UPF Interrupt] Process is fixing issues for thread_id:', threadId);
        toast.info('Fixing UPF issues...');
      } else {
        toast.success('UPF generation resumed successfully');
      }
    } catch (error) {
      console.error('[UPF Interrupt] Resume error:', error);
      toast.error(`Failed to resume UPF: ${error.message}`);
      setIsInterruptDialogOpen(false);
      setInterruptData(null);
      console.log('[CORS Debug] Resume error details:', error);
    }
  };

  // Session Validation
  const validateSession = () => {
    if (!user || !sessionId) {
      console.error('[Dashboard] Session validation failed', {
        user: user ? { username: user.username, session_id: user.session_id } : null,
        sessionId,
      });
      throw new Error('Session validation failed. Please log in again.');
    }
    return true;
  };

  // Logout
  const handleLogout = async () => {
    try {
      console.log('[Dashboard] Initiating logout');
      await logout();
      navigate('/auth/login', { replace: true });
    } catch (error) {
      console.error('[Dashboard] Logout failed:', error.message);
      toast.error('Failed to log out. Please try again.');
    }
  };

  // New Chat
  const handleNewChat = async () => {
    if (isCreatingChat) return;

    try {
      validateSession();
      setIsCreatingChat(true);

      const title = newChatTitle.trim() || 'New Conversation';
      console.log('[Dashboard] Starting new chat with title:', title);

      const chatResponse = await startNewChat({ title, model_name: selectedModel });
      const newChatId = chatResponse.chat_id;

      console.log('[Dashboard] New chat created:', newChatId);
      navigate(`/${sessionId}/chat/${newChatId}`);
      setIsDialogOpen(false);
      setNewChatTitle('');
    } catch (error) {
      console.error('[Dashboard] Failed to start new chat:', error.message);
      toast.error(`Failed to start new chat: ${error.message}`);
    } finally {
      setIsCreatingChat(false);
    }
  };

  // New Chat + Send First Message
  const handleNewChatAndSendMessage = async (prompt) => {
    if (isCreatingChat || loading) return;

    try {
      validateSession();
      setIsCreatingChat(true);

      const words = prompt.trim().split(/\s+/);
      const title = words.slice(0, 10).join(' ') || 'New Conversation';

      console.log('[Dashboard] Starting new chat and sending message', { title, prompt });

      const chatResponse = await startNewChat({ title, model_name: selectedModel });
      const newChatId = chatResponse.chat_id;

      console.log('[Dashboard] New chat created:', newChatId);
      navigate(`/${sessionId}/chat/${newChatId}`);

      await handleSendMessage(newChatId, {
        message_text: prompt,
        message_role: 'user',
      });
    } catch (error) {
      console.error('[Dashboard] Failed to start chat and send message:', error.message);
      toast.error(`Failed to start chat and send message: ${error.message}`);
      setIsCreatingChat(false);
    }
  };

  // Select Chat
  const handleSelectChat = async (selectedChatId) => {
    try {
      validateSession();
      const chat = chatHistory.find((c) => c.chat_id === selectedChatId);
      if (!chat) {
        console.error('[Dashboard] Chat not found:', selectedChatId);
        toast.error('Chat not found.');
        return;
      }

      const targetSessionId = chat.session_id || sessionId;
      console.log('[Dashboard] Selecting chat:', selectedChatId);
      await getChatMessages(selectedChatId, targetSessionId);
      setActiveView('chat');
      setInputMessage('');
      navigate(`/${targetSessionId}/chat/${selectedChatId}`);
    } catch (error) {
      console.error('[Dashboard] Failed to fetch messages:', error.message);
      toast.error('Failed to load chat messages.');
    }
  };

  // Send Message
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
        message_text: messageData.message_text,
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
          if (accumulatedMessage.trim()) {
            setMessages((prev) => [
              ...prev,
              {
                message_id: finalMessageId || `assistant-${Date.now()}`,
                message_role: 'assistant',
                message_text: accumulatedMessage,
              },
            ]);
          }
          if (wasAborted) {
            setMessages((prev) => [
              ...prev,
              {
                message_id: `stopped-${Date.now()}`,
                message_role: 'system',
                message_text: '⏹️ Response stopped by user',
              },
            ]);
          }
          setIsStreaming(false);
          setStreamingMessage('');
          setIsCreatingChat(false);
          setCurrentAbortController(null);
        },
        (error) => {
          if (error.name === 'AbortError') {
            console.log('[Dashboard] Request aborted');
          } else {
            setMessages((prev) => [
              ...prev,
              {
                message_id: `error-${Date.now()}`,
                message_role: 'assistant',
                message_text: `Error: ${error.message}`,
              },
            ]);
          }
          setIsStreaming(false);
          setStreamingMessage('');
          setIsCreatingChat(false);
          setCurrentAbortController(null);
          console.log('[CORS Debug] Send message error:', error);
        }
      );
    } catch (error) {
      console.error('[Dashboard] Failed to send message:', error.message);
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
      console.log('[CORS Debug] Send message catch error:', error);
    }
  };

  // KeyPress handler
  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      console.log('[Dashboard] Sending from keypress:', inputMessage);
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

  // Settings
  const handleOpenSettings = () => {
    console.log('[Dashboard] Opening settings');
    setActiveView('settings');
  };

  const handleBackToChat = () => {
    console.log('[Dashboard] Returning to chat view');
    setActiveView('chat');
    const updatedKeys = {
      openai: localStorage.getItem('apiKey_openai') || '',
      google: localStorage.getItem('apiKey_google') || '',
      anthropic: localStorage.getItem('apiKey_anthropic') || '',
    };
    setApiKeys(updatedKeys);
  };

  const handleModelChange = (modelId) => {
    console.log('[Dashboard] Model changed:', modelId);
    setSelectedModel(modelId);
  };

  const handleRefreshModels = async () => {
    try {
      validateSession();
      console.log('[Dashboard] Refreshing models');
      await getAvailableModels(sessionId);
    } catch (error) {
      console.error('[Dashboard] Failed to refresh models:', error);
      toast.error('Failed to refresh models.');
      console.log('[CORS Debug] Refresh models error:', error);
    }
  };

  return (
    <ErrorBoundary>
      <div className="h-screen flex flex-col overflow-hidden">
        {/* HEADER */}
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
                    <span className="hidden sm:inline-block">
                      {user?.username || 'User'}
                    </span>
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

        {/* MAIN */}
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
              <ChatSettings onBack={handleBackToChat} apiKeys={apiKeys} setApiKeys={setApiKeys} />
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
                      console.log('[Dashboard] Sending message from ChatInput');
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
                    onStopRequest={() => {
                      console.log('[Dashboard] Stop request triggered');
                      if (currentAbortController) {
                        currentAbortController.abort();
                        setCurrentAbortController(null);
                      }
                      setIsStreaming(false);
                      setStreamingMessage('');
                      setIsCreatingChat(false);
                    }}
                    selectedModel={selectedModel}
                    onModelChange={handleModelChange}
                    onOpenSettings={handleOpenSettings}
                    hasApiKey={() => {
                      const provider = {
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
                      }[selectedModel] || null;
                      return !provider || apiKeys[provider];
                    }}
                    availableModels={availableModels || []}
                    onRefreshModels={handleRefreshModels}
                  />
                </div>
              </div>
            )}
          </main>
        </div>

        {/* NEW CHAT DIALOG */}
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
              <Button variant="outline" onClick={() => setIsDialogOpen(false)}>
                Cancel
              </Button>
              <Button onClick={handleNewChat} disabled={isCreatingChat}>
                {isCreatingChat ? 'Creating...' : 'Create'}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* INTERRUPT DIALOG */}
        <InterruptDialog
          open={isInterruptDialogOpen}
          onOpenChange={setIsInterruptDialogOpen}
          data={interruptData}
          onSelect={handleInterruptChoice}
        />
      </div>
    </ErrorBoundary>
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