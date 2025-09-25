import React, { useRef, useState, useCallback, useEffect, useMemo } from 'react';
import { ScrollArea } from '../ui/scroll-area';
import { User as UserIcon, Loader2, Copy, Check } from 'lucide-react';
import { Button } from '../ui/button';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkBreaks from 'remark-breaks';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { oneDark, oneLight } from 'react-syntax-highlighter/dist/esm/styles/prism';
import { useTheme } from '../../contexts/themeContext';
import { toast } from 'react-toastify';

const generateSafeId = (str) => {
  let hash = 0;
  for (let i = 0; i < str.length; i++) {
    hash = ((hash << 5) - hash + str.charCodeAt(i)) & 0x7fffffff;
  }
  return `code-${hash}-${str.length}`;
};

const UpfProgressLog = ({ logs, onFetchChatHistory }) => {
  const latestLog = logs[logs.length - 1];
  const isFinished = latestLog && (latestLog.run_status === 'finished' || latestLog.run_status === 'error');
  const hasFetchedRef = useRef(false); // Track if fetch has been triggered for the current completion
  const lastLogIdRef = useRef(null); // Track the latest log ID to detect new logs
  const logsEndRef = useRef(null); // Reference to the end of the logs list

  // Debug logs to track prop updates
  useEffect(() => {
    console.log('[UpfProgressLog] Logs updated:', {
      logCount: logs.length,
      latestLog: latestLog,
      isFinished: isFinished,
      hasFetched: hasFetchedRef.current,
    });
  }, [logs, isFinished]);

  // Handle automatic fetch on completion
  useEffect(() => {
    if (isFinished && !hasFetchedRef.current && latestLog?.id !== lastLogIdRef.current) {
      const fetchHistory = async () => {
        try {
          console.log('[UpfProgressLog] Automatically fetching chat history on process completion', {
            run_status: latestLog.run_status,
            logId: latestLog.id,
          });
          await onFetchChatHistory();
          toast.success('Chat history refreshed automatically');
          hasFetchedRef.current = true; // Mark as fetched
          lastLogIdRef.current = latestLog.id; // Update last log ID
        } catch (error) {
          console.error('[UpfProgressLog] Failed to fetch chat history automatically:', error);
          toast.error('Failed to refresh chat history');
        }
      };

      fetchHistory();
    }
  }, [isFinished, onFetchChatHistory, logs]);

  // Reset hasFetchedRef when a new process starts (based on first log's timestamp or ID)
  useEffect(() => {
    if (logs.length > 0) {
      console.log('[UpfProgressLog] Resetting fetch state for new process', {
        firstLogId: logs[0]?.id,
        firstLogTimestamp: logs[0]?.timestamp,
      });
      hasFetchedRef.current = false;
      lastLogIdRef.current = null;
    }
  }, [logs[0]?.id, logs[0]?.timestamp]);

  // Scroll to bottom when logs update
  useEffect(() => {
    logsEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [logs]);

  const handleFinishClick = async () => {
    try {
      console.log('[UpfProgressLog] Fetching chat history on Finish click');
      await onFetchChatHistory();
      toast.success('Chat history refreshed');
      hasFetchedRef.current = true; // Prevent re-fetching
      lastLogIdRef.current = latestLog?.id; // Update last log ID
    } catch (error) {
      console.error('[UpfProgressLog] Failed to fetch chat history on click:', error);
      toast.error('Failed to refresh chat history');
    }
  };

  return (
    <div className="my-4 p-4 bg-muted rounded-lg" style={{ height: '200px' }}>
      <div className="flex justify-between items-center mb-2">
        <h3 className="font-semibold">UPF Progress Logs</h3>
        {isFinished && (
          <Button
            variant="outline"
            size="sm"
            onClick={handleFinishClick}
            className="text-sm"
          >
            Finish
          </Button>
        )}
      </div>
      <ScrollArea className="h-[150px]">
        <ul className="space-y-2">
          {logs.map((log, index) => (
            <li key={log.id || `log-${index}`} className="text-sm">
              <span className="text-muted-foreground">[{new Date(log.timestamp).toLocaleTimeString()}] </span>
              {log.message || `Status: ${log.run_status || 'update'}`}
            </li>
          ))}
          <div ref={logsEndRef} />
        </ul>
      </ScrollArea>
    </div>
  );
};

const MessageItem = React.memo(function MessageItem({ message, user, handleMarkdownRender }) {
  return (
    <div className="flex space-x-4 mb-8">
      {message.message_role === 'user' && (
        <div className="flex-shrink-0">
          <div className="w-8 h-8 rounded-full bg-primary flex items-center justify-center">
            <UserIcon className="w-4 h-4 text-primary-foreground" />
          </div>
        </div>
      )}
      <div className={`flex-1 min-w-0 ${message.message_role === 'Copilot' ? 'ml-12' : ''}`}>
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
                <span className="font-semibold text-sm text-foreground">Copilot</span>
              </div>
              <div className="markdown-wrapper">
                {handleMarkdownRender(message.message_text)}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
});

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
  upfProgressLogs = [],
  fetchChatHistory,
}) => {
  const messagesEndRef = useRef(null);
  const [copiedStates, setCopiedStates] = useState({});
  const { theme } = useTheme();

  const messagesArray = Array.isArray(messages) ? messages : [];

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'auto' });
  }, []);

  // Debounce streaming UI updates to ~10 fps (100ms)
  const [debouncedStreamingMessage, setDebouncedStreamingMessage] = useState('');
  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedStreamingMessage(streamingMessage);
    }, 100);
    return () => clearTimeout(t);
  }, [streamingMessage]);

  useEffect(() => {
    scrollToBottom();
  }, [messagesArray, debouncedStreamingMessage, scrollToBottom]);

  const copyToClipboard = useCallback(async (text, codeId) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedStates((prev) => {
        const next = { ...prev, [codeId]: true };
        if (Object.keys(next).length > 40) {
          const keys = Object.keys(next).slice(-20);
          const pruned = {};
          keys.forEach((k) => (pruned[k] = next[k]));
          return pruned;
        }
        return next;
      });
      setTimeout(() => {
        setCopiedStates((prev) => ({ ...prev, [codeId]: false }));
      }, 2000);
    } catch (err) {
      console.error('Copy failed:', err);
    }
  }, []);

  const isDark =
    theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
  const syntaxTheme = isDark ? oneDark : oneLight;

  const markdownComponents = useMemo(
    () => ({
      code({ inline, className, children, ...props }) {
        const match = /language-(\w+)/.exec(className || '');
        const language = match ? match[1] : '';
        const codeString = String(children).replace(/\n$/, '');
        const codeId = generateSafeId(codeString.substring(0, 20));
        const isCopied = Boolean(copiedStates[codeId]);
        return !inline && match ? (
          <div className="relative my-4">
            <div className="flex items-center justify-between px-4 py-2 rounded-t-lg border-b bg-muted text-muted-foreground border-border">
              <span className="text-xs font-mono uppercase tracking-wide">{language || 'code'}</span>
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
            <div className="space-y-1">{children}</div>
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
        return (
          <p className="leading-relaxed my-2" {...props}>
            {children}
          </p>
        );
      },
    }),
    [copiedStates, syntaxTheme, copyToClipboard]
  );

  const handleMarkdownRender = useCallback(
    (rawMarkdown) => {
      if (!rawMarkdown) return null;

      const processed = rawMarkdown
        .replace(/\n\s*\|\s*/g, '\n|')
        .replace(/\|\s*\n\s*\|/g, '|\n|')
        .replace(/(\|[^|\n]+\|)\s*\n\s*(\|[^|\n]+\|)/g, '$1\n$2')
        .trim();

      return (
        <div className="prose prose-sm max-w-none dark:prose-invert">
          <ReactMarkdown components={markdownComponents} remarkPlugins={[remarkGfm, remarkBreaks]}>
            {processed}
          </ReactMarkdown>
        </div>
      );
    },
    [markdownComponents]
  );

 return (
    <div className={`relative pb-[10rem] flex-1 flex flex-col ${className}`}>
      <ScrollArea className="flex-1 w-full">
        <div className="px-6 py-6 max-w-4xl mx-auto">
          {messagesArray.length === 0 && !isLoading && !isStreaming ? (
            <div className="flex justify-center p-4 text-muted-foreground">No messages yet.</div>
          ) : (
            <>
              {messagesArray.map((message) => (
                <MessageItem
                  key={message.message_id}
                  message={message}
                  user={user}
                  handleMarkdownRender={handleMarkdownRender}
                />
              ))}

              {(isStreaming || debouncedStreamingMessage) && (
                <div className="flex space-x-4 mb-8">
                  <div className="flex-1 min-w-0 ml-12">
                    <div className="flex items-center space-x-2 mb-2">
                      <span className="font-semibold text-sm text-foreground">Copilot</span>
                      {isStreaming && <Loader2 className="w-3 h-3 animate-spin text-muted-foreground" />}
                    </div>
                    <div className="max-w-none text-sm markdown-wrapper">
                      {debouncedStreamingMessage ? (
                        handleMarkdownRender(debouncedStreamingMessage)
                      ) : (
                        <div className="text-muted-foreground">Waiting for response...</div>
                      )}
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
                  <span className="font-semibold text-sm text-foreground">Copilot</span>
                  <Loader2 className="w-3 h-3 animate-spin text-muted-foreground" />
                </div>
                <div className="text-muted-foreground">Loading...</div>
              </div>
            </div>
          )}
          {upfProgressLogs.length > 0 && <UpfProgressLog logs={upfProgressLogs} onFetchChatHistory={fetchChatHistory} />}
          <div ref={messagesEndRef} />
        </div>
      </ScrollArea>
    </div>
  );
};

export default ChatMessages;