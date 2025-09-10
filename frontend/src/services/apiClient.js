// import { API_BASE_URL, COOKIE_NAMES, COOKIE_EXPIRY_DAYS } from '../utils/constant';
// import { getCookieValue, deleteAllAuthCookies, setCookie } from '../utils/storageUtils';

// class ApiClient {
//   constructor() {
//     this.baseURL = API_BASE_URL;
//     this.isRefreshing = false;
//     this.refreshSubscribers = [];
//     this.token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
//     this.defaultHeaders = {
//       'Content-Type': 'application/json',
//       ...(this.token && { Authorization: `Bearer ${this.token}` }),
//     };
//   }

//   async request(endpoint, options = {}) {
//     const url = `${this.baseURL}${endpoint}`;
//     this.token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);

//     if (!this.token && !options._isPublicEndpoint) {
//       console.error('ApiClient: No access token available');
//       throw new Error('Not authenticated');
//     }

//     const defaultHeaders = {
//       'Content-Type': 'application/json',
//       ...(this.token && { Authorization: `Bearer ${this.token}` }),
//     };

//     const config = {
//       credentials: 'include',
//       headers: {
//         ...defaultHeaders,
//         ...options.headers,
//       },
//       ...options,
//     };

//     try {
//       const response = await fetch(url, config);

//       if (response.status === 401 && !options._retry) {
//         return this.handleTokenRefresh(endpoint, { ...options, _retry: true });
//       }

//       const contentType = response.headers.get('content-type');
//       if (contentType && contentType.includes('text/event-stream')) {
//         return response;
//       }

//       let data;
//       if (contentType && contentType.includes('application/json')) {
//         data = await response.json();
//       } else {
//         data = await response.text();
//       }

//       if (!response.ok) {
//         const error = new Error(data.detail || data.message || `HTTP error! status: ${response.status}`);
//         error.status = response.status;
//         error.response = { data, status: response.status };
//         throw error;
//       }

//       return data;
//     } catch (error) {
//       if (error.name === 'TypeError' && error.message === 'Failed to fetch') {
//         throw new Error('Network error. Please check your connection.');
//       }
//       throw error;
//     }
//   }

//   async handleTokenRefresh(endpoint, options) {
//     if (this.isRefreshing) {
//       return new Promise((resolve, reject) => {
//         this.refreshSubscribers.push({ resolve, reject, endpoint, options });
//       });
//     }

//     this.isRefreshing = true;

//     try {
//       const refreshToken = getCookieValue(COOKIE_NAMES.REFRESH_TOKEN);
//       if (!refreshToken) {
//         throw new Error('No refresh token available');
//       }

//       const response = await fetch(`${this.baseURL}/auth/refresh`, {
//         method: 'POST',
//         credentials: 'include',
//         headers: {
//           'Content-Type': 'application/json',
//         },
//         body: JSON.stringify({ refresh_token: refreshToken }),
//       });

//       if (!response.ok) {
//         throw new Error('Token refresh failed');
//       }

//       const data = await response.json();

//       if (data.access_token) {
//         setCookie(COOKIE_NAMES.ACCESS_TOKEN, data.access_token, COOKIE_EXPIRY_DAYS);
//         this.token = data.access_token;
//         this.defaultHeaders['Authorization'] = `Bearer ${data.access_token}`;
//       }

//       const retryResult = await this.request(endpoint, options);

//       this.refreshSubscribers.forEach(({ resolve }) => {
//         resolve(retryResult);
//       });
//       this.refreshSubscribers = [];

//       return retryResult;
//     } catch (error) {
//       this.refreshSubscribers.forEach(({ reject }) => {
//         reject(error);
//       });
//       this.refreshSubscribers = [];

//       deleteAllAuthCookies();
//       if (typeof window !== 'undefined') {
//         window.location.href = '/auth/login';
//       }
//       throw error;
//     } finally {
//       this.isRefreshing = false;
//     }
//   }

//   async get(endpoint, options = {}) {
//     return this.request(endpoint, { method: 'GET', ...options });
//   }

//   async post(endpoint, data, options = {}) {
//     return this.request(endpoint, {
//       method: 'POST',
//       body: JSON.stringify(data),
//       ...options,
//     });
//   }

//   async put(endpoint, data, options = {}) {
//     return this.request(endpoint, {
//       method: 'PUT',
//       body: JSON.stringify(data),
//       ...options,
//     });
//   }

//   async patch(endpoint, data, options = {}) {
//     return this.request(endpoint, {
//       method: 'PATCH',
//       body: JSON.stringify(data),
//       ...options,
//     });
//   }

//   async delete(endpoint, options = {}) {
//     return this.request(endpoint, { method: 'DELETE', ...options });
//   }
// }

// export const apiClient = new ApiClient();
// export default apiClient;

import { API_BASE_URL, COOKIE_NAMES, COOKIE_EXPIRY_DAYS } from '../utils/constant';
import { getCookieValue, deleteAllAuthCookies, setCookie } from '../utils/storageUtils';

class ApiClient {
  constructor() {
    this.baseURL = API_BASE_URL;
    this.isRefreshing = false;
    this.refreshSubscribers = [];
    this.token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
    this.defaultHeaders = {
      ...(this.token && { Authorization: `Bearer ${this.token}` }),
    };
  }

  async request(endpoint, options = {}) {
    const url = `${this.baseURL}${endpoint}`;
    this.token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);

    if (!this.token && !options._isPublicEndpoint) {
      console.error('ApiClient: No access token available');
      throw new Error('Not authenticated');
    }

    // Decide headers based on body type
    const isFormData = options.body instanceof FormData;
    const defaultHeaders = {
      ...(this.token && { Authorization: `Bearer ${this.token}` }),
      ...(!isFormData && { 'Content-Type': 'application/json' }),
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

      if (response.status === 401 && !options._retry) {
        return this.handleTokenRefresh(endpoint, { ...options, _retry: true });
      }

      const contentType = response.headers.get('content-type');
      if (contentType && contentType.includes('text/event-stream')) {
        return response;
      }

      let data;
      if (contentType && contentType.includes('application/json')) {
        data = await response.json();
      } else {
        data = await response.text();
      }

      if (!response.ok) {
        const error = new Error(
          data.detail || data.message || `HTTP error! status: ${response.status}`
        );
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
      return new Promise((resolve, reject) => {
        this.refreshSubscribers.push({ resolve, reject, endpoint, options });
      });
    }

    this.isRefreshing = true;

    try {
      const refreshToken = getCookieValue(COOKIE_NAMES.REFRESH_TOKEN);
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
        setCookie(COOKIE_NAMES.ACCESS_TOKEN, data.access_token, COOKIE_EXPIRY_DAYS);
        this.token = data.access_token;
        this.defaultHeaders['Authorization'] = `Bearer ${data.access_token}`;
      }

      const retryResult = await this.request(endpoint, options);

      this.refreshSubscribers.forEach(({ resolve }) => {
        resolve(retryResult);
      });
      this.refreshSubscribers = [];

      return retryResult;
    } catch (error) {
      this.refreshSubscribers.forEach(({ reject }) => {
        reject(error);
      });
      this.refreshSubscribers = [];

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
    const body = data instanceof FormData ? data : JSON.stringify(data);
    return this.request(endpoint, {
      method: 'POST',
      body,
      ...options,
    });
  }

  async put(endpoint, data, options = {}) {
    const body = data instanceof FormData ? data : JSON.stringify(data);
    return this.request(endpoint, {
      method: 'PUT',
      body,
      ...options,
    });
  }

  async patch(endpoint, data, options = {}) {
    const body = data instanceof FormData ? data : JSON.stringify(data);
    return this.request(endpoint, {
      method: 'PATCH',
      body,
      ...options,
    });
  }

  async delete(endpoint, options = {}) {
    return this.request(endpoint, { method: 'DELETE', ...options });
  }
}

export const apiClient = new ApiClient();
export default apiClient;
