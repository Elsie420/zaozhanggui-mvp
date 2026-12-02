import type { DataMode, PlatformFilter } from './types';

export interface ChatCard { type: string; title?: string; data: Record<string, unknown> }
export interface ChatMessage {
  id: string; role: 'user' | 'assistant'; text: string; status: string;
  execution_mode?: string | null; fallback_reason?: string | null;
  platform: PlatformFilter; mode: DataMode; task_id?: string | null;
  cards: ChatCard[]; created_at: string;
}
export interface Conversation { id: string; title: string; created_at: string; updated_at: string }
export interface ConversationDetail extends Conversation { messages: ChatMessage[] }
export interface ChatSend { text: string; platform: PlatformFilter; mode: DataMode }
export interface ChatStatus { model_available: boolean; reason?: string }
export type ThinkingMode = 'non_reasoning' | 'enable_thinking_false' | 'reasoning_effort_none';
export interface ModelCapabilities { connection?: boolean; tools?: boolean; thinking_off?: boolean; verified?: boolean }
export interface ModelConfig {
  version: number; base_url: string; model: string; enabled: boolean; has_api_key: boolean;
  thinking_mode: ThinkingMode; capabilities: ModelCapabilities; diagnostic?: string;
}
export interface ModelConfigInput {
  base_url: string; model: string; enabled: boolean; api_key?: string;
  clear_api_key: boolean; thinking_mode: ThinkingMode; expected_version?: number;
}

export function shouldSendChat(event: { key: string; shiftKey: boolean; isComposing: boolean; keyCode?: number }) {
  return event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229;
}
export function chatPending(message: Pick<ChatMessage, 'role' | 'status'>) {
  return message.role === 'assistant' && ['queued', 'running', 'waiting', 'pending'].includes(message.status);
}
export function safeExportUrl(value: unknown): string | null {
  return typeof value === 'string' && /^\/api\/v1\/exports\/[a-f0-9-]+\/download$/.test(value) ? value : null;
}
