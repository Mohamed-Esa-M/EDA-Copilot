const API_URL = "http://localhost:8000/upf";
import { getCookieValue, COOKIE_NAMES } from "@/utils/storageUtils";

export const upfService = {
  start: async (imageUrl, conversationId) => {
    const payload = {
      image_source: imageUrl,
      conversation_id: String(conversationId),
      model_name: "gpt-4o-mini",
    };
    
    console.log('[UPF Debug] Start payload:', JSON.stringify(payload, null, 2));
    
    try {
      const response = await fetch(`${API_URL}/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      
      console.log('[UPF Debug] Start response status:', response.status);
      
      if (!response.ok) {
        const errorText = await response.text();
        console.error('[UPF Debug] Start error response:', errorText);
        throw new Error(`HTTP ${response.status}: ${errorText}`);
      }
      
      const data = await response.json();
      console.log('[UPF Debug] Start success data:', data);
      return data;
    } catch (error) {
      console.error('[UPF Service] Start error:', error);
      throw error;
    }
  },

  resume: async (threadId, conversationId, payload) => {
    const requestBody = {
      thread_id: String(threadId),
      conversation_id: String(conversationId),
      ...payload,
    };

    console.log('[UPF Debug] Resume payload:', JSON.stringify(requestBody, null, 2));

    try {
      const res = await fetch(`${API_URL}/resume`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(requestBody),
      });

      console.log('[UPF Debug] Resume response status:', res.status);

      if (!res.ok) {
        const errorText = await res.text();
        console.error('[UPF Debug] Resume error response:', errorText);
        throw new Error(`HTTP ${res.status}: ${errorText}`);
      }

      const data = await res.json();
      console.log('[UPF Debug] Resume success data:', data);
      return data;
    } catch (error) {
      console.error('[UPF Service] Resume error:', error);
      throw error;
    }
  },

  subscribeToProgress: (conversationId, onMessage) => {
    const url = `${API_URL}/progress?conversation_id=${conversationId}`;
    console.log('[UPF Debug] SSE URL:', url);
    
    const evtSource = new EventSource(url);
    evtSource.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        console.log('[UPF SSE Debug] Parsed SSE data:', data);
        onMessage?.(data);
      } catch (err) {
        console.log('[UPF Service] Plain text SSE:', event.data);
        if (event.data.includes("Issues found")) {
          onMessage?.({
            message: event.data,
            run_status: "issues_found",
            thread_id: "unknown"
          });
        } else {
          onMessage?.({
            message: event.data,
            run_status: "in_progress"
          });
        }
      }
    };
    evtSource.onerror = (err) => {
      console.error('[UPF Service] SSE error:', err);
      onMessage?.({ message: "SSE connection error", run_status: "error" });
    };
    return evtSource;
  },

  fetchResult: async (threadId, conversationId) => {
    console.log('[UPF Debug] Fetching result for:', { threadId, conversationId });
    try {
      const response = await fetch(`${API_URL}/result?thread_id=${threadId}&conversation_id=${conversationId}`, {
        method: "GET",
        headers: { "Content-Type": "application/json" },
      });

      console.log('[UPF Debug] Fetch result response status:', response.status);

      if (!response.ok) {
        const errorText = await response.text();
        console.error('[UPF Debug] Fetch result error response:', errorText);
        throw new Error(`HTTP ${response.status}: ${errorText}`);
      }

      const data = await response.json();
      console.log('[UPF Debug] Fetch result success data:', data);
      return data;
    } catch (error) {
      console.error('[UPF Service] Fetch result error:', error);
      throw error;
    }
  },
  async sendUPFChatStream(conversationId, query, modelName = "gpt-4o-mini", abortSignal, onChunk, onComplete, onError) {
    try {
      const token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
      if (!token) throw new Error('No access token available');

      const url = `${API_URL}/chat`;
      const payload = {
        query,
        conversation_id: String(conversationId),
        model_name: modelName,
      };

      console.log('[UPF Debug] Chat stream payload:', JSON.stringify(payload, null, 2));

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
        body: JSON.stringify(payload),
        signal: abortSignal,
      });

      console.log('[UPF Debug] Chat stream response status:', response.status);

      if (!response.ok) {
        const errorText = await response.text();
        console.error('[UPF Debug] Chat stream error response:', errorText);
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
                      console.log('[UPF SSE Debug] Parsed chat stream data:', parsed);
                      onChunk && onChunk(parsed);
                    } catch {
                      // Ignore parse errors on trailing partials
                    }
                  }
                }
              }
            }
            console.log('[UPF Debug] Chat stream completed');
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
              console.log('[UPF Debug] Chat stream received [DONE]');
              onComplete && onComplete();
              try { reader.releaseLock(); } catch {}
              return;
            }
            try {
              const parsed = JSON.parse(data);
              console.log('[UPF SSE Debug] Parsed chat stream data:', parsed);
              onChunk && onChunk(parsed);
            } catch (e) {
              console.error('[UPF Debug] Failed to parse SSE data:', data, e);
              // Ignore malformed partial lines
            }
          }
        }
      } catch (readerError) {
        if (readerError.name === 'AbortError') {
          console.log('[UPF Debug] Chat stream aborted');
          onError && onError(readerError);
          return;
        }
        console.error('[UPF Debug] Chat stream reader error:', readerError);
        onError ? onError(readerError) : console.error(readerError);
      } finally {
        try { reader.releaseLock(); } catch {}
      }
    } catch (error) {
      if (error.name === 'AbortError') {
        console.log('[UPF Debug] Chat stream aborted');
        onError && onError(error);
        return;
      }
      console.error('[UPF Service] Chat stream error:', error);
      onError ? onError(error) : console.error(error);
    }
  },
};