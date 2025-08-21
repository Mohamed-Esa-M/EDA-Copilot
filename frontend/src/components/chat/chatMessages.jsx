import React, { useRef, useState, useCallback, useEffect } from 'react';
import { ScrollArea } from '../ui/scroll-area';
import { User as UserIcon, Loader2, Copy, Check } from 'lucide-react';
import { Button } from '../ui/button';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkBreaks from 'remark-breaks';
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
  streamingMessage = '',
  isStreaming = false,
}) => {
  const messagesEndRef = useRef(null);
  const [copiedStates, setCopiedStates] = useState({});
  const { theme } = useTheme();

  const messagesArray = Array.isArray(messages) ? messages : [];
  
  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'auto' });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messagesArray, streamingMessage, scrollToBottom]);

  const copyToClipboard = useCallback(async (text, codeId) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedStates((prev) => ({ ...prev, [codeId]: true }));
      setTimeout(() => {
        setCopiedStates((prev) => ({ ...prev, [codeId]: false }));
      }, 2000);
    } catch (err) {
      console.error('ChatMessages.jsx: Failed to copy text:', err);
    }
  }, []);

  const isDark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  const syntaxTheme = isDark ? oneDark : oneLight;

  const markdownComponents = {
    code({ node, inline, className, children, ...props }) {
      const match = /language-(\w+)/.exec(className || '');
      const language = match ? match[1] : '';
      const codeString = String(children).replace(/\n$/, '');
      const codeId = `code-${btoa(codeString.substring(0, 20)).replace(/[^a-zA-Z0-9]/g, '')}-${codeString.length}`;
      const isCopied = Boolean(copiedStates[codeId]);

      return !inline && match ? (
        <div className="relative my-4">
          <div className="flex items-center justify-between px-4 py-2 rounded-t-lg border-b bg-muted text-muted-foreground border-border">
            <span className="text-xs font-mono uppercase tracking-wide">
              {language || 'code'}
            </span>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => copyToClipboard(codeString, codeId)}
              className="h-6 w-6 p-0 transition-all duration-200 hover:bg-accent"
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
        <code className="px-1.5 py-0.5 rounded text-sm font-mono bg-muted text-foreground" {...props}>
          {children}
        </code>
      );
    },

    pre({ children }) {
      return <>{children}</>;
    },

    table({ children, ...props }) {
      return (
        <div className="my-6 overflow-x-auto rounded-lg border border-border">
          <table className="w-full border-collapse bg-background" {...props}>
            {children}
          </table>
        </div>
      );
    },

    thead({ children, ...props }) {
      return (
        <thead className="bg-muted/50" {...props}>
          {children}
        </thead>
      );
    },

    tr({ children, ...props }) {
      return (
        <tr className="border-b border-border hover:bg-muted/30 transition-colors" {...props}>
          {children}
        </tr>
      );
    },

    th({ children, ...props }) {
      return (
        <th className="text-left font-semibold text-foreground px-4 py-3 border-r border-border last:border-r-0" {...props}>
          {children}
        </th>
      );
    },

    td({ children, ...props }) {
      return (
        <td className="px-4 py-3 border-r border-border last:border-r-0 align-top" {...props}>
          <div className="space-y-1">
            {children}
          </div>
        </td>
      );
    },

    ul({ children, ...props }) {
      return (
        <ul className="space-y-1 my-2" {...props}>
          {children}
        </ul>
      );
    },

    ol({ children, ...props }) {
      return (
        <ol className="space-y-1 my-2" {...props}>
          {children}
        </ol>
      );
    },

    li({ children, ...props }) {
      return (
        <li className="flex items-start space-x-2" {...props}>
          <span className="text-primary mt-1.5 text-xs">•</span>
          <span className="flex-1">{children}</span>
        </li>
      );
    },

    p({ children, ...props }) {
      return <p className="leading-relaxed my-2" {...props}>{children}</p>;
    },
  };

  const handleMarkdownRender = useCallback((rawMarkdown) => {
    if (!rawMarkdown) return null;
    
    // Process markdown for better table and list rendering
    let processed = rawMarkdown
      .replace(/\n\s*\|\s*/g, '\n|') // Clean table formatting
      .replace(/\|\s*\n\s*\|/g, '|\n|') // Fix table row breaks
      .replace(/(\|[^|\n]+\|)\s*\n\s*(\|[^|\n]+\|)/g, '$1\n$2') // Clean table spacing
      .trim();
    
    return (
      <div className="prose prose-sm max-w-none dark:prose-invert">
        <ReactMarkdown 
          components={markdownComponents}
          remarkPlugins={[remarkGfm, remarkBreaks]}
        >
          {processed}
        </ReactMarkdown>
      </div>
    );
  }, [markdownComponents, isDark]);

  return (
    <div className={`relative h-[78%] flex-1 flex flex-col ${className}`}>
      <ScrollArea className="flex-1 w-full">
        <div className="px-6 py-6 max-w-4xl mx-auto">
          {messagesArray.length === 0 && !isLoading && !isStreaming ? (
            <div className="flex justify-center p-4 text-muted-foreground">
              No messages yet.
            </div>
          ) : (
            <>
              {messagesArray.map((message, index) => (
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
                    <div className="max-w-none">
                      {message.message_role === 'user' ? (
                        <div className="bg-muted rounded-2xl px-4 py-3 text-sm">
                          <p className="whitespace-pre-wrap m-0 text-foreground">{message.message_text}</p>
                        </div>
                      ) : (
                        <div className="text-sm">
                          <div className="mb-2">
                            <span className="font-semibold text-sm text-foreground">Assistant</span>
                          </div>
                          <div className="markdown-wrapper">
                            {handleMarkdownRender(message.message_text)}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              ))}
              
              {(isStreaming || streamingMessage) && (
                <div className="flex space-x-4 mb-8">
                  <div className="flex-1 min-w-0 ml-12">
                    <div className="flex items-center space-x-2 mb-2">
                      <span className="font-semibold text-sm text-foreground">Assistant</span>
                      {isStreaming && <Loader2 className="w-3 h-3 animate-spin text-muted-foreground" />}
                    </div>
                    <div className="max-w-none">
                      <div className="text-sm">
                        <div className="markdown-wrapper">
                          {streamingMessage && handleMarkdownRender(streamingMessage)}
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </>
          )}
          
          {isLoading && !isStreaming && (
            <div className="flex space-x-4 mb-8">
              <div className="flex-1 min-w-0 ml-12">
                <div className="flex items-center space-x-2 mb-2">
                  <span className="font-semibold text-sm text-foreground">Assistant</span>
                  <Loader2 className="w-3 h-3 animate-spin text-muted-foreground" />
                </div>
                <div className="flex space-x-1"></div>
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