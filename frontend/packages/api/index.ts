import axios, { AxiosError } from 'axios';
import { getCache, setCache, clearCache, createCacheKey, type TypedCacheKey } from './cache';
export { getCache, setCache, clearCache, createCacheKey, type TypedCacheKey };
import { deduplicateRequest } from './deduplication';

/* =========================
   Axios Instance
========================= */
const getBaseURL = () => {

  // 1. ALWAYS respect the explicit environment variable FIRST (e.g. https://api.elevate.samta.ai/api/)
  if (process.env.NEXT_PUBLIC_API_URL) {
    return process.env.NEXT_PUBLIC_API_URL;
  }

  // 2. Only if no env is found, attempt to construct a local fallback (useful for dev without env)
  if (typeof window !== 'undefined') {
    const hostname = window.location.hostname;
    const isLocalhost = hostname === 'localhost' || hostname === '127.0.0.1';

    // If not localhost, use a relative path to inherit the current protocol and domain
    if (!isLocalhost) {
      return '/api/';
    }

    // For local development, default to http://localhost:8000/api/
    return `http://${hostname}:8000/api/`;
  }

  // 3. Server-side fallback if all else fails
  return process.env.NEXT_PUBLIC_API_URL_FALLBACK || 'http://backend:8000/api/';
};

const api = axios.create({
  baseURL: getBaseURL(),
});

// Add JWT token and X-Tenant if available
api.interceptors.request.use((config) => {
  if (typeof window !== 'undefined') {
    const token = localStorage.getItem('dmt-access-token');
    if (token) {
      config.headers['Authorization'] = `Bearer ${token}`;
    }

    // Explicitly pull from defaults if not in config (Axios should do this but sometimes it's shaky with interceptors)
    if (!config.headers['X-Tenant'] && api.defaults.headers.common['X-Tenant']) {
      config.headers['X-Tenant'] = api.defaults.headers.common['X-Tenant'];
    }

    // Auto-inject X-Tenant from hostname if not already set (preventing overriding Admin Portal explicit setting)
    if (!config.headers['X-Tenant']) {
      const host = window.location.hostname;
      const parts = host.split('.');
      const devDomains = process.env.NEXT_PUBLIC_DEV_DOMAINS
        ? process.env.NEXT_PUBLIC_DEV_DOMAINS.split(',')
        : ['localhost', '127.0.0.1'];
      if (parts.length > 1 && !devDomains.includes(parts[0])) {
        config.headers['X-Tenant'] = parts[0];
      }
    }

    // Admin portal operations and authentication must target the public schema; strip X-Tenant
    const isPortalAdmin =
      (typeof config.data === 'string' && config.data.includes('"portal":"admin"')) ||
      (config.data && typeof config.data === 'object' && (config.data as any).portal === 'admin');
    if (isPortalAdmin && config.headers['X-Tenant']) {
      delete config.headers['X-Tenant'];
    }
  }
  return config;
});

// Interceptor for handling token refresh
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (error.response?.status === 401 && !originalRequest?._retry && originalRequest.url !== '/auth/token/refresh/') {
      originalRequest._retry = true;
      try {
        const refreshToken =
          typeof window !== 'undefined' ? localStorage.getItem('dmt-refresh-token') : null;
        if (refreshToken) {
          const response = await api.post('/auth/token/refresh/', { refresh: refreshToken });
          const { access } = response.data;
          if (typeof window !== 'undefined') {
            localStorage.setItem('dmt-access-token', access);
          }
          originalRequest.headers['Authorization'] = `Bearer ${access}`;
          return api(originalRequest);
        }
      } catch (err) {
        // Refresh failed, redirect to login
        if (typeof window !== 'undefined') {
          localStorage.removeItem('dmt-access-token');
          localStorage.removeItem('dmt-refresh-token');
          window.location.href = '/auth/login';
        }
      }
    }
    if (error.response) {
      // Handle 403 (Forbidden) and 5xx (Server Errors) via global handler
      if (error.response.status === 403 || error.response.status >= 500) {
        if (globalErrorHandler) {
          globalErrorHandler(error);
        }
      }
    }
    return Promise.reject(error);
  }
);

let globalErrorHandler: ((error: any) => void) | null = null;

export const setGlobalErrorHandler = (handler: (error: any) => void) => {
  globalErrorHandler = handler;
};

/* =========================
   Shared Types / Helpers
========================= */

export interface ApiErrorPayload {
  detail?: string;
  message?: string;
  error?: string;
  [key: string]: unknown;
}

export class ApiClientError extends Error {
  status?: number;
  data?: ApiErrorPayload | unknown;
  response?: { status?: number; data?: any };

  constructor(message: string, status?: number, data?: ApiErrorPayload | unknown, response?: { status?: number; data?: any }) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.data = data;
    this.response = response || (status !== undefined || data !== undefined ? { status, data } : undefined);
  }
}

/** Builds a query string from an object, skipping null/undefined/empty values */
function buildQuery(params: Record<string, string | number | null | undefined>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== null && v !== undefined && v !== '' && v !== 'null' && v !== 'undefined')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

export const getFileUrl = (path: string) => {
  if (!path) return '#';

  let resultUrl = path;

  if (resultUrl.startsWith('http://') || resultUrl.startsWith('https://')) {
    try {
      const urlObj = new URL(resultUrl);
      if (
        urlObj.host.includes('backend:8000') ||
        urlObj.host.includes('localhost:8000') ||
        urlObj.host.includes('127.0.0.1:8000')
      ) {
        resultUrl = urlObj.pathname + urlObj.search + urlObj.hash;
      }
    } catch (e) {
      // Ignore parsing errors
    }
  }

  if (!resultUrl.startsWith('http://') && !resultUrl.startsWith('https://')) {
    let apiBase = process.env.NEXT_PUBLIC_API_URL || 'https://api.elevate.samta.ai/api/';

    try {
      const urlObj = new URL(apiBase);

      if (typeof window !== 'undefined') {
        const hostname = window.location.hostname;
        const currentParts = hostname.split('.');
        const currentSubdomain = currentParts[0]; // e.g. "samta"

        // If it's a multi-tenant URL on the deployed server (e.g. *.elevate.samta.ai)
        if (urlObj.host.includes('elevate.samta.ai')) {
          const isUrlObjLocal = urlObj.host.includes('localhost') || urlObj.host.includes('127.0.0.1');
          if (isUrlObjLocal) {
            const port = urlObj.port || '8000';
            resultUrl = `${urlObj.protocol}//${urlObj.hostname}:${port}${path}`;
          } else {
            const origin = urlObj.origin || window.location.origin;
            if (!origin && currentSubdomain) {
              resultUrl = `https://${currentSubdomain}.elevate.samta.ai${path}`;
            } else {
              resultUrl = `${origin}${path}`;
            }
          }
        } else {
          // Local development
          const isLocal = hostname === 'localhost' || hostname === '127.0.0.1' || hostname.endsWith('.localhost');
          if (isLocal) {
            if (urlObj.host.includes('localhost') || urlObj.host.includes('127.0.0.1')) {
              const backendPort = urlObj.port || '8000';
              const baseOrigin = urlObj.origin || window.location.origin;
              const finalHost = urlObj.hostname || hostname;
              const finalProtocol = urlObj.protocol || window.location.protocol;
              resultUrl = `${finalProtocol}//${finalHost}:${backendPort}${path}`;
            } else {
              // Hybrid: local frontend connected to deployed backend
              const isUrlObjLocal = urlObj.host.includes('localhost') || urlObj.host.includes('127.0.0.1');
              if (isUrlObjLocal) {
                const port = urlObj.port || '8000';
                resultUrl = `${urlObj.protocol}//${urlObj.hostname}:${port}${path}`;
              } else {
                const origin = urlObj.origin || window.location.origin;
                if (!origin && currentSubdomain) {
                  resultUrl = `https://${currentSubdomain}.elevate.samta.ai${path}`;
                } else {
                  resultUrl = `${origin}${path}`;
                }
              }
            }
          } else {
            // Fallback to active window origin
            const cleanPort = window.location.port ? `:${window.location.port}` : '';
            resultUrl = `${window.location.protocol}//${hostname}${cleanPort}${path}`;
          }
        }
      } else {
        const cleanHost = urlObj.host;
        resultUrl = `${urlObj.protocol}//${cleanHost}${path}`;
      }
    } catch (e) {
      resultUrl = path;
    }
  }

  // --- Domain Swapping Logic ---
  // If the constructed or input URL includes api.elevate.samta.ai, swap it with the correct tenant domain
  if (typeof window !== 'undefined' && resultUrl.includes('api.elevate.samta.ai')) {
    const hostname = window.location.hostname;
    const parts = hostname.split('.');

    const devDomains = (process.env.NEXT_PUBLIC_DEV_DOMAINS || "localhost,127.0.0.1").split(',');
    const isLocal = devDomains.includes(parts[0]);

    let tenant = null;
    if (!isLocal && parts.length > 2) {
      tenant = parts[0];
    } else {
      tenant = localStorage.getItem('dmt-tenant');
    }

    if (tenant) {
      resultUrl = resultUrl.replace('api.elevate.samta.ai', `${tenant}.elevate.samta.ai`);
    }
  }

  return resultUrl;
};

function isHtmlDocumentString(value: string): boolean {
  return /^\s*<(?:!doctype|html|head|body|title|h[1-6]|p|div|pre|section|main)\b/i.test(value);
}

function getHttpStatusFallbackMessage(status?: number): string {
  if (status === 404) {
    return 'Requested resource not found';
  }
  if (status === 403) {
    return 'You do not have permission to perform this action';
  }
  if (status === 401) {
    return 'Authentication required';
  }
  if (typeof status === 'number' && status >= 500) {
    return 'Server error occurred';
  }
  return 'An unexpected API error occurred';
}

function handleApiError(error: unknown): never {
  if (axios.isAxiosError(error)) {
    const axiosErr = error as AxiosError<ApiErrorPayload>;
    const status = axiosErr.response?.status;
    const data: any = axiosErr.response?.data;
    let rawStringMessage: string | null = null;
    let htmlFallbackMessage: string | null = null;
    if (typeof data === 'string' && data.trim()) {
      if (isHtmlDocumentString(data)) {
        htmlFallbackMessage = getHttpStatusFallbackMessage(status);
      } else {
        rawStringMessage = data.trim();
      }
    }
    const message =
      rawStringMessage ||
      (typeof data?.error === 'string' ? data.error : null) ||
      (typeof data?.detail === 'string' ? data.detail : null) ||
      (typeof data?.message === 'string' ? data.message : null) ||
      (Array.isArray(data?.email) && data.email[0]) ||
      (typeof data?.email === 'string' ? data.email : null) ||
      (Array.isArray(data?.non_field_errors) && data.non_field_errors[0]) ||
      (typeof data?.non_field_errors === 'string' ? data.non_field_errors : null) ||
      htmlFallbackMessage ||
      axiosErr.message ||
      'An unexpected API error occurred';
    throw new ApiClientError(message, status, data, axiosErr.response);
  }
  throw error instanceof Error ? error : new ApiClientError('Unknown API error');
}

export const getUploadErrorMessage = (err: unknown, defaultMessage: string = 'An unexpected error occurred.'): string => {
  if (err && typeof err === 'object') {
    const errorObj = err as { status?: number; message?: string };
    if (
      errorObj.status === 413 ||
      errorObj.message?.includes('413') ||
      errorObj.message?.toLowerCase().includes('too large') ||
      errorObj.message === 'Network Error'
    ) {
      return 'Document size is too large. Please upload a smaller size document.';
    }
    if (errorObj.message && errorObj.message !== 'Unknown API error') {
      return errorObj.message;
    }
  }
  return defaultMessage;
};

/* =========================
   Identity Mapping Types
========================= */

export interface IdentityMapping {
  id: number;
  canonical_email: string;
  canonical_name: string;
  source_identities: Array<{
    system: string;
    email: string;
  }>;
  created_at: string;
  updated_at: string;
}

export interface IdentitySuggestion {
  name: string;
  emails: string[];
}

interface RequestConfig {
  cache?: boolean;
  ttl?: number;
  deduplicate?: boolean;
  headers?: Record<string, string>;
}

async function get<T>(url: string, params?: Record<string, unknown>, config?: RequestConfig): Promise<T> {
  const cacheKey = config?.cache || config?.deduplicate ? createCacheKey<T>(`${url}?${JSON.stringify(params || {})}`) : null;

  // 1. Check Cache
  if (config?.cache && cacheKey) {
    const cached = getCache(cacheKey);
    if (cached) return cached;
  }

  const performRequest = async () => {
    try {
      const res = await api.get<T>(url, {
        params,
        ...(config?.headers ? { headers: config.headers } : {})
      });
      return res.data;
    } catch (error) {
      handleApiError(error);
      throw error; // handleApiError throws, but just in case
    }
  };

  try {
    let result: T;

    // 2. Deduplication or Direct Call
    if (config?.deduplicate !== false && cacheKey) {
      if (config?.deduplicate || config?.cache) {
        result = await deduplicateRequest(cacheKey.key, performRequest);
      } else {
        result = await performRequest();
      }
    } else {
      result = await performRequest();
    }

    // 3. Set Cache
    if (config?.cache && cacheKey) {
      setCache(cacheKey, result, config.ttl);
    }

    return result;
  } catch (error) {
    throw error;
  }
}

async function post<TResponse, TBody = unknown>(url: string, body?: TBody, headers?: Record<string, string>): Promise<TResponse> {
  try {
    const res = await api.post<TResponse>(url, body, headers ? { headers } : undefined);
    return res.data;
  } catch (error) {
    handleApiError(error);
  }
}

async function patch<TResponse, TBody = unknown>(url: string, body?: TBody, headers?: Record<string, string>): Promise<TResponse> {
  try {
    const res = await api.patch<TResponse>(url, body, headers ? { headers } : undefined);
    return res.data;
  } catch (error) {
    handleApiError(error);
  }
}

async function del<TResponse = void>(url: string, headers?: Record<string, string>): Promise<TResponse> {
  try {
    const res = await api.delete<TResponse>(url, headers ? { headers } : undefined);
    return res.data;
  } catch (error) {
    handleApiError(error);
  }
}

/* =========================
   Existing Modules
========================= */

export interface AuthRegisterPayload {
  username: string;
  email: string;
  password: string;
  password2: string;
  first_name?: string;
  last_name?: string;
}

export interface AuthTokenResponse {
  access: string;
  refresh: string;
  user: any;
}

export interface AuthRefreshResponse {
  access: string;
}

export interface UserProfile {
  id: string | number;
  username: string;
  email: string;
  first_name?: string;
  last_name?: string;
  profile_picture?: string;
  custom_title?: string;
  avatar_url?: string;
  [key: string]: unknown;
}

export const auth = {
  register: (data: AuthRegisterPayload) => post<UserProfile, AuthRegisterPayload>('/auth/register/', data),
  login: (username: string, password: string, portal?: string) =>
    post<AuthTokenResponse, { username: string; password: string; portal?: string }>('/auth/token/', { username, password, portal }),
  refreshToken: (refresh: string) =>
    post<AuthRefreshResponse, { refresh: string }>('/auth/token/refresh/', { refresh }),
  getProfile: () => get<UserProfile>('/auth/profile/'),
  updateProfile: (data: FormData | Partial<UserProfile>) => {
    if (data instanceof FormData) {
      return api.patch<UserProfile>('/auth/profile/', data, {
        headers: { 'Content-Type': 'multipart/form-data' },
      }).then(res => res.data);
    }
    return patch<UserProfile, Partial<UserProfile>>('/auth/profile/', data);
  },
  logout: () => post<{ success?: boolean; detail?: string }>('/auth/logout/'),
  passwordResetRequest: (email: string) =>
    post<{ message: string }, { email: string }>('/auth/password-reset-request/', { email }),
  resetPasswordConfirm: (data: { uid: string; token: string; new_password: string }) =>
    post<{ message: string }, { uid: string; token: string; new_password: string }>('/auth/password-reset/confirm/', data),
};

export interface Tenant {
  id: string | number;
  name: string;
  slug?: string;
  code?: string;
  schema_name?: string;
  status?: 'active' | 'inactive' | 'pending' | string;
  users?: number;
  users_count?: number;
  created?: string;
  created_at?: string;
  created_on?: string;
  updated_at?: string;
  [key: string]: unknown;
}

export const tenants = {
  list: (config?: RequestConfig) => get<Tenant[]>('/admin/tenants/', {}, config),
  get: (id: string | number, config?: RequestConfig) => get<Tenant>(`/admin/tenants/${id}/`, {}, config),
  create: async (data: Partial<Tenant>) => {
    const res = await post<Tenant, Partial<Tenant>>('/admin/tenants/', data);
    clearCache('/admin/tenants');
    return res;
  },
  update: async (id: string | number, data: Partial<Tenant>) => {
    const res = await patch<Tenant, Partial<Tenant>>(`/admin/tenants/${id}/`, data);
    clearCache('/admin/tenants');
    return res;
  },
  delete: async (id: string | number) => {
    const res = await del<{ success?: boolean; detail?: string }>(`/admin/tenants/${id}/`);
    clearCache('/admin/tenants');
    return res;
  },
  activate: async (id: string | number) => {
    const res = await post<{ success?: boolean }>(`/admin/tenants/${id}/activate/`);
    clearCache('/admin/tenants');
    return res;
  },
  deactivate: async (id: string | number) => {
    const res = await post<{ success?: boolean }>(`/admin/tenants/${id}/deactivate/`);
    clearCache('/admin/tenants');
    return res;
  },
  archiveData: async (id: string | number) => {
    const res = await post<{ status: string }>(`/admin/tenants/${id}/archive-data/`);
    clearCache('/admin/tenants');
    return res;
  },
};

export interface Project {
  id: string | number;
  name: string;
  key?: string;
  description?: string;
  is_active?: boolean;
  [key: string]: unknown;
}

export const projects = {
  list: (config?: RequestConfig) => get<Project[]>('/admin/projects/', {}, config),
  get: (id: string, config?: RequestConfig) => get<Project>(`/admin/projects/${id}/`, {}, config),
  triggerSync: (id: string | number) => post<{ status: string; message: string; task_ids?: string[] }>(`/admin/projects/${id}/trigger_sync/`),
};

export interface Source {
  id: string | number;
  project?: string | number;
  name?: string;
  type?: string;
  [key: string]: unknown;
}

export const sources = {
  list: (projectId: string | number) => get<Source[]>('/admin/sources/', { project_id: projectId }),
  discover: (sourceId: string | number) => post<{ detail?: string }>(`/admin/sources/${sourceId}/discover/`),
  sync: (sourceId: string | number) => post<{ detail?: string }>(`/admin/sources/${sourceId}/sync/`),
  testConnection: (sourceId: string | number) => post<{ status: string; message: string }>(`/admin/sources/${sourceId}/test_connection/`),
  triggerSync: (sourceId: string | number) => post<{ status: string; message: string; task_id?: string }>(`/admin/sources/${sourceId}/trigger_sync/`),
  triggerPrAnalysis: (sourceId: string | number) => post<{ status: string; message: string; task_id?: string }>(`/admin/sources/${sourceId}/trigger_pr_analysis/`),
  resetSync: (sourceId: string | number) => post<{ status: string; message: string }>(`/admin/sources/${sourceId}/reset_sync/`),
  prAnalysisStatus: (sourceId: string | number) => get<{ status: string; message: string; error_message?: string; created_at?: string; finished_at?: string }>(`/admin/sources/${sourceId}/pr_analysis_status/`),
  remoteFolders: (sourceId: string | number) => get<{ status: string; folders?: { id: string; name: string }[] }>(`/admin/sources/${sourceId}/remote_folders/`),
  delete: (sourceId: string | number) => del<{ success?: boolean; detail?: string }>(`/admin/sources/${sourceId}/`),
  create: (data: any) => post<Source, any>('/admin/sources/', data),
  update: (sourceId: string | number, data: any) => patch<Source, any>(`/admin/sources/${sourceId}/`, data),
};

export interface HealthResponse {
  status?: string;
  [key: string]: unknown;
}

export const health = {
  get: () => get<HealthResponse>('/admin/health/'),
};

export interface DashboardMetrics {
  [key: string]: unknown;
}

export interface DashboardForecast {
  [key: string]: unknown;
}

export type InsightFeedbackStatus = 'accepted' | 'rejected';

export interface StarPerformerData { id?: number;[key: string]: unknown; }
export interface PolicyData { id: number; policy_file: string;[key: string]: unknown; }
export interface HolidayCalendarData { id: number; holiday_calendar_file: string;[key: string]: unknown; }
export interface EmployeeEngagementData { id: number; employee_engagement_calendar_file: string;[key: string]: unknown; }
export interface LearningAndDevelopmentData { id: number; learning_and_development_file: string;[key: string]: unknown; }
export interface OnboardingData { id: number; onboarding_file: string; title?: string;[key: string]: unknown; }
export interface EventData { id?: number;[key: string]: unknown; }
export interface HolidayData { id?: number;[key: string]: unknown; }

export const dashboard = {
  getMetrics: () => get<DashboardMetrics>('/analytics/metrics/'),
  getForecast: (integrationId: string, remainingItems = 10) =>
    get<DashboardForecast>('/analytics/forecast/', {
      integration_id: integrationId,
      remaining_items: remainingItems,
    }),
  updateInsightFeedback: (insightId: number, suggestionId: string, status: InsightFeedbackStatus) =>
    patch<{ success?: boolean; detail?: string }, { insight_id: number; suggestion_id: string; status: InsightFeedbackStatus }>(
      '/analytics/insights/feedback/',
      { insight_id: insightId, suggestion_id: suggestionId, status }
    ),
  getLeaderboard: (projectId?: string | number) =>
    get<LeaderboardResponse>(`/dashboard/leaderboard/${projectId ? `?project_id=${projectId}` : ''}`),
  getSprintComparison: (sprintA: string, sprintB: string, projectId?: string | number | null, developerId?: string | null) =>
    get<any>(`/dashboard/sprint-comparison/${buildQuery({ sprint_a: sprintA, sprint_b: sprintB, project_id: projectId, developer_id: developerId })}`),


  getStarPerformer: () =>
    get<StarPerformerData>('/homepage/star-performer/', undefined, {
      cache: true,
      deduplicate: true,
      ttl: 30 * 60 * 1000,
    }),
  getPolicies: () => get<PolicyData[]>('/homepage/policy/'),
  uploadPolicy: (formData: FormData) => post<PolicyData, FormData>('/homepage/policy/', formData),
  updatePolicy: (id: number, formData: FormData) => patch<PolicyData, FormData>(`/homepage/policy/${id}/`, formData),
  deletePolicy: (id: number) => del<{ success?: boolean }>(`/homepage/policy/${id}/`),

  getHolidayCalendars: () => get<HolidayCalendarData[]>('/homepage/holiday-calendar/'),
  uploadHolidayCalendar: (formData: FormData) => post<HolidayCalendarData, FormData>('/homepage/holiday-calendar/', formData),
  updateHolidayCalendar: (id: number, formData: FormData) => patch<HolidayCalendarData, FormData>(`/homepage/holiday-calendar/${id}/`, formData),
  deleteHolidayCalendar: (id: number) => del<{ success?: boolean }>(`/homepage/holiday-calendar/${id}/`),

  getEmployeeEngagements: () => get<EmployeeEngagementData[]>('/homepage/employee-engagement/'),
  uploadEmployeeEngagement: (formData: FormData) => post<EmployeeEngagementData, FormData>('/homepage/employee-engagement/', formData),
  updateEmployeeEngagement: (id: number, formData: FormData) => patch<EmployeeEngagementData, FormData>(`/homepage/employee-engagement/${id}/`, formData),
  deleteEmployeeEngagement: (id: number) => del<{ success?: boolean }>(`/homepage/employee-engagement/${id}/`),

  getLearningAndDevelopment: () => get<LearningAndDevelopmentData[]>('/homepage/learning-and-development/'),
  uploadLearningAndDevelopment: (formData: FormData) => post<LearningAndDevelopmentData, FormData>('/homepage/learning-and-development/', formData),
  updateLearningAndDevelopment: (id: number, formData: FormData) => patch<LearningAndDevelopmentData, FormData>(`/homepage/learning-and-development/${id}/`, formData),
  deleteLearningAndDevelopment: (id: number) => del<{ success?: boolean }>(`/homepage/learning-and-development/${id}/`),


  getOnboarding: () => get<OnboardingData[]>('/homepage/onboarding/'),
  uploadOnboarding: (formData: FormData) => post<OnboardingData, FormData>('/homepage/onboarding/', formData),
  updateOnboarding: (id: number, formData: FormData) => patch<OnboardingData, FormData>(`/homepage/onboarding/${id}/`, formData),
  deleteOnboarding: (id: number) => del<{ success?: boolean }>(`/homepage/onboarding/${id}/`),
  getEvents: () => get<EventData[]>('/homepage/events/'),
  getHolidays: () => get<HolidayData[]>('/homepage/holidays/'),

  getUserSprintTaskSummary: () => get<{ status: boolean; data: { active: number; done: number } }>('/user-sprint-task-summary/'),
};

export interface LeaderboardWinner {
  name: string;
  email: string;
  title: string;
  avatar: string;
  score: number;
  reason?: string;
  history?: { date: string; score: number }[];
}

export interface MonthLeaderboardData {
  quality: LeaderboardWinner[];
  velocity: LeaderboardWinner[];
  reviewer: LeaderboardWinner[];
  ai: LeaderboardWinner[];
  objective_ai: LeaderboardWinner[];
  throughput: LeaderboardWinner[];
  coverage: LeaderboardWinner[];
  clean_coder: LeaderboardWinner[];
}

export interface LeaderboardResponse {
  current_month: MonthLeaderboardData;
  past_month: MonthLeaderboardData;
}

/* =========================
   1.2 NEW MODULES
========================= */

/** ---------- developers ---------- */

export interface Developer {
  id: string; // This is the email
  developer_name: string;
  developer_email: string;
  projects?: { id: number; name: string; active?: boolean }[];
  [key: string]: unknown;
}

export interface DeveloperEffortTask {
  id: number | string;
  title: string;
  project_name: string | null;
  sprint_name?: string | null;
  planned_hours: number | null;
  actual_hours: number | null;
  variance_percent: number | null;
}

export interface DeveloperEffortResponse {
  planned_hours: number | null;
  actual_hours: number | null;
  variance_percent: number | null;
  tasks_missing_hours: number | null;
  tasks: DeveloperEffortTask[];
  error?: string;
}

export const developers = {
  list: (projectId?: string | number | null) => get<Developer[]>(`/developers/${buildQuery({ project_id: projectId })}`),
  getMetrics: (id: string, projectId?: string | null, sprintIds?: number[] | 'all') =>
    get<any>(`/developers/${id}/metrics/${buildQuery({ project_id: projectId, sprint_ids: sprintIds === 'all' ? 'all' : sprintIds?.join(',') })}`),
  getComparison: (id: string, projectId?: string | null, sprintIds?: number[] | 'all') =>
    get<any>(`/developers/${id}/comparison/${buildQuery({ project_id: projectId, sprint_ids: sprintIds === 'all' ? 'all' : sprintIds?.join(',') })}`),
  getTrends: (id: string, projectId?: string | null, sprintIds?: number[] | 'all') =>
    get<any>(`/developers/${id}/trends/${buildQuery({ project_id: projectId, sprint_ids: sprintIds === 'all' ? 'all' : sprintIds?.join(',') })}`),
  /** Fetches developer effort totals and per-task breakdown for the selected project/sprint scope. */
  getEffort: (
    id: string,
    projectId?: string | number | null,
    sprintIds?: number[] | 'all' | number | string,
  ) => {
    const queryParams: Record<string, string | number | null | undefined> = {
      project_id: projectId,
    };
    if (Array.isArray(sprintIds)) {
      if (sprintIds.length > 0) {
        queryParams.sprint_ids = sprintIds.join(',');
      }
    } else if (sprintIds === 'all') {
      queryParams.sprint_ids = 'all';
    } else if (sprintIds !== undefined && sprintIds !== null && sprintIds !== '') {
      queryParams.sprint_id = sprintIds;
    }
    return get<DeveloperEffortResponse>(`/developers/${id}/effort/${buildQuery(queryParams)}`);
  },
};

export const compliance = {
  listFlags: (projectId?: string | number | null, sprintId?: string | number | null, workItemId?: string | number | null, page?: number, pageSize?: number, severity?: string | null) =>
    get<any>(`/compliance-flags/${buildQuery({ project_id: projectId, sprint_id: sprintId, work_item_id: workItemId, page, page_size: pageSize, severity })}`),
  resolveFlag: (flagId: string) =>
    post<any>(`/compliance-flags/${flagId}/resolve/`, {}),
  getSummary: (projectId?: string | number | null, sprintId?: string | number | null) =>
    get<any>(`/compliance-summary/${buildQuery({ project_id: projectId, sprint_id: sprintId })}`),
  listFixedLater: (projectId?: string | number | null, sprintId?: string | number | null) =>
    get<any[]>(`/compliance-fixed-later/${buildQuery({ project_id: projectId, sprint_id: sprintId })}`),
};

export const sprints = {
  list: (projectId?: string | number | null) =>
    get<any[]>(`/sprints/${buildQuery({ project_id: projectId })}`),
};

export const search = {
  query: (q: string, limit?: number) =>
    get<{ count: number; results: any[] }>('/search/', { q, limit }),
};

/** ---------- users ---------- */

export interface UserRole {
  role_name?: string;
  [key: string]: unknown;
}

export interface User {
  id: string | number;
  username: string;
  email: string;
  role?: string | UserRole;
  designation?: string;
  status?: string;
  first_name?: string;
  last_name?: string;
  profile_picture?: string;
  custom_title?: string;
  avatar_url?: string;
  is_active?: boolean;
  date_joined?: string;
  seniority?: 'junior' | 'mid' | 'senior' | string;
  [key: string]: unknown;
}

export interface UserListFilters {
  role?: string;
  status?: string;
  [key: string]: string | undefined;
}

export type CreateUserPayload = Record<string, unknown>;
export type UpdateUserPayload = Record<string, unknown>;

export const users = {
  list: (filters?: UserListFilters) => get<User[]>('/admin/users/', filters),
  create: (data: CreateUserPayload) => post<User, CreateUserPayload>('/admin/users/', data),
  get: (id: string | number) => get<User>(`/admin/users/${id}/`),
  update: (id: string | number, data: UpdateUserPayload) =>
    patch<User, UpdateUserPayload>(`/admin/users/${id}/`, data),
  delete: (id: string | number) => del<{ success?: boolean; detail?: string }>(`/admin/users/${id}/`),
  updateRole: (id: string | number, role: string) =>
    patch<User, { role: string }>(`/admin/users/${id}/role/`, { role }),
  invite: (id: string | number) => post<{ message: string; invite_link: string; user: any }, any>(`/users/${id}/invite/`, {}),
  getSeniorityHistory: (id: string | number) =>
    get<{ id: number; seniority?: string; effective_from: string; created_at?: string }[]>(`/admin/users/${id}/seniority-history/`),
  deleteSeniorityHistory: (id: string | number, effectiveFrom: string) =>
    del<any>(`/admin/users/${id}/seniority-history/?effective_from=${encodeURIComponent(effectiveFrom)}`),
};

/** ---------- integrations ---------- */

export interface Integration {
  id: string | number;
  name?: string;
  type?: string;
  status?: string;
  config?: Record<string, unknown>;
  [key: string]: unknown;
}

export type CreateIntegrationPayload = Record<string, unknown>;
export type UpdateIntegrationPayload = Record<string, unknown>;

// Mapped to 'sources' in backend
export const integrations = {
  list: () => get<Integration[]>('/admin/sources/'),
  create: (data: CreateIntegrationPayload) =>
    post<Integration, CreateIntegrationPayload>('/admin/sources/', data),
  get: (id: string | number) => get<Integration>(`/admin/sources/${id}/`),
  update: (id: string | number, data: UpdateIntegrationPayload) =>
    patch<Integration, UpdateIntegrationPayload>(`/admin/sources/${id}/`, data),
  delete: (id: string | number) =>
    del<{ success?: boolean; detail?: string }>(`/admin/sources/${id}/`),
  sync: (id: string | number) =>
    post<{ success?: boolean; detail?: string }>(`/admin/sources/${id}/sync/`),
  testConnection: (id: string | number) =>
    post<{ success?: boolean; detail?: string; result?: unknown }>(`/admin/sources/${id}/test_connection/`),
};

/** ---------- workItems ---------- */

export interface WorkItem {
  id: string | number;
  title?: string;
  status?: string;
  assignee?: string | number;
  [key: string]: unknown;
}

export interface WorkItemFilters {
  [key: string]: string | number | boolean | undefined;
}

export type UpdateWorkItemPayload = Record<string, unknown>;

export const workItems = {
  list: (filters?: WorkItemFilters) => get<WorkItem[]>('/work-items/', filters),
  get: (id: string | number) => get<WorkItem>(`/work-items/${id}/`),
  update: (id: string | number, data: UpdateWorkItemPayload) =>
    patch<WorkItem, UpdateWorkItemPayload>(`/work-items/${id}/`, data),
};

/** ---------- pullRequests ---------- */

export interface PullRequest {
  id: string | number;
  title?: string;
  status?: string;
  author?: string;
  repository?: string;
  [key: string]: unknown;
}

export interface PullRequestFilters {
  [key: string]: string | number | boolean | undefined;
}

export const pullRequests = {
  list: (filters?: PullRequestFilters) => get<PullRequest[]>('/pull-requests/', filters),
  get: (id: string | number) => get<PullRequest>(`/pull-requests/${id}/`),
};

/** ---------- aiInsights ---------- */

export interface AiInsight {
  id: string | number;
  type?: string;
  severity?: string;
  summary?: string;
  [key: string]: unknown;
}

export interface AiInsightFilters {
  project_id?: string | number;
  insight_type?: 'general' | 'deep_sprint';
  [key: string]: string | number | boolean | undefined;
}

export type AiSuggestionFeedbackStatus = 'accepted' | 'rejected' | 'pending';

export interface AiInsightFeedbackPayload {
  suggestion_id: string;
  status: AiSuggestionFeedbackStatus;
}

export const aiInsights = {
  list: (filters?: AiInsightFilters) => get<AiInsight[]>('/ai-insights/', filters),
  get: (id: string | number) => get<AiInsight>(`/ai-insights/${id}/`),
  updateFeedback: (
    insightId: string | number,
    suggestionId: string,
    status: AiSuggestionFeedbackStatus
  ) =>
    patch<{ success?: boolean; detail?: string }, AiInsightFeedbackPayload>(
      `/ai-insights/${insightId}/feedback/`,
      { suggestion_id: suggestionId, status }
    ),
  refresh: (projectId?: number | null, insightType: string = 'general', sprintId?: number | null) =>
    post<{ status: string; message: string }>('/ai-insights/refresh/', {
      project_id: projectId,
      insight_type: insightType,
      sprint_id: sprintId
    }),
};

/** ---------- settings ---------- */

export interface SystemSettings {
  // Platform-wide settings
  [key: string]: unknown;
}

export interface UpdateSystemSettingsPayload {
  [key: string]: unknown;
}

export interface RetentionPolicy {
  work_items_months: number;
  ai_insights_months: number;
  pull_requests_months: number;
  [key: string]: unknown;
}

export interface UpdateRetentionPolicyPayload {
  [key: string]: unknown;
}

export const settings = {
  getSystemSettings: () => get<SystemSettings>('/admin/settings/', {}, { cache: true }),
  updateSystemSettings: (data: UpdateSystemSettingsPayload) =>
    patch<SystemSettings, UpdateSystemSettingsPayload>('/admin/settings/', data),
  getRetentionPolicy: (tenantId: string | number) =>
    get<RetentionPolicy>(`/admin/tenants/${tenantId}/retention-policy/`),
  updateRetentionPolicy: (tenantId: string | number, data: UpdateRetentionPolicyPayload) =>
    patch<RetentionPolicy, UpdateRetentionPolicyPayload>(
      `/admin/tenants/${tenantId}/retention-policy/`,
      data
    ),
};

export interface AuditLogEntry {
  id: number;
  action: string;
  entity_type: string;
  entity_id: string;
  actor_name: string;
  tenant_name: string;
  timestamp: string;
  new_values?: any;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export const activityLog = {
  list: (params?: { tenant?: string | number; action?: string; limit?: number; page?: number }) =>
    get<PaginatedResponse<AuditLogEntry>>('/admin/activity-log/', params),
};

/** ---------- notifications ---------- */

export interface DMTNotification {
  id: string | number;
  user_name?: string;
  sender_id?: number | null;
  sender_name?: string;
  other_user_id?: number | null;
  title?: string;
  message: string;
  notification_type: 'info' | 'success' | 'warning' | 'error' | 'qucik_update' | string;
  is_read: boolean;
  created_at: string;
  data?: Record<string, any>;
}

/** @deprecated Use DMTNotification instead */
export type Notification = DMTNotification;

export const notifications = {
  list: () => get<DMTNotification[]>('/notifications/'),
  quickUpdates: (params?: { page?: number; page_size?: number; notification_id?: string | number }) =>
    get<any>('/notifications/quick-update/', params),
  chatHistory: (userId: string | number, page: number = 1) => get<any>(`/notifications/chat-history/?user_id=${userId}&page=${page}`),
  markAsRead: (id: string | number) => post<{ status: string }>(`/notifications/${id}/mark-as-read/`),
  markAllAsRead: () => post<{ status: string }>('/notifications/mark-all-as-read/'),
  delete: (id: string | number) => del<{ success?: boolean; detail?: string }>(`/notifications/${id}/`),
  send: (data: { recipient_id: string | number; title: string; message: string; notification_type?: string }) =>
    post<DMTNotification, any>('/notifications/send/', data),
  sendBulk: (data: {
    recipient_ids: (string | number)[];
    title: string;
    message: string;
    notification_type?: string;
  }) => post<{ sent: number; failed: { id: string | number; reason: string }[] }, any>('/notifications/send-bulk/', data),
};

export const identity = {
  getMappings: (tenantId: string) => get<IdentityMapping[]>('/admin/identity-mappings/', {}, { headers: { 'X-Tenant': tenantId } }),
  getSuggestions: (tenantId: string) => get<IdentitySuggestion[]>('/admin/identity-mappings/suggestions/', {}, { headers: { 'X-Tenant': tenantId } }),
  search: (query: string, tenantId: string) => get<{ email: string; name: string }[]>(`/admin/identity-mappings/search/?q=${encodeURIComponent(query)}`, {}, { headers: { 'X-Tenant': tenantId } }),
  createMapping: (data: Partial<IdentityMapping>, tenantId: string) => post<IdentityMapping>('/admin/identity-mappings/', data, { 'X-Tenant': tenantId }),
  updateMapping: (id: number, data: Partial<IdentityMapping>, tenantId: string) => patch<IdentityMapping>(`/admin/identity-mappings/${id}/`, data, { 'X-Tenant': tenantId }),
  deleteMapping: (id: number, tenantId: string) => del<{ success?: boolean }>(`/admin/identity-mappings/${id}/`, { 'X-Tenant': tenantId }),
};

export { tags } from './knowledge-base-apis/tags-api';
export type { Tag } from './knowledge-base-apis/tags-api';

export { metadata } from './knowledge-base-apis/metadata-api';
export type { Metadata, MetadataCategory, MetadataValue } from './knowledge-base-apis/metadata-api';

export { users as knowledgeUsers } from './knowledge-base-apis/users-api';
export type { KnowledgeManager } from './knowledge-base-apis/users-api';

export { knowledgeRecords } from './knowledge-base-apis/records-api';
export type { KnowledgeRecord, RecordSearchParams, RecordVersionUI } from './knowledge-base-apis/records-api';

/** ---------- newsfeed ---------- */

export interface Comment {
  comment_id: number;
  post: number;
  user: number | { id: number; username: string; avatar_url?: string };
  user_name?: string;
  user_avatar?: string;
  comment_text: string;
  parent_comment?: number | null;
  replies?: Comment[];
  created_at: string;
  updated_at: string;
  is_updated?: boolean;
}

export interface CommentSummary {
  total_comments: number;
  comments: Comment[];
}

export const comments = {
  list: (postId: number) => {
    const url = `/news/comments/post/${postId}/`;

    return get<CommentSummary>(url);
  },
  create: (data: { post: number; comment_text: string; parent_comment?: number | null }) => {
    const url = '/news/comments/create/';

    return post<Comment, typeof data>(url, data);
  },
  update: (id: number, data: { comment_text: string }) => {
    const url = `/news/comments/update/${id}/`;

    return api.put<Comment>(url, data).then(res => res.data);
  },
  delete: (id: number) => {
    const url = `/news/comments/delete/${id}/`;

    return del<{ success?: boolean }>(url);
  },
};

export type ReactionType = 'like' | 'love' | 'haha' | 'sad';

export interface ReactionItem {
  reaction_id: number;
  post: number;
  reaction_type: ReactionType;
  user: number;
  username?: string;
  avatar_url?: string;
  created_at?: string;
}

export interface ReactionSummary {
  total_reactions: number;
  reactions: ReactionItem[];
  types: Record<ReactionType, number>;
  user_reaction?: ReactionType;
}

export const reactions = {
  getSummary: (postId: number) => {
    const url = `/news/reactions/post/${postId}/`;

    return get<ReactionSummary>(url).then(data => {

      return data;
    });
  },
  create: (data: { post: number; reaction_type: ReactionType }) => {
    const url = '/news/reactions/create/';

    return post<{ success: boolean; reaction: any }, typeof data>(url, data).then(res => {

      return res;
    });
  },
  delete: (postId: number) => {
    const url = `/news/reactions/delete/${postId}/`;

    return del<{ success: boolean }>(url).then(res => {

      return res;
    });
  },
};

export { getWebSocketManager } from './websocket';
export type { TelemetryMessage } from './websocket';

/** ---------- orgChart ---------- */

export interface OrgChartUser {
  id: number;
  full_name: string;
  email: string;
  username: string;
  role_id: number;
  role: string;
  department: string;
  parent_id: number | null;
  is_active: boolean;
  children: OrgChartUser[];
}

export interface OrgChartCreatePayload {
  email: string;
  first_name?: string;
  last_name?: string;
  designation?: number | string;
  department?: string;
  parent?: number | string;
}

export interface OrgChartUpdatePayload {
  first_name?: string;
  last_name?: string;
  designation?: number | string;
  department?: string;
  parent?: number | string;
  is_active?: boolean;
}

export interface OrgChartActionResponse {
  status: boolean;
  message: string;
  data?: OrgChartUser;
  [key: string]: unknown;
}

export interface OrgDropdownItem {
  id: number | string;
  name?: string;
  role_name?: string;
  [key: string]: unknown;
}

export interface AutocompleteItem {
  id?: number | string;
  name?: string;
  full_name?: string;
  email?: string;
  role?: string;
  department?: string;
  [key: string]: unknown;
}

export const orgChart = {
  getHierarchy: () => get<{ status: boolean; message: string; data: OrgChartUser[] }>('/org-chart/'),
  createOrUpdateUser: (data: OrgChartCreatePayload) =>
    post<OrgChartActionResponse, OrgChartCreatePayload>('/org-chart/', data),
  updateUser: (id: number | string, data: OrgChartUpdatePayload) =>
    api.put<OrgChartActionResponse>(`/org-chart/${id}/`, data).then(res => res.data),
  deleteUser: (id: number | string) => del<OrgChartActionResponse>(`/org-chart/${id}/`),
  getUsersDropdown: () => get<{ status: boolean; data: OrgDropdownItem[] }>('/org-users/'),
  getRolesDropdown: () => get<{ status: boolean; data: OrgDropdownItem[] }>('/org-roles/'),
  searchAutocomplete: (query: string) => get<{ status: boolean; data: AutocompleteItem[] }>(`/org-users/autocomplete/?q=${encodeURIComponent(query)}`),
  createRole: (role_name: string) => post<{ id: number; role_name: string; dep_name?: string;[key: string]: unknown }, { role_name: string }>('/roles/', { role_name }),
  getDepartments: () => get<{ status: boolean; data: { id: number; name: string }[] }>('/org-departments/'),
  createDepartment: (name: string) => post<{ status: boolean; message: string; data: { id: number; name: string } }, { name: string }>('/org-departments/', { name }),
};
export const companyBaseline = {
  getBaseline: (params?: Record<string, unknown>) => get<any>('/admin/company-baseline/', params),
  updateBaseline: (data: any) => post<any, any>('/admin/company-baseline/', data),
  deleteWorkloadSettingsVersion: (effectiveFrom: string) =>
    del<any>(`/admin/company-baseline/?workload_settings_effective_from=${encodeURIComponent(effectiveFrom)}`),
};

/** ---------- resourceAllocations ---------- */

export interface AllocationDeveloperSummary {
  id: number;
  full_name: string;
}

export interface AllocationProjectHeader {
  id: number;
  name: string;
  key?: string;
}

export interface DeveloperAllocationItem {
  id?: number;
  project_id: number;
  project_name?: string;
  project_key?: string;
  percentage_allocated: number;
}

export interface DeveloperMatrixRow {
  developer_id: number;
  developer_name: string;
  total_allocated_percentage: number;
  remaining_capacity_percentage: number;
  is_over_capacity: boolean;
  allocations: Record<string | number, number>;
}

export interface ResourceAllocationOverviewData {
  month: number;
  year: number;
  monthly_status: 'DRAFT' | 'PUBLISHED' | string;
  projects: AllocationProjectHeader[];
  developers: DeveloperMatrixRow[];
}

export interface SaveAllocationItemPayload {
  project_id: number;
  percentage_allocated: number;
}

export interface SaveAllocationPayload {
  user_id: number;
  month: number;
  year: number;
  status?: 'DRAFT' | 'PUBLISHED' | string;
  allocations: SaveAllocationItemPayload[];
}

export interface SaveAllocationResponse {
  status: boolean;
  message: string;
  data?: {
    user_id: number;
    user_email?: string;
    month: number;
    year: number;
    status: string;
    total_allocation_percentage: number;
    allocations: DeveloperAllocationItem[];
  };
}

export interface PublishAllocationPayload {
  month: number;
  year: number;
}

export interface PublishAllocationResponse {
  status: boolean;
  message: string;
  data?: {
    month: number;
    year: number;
    status: string;
    published_at: string;
  };
}

export const resourceAllocations = {
  getOverview: (params?: { month?: number; year?: number; status?: string }) =>
    get<{ status: boolean; data: ResourceAllocationOverviewData }>(
      `/allocations/overview/${buildQuery({
        month: params?.month,
        year: params?.year,
        status: params?.status && params.status !== 'ALL' ? params.status : undefined,
      })}`
    ),

  save: (data: SaveAllocationPayload) =>
    post<SaveAllocationResponse, SaveAllocationPayload>('/allocations/', data),

  publish: (data: PublishAllocationPayload) =>
    post<PublishAllocationResponse, PublishAllocationPayload>('/allocations/publish/', data),
};


export interface IndividualWorkload {
  total: number;
  in_progress: number;
  completed: number;
  todo: number;
  status?: 'Overloaded' | 'Balanced' | 'Underutilised' | string | null;
  percentile?: number | null;
  effective_load?: number;
  capacity?: number;
  ideal_min?: number;
  ideal_max?: number;
}

export interface WorkloadWarning {
  code: 'settings_not_set' | 'allocation_not_published' | 'level_not_set' | 'allocation_not_set' | 'no_sprint_data' | string;
  message: string;
}

export interface WorkloadWarningsResponse {
  warnings: WorkloadWarning[];
}

export const workloadWarnings = {
  get: (projectId?: string | number | null) =>
    get<WorkloadWarningsResponse>(
      `/dashboard/workload-warnings/${buildQuery({
        project_id: projectId && projectId !== 'all' ? projectId : undefined,
      })}`
    ),
};

export default api;
