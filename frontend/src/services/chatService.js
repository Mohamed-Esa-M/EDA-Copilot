// src/services/chatService.js
import { apiClient } from './apiClient';

class ChatService {
  async startNewChat(sessionId, chatData) {
    const response = await apiClient.post(`/${sessionId}/chat`, chatData);
    return response.data;
  }

  async sendMessage(sessionId, chatId, messageData) {
    const response = await apiClient.post(`/${sessionId}/chat/${chatId}`, messageData);
    return response.data;
  }

  async getChatMessages(sessionId, chatId, params = {}) {
    const { limit = 100, offset = 0 } = params;
    const response = await apiClient.get(`/${sessionId}/chat/${chatId}`, {
      params: { limit, offset }
    });
    return response.data;
  }

  async getChatHistory(sessionId, email, params = {}) {
    const response = await apiClient.post(`/${sessionId}/chat/history`, 
      { email }, 
      { params }
    );
    return response.data;
  }
}

export const chatService = new ChatService();
