import React, { useState, useRef, useEffect } from 'react';
import { Button } from '../ui/button';
import { Textarea } from '../ui/textarea';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
} from '../ui/dropdown-menu';
import { Send, Settings, Paperclip, ArrowUp, ChevronDown, RefreshCw } from 'lucide-react';
import { useAuth } from '../../contexts/authContext';
import { useParams } from 'react-router-dom';
import { useChat } from '../../contexts/chatContext';

const ChatInput = ({
  message,
  setMessage,
  onSend,
  onKeyPress,
  isLoading,
  selectedModel,
  onModelChange,
  onOpenSettings,
  hasApiKey,
  availableModels = [
    // {
    //   id: 'gpt-oss',
    //   name: 'Gpt Oss (12.8GB)',
    //   provider: 'ollama',
    //   requiresApi: false,
    //   full_name: 'gpt-oss:20b',
    // },
    // {
    //   id: 'mistral',
    //   name: 'Mistral (3.8GB)',
    //   provider: 'ollama',
    //   requiresApi: false,
    //   full_name: 'mistral:7b',
    // },
  ],
  onRefreshModels,
}) => {
  const textareaRef = useRef(null);
  const { user } = useAuth();
  const { sessionId } = useParams();
  const { getAvailableModels, availableModels: contextModels } = useChat();
  const [loadingModels, setLoadingModels] = useState(false);
  const [hasFetched, setHasFetched] = useState(false);

  // Log initial model lists for debugging
  useEffect(() => {
    console.log('ChatInput.jsx: Initial availableModels prop received:', {
      availableModels,
      isArray: Array.isArray(availableModels),
      length: Array.isArray(availableModels) ? availableModels.length : 'N/A',
    });
    console.log('ChatInput.jsx: Initial context availableModels received:', {
      contextModels,
      isArray: Array.isArray(contextModels),
      length: Array.isArray(contextModels) ? contextModels.length : 'N/A',
    });
  }, [availableModels, contextModels]);

  // Fetch models on mount or when sessionId changes if no models are available
  useEffect(() => {
    console.log('ChatInput.jsx: Component mounted, checking conditions for model refresh:', {
      sessionId,
      user: user ? { username: user.username } : null,
      onRefreshModels: !!onRefreshModels,
      getAvailableModels: typeof getAvailableModels,
      availableModelsLength: availableModels.length,
    });
    if (sessionId && user && !hasFetched && availableModels.length === 0 && contextModels.length === 0) {
      console.log('ChatInput.jsx: Triggering initial model fetch on mount');
      fetchModelsDirectly();
      setHasFetched(true);
    } else {
      console.log('ChatInput.jsx: Skipping initial model fetch due to valid conditions or already fetched');
    }
  }, [sessionId, user, onRefreshModels, getAvailableModels, availableModels.length, contextModels.length, hasFetched]);

  // Reset hasFetched when sessionId changes to ensure model refresh
  useEffect(() => {
    setHasFetched(false);
  }, [sessionId]);

  // Adjust textarea height dynamically
  const adjustTextareaHeight = () => {
    const textarea = textareaRef.current;
    if (textarea) {
      textarea.style.height = 'auto';
      const scrollHeight = textarea.scrollHeight;
      const lineHeight = 20;
      const maxHeight = lineHeight * 10;
      const minHeight = 60;
      const newHeight = Math.min(Math.max(scrollHeight, minHeight), maxHeight);
      textarea.style.height = `${newHeight}px`;
    }
  };

  useEffect(() => {
    adjustTextareaHeight();
  }, [message]);

  const handleInputChange = (e) => {
    setMessage(e.target.value);
    setTimeout(adjustTextareaHeight, 0);
  };

  // Refresh models using the provided onRefreshModels prop
  const refreshModels = async () => {
    if (!sessionId || !user || loadingModels || !onRefreshModels) {
      console.log('ChatInput.jsx: Skipping refreshModels due to invalid conditions:', {
        sessionId,
        user: user ? { username: user.username } : null,
        loadingModels,
        onRefreshModels: !!onRefreshModels,
      });
      return;
    }
    setLoadingModels(true);
    console.log('ChatInput.jsx: Starting model refresh for session:', sessionId);
    try {
      await onRefreshModels();
      console.log('ChatInput.jsx: Model refresh completed, awaiting updated availableModels prop');
    } catch (error) {
      console.error('ChatInput.jsx: Failed to refresh models:', {
        message: error.message,
        status: error.status,
        response: error.response,
        stack: error.stack,
      });
      alert(`Failed to refresh models: ${error.message}. Please try again.`);
    } finally {
      setLoadingModels(false);
      console.log('ChatInput.jsx: Model refresh finished, loadingModels set to false');
    }
  };

  // Fetch models directly using getAvailableModels from context
  const fetchModelsDirectly = async () => {
    if (!sessionId || !user || loadingModels || !getAvailableModels) {
      console.log('ChatInput.jsx: Skipping direct fetch due to invalid conditions:', {
        sessionId,
        user: user ? { username: user.username } : null,
        loadingModels,
        getAvailableModels: !!getAvailableModels,
      });
      return;
    }
    setLoadingModels(true);
    console.log('ChatInput.jsx: Starting direct model fetch for session:', sessionId);
    try {
      const models = await getAvailableModels(sessionId);
      console.log('ChatInput.jsx: Models fetched directly:', {
        models,
        isArray: Array.isArray(models),
        length: Array.isArray(models) ? models.length : 'N/A',
      });
      // Note: Assumes a mechanism exists to update availableModels or contextModels in the parent component or context
    } catch (error) {
      console.error('ChatInput.jsx: Failed to fetch models directly:', {
        message: error.message,
        status: error.status,
        response: error.response,
        stack: error.stack,
      });
      alert(`Failed to fetch models: ${error.message}. Please try again.`);
    } finally {
      setLoadingModels(false);
      console.log('ChatInput.jsx: Direct model fetch finished, loadingModels set to false');
    }
  };

  // Get the current models list (prefer availableModels prop over contextModels)
  const currentModels = availableModels.length > 0 ? availableModels : contextModels;

  // Define model categories, using provided models for ollama and static lists for others
  const modelCategories = {
    ollama: {
      name: 'Default Models',
      requiresApi: false,
      models: currentModels.length > 0 
        ? currentModels.map(model => ({
            id: model.id, // Use the id directly for display
            name: model.name || model.id, // Use name if available, fallback to id
            provider: model.provider || 'ollama',
            requiresApi: model.requiresApi || false,
            full_name: model.full_name,
          }))
        : [], // Empty array to avoid invalid defaults
    },
    openai: {
      name: 'OpenAI',
      requiresApi: true,
      models: [
        { id: 'gpt-4o', name: 'GPT-4o', provider: 'openai', requiresApi: true, full_name: 'gpt-4o' },
        { id: 'gpt-4-turbo', name: 'GPT-4 Turbo', provider: 'openai', requiresApi: true, full_name: 'gpt-4-turbo' },
        { id: 'gpt-4', name: 'GPT-4', provider: 'openai', requiresApi: true, full_name: 'gpt-4' },
        { id: 'gpt-3.5-turbo', name: 'GPT-3.5 Turbo', provider: 'openai', requiresApi: true, full_name: 'gpt-3.5-turbo' },
      ],
    },
    gemini: {
      name: 'Gemini',
      requiresApi: true,
      models: [
        { id: 'gemini-pro', name: 'Gemini Pro', provider: 'google', requiresApi: true, full_name: 'gemini-pro' },
        { id: 'gemini-flash', name: 'Gemini Flash', provider: 'google', requiresApi: true, full_name: 'gemini-flash' },
        { id: 'gemini-ultra', name: 'Gemini Ultra', provider: 'google', requiresApi: true, full_name: 'gemini-ultra' },
      ],
    },
    anthropic: {
      name: 'Anthropic',
      requiresApi: true,
      models: [
        { id: 'claude-3-opus', name: 'Claude 3 Opus', provider: 'anthropic', requiresApi: true, full_name: 'claude-3-opus' },
        { id: 'claude-3-sonnet', name: 'Claude 3 Sonnet', provider: 'anthropic', requiresApi: true, full_name: 'claude-3-sonnet' },
        { id: 'claude-3-haiku', name: 'Claude 3 Haiku', provider: 'anthropic', requiresApi: true, full_name: 'claude-3-haiku' },
        { id: 'claude-2', name: 'Claude 2', provider: 'anthropic', requiresApi: true, full_name: 'claude-2' },
      ],
    },
  };

  // Get details of the currently selected model
  const getCurrentModelDetails = () => {
    for (const [categoryKey, category] of Object.entries(modelCategories)) {
      // Match against full_name for selection, but display using name/id
      const model = category.models.find((m) => m.full_name === selectedModel);
      if (model) {
        return {
          ...model,
          category: category.name,
          categoryKey,
          requiresApi: category.requiresApi,
        };
      }
    }
    
    // If no match found, return default
    return {
      id: 'select-model',
      name: 'Select Model',
      category: 'Local Models',
      categoryKey: 'ollama',
      requiresApi: false,
      full_name: '',
    };
  };

  const currentModelDetails = getCurrentModelDetails();
  const needsApiKey = currentModelDetails.requiresApi && !hasApiKey;

  // Handle model selection, sending only the full_name to the backend
  const handleModelSelect = (model) => {
    console.log('ChatInput.jsx: Selected model:', model);
    console.log('ChatInput.jsx: Sending model request with full_name:', model.full_name);
    onModelChange(model.full_name); // Use full_name for backend request
  };

  const handleAttachFile = () => {
    console.log('ChatInput.jsx: Attach file clicked');
    // TODO: Implement file attachment
  };

  return (
    <div className="p-4 scale-90">
      <div className="flex justify-center">
        <div className="w-full max-w-4xl px-6 bg-muted/90 border border-2 rounded-xl py-4 space-y-4">
          <div className="w-full">
            <textarea
              ref={textareaRef}
              value={message}
              onChange={handleInputChange}
              onKeyPress={onKeyPress}
              placeholder={needsApiKey ? 'Please configure API key in settings to continue' : 'Type your prompt...'}
              disabled={isLoading || needsApiKey}
              className="w-full min-h-[60px] bg-transparent px-4 py-3 text-md resize-none overflow-y-auto transition-all duration-200 !border-0 !outline-0 !ring-0 !shadow-none"
              style={{
                border: 'none',
                outline: 'none',
                boxShadow: 'none',
                borderRadius: '0',
                WebkitAppearance: 'none',
                MozAppearance: 'none',
                scrollbarWidth: 'none',
                msOverflowStyle: 'none',
                fontFamily: 'inherit',
                lineHeight: '1.4',
              }}
              rows={1}
            />
          </div>
          
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-3">
              <Button
                variant="ghost"
                size="icon"
                onClick={handleAttachFile}
                className="h-9 w-9 rounded-full hover:bg-muted border-0 outline-none focus:outline-none focus:ring-0"
                disabled={isLoading || needsApiKey}
                title="Attach file"
              >
                <Paperclip className="h-4 w-4" />
              </Button>
              
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    className="h-9 px-3 text-sm min-w-[160px] justify-between hover:bg-muted border-0 outline-none focus:outline-none focus:ring-0"
                    disabled={isLoading}
                  >
                    <span className="text-sm font-medium truncate">{currentModelDetails.id}</span>
                    <ChevronDown className="h-3 w-3 ml-2 flex-shrink-0" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent className="w-64 border-0 shadow-lg bg-background" align="start">
                  <div className="p-2 border-b">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={refreshModels}
                      disabled={loadingModels}
                      className="w-full justify-start text-xs"
                    >
                      <RefreshCw className="h-3 w-3 mr-2" />
                      Refresh Local Models
                    </Button>
                  </div>
                  
                  {Object.entries(modelCategories).map(([categoryKey, category]) => {
                    if (category.models.length === 0 && categoryKey === 'ollama') {
                      return (
                        <DropdownMenuSub key={categoryKey}>
                          <DropdownMenuSubTrigger className="border-0 outline-none focus:outline-none hover:bg-muted/50">
                            <span className="text-sm">{category.name}</span>
                          </DropdownMenuSubTrigger>
                          <DropdownMenuSubContent className="w-56 border-0 shadow-lg bg-background">
                            <DropdownMenuItem disabled className="text-xs text-muted-foreground">
                              No models available
                            </DropdownMenuItem>
                          </DropdownMenuSubContent>
                        </DropdownMenuSub>
                      );
                    }
                    
                    return (
                      <DropdownMenuSub key={categoryKey}>
                        <DropdownMenuSubTrigger className="border-0 outline-none focus:outline-none hover:bg-muted/50">
                          <span className="text-sm">{category.name}</span>
                          {categoryKey === 'ollama' && currentModels.length > 0 && (
                            <span className="ml-auto text-xs text-muted-foreground">
                              ({currentModels.length})
                            </span>
                          )}
                        </DropdownMenuSubTrigger>
                        <DropdownMenuSubContent className="w-56 border-0 shadow-lg bg-background">
                          {category.models.map((model) => (
                            <DropdownMenuItem
                              key={model.id}
                              onClick={() => handleModelSelect(model)}
                              className={`border-0 outline-none focus:outline-none hover:bg-muted/50 cursor-pointer ${
                                selectedModel === model.full_name ? 'bg-accent' : ''
                              }`}
                            >
                              <div className="flex flex-col items-start">
                                <span className="text-sm font-medium">{model.id}</span>
                              </div>
                            </DropdownMenuItem>
                          ))}
                        </DropdownMenuSubContent>
                      </DropdownMenuSub>
                    );
                  })}
                </DropdownMenuContent>
              </DropdownMenu>
              
              {needsApiKey && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={onOpenSettings}
                  className="text-orange-600 bg-orange-50 hover:bg-orange-100 dark:bg-orange-950 dark:hover:bg-orange-900 border-0 outline-none focus:outline-none focus:ring-0"
                >
                  <Settings className="h-3 w-3 mr-1" />
                  Configure API
                </Button>
              )}
            </div>
            
            <Button
              onClick={onSend}
              disabled={!message?.trim() || isLoading || needsApiKey}
              className="h-9 w-9 rounded-full p-0 bg-primary hover:bg-primary/90 border-0 outline-none focus:outline-none focus:ring-0"
              title="Send message"
            >
              <ArrowUp className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default ChatInput;