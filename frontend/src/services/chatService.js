import { apiClient } from './apiClient';

export const chatService = {
  async startNewChat(sessionId, data) {
    if (!sessionId) {
      throw new Error('Invalid or missing session ID');
    }
    if (!apiClient) {
      console.error('apiClient is undefined in startNewChat');
      throw new Error('API client not initialized');
    }
    try {
      const response = await apiClient.post(`/${sessionId}/chat`, data);
      console.log('Start new chat response:', response.data);
      return response;
    } catch (error) {
      console.error('Start new chat error:', error);
      throw error;
    }
  },

  async getChatMessages(sessionId, chatId) {
    if (!apiClient) {
      console.error('apiClient is undefined in getChatMessages');
      throw new Error('API client not initialized');
    }
    try {
      const response = await apiClient.get(`/${sessionId}/chat/${chatId}`);
      return response;
    } catch (error) {
      console.error('Get chat messages error:', error);
      throw error;
    }
  },

  async sendMessage(sessionId, chatId, message) {
    if (!apiClient) {
      console.error('apiClient is undefined in sendMessage');
      throw new Error('API client not initialized');
    }
    try {
      const response = await apiClient.post(`/${sessionId}/chat/${chatId}`, message);
      return response;
    } catch (error) {
      console.error('Send message error:', error);
      throw error;
    }
  },

  async sendMessageStream(sessionId, chatId, message, onChunk) {
    if (!apiClient) {
      console.error('apiClient is undefined in sendMessageStream');
      throw new Error('API client not initialized');
    }
    try {
      const url = `${apiClient.defaults.baseURL}/${sessionId}/chat/${chatId}`;
      const eventSource = new EventSource(url);
      
      eventSource.onmessage = (event) => {
        if (event.data === '[DONE]') {
          eventSource.close();
          return;
        }
        const data = JSON.parse(event.data);
        onChunk(data);
      };

      eventSource.onerror = (error) => {
        console.error('SSE error:', error);
        eventSource.close();
        throw new Error('Streaming failed');
      };

      await apiClient.post(`/${sessionId}/chat/${chatId}`, message);
    } catch (error) {
      console.error('Send message stream error:', error);
      throw error;
    }
  },

  async getChatHistory(sessionId) {
    if (!apiClient) {
      console.error('apiClient is undefined in getChatHistory');
      throw new Error('API client not initialized');
    }
    try {
      const response = await apiClient.get(`/${sessionId}/chat/history`);
      return response;
    } catch (error) {
      console.error('Get chat history error:', error);
      throw error;
    }
  },

  async getAvailableModels(sessionId) {
    if (!sessionId) {
      throw new Error('Invalid or missing session ID');
    }
    if (!apiClient) {
      console.error('apiClient is undefined in getAvailableModels');
      throw new Error('API client not initialized');
    }
    try {
      const response = await apiClient.get(`/${sessionId}/chat/models`);
      console.log(response)
      const responseData = response || [];
      console.log('Get available models response:', responseData);
      return { data: responseData };
    } catch (error) {
      console.error('Get available models error:', error);
      console.error('Error response:', error.response);
      console.error('Error status:', error.response?.status);
      console.error('Error data:', error.response?.data);
      return { data: [] };
    }
  },
};