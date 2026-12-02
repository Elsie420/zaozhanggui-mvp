import type { AdminRuntimeStatus, Connection, DataMode, Draft, Evidence, Notice, PackageInput, Platform, PlatformFilter, Product, Report, Session, Task, TaskEvent } from './types';
import type { MediaAsset, MediaCreate, MediaRenderInput, MediaPreferences, MediaPreferencesInput, MediaModelConfig, MediaModelConfigInput, MediaModelConfigTestResult, MediaStatus, MediaWork } from './media';
import type { MerchantModels } from './merchant-ai';
import type { ChatSend, ChatStatus, Conversation, ConversationDetail, ModelConfig, ModelConfigInput } from './chat';

let csrfToken = '';
export function setCsrfToken(value: string) { csrfToken = value; }
const TOKEN_KEY = 'zzg.session.token';
let authToken = '';
try { authToken = localStorage.getItem(TOKEN_KEY) ?? ''; } catch { /* Storage may be blocked inside an iframe. */ }
export function setAuthToken(value: string) {
  authToken = value;
  try { if (value) localStorage.setItem(TOKEN_KEY, value); else localStorage.removeItem(TOKEN_KEY); } catch { /* The current tab can use the in-memory token. */ }
}
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); this.name = 'ApiError'; }
}

export async function request<T>(path: string, options: { method?: string; body?: unknown; signal?: AbortSignal; idempotencyKey?: string } = {}): Promise<T> {
  const method = options.method ?? 'GET';
  const multipart = options.body instanceof FormData;
  const headers: Record<string, string> = { Accept: 'application/json' };
  // ModelScope reserves Authorization for its own gateway credentials.
  if (authToken) headers['X-Zzg-Ctx'] = authToken;
  if (method !== 'GET') {
    if (!multipart) headers['Content-Type'] = 'application/json';
    headers['X-CSRF-Token'] = csrfToken;
    headers['Idempotency-Key'] = options.idempotencyKey ?? crypto.randomUUID();
  }
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, { method, headers, credentials: 'same-origin', signal: options.signal, ...(options.body !== undefined ? { body: multipart ? options.body as FormData : JSON.stringify(options.body) } : {}) });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, 'NETWORK_ERROR', '暂时连接不到服务，请检查网络后重试。');
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    throw new ApiError(response.status, typeof detail === 'object' ? detail?.code ?? 'REQUEST_FAILED' : 'REQUEST_FAILED', typeof detail === 'string' ? detail : detail?.message ?? `请求失败（${response.status}），请重试。`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
const id = encodeURIComponent;
function scope(platform?: PlatformFilter, mode?: DataMode) { const params = new URLSearchParams(); if (platform) params.set('platform', platform); if (mode) params.set('mode', mode); return params.size ? `?${params}` : ''; }
export const api = {
  me: () => request<Session>('/auth/me'),
  login: (login_name: string, password: string) => request<Session>('/auth/login', { method: 'POST', body: { login_name, password } }),
  logout: () => request<void>('/auth/logout', { method: 'POST', body: {} }),
  adminStatus: () => request<AdminRuntimeStatus>('/admin/status'),
  chatStatus: () => request<ChatStatus>('/chat/status'),
  chatConversations: (signal?: AbortSignal) => request<Conversation[]>('/chat/conversations', { signal }),
  chatCreate: (idempotencyKey: string) => request<Conversation>('/chat/conversations', { method: 'POST', body: {}, idempotencyKey }),
  chatConversation: (conversationId: string, signal?: AbortSignal) => request<ConversationDetail>(`/chat/conversations/${id(conversationId)}`, { signal }),
  chatSend: (conversationId: string, body: ChatSend, idempotencyKey: string) => request<unknown>(`/chat/conversations/${id(conversationId)}/messages`, { method: 'POST', body, idempotencyKey }),
  chatConfirm: (actionId: string, idempotencyKey: string) => request<unknown>(`/chat/actions/${id(actionId)}/confirm`, { method: 'POST', body: {}, idempotencyKey }),
  modelConfig: () => request<ModelConfig>('/admin/model-config'),
  modelConfigSave: (body: ModelConfigInput) => request<ModelConfig>('/admin/model-config', { method: 'PUT', body }),
  modelConfigTest: (version: number) => request<ModelConfig>('/admin/model-config/test', { method: 'POST', body: { version } }),
  mediaModelConfig: () => request<MediaModelConfig>('/admin/media-model-config'),
  mediaModelConfigSave: (body: MediaModelConfigInput) => request<MediaModelConfig>('/admin/media-model-config', { method: 'PUT', body }),
  mediaModelConfigTest: (version: number) => request<MediaModelConfigTestResult>('/admin/media-model-config/test', { method: 'POST', body: { version } }),
  connections: () => request<Connection[]>('/connections'),
  connection: (platform?: Platform) => request<Connection>(`/connection${scope(platform)}`),
  register: (alias: string, account_id: string, platform?: Platform) => request<Connection>(`/connection/registration${scope(platform)}`, { method: 'PUT', body: { alias, account_id } }),
  check: (platform?: Platform) => request<Task>(`/connection/check${scope(platform)}`, { method: 'POST', body: {} }),
  demo: (scenario: string, expected_mode_version: number, platform?: Platform) => request<Task>(`/connection/demo${scope(platform)}`, { method: 'POST', body: { scenario, expected_mode_version } }),
  mode: (target_mode: string, expected_mode_version: number, connection_check_id?: string, platform?: Platform) => request<Task>(`/connection/mode${scope(platform)}`, { method: 'POST', body: { target_mode, expected_mode_version, connection_check_id } }),
  sync: (platform?: Platform) => request<Task>(`/reports/sync${scope(platform)}`, { method: 'POST', body: {} }),
  report: (platform?: PlatformFilter, mode?: DataMode) => request<Report | null>(`/reports/latest${scope(platform, mode)}`),
  reports: (platform?: PlatformFilter, mode?: DataMode) => request<Report[]>(`/reports${scope(platform, mode)}`),
  evidence: (reportId: string) => request<Evidence>(`/reports/${id(reportId)}/evidence`),
  products: (platform?: PlatformFilter, mode?: DataMode) => request<Product[]>(`/products${scope(platform, mode)}`),
  saveInput: (productId: string, input: PackageInput) => request<Product>(`/products/${id(productId)}/input`, { method: 'PUT', body: input }),
  propose: (productId: string) => request<Task>(`/products/${id(productId)}/propose`, { method: 'POST', body: {} }),
  drafts: (platform?: PlatformFilter, mode?: DataMode) => request<Draft[]>(`/drafts${scope(platform, mode)}`),
  draft: (draftId: string) => request<Draft>(`/drafts/${id(draftId)}`),
  saveDraft: (draftId: string, expected_version: number, title: string, description: string, price_fen: number) => request<Draft>(`/drafts/${id(draftId)}`, { method: 'PUT', body: { expected_version, title, description, price_fen } }),
  confirm: (draft: Draft) => request<Draft>(`/drafts/${id(draft.id)}/confirm`, { method: 'POST', body: { expected_version: draft.version, content_hash: draft.content_hash } }),
  export: (draft: Draft) => request<{ id: string; download_url: string }>(`/drafts/${id(draft.id)}/exports`, { method: 'POST', body: { expected_version: draft.version } }),
  task: (taskId: string) => request<Task>(`/tasks/${id(taskId)}`),
  events: (taskId: string) => request<{ events: TaskEvent[]; terminal: boolean }>(`/tasks/${id(taskId)}/events`),
  notices: () => request<Notice[]>('/notifications'),
  mediaStatus: (signal?: AbortSignal) => request<MediaStatus>('/media/status', { signal }),
  merchantAiSummary: (signal?: AbortSignal) => request<MerchantModels>('/merchant-ai', { signal }),
  mediaPreferences: (signal?: AbortSignal) => request<MediaPreferences>('/media/preferences', { signal }),
  mediaSavePreferences: (body: MediaPreferencesInput, idempotencyKey?: string) => request<MediaPreferences>('/media/preferences', { method: 'PUT', body, idempotencyKey }),
  mediaDeletePreferences: (version = 0) => request<MediaPreferences>(`/media/preferences?version=${version}`, { method: 'DELETE' }),
  mediaUpload: (file: File, signal?: AbortSignal) => { const body = new FormData(); body.append('file', file); return request<MediaAsset>('/media/assets', { method: 'POST', body, signal }); },
  mediaWorks: (signal?: AbortSignal) => request<MediaWork[]>('/media/works', { signal }),
  mediaWork: (workId: string, signal?: AbortSignal) => request<MediaWork>(`/media/works/${id(workId)}`, { signal }),
  mediaCreate: (body: MediaCreate, idempotencyKey: string) => request<MediaWork>('/media/works', { method: 'POST', body, idempotencyKey }),
  mediaRender: (workId: string, body: MediaRenderInput, idempotencyKey: string) => request<MediaWork>(`/media/works/${id(workId)}/render`, { method: 'POST', body, idempotencyKey }),
  mediaRetry: (workId: string, idempotencyKey: string) => request<MediaWork>(`/media/works/${id(workId)}/retry`, { method: 'POST', body: {}, idempotencyKey }),
};
export function errorMessage(error: unknown) { return error instanceof Error ? error.message : '操作未完成，请重试。'; }
