// src/services/apiClient.js
import { API_BASE_URL, COOKIE_NAMES } from '../utils/constant';
import { getCookieValue, deleteAllAuthCookies, setCookie } from '../utils/storageUtils';

class ApiClient {
  constructor() {
    this.baseURL = API_BASE_URL;
    this.isRefreshing = false;
    this.refreshSubscribers = [];
  }

  async request(endpoint, options = {}) {
    const url = `${this.baseURL}${endpoint}`;
    const token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);

    const defaultHeaders = {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Bearer ${token}` }),
    };

    const config = {
      credentials: 'include',
      headers: {
        ...defaultHeaders,
        ...options.headers,
      },
      ...options,
    };

    try {
      const response = await fetch(url, config);
      
      // Handle 401 responses with token refresh
      if (response.status === 401 && !options._retry) {
        return this.handleTokenRefresh(endpoint, { ...options, _retry: true });
      }

      // Handle non-JSON responses
      const contentType = response.headers.get('content-type');
      let data;
      
      if (contentType && contentType.includes('application/json')) {
        data = await response.json();
      } else {
        data = await response.text();
      }

      if (!response.ok) {
        const error = new Error(data.detail || data.message || `HTTP error! status: ${response.status}`);
        error.status = response.status;
        error.response = { data, status: response.status };
        throw error;
      }

      return data;
    } catch (error) {
      if (error.name === 'TypeError' && error.message === 'Failed to fetch') {
        throw new Error('Network error. Please check your connection.');
      }
      throw error;
    }
  }

  async handleTokenRefresh(endpoint, options) {
    if (this.isRefreshing) {
      // If already refreshing, wait for it to complete
      return new Promise((resolve, reject) => {
        this.refreshSubscribers.push({ resolve, reject, endpoint, options });
      });
    }

    this.isRefreshing = true;

    try {
      const refreshToken = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
      if (!refreshToken) {
        throw new Error('No refresh token available');
      }

      const response = await fetch(`${this.baseURL}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });

      if (!response.ok) {
        throw new Error('Token refresh failed');
      }

      const data = await response.json();
      
      if (data.access_token) {
        setCookie(COOKIE_NAMES.ACCESS_TOKEN, data.access_token, 7);
      }

      // Retry original request
      const retryResult = await this.request(endpoint, options);

      // Resolve all pending requests
      this.refreshSubscribers.forEach(({ resolve }) => {
        resolve(retryResult);
      });
      this.refreshSubscribers = [];

      return retryResult;
    } catch (error) {
      // Reject all pending requests
      this.refreshSubscribers.forEach(({ reject }) => {
        reject(error);
      });
      this.refreshSubscribers = [];

      // Clear auth cookies and redirect to login
      deleteAllAuthCookies();
      if (typeof window !== 'undefined') {
        window.location.href = '/auth/login';
      }
      throw error;
    } finally {
      this.isRefreshing = false;
    }
  }

  async get(endpoint, options = {}) {
    return this.request(endpoint, { method: 'GET', ...options });
  }

  async post(endpoint, data, options = {}) {
    return this.request(endpoint, {
      method: 'POST',
      body: JSON.stringify(data),
      ...options,
    });
  }

  async put(endpoint, data, options = {}) {
    return this.request(endpoint, {
      method: 'PUT',
      body: JSON.stringify(data),
      ...options,
    });
  }

  async patch(endpoint, data, options = {}) {
    return this.request(endpoint, {
      method: 'PATCH',
      body: JSON.stringify(data),
      ...options,
    });
  }

  async delete(endpoint, options = {}) {
    return this.request(endpoint, { method: 'DELETE', ...options });
  }
}

export const apiClient = new ApiClient();
export default apiClient;
