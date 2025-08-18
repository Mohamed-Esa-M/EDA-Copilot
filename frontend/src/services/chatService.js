import { COOKIE_NAMES } from '../utils/constant';
import { getCookieValue } from '../utils/storageUtils';
import { apiClient } from './apiClient';

export const chatService = {
  async startNewChat(sessionId, data) {
    if (!sessionId) {
      console.error('startNewChat: Invalid or missing session ID');
      throw new Error('Invalid or missing session ID');
    }
    if (!apiClient) {
      console.error('startNewChat: apiClient is undefined');
      throw new Error('API client not initialized');
    }
    try {
      console.log('startNewChat: Sending request', { sessionId, data });
      const response = await apiClient.post(`/${sessionId}/chat`, data);
      console.log('startNewChat: Response received', response);
      return response;
    } catch (error) {
      console.error('startNewChat: Error', {
        message: error.message,
        status: error.status,
        response: error.response
      });
      throw error;
    }
  },

  async getChatMessages(sessionId, chatId) {
    if (!apiClient) {
      console.error('getChatMessages: apiClient is undefined');
      throw new Error('API client not initialized');
    }
    try {
      console.log('getChatMessages: Sending request', { sessionId, chatId });
      const response = await apiClient.get(`/${sessionId}/chat/${chatId}`);
      console.log('getChatMessages: Response received', response);
      return response;
    } catch (error) {
      console.error('getChatMessages: Error', {
        message: error.message,
        status: error.status,
        response: error.response
      });
      throw error;
    }
  },

  async sendMessage(sessionId, chatId, message) {
    if (!apiClient) {
      console.error('sendMessage: apiClient is undefined');
      throw new Error('API client not initialized');
    }
    try {
      console.log('sendMessage: Sending request', { sessionId, chatId, message });
      const response = await apiClient.post(`/${sessionId}/chat/${chatId}`, message);
      console.log('sendMessage: Response received', response);
      return response;
    } catch (error) {
      console.error('sendMessage: Error', {
        message: error.message,
        status: error.status,
        response: error.response
      });
      throw error;
    }
  },

  async sendMessageStream(sessionId, chatId, message, onChunk, onComplete, onError) {
    try {
      // Get token directly from cookies
      const token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
      if (!token) {
        console.error('sendMessageStream: No access token available');
        throw new Error('No access token available');
      }

      const url = `${apiClient.baseURL}/${sessionId}/chat/${chatId}`;
      console.log('sendMessageStream: Direct fetch request', { url, hasToken: !!token });

      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream',
          'Cache-Control': 'no-cache',
          'Authorization': `Bearer ${token}`,
        },
        credentials: 'include',
        body: JSON.stringify(message),
      });

      if (!response.ok) {
        const errorText = await response.text();
        console.error('sendMessageStream: HTTP error', { 
          status: response.status, 
          statusText: response.statusText,
          body: errorText 
        });
        throw new Error(`HTTP error! status: ${response.status}, details: ${errorText}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      console.log('sendMessageStream: Starting to read stream');

      while (true) {
        const { done, value } = await reader.read();
        
        if (done) {
          console.log('sendMessageStream: Stream completed');
          if (onComplete) onComplete();
          break;
        }

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = line.slice(6);
            
            if (data === '[DONE]') {
              console.log('sendMessageStream: Received completion signal');
              if (onComplete) onComplete();
              return;
            }

            try {
              const parsedData = JSON.parse(data);
              console.log('sendMessageStream: Received chunk', parsedData);
              if (onChunk) onChunk(parsedData);
            } catch (parseError) {
              console.error('sendMessageStream: Failed to parse chunk', { data, error: parseError });
            }
          }
        }
      }
    } catch (error) {
      console.error('sendMessageStream: Error', {
        message: error.message,
        status: error.status,
        response: error.response
      });
      if (onError) onError(error);
      throw error;
    }
  },

  async getChatHistory(sessionId) {
    if (!apiClient) {
      console.error('getChatHistory: apiClient is undefined');
      throw new Error('API client not initialized');
    }
    try {
      console.log('getChatHistory: Sending request', { sessionId });
      const response = await apiClient.get(`/${sessionId}/chat/history`);
      console.log('getChatHistory: Response received', response);
      return response;
    } catch (error) {
      console.error('getChatHistory: Error', {
        message: error.message,
        status: error.status,
        response: error.response
      });
      throw error;
    }
  },

  async getAvailableModels(sessionId) {
    if (!sessionId) {
      console.error('getAvailableModels: Invalid or missing session ID');
      throw new Error('Invalid or missing session ID');
    }
    if (!apiClient) {
      console.error('getAvailableModels: apiClient is undefined');
      throw new Error('API client not initialized');
    }
    try {
      console.log('getAvailableModels: Sending request to /${sessionId}/chat/models', { sessionId });
      const response = await apiClient.get(`/${sessionId}/chat/models`);
      console.log('getAvailableModels: Response received', {
        data: response,
        isArray: Array.isArray(response),
        length: Array.isArray(response) ? response.length : 'N/A',
      });
      return response;
    } catch (error) {
      console.error('getAvailableModels: Error', {
        message: error.message,
        status: error.status,
        response: error.response,
        stack: error.stack,
      });
      return [];
    }
  },
};