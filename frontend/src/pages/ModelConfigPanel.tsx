import { useEffect, useState } from 'react';
import { api, errorMessage } from '../api';
import type { ModelConfig, ModelConfigInput, ThinkingMode } from '../chat';
import { Icon } from '../components/Icon';
import { ErrorBox, Loading } from '../components/UI';

interface FormProps {
  config: ModelConfig;
  busy: boolean;
  error: string;
  onSave: (body: ModelConfigInput) => Promise<void>;
  onTest: () => void;
}

export function ModelConfigForm({ config, busy, error, onSave, onTest }: FormProps) {
  const [baseUrl, setBaseUrl] = useState(config.base_url ?? '');
  const [model, setModel] = useState(config.model ?? '');
  const [thinkingMode, setThinkingMode] = useState<ThinkingMode>(config.thinking_mode ?? 'non_reasoning');
  const [key, setKey] = useState('');
  const [clear, setClear] = useState(false);
  const changed = baseUrl !== (config.base_url ?? '') || model !== (config.model ?? '') || thinkingMode !== (config.thinking_mode ?? 'non_reasoning') || !!key || clear;
  const capabilities = config.capabilities ?? {};
  const usable = capabilities.verified === true && capabilities.connection === true && capabilities.tools === true && capabilities.thinking_off === true;
  async function save(enabled: boolean) {
    await onSave({ base_url: baseUrl.trim(), model: model.trim(), thinking_mode: thinkingMode, enabled, clear_api_key: clear, ...(key.trim() ? { api_key: key.trim() } : {}), expected_version: config.version });
    setKey(''); setClear(false);
  }
  return <section className="model-config card" aria-label="小灶模型配置">
    <div className="section-heading"><div><span className="eyebrow">小灶运行设置</span><h2>对话模型</h2></div><span className={`badge ${config.enabled ? 'badge-green' : 'badge-orange'}`}>{config.enabled ? '模型已启用' : '当前使用规则兜底'}</span></div>
    <p className="model-config-intro">配置支持工具调用的 OpenAI 兼容接口。先保存、测试能力，再启用；每轮使用开始时的配置版本。</p>
    <ErrorBox message={error} />
    <form onSubmit={event => { event.preventDefault(); void save(false).catch(() => {}); }}>
      <fieldset disabled={busy} className="model-config-fields"><label>Base URL<input type="url" value={baseUrl} onChange={event => setBaseUrl(event.target.value)} placeholder="https://api.example.com/v1" maxLength={500} autoComplete="off" /></label><label>模型名称<input value={model} onChange={event => setModel(event.target.value)} placeholder="供应商提供的模型 ID" maxLength={200} autoComplete="off" /></label>
        <label>API Key <span className="small muted">{config.has_api_key ? '已配置，留空保留' : '尚未配置'}</span><input type="password" value={key} onChange={event => setKey(event.target.value)} autoComplete="new-password" placeholder={config.has_api_key ? '不回显已保存凭据' : '输入模型接口凭据'} disabled={clear || busy} maxLength={4096} /></label>
        {config.has_api_key && <label className="checkbox-label model-clear-key"><input type="checkbox" checked={clear} onChange={event => { setClear(event.target.checked); if (event.target.checked) setKey(''); }} />清除已保存的 API Key</label>}
        <label>关闭思考的协议方式<select value={thinkingMode} onChange={event => setThinkingMode(event.target.value as ThinkingMode)}><option value="non_reasoning">非思考模型（需验证型号能力）</option><option value="enable_thinking_false">供应商支持 enable_thinking: false</option><option value="reasoning_effort_none">供应商支持 reasoning_effort: none</option></select></label>
      </fieldset>
      <div className="model-policy"><Icon name="clock" size={17} /><span>固定关闭思考 · 单次完整有效响应限时 10 秒 · 超时进入规则兜底</span></div>
      <div className="model-capabilities" aria-label="模型能力测试">{[['connection', '接口连接'], ['tools', '工具调用'], ['thinking_off', '关闭思考']].map(([name, label]) => <div key={name}><Icon name={capabilities[name as keyof typeof capabilities] === true ? 'check' : 'help'} size={16} /><span>{label}</span><strong>{changed ? '配置已变更，需重新测试' : capabilities[name as keyof typeof capabilities] === true ? '已验证' : '未验证'}</strong></div>)}</div>
      {config.diagnostic && <p className="model-diagnostic" role="status">{config.diagnostic}</p>}
      <div className="model-config-actions"><button className="button button-secondary" type="submit" disabled={busy}>保存配置</button><button className="button button-secondary" type="button" disabled={busy || changed || !config.version} onClick={onTest}><Icon name="link" size={16} />测试连接与能力</button>{config.enabled ? <button className="button button-secondary" type="button" disabled={busy} onClick={() => void save(false).catch(() => {})}>停用模型</button> : <button className="button button-primary" type="button" disabled={busy || changed || !usable} onClick={() => void save(true).catch(() => {})}>启用模型</button>}</div>
      <p className="model-config-note">{changed ? '请先保存当前修改，再测试能力。' : !usable ? '连接、工具调用和关闭思考均验证通过后可启用。' : `配置版本 v${config.version} · 能力已通过测试。`}</p>
    </form>
  </section>;
}

export function ModelConfigPanel() {
  const [config, setConfig] = useState<ModelConfig | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { let active = true; api.modelConfig().then(value => { if (active) setConfig(value); }).catch(reason => { if (active) setError(errorMessage(reason)); }); return () => { active = false; }; }, []);
  async function save(body: ModelConfigInput) {
    setBusy(true); setError('');
    try { setConfig(await api.modelConfigSave(body)); }
    catch (reason) { setError(errorMessage(reason)); throw reason; }
    finally { setBusy(false); }
  }
  async function test() {
    if (!config) return;
    setBusy(true); setError('');
    try { setConfig(await api.modelConfigTest(config.version)); }
    catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); }
  }
  return config ? <ModelConfigForm key={`${config.version}:${JSON.stringify(config.capabilities)}`} config={config} busy={busy} error={error} onSave={save} onTest={() => void test()} /> : <section className="model-config card"><h2>对话模型</h2>{error ? <ErrorBox message={error} /> : <Loading text="正在读取模型配置…" />}</section>;
}
