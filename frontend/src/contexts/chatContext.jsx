import React, { createContext, useContext, useState, useCallback } from 'react';
import { chatService } from '../services/chatService';

const ChatContext = createContext();

export const ChatProvider = ({ sessionId, children }) => {
  const [currentChatId, setCurrentChatId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [chatHistory, setChatHistory] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const startNewChat = useCallback(async (data) => {
    if (!sessionId) {
      const errorMessage = 'Invalid or missing session ID';
      setError(errorMessage);
      throw new Error(errorMessage);
    }
    setLoading(true);
    setError(null);
    try {
      const response = await chatService.startNewChat(sessionId, data);
      setCurrentChatId(response.chat_id);
      setMessages([]);
      setChatHistory((prev) => [response, ...prev]);
      return response;
    } catch (error) {
      const errorMessage = error.response?.data?.detail || error.message || 'Failed to start new chat';
      setError(errorMessage);
      throw new Error(errorMessage);
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  const fetchMessages = useCallback(async (chatId, newMessage = null) => {
    if (!sessionId || !chatId) {
      const errorMessage = 'Invalid session or chat ID';
      setError(errorMessage);
      throw new Error(errorMessage);
    }
    setLoading(true);
    setError(null);
    try {
      if (newMessage) {
        await chatService.sendMessage(sessionId, chatId, newMessage);
      }
      const response = await chatService.getChatMessages(sessionId, chatId);
      setMessages(response.messages);
      setCurrentChatId(chatId);
    } catch (error) {
      const errorMessage = error.response?.data?.detail || error.message || 'Failed to fetch messages';
      setError(errorMessage);
      throw new Error(errorMessage);
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  const fetchChatHistory = useCallback(async () => {
    if (!sessionId) {
      const errorMessage = 'Invalid or missing session ID';
      setError(errorMessage);
      throw new Error(errorMessage);
    }
    setLoading(true);
    setError(null);
    try {
      const response = await chatService.getChatHistory(sessionId);
      setChatHistory(response);
    } catch (error) {
      const errorMessage = error.response?.data?.detail || error.message || 'Failed to fetch chat history';
      setError(errorMessage);
      throw new Error(errorMessage);
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  const clearChatContext = useCallback(() => {
    setCurrentChatId(null);
    setMessages([]);
    setChatHistory([]);
    setError(null);
    setLoading(false);
  }, []);

  return (
    <ChatContext.Provider
      value={{
        currentChatId,
        messages,
        chatHistory,
        loading,
        error,
        startNewChat,
        fetchMessages,
        fetchChatHistory,
        clearChatContext
      }}
    >
      {children}
    </ChatContext.Provider>
  );
};

export const useChat = () => {
  const context = useContext(ChatContext);
  if (!context) {
    throw new Error('useChat must be used within a ChatProvider');
  }
  return context;
};