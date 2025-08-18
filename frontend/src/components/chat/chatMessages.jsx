import React, { useEffect, useRef, useState, useCallback } from 'react';
import { ScrollArea } from '../ui/scroll-area';
import { User as UserIcon, Loader2, Copy, Check } from 'lucide-react';
import { Button } from '../ui/button';
import ReactMarkdown from 'react-markdown';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { oneDark, oneLight } from 'react-syntax-highlighter/dist/esm/styles/prism';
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
  selectedModel = 'mistral',
  onModelChange,
  onOpenSettings,
  hasApiKey = false,
  availableModels = [],
  className,
}) => {
  const messagesEndRef = useRef(null);
  const [copiedStates, setCopiedStates] = useState({});
  const { theme } = useTheme();

  // Log messages prop to debug
  console.log('ChatMessages.jsx: Received messages:', {
    messages,
    isArray: Array.isArray(messages),
    length: Array.isArray(messages) ? messages.length : 'N/A'
  });

  // Ensure messages is an array
  const messagesArray = Array.isArray(messages) ? messages : [];

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messagesArray, scrollToBottom]);

  const copyToClipboard = useCallback(async (text, codeId) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedStates((prev) => ({ ...prev, [codeId]: true }));
      setTimeout(() => {
        setCopiedStates((prev) => ({ ...prev, [codeId]: false }));
      }, 2000);
    } catch (err) {
      console.error('ChatMessages.jsx: Failed to copy text:', err);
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
          setCopiedStates((prev) => ({ ...prev, [codeId]: true }));
          setTimeout(() => {
            setCopiedStates((prev) => ({ ...prev, [codeId]: false }));
          }, 2000);
        }
      } catch (fallbackErr) {
        console.error('ChatMessages.jsx: Fallback copy failed:', fallbackErr);
      }
    }
  }, []);

  const isDark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  const syntaxTheme = isDark ? oneDark : oneLight;
  const headerBg = isDark ? 'bg-[#1e1e1e]' : 'bg-gray-100';
  const headerText = isDark ? 'text-gray-300' : 'text-gray-700';
  const borderColor = isDark ? 'border-gray-600' : 'border-gray-300';
  const hoverBg = isDark ? 'hover:bg-gray-700' : 'hover:bg-gray-200';
  const buttonText = isDark ? 'text-gray-300 hover:text-white' : 'text-gray-600 hover:text-gray-900';

  const markdownComponents = {
    code({ node, inline, className, children, ...props }) {
      const match = /language-(\w+)/.exec(className || '');
      const language = match ? match[1] : '';
      const codeString = String(children).replace(/\n$/, '');
      const codeId = `code-${btoa(codeString.substring(0, 20)).replace(/[^a-zA-Z0-9]/g, '')}-${codeString.length}`;
      const isCopied = Boolean(copiedStates[codeId]);

      return !inline && match ? (
        <div className="relative my-4">
          <div className={`flex items-center justify-between ${headerBg} ${headerText} px-4 py-2 rounded-t-lg border-b ${borderColor}`}>
            <span className="text-xs font-mono uppercase tracking-wide">{language || 'code'}</span>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => copyToClipboard(codeString, codeId)}
              className={`h-6 w-6 p-0 ${hoverBg} ${buttonText} transition-all duration-200`}
              title={isCopied ? 'Copied' : 'Copy code'}
              disabled={isCopied}
            >
              {isCopied ? <Check className="h-3 w-3 text-green-500 animate-pulse" /> : <Copy className="h-3 w-3" />}
            </Button>
          </div>
          <SyntaxHighlighter
            style={syntaxTheme}
            language={language}
            PreTag="div"
            className="!mt-0 !mb-0 rounded-t-none rounded-b-lg"
            showLineNumbers={true}
            wrapLines={true}
            lineProps={{ style: { display: 'block', width: 'fit-content' } }}
            customStyle={{ margin: 0, borderTopLeftRadius: 0, borderTopRightRadius: 0 }}
            {...props}
          >
            {codeString}
          </SyntaxHighlighter>
        </div>
      ) : (
        <code className="bg-muted px-1.5 py-0.5 rounded text-sm font-mono text-foreground" {...props}>
          {children}
        </code>
      );
    },
    pre({ children }) {
      return <>{children}</>;
    }
  };

  return (
    <div className={`relative flex-1 flex flex-col ${className}`}>
      <ScrollArea className="flex-1 w-full">
        <div className="px-6 py-6 max-w-3xl mx-auto">
          {messagesArray.length === 0 && !isLoading ? (
            <div className="flex justify-center p-4 text-muted-foreground">No messages yet.</div>
          ) : (
            messagesArray.map((message, index) => (
              <div key={`${message.message_id}-${index}`} className="flex space-x-4 mb-8">
                {message.message_role === 'user' && (
                  <div className="flex-shrink-0">
                    <div className="w-8 h-8 rounded-full bg-primary flex items-center justify-center">
                      <UserIcon className="w-4 h-4 text-primary-foreground" />
                    </div>
                  </div>
                )}
                <div className={`flex-1 min-w-0 ${message.message_role === 'assistant' ? 'ml-12' : ''}`}>
                  {message.message_role === 'user' && (
                    <div className="flex items-center mb-2">
                      <span className="font-semibold text-sm text-foreground">
                        {user?.username || user?.name || 'You'}
                      </span>
                    </div>
                  )}
                  <div className="prose prose-sm max-w-none dark:prose-invert prose-pre:p-0 prose-pre:bg-transparent">
                    {message.message_role === 'user' ? (
                      <div className="bg-muted rounded-2xl px-4 py-3 text-sm">
                        <p className="whitespace-pre-wrap m-0">{message.message_text}</p>
                      </div>
                    ) : (
                      <div className="text-sm">
                        <div className="prose-code:bg-transparent prose-code:p-0 prose-code:text-current">
                          <ReactMarkdown components={markdownComponents}>{message.message_text}</ReactMarkdown>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))
          )}
          {isLoading && (
            <div className="flex space-x-4 mb-8">
              <div className="flex-1 min-w-0 ml-12">
                <div className="flex items-center space-x-2 mb-2">
                  <span className="font-semibold text-sm">Assistant</span>
                  <Loader2 className="w-3 h-3 animate-spin text-muted-foreground" />
                </div>
                <div className="flex space-x-1">
                  <div className="w-2 h-2 bg-muted-foreground rounded-full animate-bounce" style={{ animationDelay: '0ms' }}></div>
                  <div className="w-2 h-2 bg-muted-foreground rounded-full animate-bounce" style={{ animationDelay: '150ms' }}></div>
                  <div className="w-2 h-2 bg-muted-foreground rounded-full animate-bounce" style={{ animationDelay: '300ms' }}></div>
                </div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>
      </ScrollArea>
   
    </div>
  );
};

export default ChatMessages;