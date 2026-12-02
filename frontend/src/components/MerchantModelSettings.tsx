import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { errorMessage } from '../api';
import { merchantAI } from '../merchant-ai';
import type { Capability, MerchantModels, MerchantProfile, ModelBackend } from '../merchant-ai';
import { ErrorBox, Loading } from './UI';
import { Icon } from './Icon';
import './merchant-model-settings.css';

const labels: Record<Capability, string> = { vision: '画面分析', asr: '语音识别', planner: '剪辑规划', customer_service: '客服回复' };
const defaults: Record<Capability, string> = { vision: '', asr: '', planner: 'deepseek-flash', customer_service: 'deepseek-flash' };
const allCapabilities: Capability[] = ['vision', 'asr', 'planner', 'customer_service'];

function ProfileEditor({ profile, availability, onSaved }: {
  profile: MerchantProfile; availability: MerchantModels['availability']; onSaved: (profile: MerchantProfile) => void;
}) {
  const [backend, setBackend] = useState<ModelBackend>(profile.backend);
  const [baseUrl, setBaseUrl] = useState(profile.base_url);
  const [model, setModel] = useState(profile.model);
  const [enabled, setEnabled] = useState(profile.enabled);
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const changed = backend !== profile.backend || baseUrl !== profile.base_url || model !== profile.model || enabled !== profile.enabled || !!key;
  const local = profile.capability === 'vision' ? 'local_vision' : profile.capability === 'asr' ? 'local_whisper' : null;

  function replace(value: MerchantProfile) {
    onSaved(value); setBackend(value.backend); setBaseUrl(value.base_url); setModel(value.model); setEnabled(value.enabled); setKey('');
  }

  async function save(event: FormEvent) {
    event.preventDefault(); setBusy('save'); setError(''); setMessage('');
    try {
      const value = await merchantAI.save(profile.capability, { expected_version: profile.version, backend,
        base_url: baseUrl.trim(), model: model.trim(), enabled, clear_api_key: false, ...(key.trim() ? { api_key: key.trim() } : {}) });
      replace(value); setMessage('已保存');
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(''); }
  }

  async function test() {
    setBusy('test'); setError(''); setMessage('');
    try { setMessage((await merchantAI.test(profile.capability, profile.version)).message); }
    catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(''); }
  }

  async function remove() {
    setBusy('remove'); setError(''); setMessage('');
    try { replace(await merchantAI.remove(profile.capability, profile.version)); setMessage('已清除配置和密钥'); }
    catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(''); }
  }

  function preset(value: string) {
    if (value === 'deepseek') { setBaseUrl('https://api.deepseek.com'); setModel(defaults[profile.capability]); setBackend('compatible'); }
    else if (value === 'local' && local) { setBackend(local); setModel(availability[local].model); setBaseUrl(''); }
    else { setBackend('compatible'); setBaseUrl(''); setModel(''); }
    setMessage('');
  }

  const presetValue = backend !== 'compatible' ? 'local' : baseUrl === 'https://api.deepseek.com' ? 'deepseek' : 'custom';
  return <form className="merchant-model-row" onSubmit={event => void save(event)}>
    <div className="merchant-model-title"><h3>{labels[profile.capability]}</h3><span className={`badge ${profile.configured ? 'badge-green' : 'badge-orange'}`}>{profile.configured ? '已配置' : '未启用'}</span></div>
    <fieldset disabled={!!busy} className="merchant-model-fields">
      <label>服务<select value={presetValue} onChange={event => preset(event.target.value)}>
        <option value="custom">自选兼容接口</option>
        {(profile.capability === 'planner' || profile.capability === 'customer_service') && <option value="deepseek">DeepSeek</option>}
        {local && <option value="local" disabled={!availability[local].available}>{local === 'local_vision' ? '自建画面分析服务' : '本地 Whisper'}{!availability[local].available ? '（未安装）' : ''}</option>}
      </select></label>
      {backend === 'compatible' ? <>
        <label>接口地址<input value={baseUrl} type="url" placeholder="https://服务商地址/v1" maxLength={500} onChange={event => { setBaseUrl(event.target.value); setMessage(''); }} autoComplete="off" required /></label>
        <label>模型名称<input value={model} placeholder={profile.capability === 'vision' ? '支持图像输入的模型' : profile.capability === 'asr' ? '支持音频转写的模型' : 'deepseek-flash'} maxLength={160} onChange={event => { setModel(event.target.value); setMessage(''); }} autoComplete="off" required /></label>
        <label>API Key<input type="password" value={key} placeholder={profile.has_api_key ? '已保存，留空保留' : '填写当前门店的密钥'} maxLength={4000} onChange={event => { setKey(event.target.value); setMessage(''); }} autoComplete="new-password" /></label>
      </> : <div className="merchant-model-local"><span className="small muted">已安装模型</span><strong>{model || availability[backend].model}</strong></div>}
      <label className="checkbox-label merchant-model-enable"><input type="checkbox" checked={enabled} onChange={event => setEnabled(event.target.checked)} />启用</label>
    </fieldset>
    <ErrorBox message={error} />
    {message && <p className="merchant-model-result" role="status">{message}</p>}
    <div className="merchant-model-actions">
      <button className="button button-primary" type="submit" disabled={!!busy || !changed}><Icon name="check" size={16} />{busy === 'save' ? '正在保存…' : '保存'}</button>
      <button className="button button-secondary" type="button" onClick={() => void test()} disabled={!!busy || changed || !profile.configured}><Icon name="link" size={16} />{busy === 'test' ? '测试中…' : '测试'}</button>
      <button className="button button-ghost merchant-model-delete" type="button" onClick={() => void remove()} disabled={!!busy || !profile.version} title={`清除${labels[profile.capability]}配置和密钥`} aria-label={`清除${labels[profile.capability]}配置和密钥`}><Icon name="trash" size={17} /></button>
    </div>
  </form>;
}

export default function MerchantModelSettings({ capabilities = allCapabilities, onChanged }: { capabilities?: Capability[]; onChanged?: () => void }) {
  const [config, setConfig] = useState<MerchantModels | null>(null);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let active = true; setError('');
    merchantAI.config().then(value => { if (active) setConfig(value); }).catch(reason => { if (active) setError(errorMessage(reason)); });
    return () => { active = false; };
  }, [reload]);
  return <section className="merchant-model-settings" aria-label="当前门店模型设置">
    <div className="section-heading"><div><h2>门店模型</h2><p className="small muted">接口费用由当前门店的服务商账户结算；本地服务使用部署服务器资源。</p></div><button className="button button-ghost" type="button" onClick={() => setReload(value => value + 1)} title="刷新模型设置" aria-label="刷新模型设置"><Icon name="refresh" size={17} /></button></div>
    <ErrorBox message={error} />
    {!config ? !error && <Loading text="正在读取模型设置…" /> : config.profiles.filter(profile => capabilities.includes(profile.capability)).map(profile => <ProfileEditor key={`${profile.capability}-${reload}`} profile={profile} availability={config.availability} onSaved={value => { setConfig(previous => previous ? { ...previous, profiles: previous.profiles.map(item => item.capability === value.capability ? value : item) } : null); onChanged?.(); }} />)}
  </section>;
}
