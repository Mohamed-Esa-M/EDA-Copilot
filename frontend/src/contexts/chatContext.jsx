import React, { createContext, useContext, useState, useCallback } from 'react';
import { chatService } from '../services/chatService';

const ChatContext = createContext();

export const ChatProvider = ({ children, sessionId }) => {
  const [currentChatId, setCurrentChatId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [chatHistory, setChatHistory] = useState([]);
  const [availableModels, setAvailableModels] = useState([]); // New state for models
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const startNewChat = useCallback(async (data) => {
    if (!sessionId) {
      throw new Error('Session ID is required');
    }
    setLoading(true);
    try {
      const response = await chatService.startNewChat(sessionId, data);
      setCurrentChatId(response.chat_id);
      setMessages([]);
      const updatedHistory = await chatService.getChatHistory(sessionId);
      setChatHistory(updatedHistory);
      return response;
    } catch (err) {
      console.error('chatContext.jsx: Failed to start new chat', {
        message: err.message,
        response: err.response
      });
      setError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  const fetchChatHistory = useCallback(async () => {
    if (!sessionId) {
      console.error('chatContext.jsx: Missing sessionId for fetchChatHistory');
      return [];
    }
    setLoading(true);
    try {
      console.log('chatContext.jsx: Fetching chat history', { sessionId });
      const history = await chatService.getChatHistory(sessionId);
      console.log('chatContext.jsx: Chat history fetched', history);
      setChatHistory(history);
      if (history.length > 0) {
        const latestChat = history.reduce((latest, current) =>
          new Date(latest.created_at) > new Date(current.created_at) ? latest : current
        );
        setCurrentChatId(latestChat.chat_id);
        const messages = await chatService.getChatMessages(sessionId, latestChat.chat_id);
        setMessages(Array.isArray(messages.messages) ? messages.messages : []);
      }
      return history;
    } catch (err) {
      console.error('chatContext.jsx: Failed to fetch chat history', {
        message: err.message,
        response: err.response
      });
      setError(err.message);
      return [];
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  const getChatMessages = useCallback(async (chatId) => {
    if (!sessionId) {
      console.error('chatContext.jsx: Missing sessionId for getChatMessages');
      throw new Error('Session ID is required');
    }
    if (!chatId) {
      console.error('chatContext.jsx: Missing chatId for getChatMessages');
      throw new Error('Chat ID is required');
    }
    setLoading(true);
    try {
      console.log('chatContext.jsx: Fetching messages', { sessionId, chatId });
      const response = await chatService.getChatMessages(sessionId, chatId);
      const messagesArray = Array.isArray(response.messages) ? response.messages : [];
      setMessages(messagesArray);
      setCurrentChatId(chatId);
      console.log('chatContext.jsx: Messages fetched', messagesArray);
      return response;
    } catch (err) {
      console.error('chatContext.jsx: Failed to fetch messages', {
        message: err.message,
        response: err.response
      });
      setError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  const sendMessage = useCallback(async (chatId, message) => {
    if (!sessionId) {
      console.error('chatContext.jsx: Missing sessionId for sendMessage');
      throw new Error('Session ID is required');
    }
    if (!chatId) {
      console.error('chatContext.jsx: Missing chatId for sendMessage');
      throw new Error('Chat ID is required');
    }
    setLoading(true);
    try {
      console.log('chatContext.jsx: Sending message', { sessionId, chatId, message });
      const response = await chatService.sendMessage(sessionId, chatId, message);
      setMessages((prev) => [...prev, response]);
      const updatedHistory = await chatService.getChatHistory(sessionId);
      setChatHistory(updatedHistory);
      console.log('chatContext.jsx: Message sent', response);
      return response;
    } catch (err) {
      console.error('chatContext.jsx: Failed to send message', {
        message: err.message,
        response: err.response
      });
      setError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  const getAvailableModels = useCallback(async () => {
    if (!sessionId) {
      console.error('chatContext.jsx: Missing sessionId for getAvailableModels');
      throw new Error('Session ID is required');
    }
    setLoading(true);
    try {
      console.log('chatContext.jsx: Fetching available models', { sessionId });
      const models = await chatService.getAvailableModels(sessionId);
      console.log('chatContext.jsx: Available models fetched', { models });
      setAvailableModels(models); // Update the state with fetched models
      return models;
    } catch (err) {
      console.error('chatContext.jsx: Failed to fetch available models', {
        message: err.message,
        response: err.response
      });
      setError(err.message);
      return [];
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  const value = {
    currentChatId,
    setCurrentChatId,
    messages,
    setMessages,
    chatHistory,
    availableModels, // Expose the models state
    loading,
    error,
    startNewChat,
    fetchChatHistory,
    getChatMessages,
    getAvailableModels,
    sendMessage,
  };

  console.log('chatContext.jsx: Providing context value:', {
    currentChatId,
    messages: Array.isArray(messages) ? messages : 'Not an array',
    chatHistory: Array.isArray(chatHistory) ? chatHistory : 'Not an array',
    availableModels: Array.isArray(availableModels) ? availableModels : 'Not an array', // Log the models
    loading,
    error,
    startNewChat: typeof startNewChat,
    fetchChatHistory: typeof fetchChatHistory,
    getChatMessages: typeof getChatMessages,
    getAvailableModels: typeof getAvailableModels,
    sendMessage: typeof sendMessage
  });

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
};

export const useChat = () => {
  const context = useContext(ChatContext);
  if (!context) {
    throw new Error('useChat must be used within a ChatProvider');
  }
  return context;
};