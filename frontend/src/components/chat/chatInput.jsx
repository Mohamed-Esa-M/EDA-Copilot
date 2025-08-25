import React, { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import { Button } from '../ui/button';
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
} from '../ui/dropdown-menu';
import { Settings, Paperclip, ArrowUp, ChevronDown, RefreshCw } from 'lucide-react';
import { useAuth } from '../../contexts/authContext';
import { useParams } from 'react-router-dom';
import { useChat } from '../../contexts/chatContext';
import { toast } from 'react-toastify';

const ChatInput = ({
  message,
  setMessage,
  onSend,
  onKeyPress,
  isLoading,
  isRequestActive,
  onStopRequest,
  selectedModel,
  onModelChange,
  onOpenSettings,
  hasApiKey,
  availableModels = [],
  onRefreshModels,
}) => {
  const textareaRef = useRef(null);
  const { user } = useAuth();
  const { sessionId } = useParams();
  const { getAvailableModels, availableModels: contextModels } = useChat();
  const [loadingModels, setLoadingModels] = useState(false);
  const [hasFetched, setHasFetched] = useState(false);
  const [previousHeight, setPreviousHeight] = useState(60);

  const resetTextareaHeight = useCallback(() => {
    const textarea = textareaRef.current;
    if (textarea) {
      textarea.style.height = '60px';
      setPreviousHeight(60);
    }
  }, []);

  useEffect(() => {
    if (sessionId && user && !hasFetched && availableModels.length === 0 && contextModels.length === 0) {
      fetchModelsDirectly();
      setHasFetched(true);
    }
  }, [sessionId, user, hasFetched, availableModels, contextModels]);

  const handleInputChange = useCallback(
    (e) => {
      setMessage(e.target.value);
      const textarea = textareaRef.current;
      if (textarea) {
        textarea.style.height = 'auto';
        const scrollHeight = textarea.scrollHeight;
        const lineHeight = 20;
        const maxHeight = lineHeight * 8;
        const minHeight = 60;
        const newHeight = Math.min(Math.max(scrollHeight, minHeight), maxHeight);
        textarea.style.height = `${newHeight}px`;
        setPreviousHeight(newHeight);
        if (scrollHeight > maxHeight) {
          textarea.scrollTop = textarea.scrollHeight;
        }
      }
    },
    [setMessage]
  );

  const refreshModels = async () => {
    if (!sessionId || !user || loadingModels || !onRefreshModels) return;
    setLoadingModels(true);
    try {
      await onRefreshModels();
    } catch (error) {
      toast.error(`Failed to refresh models: ${error.message}`);
    } finally {
      setLoadingModels(false);
    }
  };

  const fetchModelsDirectly = async () => {
    if (!sessionId || !user || loadingModels || !getAvailableModels) return;
    setLoadingModels(true);
    try {
      await getAvailableModels(sessionId);
    } catch (error) {
      toast.error(`Failed to fetch models: ${error.message}`);
    } finally {
      setLoadingModels(false);
    }
  };

  const currentModels = useMemo(
    () => (availableModels.length > 0 ? availableModels : contextModels),
    [availableModels, contextModels]
  );

  const modelCategories = useMemo(
    () => ({
      ollama: {
        name: 'Default Models',
        requiresApi: false,
        models: currentModels.length > 0
          ? currentModels.map((model) => ({
              id: model.id,
              name: model.name || model.id,
              provider: model.provider || 'ollama',
              requiresApi: model.requiresApi || false,
              full_name: model.full_name,
            }))
          : [],
      },
      openai: {
        name: 'OpenAI',
        requiresApi: true,
        models: [
          { id: 'gpt-4o', name: 'GPT-4o', provider: 'openai', requiresApi: true, full_name: 'gpt-4o' },
          { id: 'gpt-4-turbo', name: 'GPT-4 Turbo', provider: 'openai', requiresApi: true, full_name: 'gpt-4-turbo' },
          { id: 'gpt-4', name: 'GPT-4', provider: 'openai', requiresApi: true, full_name: 'gpt-4' },
          {
            id: 'gpt-3.5-turbo',
            name: 'GPT-3.5 Turbo',
            provider: 'openai',
            requiresApi: true,
            full_name: 'gpt-3.5-turbo',
          },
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
          {
            id: 'claude-3-opus',
            name: 'Claude 3 Opus',
            provider: 'anthropic',
            requiresApi: true,
            full_name: 'claude-3-opus',
          },
          {
            id: 'claude-3-sonnet',
            name: 'Claude 3 Sonnet',
            provider: 'anthropic',
            requiresApi: true,
            full_name: 'claude-3-sonnet',
          },
          {
            id: 'claude-3-haiku',
            name: 'Claude 3 Haiku',
            provider: 'anthropic',
            requiresApi: true,
            full_name: 'claude-3-haiku',
          },
          { id: 'claude-2', name: 'Claude 2', provider: 'anthropic', requiresApi: true, full_name: 'claude-2' },
        ],
      },
    }),
    [currentModels]
  );

  const currentModelDetails = useMemo(() => {
    for (const [categoryKey, category] of Object.entries(modelCategories)) {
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
    return {
      id: 'select-model',
      name: 'Select Model',
      category: 'Local Models',
      categoryKey: 'ollama',
      requiresApi: false,
      full_name: '',
    };
  }, [modelCategories, selectedModel]);

  const needsApiKey = currentModelDetails.requiresApi && !hasApiKey;

  const handleModelSelect = (model) => {
    onModelChange(model.full_name);
  };

  const handleAttachFile = () => {
    // TODO: Implement file attachment
  };

  const handleSendOrStop = useCallback(() => {
    if (isRequestActive) {
      onStopRequest();
    } else {
      onSend();
      resetTextareaHeight();
    }
  }, [isRequestActive, onStopRequest, onSend, resetTextareaHeight]);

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
              disabled={needsApiKey}
              className="w-full min-h-[60px] bg-transparent px-4 py-3 text-md resize-none overflow-y-auto transition-all duration-200 !border-0 !outline-0 !ring-0 !shadow-none scrollbar-thin scrollbar-thumb-gray-400 scrollbar-track-gray-200"
              style={{
                border: 'none',
                outline: 'none',
                boxShadow: 'none',
                borderRadius: '0',
                WebkitAppearance: 'none',
                MozAppearance: 'none',
                fontFamily: 'inherit',
                lineHeight: '1.4',
                scrollbarWidth: 'thin',
                scrollbarColor: '#9ca3af #e5e7eb',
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
                disabled={needsApiKey}
                title="Attach file"
                aria-label="Attach file"
              >
                <Paperclip className="h-4 w-4" />
              </Button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    className="h-9 px-3 text-sm min-w-[160px] justify-between hover:bg-muted border-0 outline-none focus:outline-none focus:ring-0"
                    disabled={false}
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
              onClick={handleSendOrStop}
              disabled={!isRequestActive && (!message?.trim() || needsApiKey)}
              className="h-9 w-9 rounded-full p-0 bg-primary hover:bg-primary/90 border-0 outline-none focus:outline-none focus:ring-0"
              title={isRequestActive ? 'Stop' : 'Send message'}
              aria-label={isRequestActive ? 'Stop streaming response' : 'Send message'}
            >
              {isRequestActive ? (
                <div className="h-3.5 w-3.5 bg-white dark:bg-background rounded-sm border border-white/20" />
              ) : (
                <ArrowUp className="h-4 w-4" />
              )}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
};

function areEqual(prevProps, nextProps) {
  const modelsEqual =
    prevProps.availableModels?.length === nextProps.availableModels?.length &&
    (prevProps.availableModels?.length === 0 ||
      prevProps.availableModels?.every(
        (model, idx) => model.id === nextProps.availableModels[idx]?.id
      ));

  return (
    prevProps.message === nextProps.message &&
    prevProps.isRequestActive === nextProps.isRequestActive &&
    prevProps.selectedModel === nextProps.selectedModel &&
    prevProps.hasApiKey === nextProps.hasApiKey &&
    prevProps.isLoading === nextProps.isLoading &&
    modelsEqual
  );
}

export default React.memo(ChatInput, areEqual);