const rawBaseUrl = (import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1').replace(/\/+$/, '');
const BASE_URL = rawBaseUrl.endsWith('/api/v1') ? rawBaseUrl : `${rawBaseUrl}/api/v1`;

export const apiClient = {
  async fetch(endpoint, options = {}) {
    const token = localStorage.getItem('token');
    
    const headers = {
      'Content-Type': 'application/json',
      ...options.headers,
    };

    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    if (options.body instanceof FormData) {
      delete headers['Content-Type'];
    }

    const response = await fetch(`${BASE_URL}${endpoint}`, {
      ...options,
      headers,
    });

    if (!response.ok) {
      if (response.status === 401 && endpoint !== '/auth/login') {
        localStorage.removeItem('token');
        window.dispatchEvent(new Event('auth:unauthorized'));
      }

      let errorMessage = 'An error occurred. Please try again.';
      try {
        const errorData = await response.json();
        if (errorData?.detail) {
          if (Array.isArray(errorData.detail)) {
            // Extract FastAPI validation error messages
            const messages = errorData.detail
              .map((e) => e?.msg || (typeof e === 'string' ? e : ''))
              .filter(Boolean);
            if (messages.length > 0) {
              errorMessage = messages.join(', ');
            }
          } else if (typeof errorData.detail === 'string') {
            errorMessage = errorData.detail;
          } else {
            errorMessage = JSON.stringify(errorData.detail);
          }
        } else if (typeof errorData?.message === 'string' && errorData.message) {
          errorMessage = errorData.message;
        }
      } catch {
        // Response is not JSON
      }
      throw new Error(errorMessage);
    }

    // Some endpoints might return 204 No Content
    if (response.status === 204) {
      return null;
    }

    return await response.json().catch(() => null);
  },

  get(endpoint, options = {}) {
    return this.fetch(endpoint, { ...options, method: 'GET' });
  },

  post(endpoint, body, options = {}) {
    return this.fetch(endpoint, {
      ...options,
      method: 'POST',
      body: body instanceof FormData ? body : JSON.stringify(body),
    });
  },

  patch(endpoint, body, options = {}) {
    return this.fetch(endpoint, {
      ...options,
      method: 'PATCH',
      body: JSON.stringify(body),
    });
  },

  put(endpoint, body, options = {}) {
    return this.fetch(endpoint, {
      ...options,
      method: 'PUT',
      body: JSON.stringify(body),
    });
  },

  delete(endpoint, options = {}) {
    return this.fetch(endpoint, { ...options, method: 'DELETE' });
  }
};
