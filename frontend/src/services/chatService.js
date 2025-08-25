import { COOKIE_NAMES } from '../utils/constant';
import { getCookieValue } from '../utils/storageUtils';
import { apiClient } from './apiClient';

export const chatService = {
  async startNewChat(sessionId, data) {
    if (!sessionId) throw new Error('Invalid or missing session ID');
    if (!apiClient) throw new Error('API client not initialized');
    return await apiClient.post(`/${sessionId}/chat`, data);
  },

  async getChatMessages(sessionId, chatId) {
    if (!apiClient) throw new Error('API client not initialized');
    return await apiClient.get(`/${sessionId}/chat/${chatId}`);
  },

  async sendMessage(sessionId, chatId, message) {
    if (!apiClient) throw new Error('API client not initialized');
    return await apiClient.post(`/${sessionId}/chat/${chatId}`, message);
  },

  async sendMessageStream(sessionId, chatId, message, abortSignal, onChunk, onComplete, onError) {
    try {
      const token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
      if (!token) throw new Error('No access token available');

      const url = `${apiClient.baseURL}/${sessionId}/chat/${chatId}`;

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
        signal: abortSignal,
      });

      if (!response.ok) {
        const errorText = await response.text();
        throw new Error(`HTTP error! status: ${response.status}, details: ${errorText}`);
      }

      if (!response.body) throw new Error('Response body is null - streaming not supported');

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      try {
        while (true) {
          if (abortSignal?.aborted) {
            throw new DOMException('Request aborted', 'AbortError');
          }

          const { done, value } = await reader.read();
          if (done) {
            if (buffer.trim()) {
              const lines = buffer.split('\n');
              for (const line of lines) {
                if (line.trim().startsWith('data: ')) {
                  const data = line.slice(6);
                  if (data && data !== '[DONE]') {
                    try {
                      const parsed = JSON.parse(data);
                      onChunk && onChunk(parsed);
                    } catch {
                      // Ignore parse errors on trailing partials
                    }
                  }
                }
              }
            }
            onComplete && onComplete();
            break;
          }

          const chunk = decoder.decode(value, { stream: true });
          buffer += chunk;

          const lines = buffer.split('\n');
          buffer = lines.pop() || '';

          for (const line of lines) {
            if (!line.startsWith('data: ')) continue;
            const data = line.slice(6);
            if (!data) continue;
            if (data === '[DONE]') {
              onComplete && onComplete();
              try { reader.releaseLock(); } catch {}
              return;
            }
            try {
              const parsed = JSON.parse(data);
              onChunk && onChunk(parsed);
            } catch (e) {
              // Ignore malformed partial lines
            }
          }
        }
      } catch (readerError) {
        if (readerError.name === 'AbortError') {
          onError && onError(readerError);
          return;
        }
        onError ? onError(readerError) : console.error(readerError);
      } finally {
        try { reader.releaseLock(); } catch {}
      }
    } catch (error) {
      if (error.name === 'AbortError') {
        onError && onError(error);
        return;
      }
      onError ? onError(error) : console.error(error);
    }
  },

  async getChatHistory(sessionId) {
    if (!apiClient) throw new Error('API client not initialized');
    return await apiClient.get(`/${sessionId}/chat/history`);
  },

  async getAvailableModels(sessionId) {
    if (!sessionId) throw new Error('Invalid or missing session ID');
    if (!apiClient) throw new Error('API client not initialized');
    try {
      const res = await apiClient.get(`/${sessionId}/chat/models`);
      return res;
    } catch (e) {
      return [];
    }
  },
};