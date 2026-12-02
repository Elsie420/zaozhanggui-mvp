export type MediaKind = 'image' | 'video';
export interface MediaModelConfig {
  version: number; enabled: boolean; base_url: string; image_model: string; video_model: string;
  has_api_key: boolean; runtime_override: boolean;
}
export interface MediaModelConfigInput {
  expected_version: number; enabled: boolean; base_url: string; image_model: string; video_model: string;
  api_key?: string; clear_api_key: boolean;
}

export interface MediaModelConfigTestResult {
  ok: boolean;
  message: string;
}
export type MediaTag = 'dish' | 'making' | 'store' | 'person';
export interface MediaAsset { id: string; kind: MediaKind; filename: string; url?: string; download_url?: string; tag?: MediaTag }
export interface MediaCopy { title: string; selling_points: string; price_text: string }
export type EditMode = 'dish' | 'talking' | 'promo';
export type MusicSource = 'original' | 'reference' | 'none';
export type SubtitleStyle = 'bold' | 'clean' | 'serif';
export interface EditingPreferences { mode: EditMode; duration_seconds: number; subtitle_style: SubtitleStyle; music_source: MusicSource }
export interface MediaPreferences { version: number; saved?: boolean; preferences: EditingPreferences; notes: string }
export interface MediaPreferencesInput { expected_version: number; preferences: EditingPreferences; notes: string }
export interface EditingOptions extends EditingPreferences {
  reference_asset_id?: string; reference_audio_authorized: boolean;
  use_vision: boolean; use_asr: boolean; use_planner: boolean; remember_preferences: boolean;
}
export interface EditSegment { asset_id: string; input_start: number; duration: number; tag: MediaTag; label: string }
export interface EditSubtitle { start: number; end: number; text: string }
export interface EditPlan { duration_seconds: number; segments: EditSegment[]; subtitles: EditSubtitle[]; subtitle_style: SubtitleStyle; music_source: MusicSource }
export interface MediaRenderInput extends MediaCopy { plan?: EditPlan }
export interface MediaCreate extends MediaCopy { kind: MediaKind; assets: { asset_id: string; tag: MediaTag }[]; allow_ai: boolean; package_id?: string; editing?: EditingOptions }
export interface MediaStatus { enabled: boolean; configured: boolean; image_ready: boolean; video_ready: boolean; message: string; limits?: Record<string, number | string> }
export interface MediaWork extends MediaCopy {
  id: string; kind: MediaKind; status: 'queued' | 'running' | 'succeeded' | 'failed' | 'unknown';
  can_retry?: boolean;
  progress: string | number | Record<string, unknown> | null; error: string | { message?: string; code?: string } | null;
  created_at: string; assets: MediaAsset[]; output_url: string | null; cover_url: string | null;
  warnings?: string[];
  editing?: EditingOptions & { plan?: EditPlan; analysis?: { summary?: string; reference?: { duration?: number; cut_times?: number[]; beat_times?: number[] }; [key: string]: unknown } };
}
export const mediaTags: { value: MediaTag; label: string }[] = [{ value: 'dish', label: '菜品' }, { value: 'making', label: '制作' }, { value: 'store', label: '门店' }, { value: 'person', label: '人物口播' }];
export const editModes: { value: EditMode; label: string; detail: string }[] = [{ value: 'dish', label: '菜品展示', detail: '音乐卡点' }, { value: 'talking', label: '人物口播', detail: '老板 / 店员' }, { value: 'promo', label: '探店促销', detail: '套餐 / 到店' }];
export const subtitleStyles: { value: SubtitleStyle; label: string }[] = [{ value: 'bold', label: '醒目黑体' }, { value: 'clean', label: '简洁白字' }, { value: 'serif', label: '宋体标题' }];
export const defaultEditing: EditingOptions = { mode: 'dish', duration_seconds: 20, subtitle_style: 'bold', music_source: 'original', reference_audio_authorized: false, use_vision: false, use_asr: false, use_planner: false, remember_preferences: true };
export function hasSavedMediaPreferences(value: MediaPreferences | null): boolean {
  if (!value) return false;
  if (typeof value.saved === 'boolean') return value.saved;
  return !!value.notes.trim() || (Object.keys(value.preferences) as (keyof EditingPreferences)[]).some(key => value.preferences[key] !== defaultEditing[key]);
}
export function editPlanError(plan: EditPlan): string {
  const duration = plan.segments.reduce((total, segment) => total + segment.duration, 0);
  if (plan.segments.length > 40) return '一条短片最多使用 40 个镜头。';
  if (!plan.segments.length || !Number.isFinite(duration) || duration < 3 || duration > 60) return '成片总时长须为 3 至 60 秒。';
  if (plan.segments.some(segment => !Number.isFinite(segment.input_start) || segment.input_start < 0 || segment.input_start > 600 || !Number.isFinite(segment.duration) || segment.duration < 0.4 || segment.duration > 60)) return '素材起点须在 0 至 600 秒，每个镜头的时长须为 0.4 至 60 秒。';
  if (plan.subtitles.some(subtitle => !Number.isFinite(subtitle.start) || !Number.isFinite(subtitle.end) || subtitle.start < 0 || subtitle.end <= subtitle.start || subtitle.end > duration + 0.05)) return '字幕结束时间须晚于开始时间，且不能超过成片总时长。';
  return '';
}
export const mediaStatusLabel: Record<MediaWork['status'], string> = { queued: '等待制作', running: '正在制作', succeeded: '制作完成', failed: '制作未完成', unknown: '生成状态待核对' };
export function mediaIsActive(work: MediaWork) { return work.status === 'queued' || work.status === 'running'; }
export function mediaError(error: MediaWork['error']) { return typeof error === 'string' ? error : error?.message ?? ''; }
export function mediaProgress(work: MediaWork) {
  if (typeof work.progress === 'string') return work.progress;
  if (typeof work.progress === 'number') return `已完成 ${work.progress}%`;
  const message = work.progress?.message ?? work.progress?.stage;
  return typeof message === 'string' ? message : mediaStatusLabel[work.status];
}
export function mediaDownloadUrl(url: string) { return /^(data:|blob:)/.test(url) ? url : `${url}${url.includes('?') ? '&' : '?'}download=true`; }
