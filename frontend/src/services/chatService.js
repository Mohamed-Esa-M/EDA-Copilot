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
      const response = await apiClient.post(`/${sessionId}/chat/${chatId}`, message);
      return response;
    } catch (error) {
      throw error;
    }
  },

  async sendMessageStream(sessionId, chatId, message, abortSignal, onChunk, onComplete, onError) {
    try {
      const token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
      if (!token) {
        throw new Error('No access token available');
      }

      const url = `${apiClient.baseURL}/${sessionId}/chat/${chatId}`;
      console.log('sendMessageStream: Starting stream request', { url, sessionId, chatId, message });

      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream',
          'Cache-Control': 'no-cache',
          'Connection': 'keep-alive',
          'Authorization': `Bearer ${token}`,
        },
        credentials: 'include',
        body: JSON.stringify(message),
        signal: abortSignal, // Add abort signal to fetch
      });

      console.log('sendMessageStream: Fetch response received', { status: response.status, ok: response.ok });

      if (!response.ok) {
        const errorText = await response.text();
        throw new Error(`HTTP error! status: ${response.status}, details: ${errorText}`);
      }

      const contentType = response.headers.get('content-type');
      console.log('sendMessageStream: Content-Type', contentType);

      if (!response.body) {
        throw new Error('Response body is null - streaming not supported');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';
      let chunkCount = 0;

      try {
        while (true) {
          // Check if aborted before each read
          if (abortSignal?.aborted) {
            throw new DOMException('Request aborted', 'AbortError');
          }
          
          const { done, value } = await reader.read();
          console.log('sendMessageStream: Reader read', { done, chunkCount });

          if (done) {
            console.log('sendMessageStream: Stream completed naturally', { chunkCount });
            if (buffer.trim()) {
              const lines = buffer.split('\n');
              for (const line of lines) {
                if (line.trim() && line.startsWith('data: ')) {
                  const data = line.slice(6);
                  if (data !== '[DONE]') {
                    try {
                      const parsedData = JSON.parse(data);
                      console.log('sendMessageStream: Parsed final chunk', { parsedData });
                      if (onChunk) onChunk(parsedData);
                    } catch (parseError) {
                      console.error('sendMessageStream: Failed to parse final buffer chunk', { data, error: parseError });
                    }
                  }
                }
              }
            }
            if (onComplete) {
              console.log('sendMessageStream: Calling onComplete callback');
              onComplete();
            }
            break;
          }

          chunkCount++;
          const chunk = decoder.decode(value, { stream: true });
          console.log('sendMessageStream: Decoded chunk', { chunkLength: chunk.length, chunkCount });

          buffer += chunk;
          const lines = buffer.split('\n');
          buffer = lines.pop() || '';

          for (const line of lines) {
            if (line.startsWith('data: ')) {
              const data = line.slice(6);
              if (data === '[DONE]') {
                console.log('sendMessageStream: Received [DONE] signal');
                if (onComplete) onComplete();
                return;
              }
              if (data.trim()) {
                try {
                  const parsedData = JSON.parse(data);
                  console.log('sendMessageStream: Parsed chunk', { parsedData, chunkCount });
                  if (onChunk) onChunk(parsedData);
                } catch (parseError) {
                  console.error('sendMessageStream: Failed to parse chunk', { 
                    data, 
                    error: parseError,
                    errorMessage: parseError.message 
                  });
                }
              }
            } else if (line.trim()) {
              console.log('sendMessageStream: Non-data line (possibly metadata):', line);
            }
          }

          await new Promise(resolve => setTimeout(resolve, 10));
        }
      } catch (readerError) {
        if (readerError.name === 'AbortError') {
          console.log('sendMessageStream: Stream aborted by user');
          if (onError) onError(readerError);
          return;
        }
        console.error('sendMessageStream: Error while reading stream', {
          error: readerError,
          message: readerError.message,
          stack: readerError.stack,
          aborted: abortSignal?.aborted
        });
        throw readerError;
      } finally {
        try {
          reader.releaseLock();
          console.log('sendMessageStream: Reader lock released');
        } catch (lockError) {
          console.warn('sendMessageStream: Error releasing reader lock:', lockError);
        }
      }
    } catch (error) {
      if (error.name === 'AbortError') {
        console.log('sendMessageStream: Fetch aborted by user');
        if (onError) onError(error);
        return;
      }
      console.error('sendMessageStream: General error', {
        message: error.message,
        status: error.status,
        response: error.response,
        stack: error.stack,
        name: error.name,
        aborted: abortSignal?.aborted
      });
      if (onError) {
        onError(error);
      } else {
        throw error;
      }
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