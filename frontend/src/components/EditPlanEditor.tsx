import { Icon } from './Icon';
import { editPlanError, mediaTags, subtitleStyles, type EditPlan, type MediaAsset, type MusicSource, type SubtitleStyle } from '../media';

export function EditPlanEditor({ plan, assets, referenceAudioAllowed, disabled, onChange }: { plan: EditPlan; assets: MediaAsset[]; referenceAudioAllowed: boolean; disabled: boolean; onChange: (plan: EditPlan) => void }) {
  const duration = plan.segments.reduce((total, segment) => total + segment.duration, 0);
  const update = (value: Partial<EditPlan>) => onChange({ ...plan, ...value });
  const changeSegment = (index: number, value: Partial<EditPlan['segments'][number]>) => {
    const segments = plan.segments.map((segment, item) => item === index ? { ...segment, ...value } : segment);
    update({ segments, duration_seconds: Math.round(segments.reduce((sum, segment) => sum + segment.duration, 0) * 100) / 100 });
  };
  const changeSubtitle = (index: number, value: Partial<EditPlan['subtitles'][number]>) => update({ subtitles: plan.subtitles.map((subtitle, item) => item === index ? { ...subtitle, ...value } : subtitle) });
  const moveSegment = (index: number, direction: number) => {
    const segments = [...plan.segments];
    [segments[index], segments[index + direction]] = [segments[index + direction], segments[index]];
    update({ segments });
  };
  return <fieldset className="edit-plan-editor" disabled={disabled}>
    <div className="section-heading"><h2>镜头与字幕</h2><span className="edit-duration">{Number.isFinite(duration) ? duration.toFixed(1) : '—'} 秒</span></div>
    <div className="edit-timeline" aria-label="镜头时长分布">{plan.segments.map((segment, index) => <span key={index} className={`edit-timeline-${segment.tag}`} style={{ flexGrow: Math.max(segment.duration || 0, 0.1) }} title={`${segment.label || `镜头 ${index + 1}`} · ${segment.duration} 秒`}>{index + 1}</span>)}</div>
    <div className="edit-segment-list">{plan.segments.map((segment, index) => <div className="edit-segment-row" key={index}>
      <div className="edit-segment-heading"><strong>镜头 {index + 1}<small>{segment.label || mediaTags.find(tag => tag.value === segment.tag)?.label}</small></strong><div className="inline-items"><button type="button" className="icon-button edit-move-up" title="向前移动" aria-label={`镜头 ${index + 1} 向前移动`} disabled={index === 0} onClick={() => moveSegment(index, -1)}><Icon name="arrow" size={15} /></button><button type="button" className="icon-button" title="向后移动" aria-label={`镜头 ${index + 1} 向后移动`} disabled={index === plan.segments.length - 1} onClick={() => moveSegment(index, 1)}><Icon name="arrow" size={15} /></button><button type="button" className="icon-button" title="删除镜头" aria-label={`删除镜头 ${index + 1}`} disabled={plan.segments.length === 1} onClick={() => { const segments = plan.segments.filter((_, item) => item !== index); update({ segments, duration_seconds: segments.reduce((sum, item) => sum + item.duration, 0) }); }}><Icon name="trash" size={15} /></button></div></div>
      <label className="edit-segment-source">素材<select value={segment.asset_id} onChange={event => { const asset = assets.find(item => item.id === event.target.value); changeSegment(index, { asset_id: event.target.value, tag: asset?.tag ?? segment.tag }); }}>{assets.map(asset => <option value={asset.id} key={asset.id}>{asset.filename}</option>)}</select></label>
      <div className="edit-fields-two"><label>素材起点 / 秒<input type="number" min="0" max="600" step="any" value={segment.input_start} onChange={event => changeSegment(index, { input_start: Number(event.target.value) })} /></label><label>使用时长 / 秒<input type="number" min="0.4" max="60" step="any" value={segment.duration} onChange={event => changeSegment(index, { duration: Number(event.target.value) })} /></label></div>
    </div>)}</div>
    <button className="text-button edit-add-shot" type="button" disabled={plan.segments.length >= 40 || !assets.length} onClick={() => { const asset = assets[0]; if (!asset) return; const segments = [...plan.segments, { asset_id: asset.id, input_start: 0, duration: 3, tag: asset.tag ?? 'dish', label: '' }]; update({ segments, duration_seconds: segments.reduce((sum, item) => sum + item.duration, 0) }); }}><Icon name="plus" size={15} />添加镜头</button>
    <div className="section-heading"><h2>字幕</h2><button className="text-button" type="button" disabled={plan.subtitles.length >= 100} onClick={() => update({ subtitles: [...plan.subtitles, { start: 0, end: Math.min(3, duration), text: '' }] })}><Icon name="plus" size={15} />添加字幕</button></div>
    <div className="edit-subtitle-list">{plan.subtitles.map((subtitle, index) => <div className="edit-subtitle-row" key={index}>
      <label className="edit-subtitle-text">字幕 {index + 1}<input maxLength={120} value={subtitle.text} onChange={event => changeSubtitle(index, { text: event.target.value })} /></label>
      <div className="edit-subtitle-times"><label>开始 / 秒<input type="number" min="0" max="60" step="any" value={subtitle.start} onChange={event => changeSubtitle(index, { start: Number(event.target.value) })} /></label><label>结束 / 秒<input type="number" min="0.001" max="60" step="any" value={subtitle.end} onChange={event => changeSubtitle(index, { end: Number(event.target.value) })} /></label><button type="button" className="icon-button" title="删除字幕" aria-label={`删除字幕 ${index + 1}`} onClick={() => update({ subtitles: plan.subtitles.filter((_, item) => item !== index) })}><Icon name="trash" size={16} /></button></div>
    </div>)}</div>
    <div className="edit-fields-two"><label>字幕字体<select value={plan.subtitle_style} onChange={event => update({ subtitle_style: event.target.value as SubtitleStyle })}>{subtitleStyles.map(style => <option key={style.value} value={style.value}>{style.label}</option>)}</select></label><label>音轨<select value={plan.music_source} onChange={event => update({ music_source: event.target.value as MusicSource })}><option value="original">自己素材的原声</option><option value="reference" disabled={!referenceAudioAllowed}>参考视频原声</option><option value="none">静音</option></select></label></div>
    {editPlanError(plan) && <p className="edit-validation" role="status">{editPlanError(plan)}</p>}
  </fieldset>;
}
