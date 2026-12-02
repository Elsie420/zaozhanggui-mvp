import { request } from './api';

export type CustomerPlatform = 'douyin' | 'meituan' | 'taobao-shangou';
export const customerPlatforms: { id: CustomerPlatform; name: string; short: string }[] = [
  { id: 'douyin', name: '抖音生活服务', short: '抖音' },
  { id: 'meituan', name: '美团餐饮到店', short: '美团' },
  { id: 'taobao-shangou', name: '淘宝闪购到店', short: '淘宝闪购' },
];
export interface CustomerMessage { id: string; role: 'customer' | 'staff' | 'assistant' | 'handoff_rule'; text: string; created_at: string; delivery: 'mock_only' }
export interface CustomerConversation {
  id: string; platform: CustomerPlatform; account_id: string; customer_id: string; customer_name: string;
  memory: string; auto_reply: boolean; revision: number; updated_at: string; last_message?: CustomerMessage;
  messages?: CustomerMessage[]; pending?: boolean;
}
export interface CustomerStoreSettings { name: string; hours: string; address: string; phone: string; extra: string; revision?: number }
export interface CustomerAutoResult { status: string; message?: string; delivery: 'mock_only'; handoff?: boolean }
export interface CustomerModelStatus { configured: boolean; model: string | null; message?: string }
const base = '/customer-service';
const id = encodeURIComponent;
export const customerApi = {
  conversations: () => request<CustomerConversation[]>(`${base}/conversations`),
  detail: (conversationId: string) => request<CustomerConversation>(`${base}/conversations/${id(conversationId)}`),
  settings: () => request<CustomerStoreSettings>(`${base}/settings`),
  saveSettings: (body: CustomerStoreSettings) => request<CustomerStoreSettings>(`${base}/settings`, { method: 'PUT', body: { name: body.name, hours: body.hours, address: body.address, phone: body.phone, extra: body.extra } }),
  modelStatus: () => request<CustomerModelStatus>(`${base}/model/status`),
  update: (conversation: CustomerConversation, body: { memory?: string; auto_reply?: boolean }) => request<CustomerConversation>(`${base}/conversations/${id(conversation.id)}`, { method: 'PATCH', body: { ...body, expected_revision: conversation.revision } }),
  remove: (conversationId: string) => request<void>(`${base}/conversations/${id(conversationId)}`, { method: 'DELETE' }),
  receive: (body: { platform: CustomerPlatform; customer_id: string; customer_name: string; text: string; event_id: string; generate_reply: boolean }) => request<{ conversation_id: string; auto_result?: CustomerAutoResult }>(`${base}/mock/messages`, { method: 'POST', body }),
  generate: (conversationId: string) => request<CustomerAutoResult>(`${base}/mock/conversations/${id(conversationId)}/generate`, { method: 'POST', body: {} }),
  reply: (conversationId: string, text: string, requestId: string) => request(`${base}/mock/conversations/${id(conversationId)}/reply`, { method: 'POST', body: { text, request_id: requestId } }),
};
