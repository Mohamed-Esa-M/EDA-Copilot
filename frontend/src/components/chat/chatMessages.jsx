// src/components/chat/chatMessages.jsx
import React, { useEffect, useRef, useState, useCallback } from 'react';
import { ScrollArea } from '../ui/scroll-area';
import { User as UserIcon, Loader2, Copy, Check } from 'lucide-react';
import { Button } from '../ui/button';
import ReactMarkdown from 'react-markdown';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { oneDark } from 'react-syntax-highlighter/dist/esm/styles/prism';
import { oneLight } from 'react-syntax-highlighter/dist/esm/styles/prism';
import { useTheme } from '../../contexts/themeContext';
import ChatInput from './chatInput';

const ChatMessages = ({ 
  messages = [], 
  isLoading = false, 
  user,
  message = '',
  setMessage,
  onSend,
  onKeyPress,
  selectedModel = 'gpt-4o',
  onModelChange,
  onOpenSettings,
  hasApiKey = false
}) => {
  const messagesEndRef = useRef(null);
  const [copiedStates, setCopiedStates] = useState({});
  const { theme } = useTheme();

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  // ✅ Fixed copy function with better state management
  const copyToClipboard = useCallback(async (text, codeId) => {
    try {
      await navigator.clipboard.writeText(text);
      
      // Immediately update state
      setCopiedStates(prev => ({ ...prev, [codeId]: true }));
      
      // Reset after 2 seconds
      setTimeout(() => {
        setCopiedStates(prev => ({ ...prev, [codeId]: false }));
      }, 2000);
      
    } catch (err) {
      console.error('Failed to copy text: ', err);
      // Fallback for older browsers
      try {
        const textArea = document.createElement('textarea');
        textArea.value = text;
        textArea.style.position = 'fixed';
        textArea.style.left = '-999999px';
        textArea.style.top = '-999999px';
        document.body.appendChild(textArea);
        textArea.focus();
        textArea.select();
        
        const successful = document.execCommand('copy');
        document.body.removeChild(textArea);
        
        if (successful) {
          setCopiedStates(prev => ({ ...prev, [codeId]: true }));
          setTimeout(() => {
            setCopiedStates(prev => ({ ...prev, [codeId]: false }));
          }, 2000);
        }
      } catch (fallbackErr) {
        console.error('Fallback copy failed: ', fallbackErr);
      }
    }
  }, []);

  // Determine theme-based styles
  const isDark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  const syntaxTheme = isDark ? oneDark : oneLight;
  const headerBg = isDark ? 'bg-[#1e1e1e]' : 'bg-gray-100';
  const headerText = isDark ? 'text-gray-300' : 'text-gray-700';
  const borderColor = isDark ? 'border-gray-600' : 'border-gray-300';
  const hoverBg = isDark ? 'hover:bg-gray-700' : 'hover:bg-gray-200';
  const buttonText = isDark ? 'text-gray-300 hover:text-white' : 'text-gray-600 hover:text-gray-900';

  // ✅ Fixed markdown components with stable code IDs
  const markdownComponents = {
    code({ node, inline, className, children, ...props }) {
      const match = /language-(\w+)/.exec(className || '');
      const language = match ? match[1] : '';
      const codeString = String(children).replace(/\n$/, '');
      
      // ✅ Create stable ID based on content and position
      const codeId = `code-${btoa(codeString.substring(0, 20)).replace(/[^a-zA-Z0-9]/g, '')}-${codeString.length}`;
      const isCopied = Boolean(copiedStates[codeId]);
      
      return !inline && match ? (
        <div className="relative my-4">
          {/* Theme-aware header with language label and copy button */}
          <div className={`flex items-center justify-between ${headerBg} ${headerText} px-4 py-2 rounded-t-lg border-b ${borderColor}`}>
            <span className="text-xs font-mono uppercase tracking-wide">
              {language || 'code'}
            </span>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => copyToClipboard(codeString, codeId)}
              className={`h-6 w-6 p-0 ${hoverBg} ${buttonText} transition-all duration-200`}
              title={isCopied ? "Copied!" : "Copy code"}
              disabled={isCopied} // ✅ Prevent multiple clicks during animation
            >
              {isCopied ? (
                <Check className="h-3 w-3 text-green-500 animate-pulse" />
              ) : (
                <Copy className="h-3 w-3" />
              )}
            </Button>
          </div>
          
          {/* Code block with theme-aware styling */}
          <SyntaxHighlighter
            style={syntaxTheme}
            language={language}
            PreTag="div"
            className="!mt-0 !mb-0 rounded-t-none rounded-b-lg"
            showLineNumbers={true}
            wrapLines={true}
            lineProps={{
              style: { display: 'block', width: 'fit-content' }
            }}
            customStyle={{
              margin: 0,
              borderTopLeftRadius: 0,
              borderTopRightRadius: 0,
            }}
            {...props}
          >
            {codeString}
          </SyntaxHighlighter>
        </div>
      ) : (
        <code 
          className="bg-muted px-1.5 py-0.5 rounded text-sm font-mono text-foreground" 
          {...props}
        >
          {children}
        </code>
      );
    },
    pre({ children }) {
      return <>{children}</>;
    }
  };

  return (
    <div className="relative flex-1 flex flex-col overflow-hidden">
      {/* Messages Area */}
      <ScrollArea className="flex-1 pb-40">
        <div className="flex justify-center px-6 py-6">
          <div className="w-3/5 space-y-8">
            {messages.map((message) => (
              <div key={message.id} className="flex space-x-4">
                {/* Only show user icon for user messages */}
                {message.role === 'user' && (
                  <div className="flex-shrink-0">
                    <div className="w-8 h-8 rounded-full bg-primary flex items-center justify-center">
                      <UserIcon className="w-4 h-4 text-primary-foreground" />
                    </div>
                  </div>
                )}
                
                <div className={`flex-1 min-w-0 ${message.role === 'assistant' ? 'ml-0' : ''}`}>
                  {/* Show username for user messages */}
                  {message.role === 'user' && (
                    <div className="flex items-center mb-2">
                      <span className="font-semibold text-sm text-foreground">
                        {user?.username || user?.name || 'You'}
                      </span>
                    </div>
                  )}
                  
                  <div className="prose prose-sm max-w-none dark:prose-invert prose-pre:p-0 prose-pre:bg-transparent">
                    {message.role === 'user' ? (
                      <div className="bg-muted/50 rounded-2xl px-4 py-3 text-sm">
                        <p className="whitespace-pre-wrap m-0">{message.content}</p>
                      </div>
                    ) : (
                      <div className="text-sm">
                        <div className="prose-code:bg-transparent prose-code:p-0 prose-code:text-current">
                          <ReactMarkdown components={markdownComponents}>
                            {message.content}
                          </ReactMarkdown>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))}
            
            {/* Loading state without bot icon */}
            {isLoading && (
              <div className="flex space-x-4">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center space-x-2 mb-2">
                    <span className="font-semibold text-sm">Assistant</span>
                    <Loader2 className="w-3 h-3 animate-spin text-muted-foreground" />
                  </div>
                  <div className="flex space-x-1">
                    <div className="w-2 h-2 bg-muted-foreground rounded-full animate-bounce" style={{animationDelay: '0ms'}}></div>
                    <div className="w-2 h-2 bg-muted-foreground rounded-full animate-bounce" style={{animationDelay: '150ms'}}></div>
                    <div className="w-2 h-2 bg-muted-foreground rounded-full animate-bounce" style={{animationDelay: '300ms'}}></div>
                  </div>
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        </div>
      </ScrollArea>

      {/* Use the ChatInput component with absolute positioning */}
      <div className="absolute bottom-5 left-0 right-0">
        <ChatInput
          message={message}
          setMessage={setMessage}
          onSend={onSend}
          onKeyPress={onKeyPress}
          isLoading={isLoading}
          selectedModel={selectedModel}
          onModelChange={onModelChange}
          onOpenSettings={onOpenSettings}
          hasApiKey={hasApiKey}
        />
      </div>
    </div>
  );
};

export default ChatMessages;
