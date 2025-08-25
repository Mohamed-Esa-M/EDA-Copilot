import React, { createContext, useContext, useState, useCallback } from 'react';
import { chatService } from '../services/chatService';

const ChatContext = createContext();

export const ChatProvider = ({ children, sessionId }) => {
  const [messages, setMessages] = useState([]);
  const [chatHistory, setChatHistory] = useState([]);
  const [availableModels, setAvailableModels] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const startNewChat = useCallback(async (data) => {
    if (!sessionId) {
      console.error('chatContext.jsx: Missing sessionId for startNewChat');
      throw new Error('Session ID is required');
    }
    setLoading(true);
    try {
      console.log('chatContext.jsx: Starting new chat', { sessionId, data });
      const response = await chatService.startNewChat(sessionId, data);
      setMessages([]);
      const updatedHistory = await chatService.getChatHistory(sessionId);
      setChatHistory(updatedHistory);
      console.log('chatContext.jsx: New chat created', response);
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

 const getChatMessages = useCallback(async (chatId, targetSessionId) => {
  // Validate inputs before proceeding
  if (!targetSessionId) {
    console.error('chatContext.jsx: Missing sessionId for getChatMessages', { chatId, targetSessionId });
    throw new Error('Session ID is required');
  }
  if (!chatId) {
    console.error('chatContext.jsx: Missing chatId for getChatMessages', { chatId, targetSessionId });
    throw new Error('Chat ID is required');
  }
  
  // Additional validation to ensure they are not empty strings
  if (!String(targetSessionId).trim()) {
    console.error('chatContext.jsx: Empty sessionId for getChatMessages', { chatId, targetSessionId });
    throw new Error('Session ID cannot be empty');
  }
  if (!String(chatId).trim()) {
    console.error('chatContext.jsx: Empty chatId for getChatMessages', { chatId, targetSessionId });
    throw new Error('Chat ID cannot be empty');
  }
  
  setLoading(true);
  try {
    console.log('chatContext.jsx: Fetching messages', { sessionId: targetSessionId, chatId });
    const response = await chatService.getChatMessages(targetSessionId, chatId);
    const messagesArray = Array.isArray(response.messages) ? response.messages : [];
    setMessages(messagesArray);
    console.log('chatContext.jsx: Messages fetched', messagesArray);
    return response;
  } catch (err) {
    console.error('chatContext.jsx: Failed to fetch messages', {
      message: err.message,
      response: err.response,
      chatId,
      targetSessionId
    });
    setError(err.message);
    throw err;
  } finally {
    setLoading(false);
  }
}, []);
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
      const chat = chatHistory.find(c => c.chat_id === chatId);
      const targetSessionId = chat ? chat.session_id || sessionId : sessionId;
      const response = await chatService.sendMessage(targetSessionId, chatId, message);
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
  }, [sessionId, chatHistory]);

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
      setAvailableModels(models);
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
    messages,
    setMessages,
    chatHistory,
    availableModels,
    loading,
    error,
    startNewChat,
    fetchChatHistory,
    getChatMessages,
    getAvailableModels,
    sendMessage,
  };

  console.log('chatContext.jsx: Providing context value:', {
    messages: Array.isArray(messages) ? messages : 'Not an array',
    chatHistory: Array.isArray(chatHistory) ? chatHistory : 'Not an array',
    availableModels: Array.isArray(availableModels) ? availableModels : 'Not an array',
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