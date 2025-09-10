// upfService.js (no changes, but included for completeness)
const API_URL = "http://localhost:8000/upf";

export const upfService = {
  start: async (imageUrl) => {
    try {
      const res = await fetch(`${API_URL}/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_source: imageUrl,
          model_name: "gpt-4.1-mini",
        }),
      });
      if (!res.ok) {
        const errorData = await res.json();
        throw new Error(errorData.message || "Failed to start UPF generation");
      }
      return res.json();
    } catch (error) {
      console.error('[UPF Service] Start error:', error);
      throw error;
    }
  },

  resume: async (threadId, payload) => {
    try {
      const res = await fetch(`${API_URL}/resume`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ thread_id: threadId, ...payload }),
      });
      if (!res.ok) {
        const errorData = await res.json();
        throw new Error(errorData.message || "Failed to resume UPF generation");
      }
      return res.json();
    } catch (error) {
      console.error('[UPF Service] Resume error:', error);
      throw error;
    }
  },

  subscribeToProgress: (onMessage) => {
    const evtSource = new EventSource(`${API_URL}/progress`);
    evtSource.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        onMessage?.(data);
      } catch (err) {
        // Handle plain text messages as well
        console.log('[UPF Service] Plain text SSE:', event.data);
        // Try to extract run_status from plain text if possible
        if (event.data.includes("Issues found")) {
          onMessage?.({
            message: event.data,
            run_status: "issues_found",
            thread_id: "unknown" // This will need to be handled properly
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
    };
    return evtSource;
  },
};