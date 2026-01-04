/**
 * Main Application JavaScript
 * Core utilities and application-wide functionality
 */

(function() {
  'use strict';

  // API Client
  window.APIClient = class {
    constructor(baseURL = '') {
      this.baseURL = baseURL;
      this.defaultHeaders = {
        'Content-Type': 'application/json',
      };
    }

    getAuthHeaders() {
      const token = localStorage.getItem('access_token');
      if (token) {
        return {
          ...this.defaultHeaders,
          'Authorization': `Bearer ${token}`,
        };
      }
      return this.defaultHeaders;
    }

    async request(endpoint, options = {}) {
      const url = `${this.baseURL}${endpoint}`;
      const config = {
        ...options,
        headers: {
          ...this.getAuthHeaders(),
          ...(options.headers || {}),
        },
      };

      try {
        const response = await fetch(url, config);
        
        // Handle 401 - Unauthorized
        if (response.status === 401) {
          // Try to refresh token
          const refreshed = await this.refreshToken();
          if (refreshed) {
            // Retry request with new token
            config.headers = this.getAuthHeaders();
            return fetch(url, config);
          } else {
            // Redirect to login
            window.location.href = '/login/';
            throw new Error('Session expired');
          }
        }

        if (!response.ok) {
          const error = await response.json().catch(() => ({ error: 'Request failed' }));
          throw new Error(error.error || error.message || `HTTP ${response.status}`);
        }

        return response;
      } catch (error) {
        console.error('API request failed:', error);
        throw error;
      }
    }

    async get(endpoint, options = {}) {
      return this.request(endpoint, { ...options, method: 'GET' });
    }

    async post(endpoint, data, options = {}) {
      return this.request(endpoint, {
        ...options,
        method: 'POST',
        body: JSON.stringify(data),
      });
    }

    async patch(endpoint, data, options = {}) {
      return this.request(endpoint, {
        ...options,
        method: 'PATCH',
        body: JSON.stringify(data),
      });
    }

    async delete(endpoint, options = {}) {
      return this.request(endpoint, { ...options, method: 'DELETE' });
    }

    async refreshToken() {
      const refreshToken = localStorage.getItem('refresh_token');
      if (!refreshToken) {
        return false;
      }

      try {
        const response = await fetch(`${this.baseURL}/api/v1/auth/refresh/`, {
          method: 'POST',
          headers: this.defaultHeaders,
          body: JSON.stringify({ refresh_token: refreshToken }),
        });

        if (response.ok) {
          const data = await response.json();
          localStorage.setItem('access_token', data.access_token);
          if (data.refresh_token) {
            localStorage.setItem('refresh_token', data.refresh_token);
          }
          return true;
        }
      } catch (error) {
        console.error('Token refresh failed:', error);
      }

      return false;
    }
  };

  // Initialize API client
  window.api = new window.APIClient();

  // Utility Functions
  window.utils = {
    // Debounce function
    debounce(func, wait) {
      let timeout;
      return function executedFunction(...args) {
        const later = () => {
          clearTimeout(timeout);
          func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
      };
    },

    // Format date
    formatDate(date, options = {}) {
      const defaultOptions = {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        ...options,
      };
      return new Date(date).toLocaleDateString('en-US', defaultOptions);
    },

    // Format time
    formatTime(date, options = {}) {
      const defaultOptions = {
        hour: 'numeric',
        minute: '2-digit',
        ...options,
      };
      return new Date(date).toLocaleTimeString('en-US', defaultOptions);
    },

    // Copy to clipboard
    async copyToClipboard(text) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (error) {
        // Fallback for older browsers
        const textArea = document.createElement('textarea');
        textArea.value = text;
        textArea.style.position = 'fixed';
        textArea.style.opacity = '0';
        document.body.appendChild(textArea);
        textArea.select();
        try {
          document.execCommand('copy');
          document.body.removeChild(textArea);
          return true;
        } catch (err) {
          document.body.removeChild(textArea);
          return false;
        }
      }
    },

    // Get time-based greeting
    getGreeting() {
      const hour = new Date().getHours();
      if (hour < 12) return 'Good morning';
      if (hour < 17) return 'Good afternoon';
      return 'Good evening';
    },
  };

  // Form Validation Utilities
  window.formValidation = {
    email(email) {
      const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
      return re.test(email);
    },

    password(password) {
      // At least 8 characters, one letter, one number
      return password.length >= 8 && /[A-Za-z]/.test(password) && /[0-9]/.test(password);
    },

    slug(slug) {
      // Lowercase alphanumeric and hyphens only
      return /^[a-z0-9-]+$/.test(slug);
    },
  };

  // Initialize on DOM ready
  document.addEventListener('DOMContentLoaded', function() {
    // Add any initialization code here
    console.log('AI-PA Application initialized');
  });

})();

