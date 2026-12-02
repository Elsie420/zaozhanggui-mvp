import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { api, errorMessage } from '../api';
import type { MediaModelConfig, MediaModelConfigInput } from '../media';
import { Icon } from '../components/Icon';
import { ErrorBox, Loading } from '../components/UI';

export function MediaModelConfigPanel() {
  const [config, setConfig] = useState<MediaModelConfig | null>(null);
  const [baseUrl, setBaseUrl] = useState('');
  const [imageModel, setImageModel] = useState('');
  const [videoModel, setVideoModel] = useState('');
  const [enabled, setEnabled] = useState(false);
  const [key, setKey] = useState('');
  const [clearKey, setClearKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState('');
  const [diagnostic, setDiagnostic] = useState('');
  const changed = !!config && (baseUrl !== config.base_url || imageModel !== config.image_model || videoModel !== config.video_model || enabled !== config.enabled || !!key.trim() || clearKey);

  useEffect(() => {
    let active = true;
    api.mediaModelConfig().then(value => {
      if (!active) return;
      setConfig(value); setBaseUrl(value.base_url); setImageModel(value.image_model);
      setVideoModel(value.video_model); setEnabled(value.enabled);
    }).catch(reason => { if (active) setError(errorMessage(reason)); });
    return () => { active = false; };
  }, []);

  async function save(event?: FormEvent) {
    event?.preventDefault();
    if (!config) return;
    setBusy(true); setError('');
    const body: MediaModelConfigInput = {
      expected_version: config.version, enabled, base_url: baseUrl.trim(),
      image_model: imageModel.trim(), video_model: videoModel.trim(), clear_api_key: clearKey,
      ...(key.trim() ? { api_key: key.trim() } : {}),
    };
    try {
      const value = await api.mediaModelConfigSave(body);
      setConfig(value); setEnabled(value.enabled); setKey(''); setClearKey(false);
      setBaseUrl(value.base_url); setImageModel(value.image_model); setVideoModel(value.video_model);
      setDiagnostic('配置已保存。');
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); }
  }

  async function testConnection() {
    if (!config) return;
    setBusy(true); setTesting(true); setError(''); setDiagnostic('');
    try {
      const result = await api.mediaModelConfigTest(config.version);
      setDiagnostic(result.message);
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); setTesting(false); }
  }

  return <section className="model-config card media-model-config" aria-label="内容创作模型配置">
    <div className="section-heading"><div><span className="eyebrow">平台运行设置</span><h2>内容创作模型</h2></div>
      {config && <span className={`badge ${config.enabled && !config.runtime_override ? 'badge-green' : 'badge-orange'}`}>
        {config.runtime_override ? '被运维开关关闭' : config.enabled ? '媒体制作已启用' : '媒体制作未启用'}
      </span>}
    </div>
    <p className="model-config-intro">平台图片与视频生成服务为可选配置；真实素材剪辑可直接启用。商家分析模型在各自门店设置，密钥加密保存且不回显。</p>
    <ErrorBox message={error} />
    {!config ? error ? null : <Loading text="正在读取内容创作配置…" /> : <form onSubmit={save}>
      <fieldset disabled={busy} className="model-config-fields media-model-fields">
        <label>接口地址<input type="url" value={baseUrl} onChange={event => { setBaseUrl(event.target.value); setDiagnostic(''); }} maxLength={500} autoComplete="url" /></label>
        <label>图片生成模型<input value={imageModel} onChange={event => { setImageModel(event.target.value); setDiagnostic(''); }} placeholder="gpt-image-2" maxLength={160} autoComplete="off" /></label>
        <label>视频生成模型<input value={videoModel} onChange={event => { setVideoModel(event.target.value); setDiagnostic(''); }} placeholder="MiniMax-H3" maxLength={160} autoComplete="off" /></label>
        <label>API Key <span className="small muted">{config.has_api_key ? '已配置，留空保留' : '选填'}</span>
          <input type="password" value={key} onChange={event => { setKey(event.target.value); setDiagnostic(''); }} autoComplete="new-password"
            placeholder={config.has_api_key ? '不回显已保存密钥' : '输入服务端加密保存的密钥'} disabled={clearKey || busy} maxLength={4000} /></label>
        {config.has_api_key && <label className="checkbox-label media-clear-key"><input type="checkbox" checked={clearKey}
          onChange={event => { setClearKey(event.target.checked); if (event.target.checked) setKey(''); setDiagnostic(''); }} />清除已保存的 API Key</label>}
        <label className="checkbox-label media-enable-toggle"><input type="checkbox" checked={enabled}
          onChange={event => { setEnabled(event.target.checked); setDiagnostic(''); }} disabled={config.runtime_override} />在当前部署环境启用媒体制作</label>
      </fieldset>
      {config.runtime_override && <p className="model-diagnostic" role="status">运维紧急开关 MEDIA_KILL_SWITCH 已关闭媒体制作，请先在部署环境解除。</p>}
      {diagnostic && <p className="model-diagnostic" role="status">{diagnostic}</p>}
      <div className="model-policy"><Icon name="shield" size={17} /><span>关闭时保留作品与素材；后台 Worker 保持待命，开关生效无需重启。</span></div>
      <div className="model-config-actions"><button className="button button-primary" type="submit" disabled={busy || config.runtime_override}>
        {busy && !testing ? '正在保存…' : enabled ? '保存并启用' : '保存设置'}
      </button><button className="button button-secondary" type="button" disabled={busy || changed || !config.has_api_key || !config.version} onClick={() => void testConnection()}>
        <Icon name="link" size={16} />{testing ? '正在测试…' : '测试连接'}
      </button></div>
      <p className="model-config-note">{changed ? '请先保存当前修改，再测试连接。' : !config.has_api_key ? '真实素材剪辑无需 API Key；测试生成服务连接前，请先保存对应密钥。' : '测试只验证 API Key 与接口连通性，不会生成图片或视频。'} · 图片模型：{imageModel || '未填写'} · 视频模型：{videoModel || '未填写'} · 配置版本 v{config.version}</p>
    </form>}
  </section>;
}
