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

    table({ node, children, ...props }) {
      return (
        <div className="my-4 overflow-x-auto">
          <table
            className="w-full text-sm bg-background border-collapse"
            style={{ border: '1px solid hsl(var(--border))' }}
            {...props}
          >
            {children}
          </table>
        </div>
      );
    },

    thead({ node, children, ...props }) {
      return (
        <thead className="bg-muted" {...props}>
          {children}
        </thead>
      );
    },

    tbody({ node, children, ...props }) {
      return (
        <tbody {...props}>
          {children}
        </tbody>
      );
    },

    tr({ node, children, ...props }) {
      return (
        <tr className="transition-colors hover:bg-muted/50" {...props}>
          {children}
        </tr>
      );
    },

    th({ node, children, ...props }) {
      return (
        <th
          className="text-left text-xs font-bold uppercase tracking-wider text-muted-foreground bg-muted"
          style={{ 
            border: '1px solid hsl(var(--border))',
            padding: '12px 16px'
          }}
          {...props}
        >
          {children}
        </th>
      );
    },

    td({ node, children, ...props }) {
      const processContent = (content) => {
        if (typeof content === 'string') {
          const lines = content.split('\n');
          return lines.map((line, index) => {
            if (line.trim().startsWith('•') || line.trim().startsWith('-')) {
              const text = line.replace(/^[\s]*[•\-][\s]*/, '');
              return (
                <div key={index} className="flex items-start mb-1">
                  <span className="text-primary mr-2 text-sm flex-shrink-0 mt-0.5">•</span>
                  <span className="flex-1">{text}</span>
                </div>
              );
            }
            return line && <div key={index} className="mb-1">{line}</div>;
          }).filter(Boolean);
        }
        
        if (React.isValidElement(content)) {
          return content;
        }
        
        if (Array.isArray(content)) {
          return content.map((item, index) => {
            if (typeof item === 'string') {
              return processContent(item);
            }
            return <span key={index}>{item}</span>;
          });
        }
        
        return content;
      };

      return (
        <td
          className="text-sm align-top text-foreground bg-background"
          style={{ 
            border: '1px solid hsl(var(--border))',
            padding: '12px 16px'
          }}
          {...props}
        >
          {processContent(children)}
        </td>
      );
    },

    ul({ node, children, ...props }) {
      const parent = node?.parent;
      const isInTable = parent && (parent.type === 'tableCell' || parent.type === 'td');
      
      if (isInTable) {
        return <>{children}</>;
      }
      
      return <ul className="list-disc list-inside my-2 space-y-1" {...props}>{children}</ul>;
    },

    ol({ node, children, ...props }) {
      const parent = node?.parent;
      const isInTable = parent && (parent.type === 'tableCell' || parent.type === 'td');
      
      if (isInTable) {
        return <>{children}</>;
      }
      
      return <ol className="list-decimal list-inside my-2 space-y-1" {...props}>{children}</ol>;
    },

    li({ node, children, ...props }) {
      const parent = node?.parent;
      const isInTable = parent && (parent.type === 'tableCell' || parent.type === 'td');
      
      if (isInTable) {
        return (
          <div className="flex items-start mb-1">
            <span className="text-primary mr-2 text-sm flex-shrink-0 mt-0.5">•</span>
            <span className="flex-1">{children}</span>
          </div>
        );
      }
      
      return <li className="ml-2" {...props}>{children}</li>;
    },

    p({ node, children, ...props }) {
      const parent = node?.parent;
      const isInTable = parent && (parent.type === 'tableCell' || parent.type === 'td');
      
      if (isInTable) {
        return <span {...props}>{children}</span>;
      }
      
      return <p className="my-2 leading-relaxed" {...props}>{children}</p>;
    },

    h1({ node, children, ...props }) {
      return <h1 className="text-2xl font-bold my-4 text-foreground" {...props}>{children}</h1>;
    },

    h2({ node, children, ...props }) {
      return <h2 className="text-xl font-bold my-3 text-foreground" {...props}>{children}</h2>;
    },

    h3({ node, children, ...props }) {
      return <h3 className="text-lg font-bold my-2 text-foreground" {...props}>{children}</h3>;
    },

    blockquote({ node, children, ...props }) {
      return (
        <blockquote className="border-l-4 border-border pl-4 my-4 italic text-muted-foreground" {...props}>
          {children}
        </blockquote>
      );
    },

    a({ node, children, ...props }) {
      return (
        <a className="underline text-primary hover:text-primary/80" {...props}>
          {children}
        </a>
      );
    },

    strong({ node, children, ...props }) {
      return <strong className="font-semibold text-foreground" {...props}>{children}</strong>;
    },

    em({ node, children, ...props }) {
      return <em className="italic text-foreground" {...props}>{children}</em>;
    },

    hr({ node, ...props }) {
      return <hr className="my-4 border-t border-border" {...props} />;
    },

    div({ node, children, ...props }) {
      return <div className="my-2" {...props}>{children}</div>;
    },
  };

  const parseMarkdownWithTables = (markdown) => {
    let processed = markdown.replace(/<br>/g, '\n');
    processed = processed.replace(/\|\s*\n\s*•/g, '| •');
    processed = processed.replace(/\n\s*•/g, ' • ');
    processed = processed.replace(/\n\s*\|/g, '\n|');
    processed = processed.replace(/\|\s*\n/g, '|\n');
    processed = processed.replace(/\n\n+/g, '\n\n');
    return processed;
  };

  const handleMarkdownRender = (rawMarkdown) => {
    const processedMarkdown = parseMarkdownWithTables(rawMarkdown);
    
    return (
      <div className={`markdown-content ${isDark ? 'dark' : 'light'}`}>
        <ReactMarkdown 
          components={markdownComponents}
          remarkPlugins={[remarkGfm, remarkBreaks]}
        >
          {processedMarkdown}
        </ReactMarkdown>
      </div>
    );
  };

  return (
    <div className={`relative h-[80%] flex-1 flex flex-col ${className}`}>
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
                          {streamingMessage ? handleMarkdownRender(streamingMessage) : <></>}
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
