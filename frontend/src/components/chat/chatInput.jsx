// src/components/chat/chatInput.jsx
import React, { useState, useRef, useEffect } from 'react';
import { Button } from '../ui/button';
import { Textarea } from '../ui/textarea';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../ui/select';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger, DropdownMenuSub, DropdownMenuSubContent, DropdownMenuSubTrigger } from '../ui/dropdown-menu';
import { Send, Settings, Paperclip, ArrowUp, ChevronDown } from 'lucide-react';

const ChatInput = ({ 
  message, 
  setMessage, 
  onSend, 
  onKeyPress, 
  isLoading, 
  selectedModel, 
  onModelChange, 
  onOpenSettings,
  hasApiKey 
}) => {
  const textareaRef = useRef(null);

  // Auto-resize textarea function
  const adjustTextareaHeight = () => {
    const textarea = textareaRef.current;
    if (textarea) {
      // Reset height to auto to get proper scrollHeight
      textarea.style.height = 'auto';
      
      // Calculate new height based on content
      const scrollHeight = textarea.scrollHeight;
      const lineHeight = 20; // Approximate line height in pixels
      const maxHeight = lineHeight * 10; // 10 rows max
      const minHeight = 60; // Minimum height
      
      // Set height, but don't exceed max height
      const newHeight = Math.min(Math.max(scrollHeight, minHeight), maxHeight);
      textarea.style.height = `${newHeight}px`;
    }
  };

  // Adjust height when message changes
  useEffect(() => {
    adjustTextareaHeight();
  }, [message]);

  // Handle input change with auto-resize
  const handleInputChange = (e) => {
    setMessage(e.target.value);
    // Small delay to ensure the content is updated before resizing
    setTimeout(adjustTextareaHeight, 0);
  };

  // Updated model categories - cleaner structure
  const modelCategories = {
    local: {
      name: 'Local',
      requiresApi: false,
      models: [
        { id: 'mistral', name: 'Mistral 7B' },
        { id: 'llama2', name: 'Llama 2 7B' },
        { id: 'codellama', name: 'Code Llama' },
        { id: 'neural-chat', name: 'Neural Chat' }
      ]
    },
    openai: {
      name: 'OpenAI',
      requiresApi: true,
      models: [
        { id: 'gpt-4o', name: 'GPT-4o' },
        { id: 'gpt-4-turbo', name: 'GPT-4 Turbo' },
        { id: 'gpt-4', name: 'GPT-4' },
        { id: 'gpt-3.5-turbo', name: 'GPT-3.5 Turbo' }
      ]
    },
    gemini: {
      name: 'Gemini',
      requiresApi: true,
      models: [
        { id: 'gemini-pro', name: 'Gemini Pro' },
        { id: 'gemini-flash', name: 'Gemini Flash' },
        { id: 'gemini-ultra', name: 'Gemini Ultra' }
      ]
    },
    anthropic: {
      name: 'Anthropic',
      requiresApi: true,
      models: [
        { id: 'claude-3-opus', name: 'Claude 3 Opus' },
        { id: 'claude-3-sonnet', name: 'Claude 3 Sonnet' },
        { id: 'claude-3-haiku', name: 'Claude 3 Haiku' },
        { id: 'claude-2', name: 'Claude 2' }
      ]
    }
  };

  // Updated to return only model name for display
  const getCurrentModelDetails = () => {
    for (const [categoryKey, category] of Object.entries(modelCategories)) {
      const model = category.models.find(m => m.id === selectedModel);
      if (model) {
        return { 
          ...model, 
          category: category.name, 
          categoryKey,
          requiresApi: category.requiresApi 
        };
      }
    }
    return { 
      name: 'Select Model', 
      category: 'Unknown', 
      categoryKey: 'local',
      requiresApi: false 
    };
  };

  const currentModelDetails = getCurrentModelDetails();
  
  // Only show API warning when model requires API AND no API key is configured
  const needsApiKey = currentModelDetails.requiresApi && !hasApiKey;

  const handleModelSelect = (modelId) => {
    onModelChange(modelId);
  };

  const handleAttachFile = () => {
    // File attachment logic
    console.log('Attach file clicked');
  };

  return (
    <div className=" ">
      <div className="flex justify-center">
        <div className="w-3/5 px-6 bg-muted/90 border border-2 rounded-xl py-4 space-y-4">
          
          <div className="w-full">
            <textarea
              ref={textareaRef}
              value={message}
              onChange={handleInputChange}
              onKeyPress={onKeyPress}
              placeholder={needsApiKey ? "Please configure API key in settings to continue..." : "Type your prompt..."}
              disabled={isLoading || needsApiKey}
              className="w-full min-h-[60px] bg-transparent px-4 py-3 text-md resize-none overflow-y-auto transition-all duration-200 !border-0 !outline-0 !ring-0 !shadow-none"
              style={{
                border: 'none !important',
                outline: 'none !important',
                boxShadow: 'none !important',
                borderRadius: '0 !important',
                WebkitAppearance: 'none',
                MozAppearance: 'none',
                scrollbarWidth: 'none',
                msOverflowStyle: 'none',
                fontFamily: 'inherit',
                lineHeight: '1.4'
              }}
              rows={1}
            />
            <style jsx global>{`
              .w-full.min-h-\\[60px\\] {
                border: none !important;
                outline: none !important;
                box-shadow: none !important;
                -webkit-appearance: none !important;
                -moz-appearance: none !important;
              }
              .w-full.min-h-\\[60px\\]:focus {
                border: none !important;
                outline: none !important;
                box-shadow: none !important;
                ring: 0 !important;
                --tw-ring-shadow: none !important;
                --tw-ring-offset-shadow: none !important;
              }
              .w-full.min-h-\\[60px\\]:active {
                border: none !important;
                outline: none !important;
                box-shadow: none !important;
              }
              .w-full.min-h-\\[60px\\]:hover {
                border: none !important;
                outline: none !important;
                box-shadow: none !important;
              }
              textarea::-webkit-scrollbar {
                display: none !important;
              }
              /* Target any potential framework styles */
              .w-full.min-h-\\[60px\\][class] {
                border: none !important;
                outline: none !important;
                box-shadow: none !important;
              }
            `}</style>
          </div>

          <div className="flex items-center justify-between">
            
            {/* Left Side - Pin Icon + Model Dropdown */}
            <div className="flex items-center space-x-3">
              {/* Pin/Attach File Button */}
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

              {/* Simplified Model Dropdown - Shows only model name */}
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button 
                    variant="ghost"
                    className="h-9 px-3 text-sm min-w-[140px] justify-between hover:bg-muted border-0 outline-none focus:outline-none focus:ring-0"
                    disabled={isLoading}
                  >
                    <span className="text-sm font-medium">{currentModelDetails.name}</span>
                    <ChevronDown className="h-3 w-3 ml-2" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent className="w-48 border-0 shadow-lg bg-background" align="start">
                  
                  {/* Clean provider list without colors */}
                  {Object.entries(modelCategories).map(([categoryKey, category]) => (
                    <DropdownMenuSub key={categoryKey}>
                      <DropdownMenuSubTrigger className="border-0 outline-none focus:outline-none hover:bg-muted/50 cursor-pointer">
                        <span className="text-sm">{category.name}</span>
                      </DropdownMenuSubTrigger>
                      <DropdownMenuSubContent className="w-44 border-0 shadow-lg bg-background">
                        {category.models.map((model) => (
                          <DropdownMenuItem 
                            key={model.id}
                            onClick={() => handleModelSelect(model.id)}
                            className={`border-0 outline-none focus:outline-none hover:bg-muted/50 cursor-pointer ${
                              selectedModel === model.id ? "bg-accent" : ""
                            }`}
                          >
                            <span className="text-sm">{model.name}</span>
                          </DropdownMenuItem>
                        ))}
                      </DropdownMenuSubContent>
                    </DropdownMenuSub>
                  ))}
                  
                </DropdownMenuContent>
              </DropdownMenu>

              {/* API Key Warning - Only shows when API model is selected AND no API key */}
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

            {/* Right Side - Send Button */}
            <Button 
              onClick={onSend} 
              disabled={!message?.trim() || isLoading || needsApiKey}
              className="h-9 w-9 rounded-full p-0 bg-primary hover:bg-primary/90 border-0 outline-none focus:outline-none focus:ring-0"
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
