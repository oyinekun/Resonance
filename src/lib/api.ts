// API Client for Resonance News Backend
// Connects to Flask backend on Azure Container Apps

// In development, use relative URL to go through Vite proxy
// In production, use the full URL from VITE_API_URL
const isDevelopment = import.meta.env.DEV;
const API_BASE_URL = isDevelopment ? '' : (import.meta.env.VITE_API_URL || 'http://localhost:8000');

class ApiClient {
  private baseUrl: string;
  private token: string | null = null;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
    // Load token from the session store that lib/auth owns (sessionStorage).
    if (typeof window !== 'undefined') {
      this.token = this.readStoredToken();
    }
  }

  /**
   * Read the access token from the session written by lib/auth.
   * Kept in sync with AUTH_STORAGE_KEY in lib/auth.ts.
   */
  private readStoredToken(): string | null {
    try {
      const raw = sessionStorage.getItem('resonance_auth_session');
      if (!raw) return null;
      const session = JSON.parse(atob(raw));
      return session.accessToken ?? null;
    } catch {
      return null;
    }
  }

  // Transform backend article to frontend schema
  private transformArticle(backendArticle: any): any {
    if (!backendArticle) return null;
    
    // Helper to convert snake_case to camelCase
    const toCamelCase = (str: string): string => {
      return str.replace(/_([a-z])/g, (_, letter) => letter.toUpperCase());
    };
    
    // Convert all snake_case keys to camelCase
    const camelArticle: any = {};
    for (const [key, value] of Object.entries(backendArticle)) {
      const camelKey = toCamelCase(key);
      camelArticle[camelKey] = value;
    }
    
    // Now apply specific transformations for frontend schema
    return {
      id: camelArticle.id || backendArticle.id,
      title: camelArticle.title,
      slug: { current: camelArticle.slug || camelArticle.id || backendArticle.id },
      publishedAt: camelArticle.publishedAt || camelArticle.createdAt,
      mainImage: camelArticle.mainImageUrl ? {
        asset: { _ref: `image-${camelArticle.id || backendArticle.id}` }
      } : null,
      excerpt: camelArticle.excerpt || '',
      isLeadStory: camelArticle.isLeadStory || false,
      isFeatured: camelArticle.isFeatured || false,
      isBreakingNews: camelArticle.isBreakingNews || false,
      readCount: camelArticle.readCount || 0,
      mediaType: camelArticle.mediaType || 'standard',
      author: camelArticle.author ? {
        name: camelArticle.author.name
      } : { name: 'Staff Writer' },
      categories: camelArticle.category ? [{ title: camelArticle.category }] : [],
      isLatestUpdate: false,
      body: camelArticle.body,
      excerpt: camelArticle.excerpt,
      category: camelArticle.category,
      tags: camelArticle.tags || [],
      status: camelArticle.status,
      readingTime: camelArticle.readingTime,
      wordCount: camelArticle.wordCount,
      // Backend-specific fields (preserve for admin)
      id: camelArticle.id || backendArticle.id,
      title: camelArticle.title,
      slug: camelArticle.slug,
      publishedAt: camelArticle.publishedAt,
      excerpt: camelArticle.excerpt,
      category: camelArticle.category,
      tags: camelArticle.tags || [],
      status: camelArticle.status,
      readingTime: camelArticle.readingTime,
      wordCount: camelArticle.wordCount,
      author: camelArticle.author,
      mainImage: camelArticle.mainImageUrl ? { asset: { _ref: `image-${camelArticle.id || backendArticle.id}` } } : null,
      excerpt: camelArticle.excerpt,
      body: camelArticle.body,
    };
  }

  private transformArticles(articles: any[]): any[] {
    return articles.map(article => this.transformArticle(article));
  }

  setToken(token: string | null) {
    this.token = token;
    if (typeof window !== 'undefined') {
      if (token) {
        // Mirror the access token into the session written by lib/auth so it
        // survives reloads; lib/auth remains the authoritative store.
        try {
          const raw = sessionStorage.getItem('resonance_auth_session');
          if (raw) {
            const session = JSON.parse(atob(raw));
            session.accessToken = token;
            sessionStorage.setItem('resonance_auth_session', btoa(JSON.stringify(session)));
          }
        } catch {
          // session not present — nothing to mirror
        }
        localStorage.setItem('auth_token', token);
      } else {
        try {
          const raw = sessionStorage.getItem('resonance_auth_session');
          if (raw) {
            const session = JSON.parse(atob(raw));
            delete session.accessToken;
            sessionStorage.setItem('resonance_auth_session', btoa(JSON.stringify(session)));
          }
        } catch {
          // ignore
        }
        localStorage.removeItem('auth_token');
      }
    }
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const url = `${this.baseUrl}${endpoint}`;
    
    const headers: HeadersInit = {
      'Content-Type': 'application/json',
      ...options.headers,
    };

    if (this.token) {
      (headers as Record<string, string>)['Authorization'] = `Bearer ${this.token}`;
    }

    const response = await fetch(url, {
      ...options,
      headers,
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new ApiError(
        error.error || `Request failed: ${response.status}`,
        response.status,
        error
      );
    }

    return response.json();
  }

  // News API
  async fetchNews(params: {
    topic: string;
    sources: string[];
    maxResults?: number;
    language?: string;
    country?: string;
    bypassCache?: boolean;
  }) {
    return this.request('/api/fetch-news', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  }

  async getSources() {
    return this.request('/api/sources', { method: 'GET' });
  }

  async getSampleArticles() {
    return this.request('/api/articles', { method: 'GET' });
  }

  // Stories API
  async readStories(params: {
    headlines: Array<{
      id: string;
      title: string;
      url: string;
      description?: string;
      source?: string | { name: string; type: string; url: string };
      publishedAt?: string;
      pubDate?: string;
    }>;
    collate?: boolean;
    similarityThreshold?: number;
  }) {
    return this.request('/api/read-stories', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  }

  // AI API
  async generateArticles(params: {
    stories: any[];
    collatedGroups?: any[];
    config: {
      style: string;
      tone: string;
      targetWordCount: number;
      includeQuotes?: boolean;
      includeStatistics?: boolean;
      seoOptimized?: boolean;
    };
    numberOfSamples?: number;
    category?: string;
    useCollatedGroups?: boolean;
  }) {
    return this.request('/api/ai-generate', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  }

  async factCheck(params: { text: string; claims?: string[] }) {
    return this.request('/api/fact-check', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  }

  async biasCheck(params: { text: string }) {
    return this.request('/api/bias-check', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  }

  async reviewArticle(params: { article: any; focus?: string }) {
    return this.request('/api/review-article', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  }

  async regenerateArticle(params: {
    original: any;
    instruction: string;
    config?: any;
  }) {
    return this.request('/api/regenerate', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  }

  // Auth API
  async login(email: string, password: string) {
    const response = await this.request<{
      token: string;
      refreshToken: string;
      user: any;
      expiresIn: number;
    }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    
    this.setToken(response.token);
    return response;
  }

  async verifyToken(token?: string) {
    const tokenToUse = token || this.token;
    if (!tokenToUse) throw new Error('No token available');
    
    return this.request('/api/auth/verify', {
      method: 'POST',
      body: JSON.stringify({ token: tokenToUse }),
    });
  }

  async refreshToken(refreshToken: string) {
    const response = await this.request<{
      token: string;
      refreshToken: string;
      expiresIn: number;
    }>('/api/auth/refresh', {
      method: 'POST',
      body: JSON.stringify({ refreshToken }),
    });
    
    this.setToken(response.token);
    return response;
  }

  async getCurrentUser() {
    return this.request('/api/auth/me', { method: 'GET' });
  }

  async logout(): Promise<void> {
    try {
      if (this.token) {
        await this.request('/api/auth/logout', { method: 'POST' });
      }
    } catch {
      // Best-effort: local token clearing must happen regardless of network state.
    } finally {
      this.setToken(null);
    }
  }

  // Public API (no auth required)
  async getPublishedArticles(params?: { page?: number; limit?: number; category?: string }) {
    const query = new URLSearchParams();
    if (params?.page) query.set('page', String(params.page));
    if (params?.limit) query.set('limit', String(params.limit));
    if (params?.category) query.set('category', params.category);
    
    const response = await this.request(`/api/public/articles?${query.toString()}`, { method: 'GET' });
    return {
      ...response,
      articles: this.transformArticles(response.articles || [])
    };
  }

  async getPublishedArticle(articleId: string) {
    const response = await this.request(`/api/public/articles/${articleId}`, { method: 'GET' });
    return {
      ...response,
      article: this.transformArticle(response.article)
    };
  }

  async getCategories() {
    const response = await this.request('/api/public/categories', { method: 'GET' });
    return response;
  }

  // Admin API (requires auth)
  async listArticles(params?: { status?: string; page?: number; limit?: number }) {
    const query = new URLSearchParams();
    if (params?.status) query.set('status', params.status);
    if (params?.page) query.set('page', String(params.page));
    if (params?.limit) query.set('limit', String(params.limit));
    
    return this.request(`/api/admin/articles?${query.toString()}`, { method: 'GET' });
  }

  async getArticle(articleId: string) {
    return this.request(`/api/admin/articles/${articleId}`, { method: 'GET' });
  }

  async createArticle(article: any) {
    return this.request('/api/admin/articles', {
      method: 'POST',
      body: JSON.stringify(article),
    });
  }

  async updateArticle(articleId: string, article: any) {
    return this.request(`/api/admin/articles/${articleId}`, {
      method: 'PUT',
      body: JSON.stringify(article),
    });
  }

  async deleteArticle(articleId: string) {
    return this.request(`/api/admin/articles/${articleId}`, { method: 'DELETE' });
  }

  async publishStory(story: any) {
    return this.request('/api/admin/publish-story', {
      method: 'POST',
      body: JSON.stringify({ story }),
    });
  }

  async getAdminStats() {
    return this.request('/api/admin/stats', { method: 'GET' });
  }

  // Stories grouped by content depth: full bodies vs teaser-only, with a
  // per-story aiReady flag for the AI generator queue.
  async getGroupedStories() {
    return this.request('/api/admin/stories/grouped', { method: 'GET' });
  }

  async adminSetup(action: string, data?: any) {
    return this.request('/api/admin/setup', {
      method: 'POST',
      body: JSON.stringify({ action, ...data }),
    });
  }

  // Health check
  async healthCheck() {
    return this.request('/health', { method: 'GET' });
  }
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public data?: any
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

// Singleton instance
export const api = new ApiClient();

// Public API (no auth required)
export const getPublishedArticles = api.getPublishedArticles.bind(api);
export const getPublishedArticle = api.getPublishedArticle.bind(api);
export const getCategories = api.getCategories.bind(api);

// Admin API (requires auth)
export const fetchNews = api.fetchNews.bind(api);
export const readStories = api.readStories.bind(api);
export const generateArticles = api.generateArticles.bind(api);
export const factCheck = api.factCheck.bind(api);
export const biasCheck = api.biasCheck.bind(api);
export const reviewArticle = api.reviewArticle.bind(api);
export const regenerateArticle = api.regenerateArticle.bind(api);
export const login = api.login.bind(api);
export const verifyToken = api.verifyToken.bind(api);
export const refreshToken = api.refreshToken.bind(api);
export const getCurrentUser = api.getCurrentUser.bind(api);
export const logout = api.logout.bind(api);
export const listArticles = api.listArticles.bind(api);
export const getArticle = api.getArticle.bind(api);
export const createArticle = api.createArticle.bind(api);
export const updateArticle = api.updateArticle.bind(api);
export const deleteArticle = api.deleteArticle.bind(api);
export const publishStory = api.publishStory.bind(api);
export const getAdminStats = api.getAdminStats.bind(api);
export const getGroupedStories = api.getGroupedStories.bind(api);
export const adminSetup = api.adminSetup.bind(api);
export const healthCheck = api.healthCheck.bind(api);
export const getSources = api.getSources.bind(api);