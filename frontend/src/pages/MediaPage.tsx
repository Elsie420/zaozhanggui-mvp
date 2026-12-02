import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError, errorMessage } from '../api';
import { CoverStudio } from '../components/CoverStudio';
import { EditPlanEditor } from '../components/EditPlanEditor';
import MerchantModelSettings from '../components/MerchantModelSettings';
import { Icon } from '../components/Icon';
import { Badge, Drawer, EmptyState, ErrorBox, Loading } from '../components/UI';
import { dateTime } from '../lib/format';
import { defaultEditing, editModes, editPlanError, hasSavedMediaPreferences, mediaDownloadUrl, mediaError, mediaIsActive, mediaProgress, mediaStatusLabel, mediaTags, subtitleStyles, type EditingOptions, type EditPlan, type MediaAsset, type MediaCopy, type MediaCreate, type MediaKind, type MediaPreferences, type MediaRenderInput, type MediaStatus, type MediaTag, type MediaWork, type MusicSource, type SubtitleStyle } from '../media';
import type { Draft } from '../types';
import '../editing.css';

type Material = { asset: MediaAsset; tag: MediaTag; preview: string; size: number };
type Pending = { key: string; type: 'create'; body: MediaCreate } | { key: string; type: 'render'; id: string; body: MediaRenderInput } | { key: string; type: 'retry'; id: string };
const emptyCopy: MediaCopy = { title: '', selling_points: '', price_text: '' };
function readPending(key: string): Pending | null {
  try { const value = JSON.parse(sessionStorage.getItem(key) ?? 'null'); return value && typeof value.key === 'string' && ['create', 'render', 'retry'].includes(value.type) ? value as Pending : null; } catch { return null; }
}

export function MediaPage({ drafts, storeId }: { drafts: Draft[]; storeId: string }) {
  const storageKey = `zaozhanggui-media-pending:${storeId}`;
  const [status, setStatus] = useState<MediaStatus | null>(null);
  const [works, setWorks] = useState<MediaWork[]>([]);
  const [selectedByKind, setSelectedByKind] = useState<Record<MediaKind, string>>({ image: '', video: '' });
  const [previewKind, setPreviewKind] = useState<MediaKind>('image');
  const [kind, setKind] = useState<MediaKind>('image');
  const [copy, setCopy] = useState<MediaCopy>(emptyCopy);
  const [materials, setMaterials] = useState<Material[]>([]);
  const [options, setOptions] = useState<EditingOptions>(defaultEditing);
  const [reference, setReference] = useState<Material | null>(null);
  const [preferences, setPreferences] = useState<MediaPreferences | null>(null);
  const [memoryNotes, setMemoryNotes] = useState('');
  const [memoryBusy, setMemoryBusy] = useState(false);
  const [memoryMessage, setMemoryMessage] = useState('');
  const [models, setModels] = useState<{ capability: string; configured: boolean; model: string }[]>([]);
  const [modelError, setModelError] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [listError, setListError] = useState('');
  const [pending, setPending] = useState<Pending | null>(() => readPending(storageKey));
  const [editing, setEditing] = useState<MediaWork | null>(null);
  const [editCopy, setEditCopy] = useState<MediaCopy>(emptyCopy);
  const [editPlan, setEditPlan] = useState<EditPlan | undefined>();
  const [refreshKey, setRefreshKey] = useState(0);
  const previews = useRef(new Set<string>());
  const uploadController = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const actionBusy = useRef(false);
  const worksReadVersion = useRef(0);
  const optionsTouched = useRef(false);
  const memoryTouched = useRef(false);
  const selected = works.find(work => work.kind === previewKind && work.id === selectedByKind[previewKind]) ?? works.find(work => work.kind === previewKind);
  const countOf = (target: MediaKind) => works.filter(work => work.kind === target).length;
  const active = works.some(mediaIsActive);
  const locked = busy || uploading || memoryBusy || !!pending;
  const memorySaved = hasSavedMediaPreferences(preferences);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; uploadController.current?.abort(); previews.current.forEach(url => URL.revokeObjectURL(url)); previews.current.clear(); };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const readVersion = ++worksReadVersion.current;
    setLoading(true);
    void Promise.allSettled([api.mediaStatus(controller.signal), api.mediaWorks(controller.signal), api.mediaPreferences(controller.signal), api.merchantAiSummary(controller.signal)]).then(results => {
      if (controller.signal.aborted) return;
      if (results[0].status === 'fulfilled') { setStatus(results[0].value); setError(''); }
      else setError(errorMessage(results[0].reason));
      if (readVersion === worksReadVersion.current) {
        if (results[1].status === 'fulfilled') { const rows = results[1].value; setWorks(previous => [...previous.filter(work => work.id.startsWith('local-cover-')), ...rows]); setListError(''); }
        else setListError(errorMessage(results[1].reason));
      }
      if (results[2].status === 'fulfilled') {
        const saved = results[2].value;
        setPreferences(saved); if (!memoryTouched.current) setMemoryNotes(saved.notes);
        if (!optionsTouched.current) setOptions(value => ({ ...value, ...saved.preferences, music_source: saved.preferences.music_source === 'reference' ? 'original' : saved.preferences.music_source }));
      } else setMemoryMessage(errorMessage(results[2].reason));
      if (results[3].status === 'fulfilled') { setModels(results[3].value.profiles); setModelError(''); }
      else setModelError(errorMessage(results[3].reason));
      setLoading(false);
    });
    return () => controller.abort();
  }, [refreshKey]);
  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      const readVersion = ++worksReadVersion.current;
      try { const rows = await api.mediaWorks(controller.signal); if (!controller.signal.aborted && readVersion === worksReadVersion.current) { setWorks(previous => [...previous.filter(work => work.id.startsWith('local-cover-')), ...rows]); setListError(''); } }
      catch (reason) { if (!controller.signal.aborted && readVersion === worksReadVersion.current) setListError(errorMessage(reason)); }
      finally { if (!controller.signal.aborted) timer = setTimeout(() => void poll(), 5000); }
    };
    timer = setTimeout(() => void poll(), 5000);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [active]);

  const remember = useCallback((value: Pending | null) => {
    setPending(value);
    try { if (value) sessionStorage.setItem(storageKey, JSON.stringify(value)); else sessionStorage.removeItem(storageKey); } catch { /* In-memory key remains usable when browser storage is unavailable. */ }
  }, [storageKey]);
  async function execute(operation: Pending) {
    if (actionBusy.current) return;
    actionBusy.current = true;
    ++worksReadVersion.current;
    setBusy(true); setError(''); remember(operation);
    try {
      const work = operation.type === 'create' ? await api.mediaCreate(operation.body, operation.key) : operation.type === 'render' ? await api.mediaRender(operation.id, operation.body, operation.key) : await api.mediaRetry(operation.id, operation.key);
      if (!mounted.current) return;
      ++worksReadVersion.current;
      remember(null);
      setWorks(rows => [work, ...rows.filter(row => row.id !== work.id)]); setSelectedByKind(rows => ({ ...rows, [work.kind]: work.id })); setPreviewKind(work.kind); setEditing(null);
      if (operation.type === 'create' && operation.body.editing?.remember_preferences) void api.mediaPreferences().then(value => { if (mounted.current) setPreferences(value); }).catch(() => undefined);
    } catch (reason) {
      if (!mounted.current) return;
      // Authentication failures and conflicts cannot disprove an earlier acceptance.
      if (reason instanceof ApiError && [400, 413, 415, 422].includes(reason.status)) remember(null);
      setError(errorMessage(reason));
    } finally { actionBusy.current = false; if (mounted.current) setBusy(false); }
  }
  async function upload(files: FileList | null) {
    if (!files?.length || locked) return;
    const incoming = Array.from(files);
    if (materials.length + incoming.length > (kind === 'image' ? 1 : 10)) { setError(kind === 'image' ? '宣传图最多使用一张实拍照片。' : '一份作品最多使用 10 项素材。'); return; }
    if (incoming.some(file => file.size > 50 * 1024 * 1024) || incoming.reduce((sum, file) => sum + file.size, materials.reduce((sum, item) => sum + item.size, reference?.size ?? 0)) > 200 * 1024 * 1024) { setError('单个素材请小于 50 MB，含参考视频的素材合计请小于 200 MB。'); return; }
    const allowed = kind === 'image' ? ['image/jpeg', 'image/png', 'image/webp'] : ['image/jpeg', 'image/png', 'image/webp', 'video/mp4'];
    if (incoming.some(file => !allowed.includes(file.type))) { setError('请选择 JPG、PNG、WebP 照片，或 MP4 视频。'); return; }
    const controller = new AbortController(); uploadController.current = controller;
    setUploading(true); setError('');
    try {
      for (const file of incoming) {
        const asset = await api.mediaUpload(file, controller.signal);
        if (controller.signal.aborted) return;
        const preview = URL.createObjectURL(file); previews.current.add(preview);
        setMaterials(rows => [...rows, { asset, tag: options.mode === 'talking' ? 'person' : 'dish', preview, size: file.size }]);
      }
    } catch (reason) { if (!controller.signal.aborted) setError(errorMessage(reason)); }
    finally { if (mounted.current) setUploading(false); }
  }
  function changeOptions(value: Partial<EditingOptions>) { optionsTouched.current = true; setOptions(previous => ({ ...previous, ...value })); }
  async function uploadReference(file?: File) {
    if (!file || locked) return;
    if (file.type !== 'video/mp4') { setError('参考视频请选择 MP4 文件。'); return; }
    if (file.size > 50 * 1024 * 1024 || materials.reduce((sum, item) => sum + item.size, file.size) > 200 * 1024 * 1024) { setError('参考视频须小于 50 MB，全部素材合计须小于 200 MB。'); return; }
    const controller = new AbortController(); uploadController.current = controller;
    setUploading(true); setError('');
    try {
      const asset = await api.mediaUpload(file, controller.signal);
      if (controller.signal.aborted) return;
      const preview = URL.createObjectURL(file); previews.current.add(preview);
      if (reference) { URL.revokeObjectURL(reference.preview); previews.current.delete(reference.preview); }
      setReference({ asset, preview, size: file.size, tag: 'dish' });
      changeOptions({ reference_audio_authorized: false, music_source: 'original' });
    } catch (reason) { if (!controller.signal.aborted) setError(errorMessage(reason)); }
    finally { if (mounted.current) setUploading(false); }
  }
  function removeReference() {
    if (reference) { URL.revokeObjectURL(reference.preview); previews.current.delete(reference.preview); }
    setReference(null); changeOptions({ reference_asset_id: undefined, reference_audio_authorized: false, music_source: 'original' });
  }
  async function refreshModels() {
    try { const value = await api.merchantAiSummary(); if (mounted.current) { setModels(value.profiles); setModelError(''); } }
    catch (reason) { if (mounted.current) setModelError(errorMessage(reason)); }
  }
  async function saveMemory(clear = false) {
    if (memoryBusy || !preferences) return;
    setMemoryBusy(true); setMemoryMessage('');
    try {
      const value = clear ? await api.mediaDeletePreferences(preferences.version) : await api.mediaSavePreferences({ expected_version: preferences.version, preferences: { mode: options.mode, duration_seconds: options.duration_seconds, subtitle_style: options.subtitle_style, music_source: options.music_source }, notes: memoryNotes });
      if (!mounted.current) return;
      setPreferences(value); setMemoryNotes(value.notes); memoryTouched.current = false; setMemoryMessage(clear ? '门店创作记忆已清空。' : '门店创作记忆已保存。');
      if (clear) { optionsTouched.current = false; setOptions(previous => ({ ...previous, ...value.preferences })); }
    } catch (reason) { if (mounted.current) setMemoryMessage(errorMessage(reason)); }
    finally { if (mounted.current) setMemoryBusy(false); }
  }
  function removeMaterial(id: string) {
    setMaterials(rows => rows.filter(item => { if (item.asset.id !== id) return true; URL.revokeObjectURL(item.preview); previews.current.delete(item.preview); return false; }));
  }
  function switchKind(next: MediaKind) {
    if (locked) return;
    setKind(next); setError('');
  }
  function create(event: FormEvent) {
    event.preventDefault();
    if (locked) return;
    if (kind === 'video' && !materials.length) { setError('先上传至少一项实拍素材，再开始制作。'); return; }
    if (options.music_source === 'reference' && (!reference || !options.reference_audio_authorized)) { setError('使用参考视频原声前，请确认已获音频使用授权。'); return; }
    if (['vision', 'asr', 'planner'].some(capability => options[`use_${capability}` as 'use_vision' | 'use_asr' | 'use_planner'] && !models.some(model => model.capability === capability && model.configured))) { setError('请先配置已勾选的模型服务，或取消对应分析选项。'); return; }
    void execute({ key: crypto.randomUUID(), type: 'create', body: { ...copy, title: copy.title.trim(), kind, assets: materials.map(item => ({ asset_id: item.asset.id, tag: item.tag })), allow_ai: kind === 'image', ...(kind === 'video' ? { editing: { ...options, reference_asset_id: reference?.asset.id } } : {}) } });
  }
  function addLocalCover(work: MediaWork) {
    ++worksReadVersion.current;
    setWorks(rows => [work, ...rows.filter(row => row.id !== work.id)]);
    setSelectedByKind(rows => ({ ...rows, [work.kind]: work.id })); setPreviewKind(work.kind);
    setError('');
  }
  function openEditor(work: MediaWork) {
    setEditing(work); setEditCopy({ title: work.title, selling_points: work.selling_points, price_text: work.price_text });
    setEditPlan(work.editing?.plan ? JSON.parse(JSON.stringify(work.editing.plan)) as EditPlan : undefined);
    setError('');
  }
  const ready = kind === 'image' ? true : !!(status?.enabled && status.video_ready);
  const confirmedDrafts = drafts.filter(draft => draft.status.toUpperCase() === 'CONFIRMED');

  return <div className="content-workspace">
    <div className="page-heading"><div><h1>内容创作<span className="heading-dot">.</span></h1></div><span className="pill-note"><Icon name="spark" size={16} />封面与短片</span></div>
    <ErrorBox message={error} onRetry={!pending ? () => setRefreshKey(value => value + 1) : undefined} />
    {pending && <div className="media-recovery" role="status"><div><strong>上一次提交还没有确认结果</strong><p>确认结果后再开始下一份，避免重复制作。</p></div><button className="button button-secondary" disabled={busy} onClick={() => void execute(pending)}>{busy ? '正在查询…' : '继续查询本次提交'}</button></div>}
    {loading && !status ? <Loading text="正在准备内容创作…" /> : <>
      {status && !ready && <div className="subtle-panel media-setup"><Icon name="help" size={19} /><div><strong>{status.enabled ? '创作服务正在准备' : '内容创作尚未启用'}</strong><p>{status.message || '请联系管理员配置创作服务后使用。'} 已保存的作品仍可预览和下载。</p></div></div>}
      {kind === 'video' && <details className="editing-service-settings" onToggle={event => { if (!(event.currentTarget as HTMLDetailsElement).open) void refreshModels(); }}><summary><span><Icon name="shield" size={17} />本店模型服务</span><span className="muted">{models.filter(model => ['vision', 'asr', 'planner'].includes(model.capability) && model.configured).length} / 3 已配置<Icon name="chevron" size={15} /></span></summary><MerchantModelSettings capabilities={['vision', 'asr', 'planner']} onChanged={() => void refreshModels()} /></details>}
      <div className="media-layout">
        <section className="media-form-card">
          <div className="tabs" role="tablist" aria-label="创作类型"><button role="tab" aria-selected={kind === 'image'} className={kind === 'image' ? 'active' : ''} disabled={locked} onClick={() => switchKind('image')}>一键生图</button><button role="tab" aria-selected={kind === 'video'} className={kind === 'video' ? 'active' : ''} disabled={locked} onClick={() => switchKind('video')}>自动成片</button></div>
          {kind === 'image' ? <CoverStudio copy={copy} onCopyChange={setCopy} onGenerated={addLocalCover} /> : <>
            <form onSubmit={create} className="media-form">
              <fieldset disabled={locked}>
                <div className="edit-mode-switch" role="radiogroup" aria-label="短片类型">{editModes.map((mode, index) => <button type="button" role="radio" aria-checked={options.mode === mode.value} tabIndex={options.mode === mode.value ? 0 : -1} className={options.mode === mode.value ? 'active' : ''} key={mode.value} onClick={() => changeOptions({ mode: mode.value, music_source: mode.value === 'talking' ? 'original' : options.music_source })} onKeyDown={event => { if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return; event.preventDefault(); const nextIndex = event.key === 'Home' ? 0 : event.key === 'End' ? editModes.length - 1 : (index + (event.key === 'ArrowLeft' ? -1 : 1) + editModes.length) % editModes.length; const next = editModes[nextIndex]; changeOptions({ mode: next.value, music_source: next.value === 'talking' ? 'original' : options.music_source }); (event.currentTarget.parentElement?.children[nextIndex] as HTMLButtonElement)?.focus(); }}><strong>{mode.label}</strong><span>{mode.detail}</span></button>)}</div>
                {confirmedDrafts.length > 0 && <label>从已确认套餐带入<select defaultValue="" onChange={event => { const draft = confirmedDrafts.find(item => item.id === event.target.value); if (draft) setCopy({ title: draft.content.title.slice(0, 40), selling_points: draft.content.description.slice(0, 150), price_text: `${(draft.content.price_fen / 100).toFixed(2)}元` }); }}><option value="">自行填写</option>{confirmedDrafts.map(draft => <option value={draft.id} key={draft.id}>{draft.content.title}</option>)}</select></label>}
                <label>宣传主题<span className="media-required">必填</span><input required maxLength={40} placeholder="例如：今天来一份招牌双人餐" value={copy.title} onChange={event => setCopy(value => ({ ...value, title: event.target.value }))} /></label>
                <label>菜品与卖点<textarea rows={3} maxLength={150} placeholder="写写菜品、口味、分量，或你想让客人记住的好。" value={copy.selling_points} onChange={event => setCopy(value => ({ ...value, selling_points: event.target.value }))} /></label>
                <label>价格文案<span className="muted">选填</span><input maxLength={30} placeholder="例如：双人套餐 59.9 元" value={copy.price_text} onChange={event => setCopy(value => ({ ...value, price_text: event.target.value }))} /></label>
                <div className="editing-section-heading"><h2>参考视频</h2><span className="muted">选填</span></div>
                {reference ? <div className="edit-reference"><video src={reference.preview} controls playsInline preload="metadata" aria-label="参考视频预览" /><div><strong>{reference.asset.filename}</strong><span>{(reference.size / 1024 / 1024).toFixed(1)} MB</span><button type="button" className="icon-button" title="移除参考视频" aria-label="移除参考视频" onClick={removeReference}><Icon name="trash" size={17} /></button></div></div> : <label className="media-upload edit-reference-upload"><Icon name="plus" size={20} /><strong>上传参考视频</strong><span>MP4 · 不超过 50 MB</span><input type="file" accept="video/mp4" aria-label="上传参考视频" onChange={event => { void uploadReference(event.target.files?.[0]); event.target.value = ''; }} /></label>}
                <div className="media-material-heading"><strong>实拍素材</strong><span className="muted">{materials.length} / 10 项</span></div>
                {materials.length > 0 && <div className="media-materials">{materials.map(item => <article className="media-material" key={item.asset.id}>{item.asset.kind === 'video' ? <video src={item.preview} muted preload="metadata" aria-label={item.asset.filename} /> : <img src={item.preview} alt={item.asset.filename} />}<div><strong title={item.asset.filename}>{item.asset.filename}</strong><select aria-label={`${item.asset.filename}的素材类型`} value={item.tag} onChange={event => setMaterials(rows => rows.map(row => row.asset.id === item.asset.id ? { ...row, tag: event.target.value as MediaTag } : row))}>{mediaTags.map(tag => <option key={tag.value} value={tag.value}>{tag.label}</option>)}</select></div><button type="button" className="icon-button" onClick={() => removeMaterial(item.asset.id)} aria-label={`移除${item.asset.filename}`}><Icon name="trash" size={17} /></button></article>)}</div>}
                {materials.length < 10 && <label className="media-upload"><Icon name="plus" size={22} /><strong>{uploading ? '正在上传素材…' : '添加照片或视频'}</strong><span>JPG / PNG / WebP / MP4 · 单项不超过 50 MB</span><input type="file" accept="image/jpeg,image/png,image/webp,video/mp4" multiple onChange={event => { void upload(event.target.files); event.target.value = ''; }} /></label>}
                <div className="editing-section-heading"><h2>成片设置</h2><span className="muted">9:16 竖屏</span></div>
                <div className="edit-fields-two"><label>目标时长 / 秒<input type="number" min="10" max="60" step="1" required value={options.duration_seconds} onChange={event => changeOptions({ duration_seconds: Number(event.target.value) })} /></label><label>字幕字体<select value={options.subtitle_style} onChange={event => changeOptions({ subtitle_style: event.target.value as SubtitleStyle })}>{subtitleStyles.map(style => <option key={style.value} value={style.value}>{style.label}</option>)}</select></label></div>
                <label>音轨<select value={options.music_source} onChange={event => changeOptions({ music_source: event.target.value as MusicSource })}><option value="original">自己素材的原声</option><option value="reference" disabled={!reference}>参考视频原声</option><option value="none">静音</option></select></label>
                {options.music_source === 'reference' && <label className="checkbox-label edit-checkbox"><input type="checkbox" checked={options.reference_audio_authorized} required onChange={event => changeOptions({ reference_audio_authorized: event.target.checked })} /><span>我已获参考视频音频的使用授权<small>将使用整条原声音轨，可能包含人声和音效。</small></span></label>}
                <div className="editing-section-heading"><h2>模型分析</h2><button className="text-button" type="button" onClick={() => void refreshModels()}><Icon name="refresh" size={13} />刷新状态</button></div>
                <div className="edit-model-options">{([{ capability: 'vision', key: 'use_vision', label: '画面分析' }, { capability: 'asr', key: 'use_asr', label: '语音识别' }, { capability: 'planner', key: 'use_planner', label: '剪辑规划' }] as const).map(service => { const model = models.find(item => item.capability === service.capability); return <label className="checkbox-label edit-checkbox" key={service.key}><input type="checkbox" checked={options[service.key]} disabled={!model?.configured && !options[service.key]} onChange={event => changeOptions({ [service.key]: event.target.checked })} /><span>{service.label}<small>{model?.configured ? model.model : '未配置'}</small></span><Badge tone={model?.configured ? 'green' : 'neutral'}>{model?.configured ? '可用' : '待配置'}</Badge></label>; })}</div>
                {modelError && <ErrorBox message={modelError} onRetry={() => void refreshModels()} />}
                {(options.use_vision || options.use_asr || options.use_planner) && <p className="edit-billing-note"><Icon name="shield" size={14} />已选服务将使用本店模型账号；费用按服务商规则计入该账号。</p>}
                <details className="edit-memory"><summary><span><Icon name="clock" size={16} />门店创作记忆</span><span className="muted">{memorySaved ? '已保存' : '未保存'}<Icon name="chevron" size={14} /></span></summary><label>风格偏好与禁用内容<textarea rows={3} maxLength={2000} placeholder="例如：菜品用暖光，不展示后厨人员正脸，结尾保留店名。" value={memoryNotes} onChange={event => { memoryTouched.current = true; setMemoryNotes(event.target.value); }} /></label><div className="edit-memory-actions"><button type="button" className="button button-secondary" disabled={memoryBusy || !preferences} onClick={() => void saveMemory()}><Icon name="check" size={14} />{memoryBusy ? '正在保存…' : '保存记忆'}</button><button type="button" className="icon-button" title="清空门店创作记忆" aria-label="清空门店创作记忆" disabled={memoryBusy || !preferences || (!memorySaved && !memoryNotes.trim())} onClick={() => void saveMemory(true)}><Icon name="trash" size={16} /></button></div>{memoryMessage && <p className="edit-memory-message" role="status">{memoryMessage}</p>}</details>
                <label className="checkbox-label edit-checkbox"><input type="checkbox" checked={options.remember_preferences} onChange={event => changeOptions({ remember_preferences: event.target.checked })} /><span>记住本次成片设置</span></label>
              </fieldset>
              <button className="button button-primary media-submit" type="submit" disabled={locked || !ready || !copy.title.trim() || !materials.length}><Icon name="spark" size={18} />{busy ? '正在提交…' : uploading ? '正在上传素材…' : '开始自动成片'}</button>
            </form>
          </>}
        </section>
        <section className="media-preview-card"><div className="section-heading"><h2>作品预览</h2>{selected && <Badge tone={selected.status === 'succeeded' ? 'green' : selected.status === 'failed' || selected.status === 'unknown' ? 'orange' : 'neutral'}>{mediaStatusLabel[selected.status]}</Badge>}</div>
          <div className="tabs media-preview-tabs" role="tablist" aria-label="预览作品类型">
            {(['image', 'video'] as MediaKind[]).map(target => <button key={target} role="tab" aria-selected={previewKind === target} className={previewKind === target ? 'active' : ''} onClick={() => setPreviewKind(target)}>{target === 'image' ? '宣传图' : '短片'}<span className="media-tab-count">{countOf(target)}</span>{works.some(work => work.kind === target && mediaIsActive(work)) && <span className="media-tab-dot" title="有作品正在制作" />}</button>)}
          </div>
          {selected ? <>
            <div className={`media-preview media-preview-${selected.kind}`}>{selected.output_url ? selected.kind === 'video' ? <video key={selected.output_url} controls playsInline preload="metadata" poster={selected.cover_url ?? undefined} src={selected.output_url} aria-label={selected.title} /> : <img src={selected.output_url} alt={selected.title} /> : <div className="media-progress">{mediaIsActive(selected) ? <><span className="spinner" /><strong>{mediaProgress(selected)}</strong><p>可以切换页面，稍后回来查看作品。</p></> : <><Icon name="help" size={32} /><strong>{mediaStatusLabel[selected.status]}</strong><p>{mediaError(selected.error) || '请查看作品状态后再继续。'}</p></>}</div>}</div>
            <div className="media-preview-meta"><h3>{selected.title}</h3><p>{dateTime(selected.created_at)} · {selected.kind === 'image' ? '宣传图' : `${selected.editing?.plan?.duration_seconds ?? selected.editing?.duration_seconds ?? 20} 秒竖屏短片`}</p></div>
            {mediaError(selected.error) && <ErrorBox message={mediaError(selected.error)} />}
            {!!selected.warnings?.length && <div className="edit-work-warnings" role="status">{selected.warnings.map((warning, index) => <p key={index}><Icon name="help" size={14} />{warning}</p>)}</div>}
            {selected.status === 'unknown' && <p className="media-form-note">生成是否受理需要管理员核对，暂不重复生成。</p>}
            {selected.editing?.plan && <details className="edit-result-plan"><summary><span><Icon name="receipt" size={16} />剪辑方案</span><span className="muted">{selected.editing.plan.segments.length} 个镜头<Icon name="chevron" size={14} /></span></summary>{selected.editing.analysis?.summary && <p className="edit-plan-summary">{selected.editing.analysis.summary}</p>}<div className="edit-timeline" aria-label="成片镜头分布">{selected.editing.plan.segments.map((segment, index) => <span key={index} className={`edit-timeline-${segment.tag}`} style={{ flexGrow: Math.max(segment.duration, 0.1) }} title={`${segment.label} · ${segment.duration} 秒`}>{index + 1}</span>)}</div><ol>{selected.editing.plan.segments.map((segment, index) => <li key={index}><span>{segment.label || mediaTags.find(tag => tag.value === segment.tag)?.label || `镜头 ${index + 1}`}</span><small>{segment.duration.toFixed(1)} 秒</small></li>)}</ol></details>}
            <div className="media-work-actions">{selected.output_url && <a className="button button-primary" href={mediaDownloadUrl(selected.output_url)} download><Icon name="download" size={17} />下载作品</a>}{selected.cover_url && <a className="button button-secondary" href={mediaDownloadUrl(selected.cover_url)} download><Icon name="download" size={15} />封面</a>}{selected.status === 'succeeded' && !selected.id.startsWith('local-cover-') && <button className="text-button" disabled={locked} onClick={() => openEditor(selected)}>{selected.editing?.plan ? '调整剪辑' : '修改文案'}</button>}{selected.status === 'failed' && selected.can_retry !== false && <button className="button button-secondary" disabled={locked} onClick={() => void execute({ type: 'retry', id: selected.id, key: crypto.randomUUID() })}><Icon name="refresh" size={15} />继续制作</button>}</div>
          </> : <EmptyState icon="spark" title={previewKind === 'image' ? '还没有宣传图' : '还没有短片'}>{previewKind === 'image' ? '填好文案，生成第一张宣传图。' : '上传实拍素材，剪出第一条小店短片。'}</EmptyState>}
        </section>
      </div>
      <section className="media-history"><div className="section-heading"><h2>我的作品<span className="media-count">{works.length}</span></h2><button className="text-button" onClick={() => setRefreshKey(value => value + 1)} disabled={loading}><Icon name="refresh" size={14} />刷新作品</button></div><ErrorBox message={listError} onRetry={() => setRefreshKey(value => value + 1)} />{works.length ? <div className="media-work-grid">{works.map(work => <button key={work.id} className={`media-work ${selected?.id === work.id ? 'is-selected' : ''}`} onClick={() => { setSelectedByKind(rows => ({ ...rows, [work.kind]: work.id })); setPreviewKind(work.kind); }}><span className="media-work-thumb">{work.cover_url || (work.kind === 'image' && work.output_url) ? <img src={work.cover_url || work.output_url!} alt="" loading="lazy" /> : <Icon name={work.kind === 'image' ? 'spark' : 'receipt'} size={24} />}</span><span><strong>{work.title}</strong><small>{work.kind === 'image' ? '宣传图' : '短片'} · {dateTime(work.created_at)}</small><span className={`media-work-state media-work-state-${work.status}`}>{mediaStatusLabel[work.status]}</span></span><Icon name="chevron" size={16} /></button>)}</div> : !loading && <p className="media-history-empty">还没有作品，先做第一份小店内容吧。</p>}</section>
    </>}
    {editing && <Drawer title={editPlan ? '调整剪辑' : '修改作品文案'} onClose={() => { if (!busy) setEditing(null); }} wide={!!editPlan}><form className="media-form edit-work-form" onSubmit={event => { event.preventDefault(); if (!locked && (!editPlan || !editPlanError(editPlan))) void execute({ type: 'render', id: editing.id, body: { ...editCopy, ...(editPlan ? { plan: editPlan } : {}) }, key: crypto.randomUUID() }); }}><fieldset disabled={locked}><label>宣传主题<input required maxLength={40} value={editCopy.title} onChange={event => setEditCopy(value => ({ ...value, title: event.target.value }))} /></label><label>菜品与卖点<textarea rows={3} maxLength={150} value={editCopy.selling_points} onChange={event => setEditCopy(value => ({ ...value, selling_points: event.target.value }))} /></label><label>价格文案<input maxLength={30} value={editCopy.price_text} onChange={event => setEditCopy(value => ({ ...value, price_text: event.target.value }))} /></label></fieldset>{editPlan && <EditPlanEditor plan={editPlan} assets={editing.assets} referenceAudioAllowed={!!editing.editing?.reference_asset_id && !!editing.editing.reference_audio_authorized} disabled={locked} onChange={setEditPlan} />}<ErrorBox message={error} /><button type="submit" className="button button-primary media-submit" disabled={locked || !editCopy.title.trim() || !!(editPlan && editPlanError(editPlan))}><Icon name="check" size={16} />{busy ? '正在提交…' : '保存并重新导出'}</button></form></Drawer>}
  </div>;
}
