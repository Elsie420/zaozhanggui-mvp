import { request } from './api';

export type Capability = 'vision' | 'asr' | 'planner' | 'customer_service';
export type ModelBackend = 'compatible' | 'local_vision' | 'local_whisper';
export interface MerchantProfile {
  capability: Capability; version: number; backend: ModelBackend; enabled: boolean;
  configured: boolean; base_url: string; model: string; has_api_key: boolean;
}
export interface MerchantModels {
  profiles: MerchantProfile[];
  availability: Record<'local_vision' | 'local_whisper', { available: boolean; model: string }>;
}
export interface MerchantProfileInput {
  expected_version: number; backend: ModelBackend; enabled: boolean; base_url: string;
  model: string; api_key?: string; clear_api_key: boolean;
}
export const merchantAI = {
  config: () => request<MerchantModels>('/merchant-ai'),
  save: (capability: Capability, body: MerchantProfileInput) => request<MerchantProfile>(`/merchant-ai/${capability}`, { method: 'PUT', body }),
  remove: (capability: Capability, expected_version: number) => request<MerchantProfile>(`/merchant-ai/${capability}`, { method: 'DELETE', body: { expected_version } }),
  test: (capability: Capability, expected_version: number) => request<{ ok: boolean; message: string }>(`/merchant-ai/${capability}/test`, { method: 'POST', body: { expected_version } }),
};
