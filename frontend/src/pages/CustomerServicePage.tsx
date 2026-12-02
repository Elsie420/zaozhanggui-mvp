import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { errorMessage } from '../api';
import { customerApi, customerPlatforms, type CustomerConversation, type CustomerModelStatus, type CustomerPlatform, type CustomerStoreSettings, type CustomerAutoResult } from '../customer-service';
import { Icon } from '../components/Icon';
import { Badge, Drawer, EmptyState, ErrorBox, Loading } from '../components/UI';
import MerchantModelSettings from '../components/MerchantModelSettings';
import '../customer-service.css';

const emptySettings: CustomerStoreSettings = { name: '', hours: '', address: '', phone: '', extra: '' };
const roleNames = { customer: '顾客', staff: '人工客服', assistant: 'AI 客服', handoff_rule: '转人工' };
function platformName(platform: CustomerPlatform) { return customerPlatforms.find(item => item.id === platform)?.name ?? platform; }
function time(value: string) { return new Intl.DateTimeFormat('zh-CN', { hour: '2-digit', minute: '2-digit', month: '2-digit', day: '2-digit' }).format(new Date(value)); }
function resultMessage(result?: CustomerAutoResult) {
  if (!result) return '模拟顾客消息已保存。';
  if (result.message) return result.message;
  return ({ replied: result.handoff ? '已生成转人工回复。' : '已生成模拟回复。', manual: '会话已由人工接管。', no_pending_message: '当前没有待回复的顾客消息。', processing: '本条消息正在生成回复。', discarded: '会话已更新，旧回复已取消。' } as Record<string, string>)[result.status] ?? '消息已保留。';
}

export function CustomerServicePage({ storeId }: { storeId?: string }) {
  const [tab, setTab] = useState<'inbox' | 'store' | 'models'>('inbox');
  const [list, setList] = useState<CustomerConversation[]>([]);
  const [selected, setSelected] = useState('');
  const selectedRef = useRef(selected); selectedRef.current = selected;
  const [detail, setDetail] = useState<CustomerConversation | null>(null);
  const [settings, setSettings] = useState<CustomerStoreSettings>(emptySettings);
  const [model, setModel] = useState<CustomerModelStatus | null>(null);
  const [platform, setPlatform] = useState<CustomerPlatform | 'all'>('all');
  const [search, setSearch] = useState('');
  const [memory, setMemory] = useState('');
  const memoryDirty = useRef(false);
  const memoryBaseline = useRef('');
  const [reply, setReply] = useState('');
  const replyRequest = useRef({ text: '', key: '' });
  const [busy, setBusy] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [showMock, setShowMock] = useState(false);
  const [showDelete, setShowDelete] = useState(false);
  const [mockPlatform, setMockPlatform] = useState<CustomerPlatform>('douyin');
  const [customerId, setCustomerId] = useState('customer-001');
  const [customerName, setCustomerName] = useState('测试顾客');
  const [customerText, setCustomerText] = useState('');
  const [autoGenerate, setAutoGenerate] = useState(true);
  const mockRequest = useRef({ text: '', key: '' });
  const messagesEnd = useRef<HTMLDivElement>(null);

  const refresh = useCallback(async (conversationId = selectedRef.current) => {
    const values = await customerApi.conversations();
    setList(values);
    if (conversationId) {
      const value = await customerApi.detail(conversationId);
      if (selectedRef.current === conversationId) {
        setDetail(value);
        if (!memoryDirty.current) { setMemory(value.memory); memoryBaseline.current = value.memory; }
      }
    }
    return values;
  }, []);
  useEffect(() => {
    let active = true;
    setLoading(true);
    Promise.all([customerApi.conversations(), customerApi.settings(), customerApi.modelStatus()]).then(([values, profile, status]) => {
      if (!active) return;
      setList(values); setSettings(profile); setModel(status);
      if (values.length) setSelected(values[0].id);
    }).catch(reason => { if (active) setError(errorMessage(reason)); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [storeId]);
  useEffect(() => {
    let active = true;
    setDetail(null); memoryDirty.current = false; memoryBaseline.current = ''; setMemory(''); setReply(''); setShowDelete(false);
    if (selected) customerApi.detail(selected).then(value => { if (active) { setDetail(value); setMemory(value.memory); memoryBaseline.current = value.memory; } }).catch(reason => { if (active) setError(errorMessage(reason)); });
    return () => { active = false; };
  }, [selected]);
  useEffect(() => {
    if (tab !== 'inbox') return;
    const timer = window.setInterval(() => { if (!document.hidden) void refresh().catch(() => undefined); }, 6000);
    return () => window.clearInterval(timer);
  }, [refresh, tab]);
  useEffect(() => { messagesEnd.current?.scrollIntoView({ block: 'nearest' }); }, [detail?.messages?.length]);
  useEffect(() => { if (tab !== 'models') void customerApi.modelStatus().then(setModel).catch(() => undefined); }, [tab]);

  async function action(name: string, execute: () => Promise<void>) {
    setBusy(name); setError(''); setNotice('');
    try { await execute(); }
    catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(current => current === name ? '' : current); }
  }
  function choose(conversationId: string) { selectedRef.current = conversationId; setSelected(conversationId); }
  async function sendMock(event: FormEvent) {
    event.preventDefault();
    const text = customerText.trim();
    if (!text) return;
    const fingerprint = JSON.stringify([mockPlatform, customerId, customerName, text]);
    if (mockRequest.current.text !== fingerprint) mockRequest.current = { text: fingerprint, key: crypto.randomUUID() };
    await action('mock', async () => {
      const result = await customerApi.receive({ platform: mockPlatform, customer_id: customerId.trim(), customer_name: customerName.trim(), text, event_id: mockRequest.current.key, generate_reply: autoGenerate });
      choose(result.conversation_id); setShowMock(false); setCustomerText(''); mockRequest.current = { text: '', key: '' };
      await refresh(result.conversation_id); setNotice(resultMessage(result.auto_result));
    });
  }
  async function saveMemory() {
    if (!detail) return;
    if (detail.memory !== memoryBaseline.current) { setError('客户记忆已由其他人更新，请载入最新记忆后编辑。'); return; }
    await action('memory', async () => { const value = await customerApi.update(detail, { memory }); memoryDirty.current = false; memoryBaseline.current = value.memory; setMemory(value.memory); setDetail(value); setNotice('客户记忆已保存。'); await refresh(); });
  }
  async function toggleAuto() {
    if (!detail) return;
    const current = detail;
    await action('toggle', async () => { const value = await customerApi.update(current, { auto_reply: !current.auto_reply }); setDetail(value); setNotice(value.auto_reply ? '已恢复自动回复。' : '已由人工接管。'); await refresh(); });
  }
  async function sendReply(event: FormEvent) {
    event.preventDefault();
    if (!detail || !reply.trim()) return;
    const conversationId = detail.id, text = reply.trim();
    if (replyRequest.current.text !== conversationId + text) replyRequest.current = { text: conversationId + text, key: crypto.randomUUID() };
    await action('reply', async () => { await customerApi.reply(conversationId, text, replyRequest.current.key); setReply(''); replyRequest.current = { text: '', key: '' }; await refresh(conversationId); setNotice('人工回复已记录在模拟会话中。'); });
  }
  const filtered = list.filter(item => (platform === 'all' || item.platform === platform) && `${item.customer_name} ${item.customer_id} ${item.last_message?.text ?? ''}`.toLowerCase().includes(search.toLowerCase()));
  const pending = list.filter(item => item.pending).length;
  const lastRole = detail?.messages?.[detail.messages.length - 1]?.role;

  return <div className="customer-service">
    <div className="page-heading customer-heading"><div><h1>智能客服<span className="heading-dot">.</span></h1></div><Badge tone="orange">模拟接入 · 未连接真实平台</Badge></div>
    <div className="customer-topline"><div className="tabs" role="tablist" aria-label="智能客服视图">{([{ id: 'inbox', label: '客户会话' }, { id: 'store', label: '门店资料' }, { id: 'models', label: '模型设置' }] as const).map(item => <button key={item.id} type="button" role="tab" aria-selected={tab === item.id} className={tab === item.id ? 'active' : ''} onClick={() => setTab(item.id)}>{item.label}</button>)}</div><span className="customer-model-state">{model?.configured ? <><Icon name="check" size={14} />{model.model}</> : <button className="text-button" onClick={() => setTab('models')}>客服模型待配置<Icon name="chevron" size={13} /></button>}</span></div>
    <ErrorBox message={error} onRetry={() => void action('refresh', async () => { await refresh(); setModel(await customerApi.modelStatus()); })} />
    {tab === 'inbox' && memoryDirty.current && detail && detail.memory !== memoryBaseline.current && <div className="error-box" role="status"><span>客户记忆已由其他人更新，本地草稿尚未保存。</span><button className="text-button" onClick={() => { setMemory(detail.memory); memoryBaseline.current = detail.memory; memoryDirty.current = false; setError(''); }}>载入最新记忆</button></div>}
    {notice && <div className="success-box" role="status"><Icon name="check" size={16} />{notice}</div>}
    {tab === 'models' && <MerchantModelSettings capabilities={['customer_service']} />}
    {tab === 'store' && <form className="customer-store-form" onSubmit={event => { event.preventDefault(); void action('settings', async () => { setSettings(await customerApi.saveSettings(settings)); setNotice('门店客服资料已保存。'); }); }}><div className="section-heading"><h2>本店客服资料</h2><button className="button button-primary" disabled={!!busy}><Icon name="check" size={16} />{busy === 'settings' ? '保存中…' : '保存'}</button></div><div className="customer-store-fields">{([{ key: 'name', label: '门店名称', max: 80 }, { key: 'hours', label: '营业时间', max: 200 }, { key: 'address', label: '门店地址', max: 300 }, { key: 'phone', label: '联系电话', max: 80 }] as const).map(field => <label key={field.key}>{field.label}<input value={settings[field.key]} maxLength={field.max} onChange={event => setSettings({ ...settings, [field.key]: event.target.value })} /></label>)}<label className="customer-full-field">菜品、优惠与服务说明<textarea rows={8} maxLength={4000} value={settings.extra} onChange={event => setSettings({ ...settings, extra: event.target.value })} /></label></div></form>}
    {tab === 'inbox' && (loading ? <Loading text="正在读取客户会话…" /> : <>
      <div className="customer-inbox-toolbar"><div className="customer-counts"><strong>{list.length}<span>会话</span></strong><strong>{pending}<span>待回复</span></strong><strong>{list.filter(item => !item.auto_reply).length}<span>人工接管</span></strong></div><div className="inline-items"><button className="icon-button" title="刷新会话" aria-label="刷新会话" disabled={busy === 'refresh'} onClick={() => void action('refresh', async () => { await refresh(); })}><Icon name="refresh" size={18} /></button><button className="button button-primary" onClick={() => { setError(''); setShowMock(true); }}><Icon name="plus" size={16} />模拟顾客消息</button></div></div>
      <div className={`customer-inbox ${selected ? 'has-selection' : ''}`}>
        <aside className="customer-list" aria-label="客户会话"><div className="customer-list-filter"><label><span className="sr-only">筛选平台</span><select value={platform} onChange={event => setPlatform(event.target.value as CustomerPlatform | 'all')}><option value="all">全部平台</option>{customerPlatforms.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label><span className="sr-only">搜索顾客</span><input value={search} placeholder="搜索顾客或消息" onChange={event => setSearch(event.target.value)} /></label></div><div className="customer-list-items">{filtered.length ? filtered.map(item => <button className={`customer-list-item ${selected === item.id ? 'active' : ''}`} key={item.id} onClick={() => choose(item.id)}><span className={`customer-avatar platform-${item.platform}`}>{item.customer_name.slice(0, 1)}</span><span className="customer-list-copy"><strong>{item.customer_name}<small>{time(item.updated_at)}</small></strong><span>{item.last_message?.text ?? '暂无消息'}</span><small>{customerPlatforms.find(value => value.id === item.platform)?.short} · {item.auto_reply ? item.pending ? '待回复' : '自动回复' : '人工接管'}</small></span></button>) : <p className="customer-list-empty">{list.length ? '没有匹配的会话' : '暂无客户会话'}</p>}</div></aside>
        <section className="customer-conversation" aria-label="会话详情">{!selected ? <EmptyState icon="help" title="暂无客户会话">{null}</EmptyState> : !detail ? <Loading text="正在读取会话…" /> : <>
          <header className="customer-conversation-header"><button className="icon-button customer-back" aria-label="返回会话列表" title="返回会话列表" onClick={() => choose('')}><Icon name="chevron" size={18} /></button><div><h2>{detail.customer_name}</h2><span>{platformName(detail.platform)} · {detail.customer_id}</span></div><Badge tone={detail.auto_reply ? 'green' : 'orange'}>{detail.auto_reply ? '自动回复' : '人工接管'}</Badge><button className="button button-ghost" disabled={busy === 'toggle'} onClick={() => void toggleAuto()}><Icon name={detail.auto_reply ? 'shield' : 'spark'} size={15} />{detail.auto_reply ? '转人工' : '恢复自动'}</button><button className="icon-button" title="删除会话与记忆" aria-label="删除会话与记忆" onClick={() => setShowDelete(true)}><Icon name="trash" size={16} /></button></header>
          <div className="customer-conversation-body"><div className="customer-messages">{detail.messages?.map(message => <article className={`customer-message role-${message.role}`} key={message.id}><div><strong>{roleNames[message.role]}</strong><time>{time(message.created_at)}</time></div><p>{message.text}</p></article>)}<div ref={messagesEnd} /></div><aside className="customer-memory"><div className="section-heading"><h3>客户记忆</h3>{memoryDirty.current && <span className="tiny-label">未保存</span>}</div><textarea aria-label="客户记忆" rows={8} maxLength={2000} value={memory} onChange={event => { memoryDirty.current = true; setMemory(event.target.value); }} placeholder="饮食偏好、到店习惯、已确认的信息" /><div className="customer-memory-actions"><small>{memory.length}/2000</small><button className="text-button" disabled={busy === 'memory' || memory === detail.memory} onClick={() => void saveMemory()}><Icon name="check" size={14} />保存</button></div><button className="text-button" disabled={busy === 'memory' || !detail.memory} onClick={() => { setMemory(''); memoryDirty.current = true; }}>清空记忆</button></aside></div>
          <form className="customer-composer" onSubmit={event => void sendReply(event)}><label className="sr-only" htmlFor="customer-manual-reply">人工回复</label><textarea id="customer-manual-reply" rows={3} maxLength={4000} value={reply} placeholder="人工回复…" onChange={event => setReply(event.target.value)} /><div><span>模拟会话</span><div className="inline-items"><button type="button" className="button button-secondary" disabled={!!busy || !detail.auto_reply || lastRole !== 'customer'} onClick={() => void action('generate', async () => { const result = await customerApi.generate(detail.id); await refresh(detail.id); setNotice(resultMessage(result)); })}><Icon name="spark" size={15} />{busy === 'generate' ? '生成中…' : 'AI 回复'}</button><button className="button button-primary" disabled={busy === 'reply' || !reply.trim()}><Icon name="arrow" size={16} />人工回复</button></div></div></form>
        </>}</section>
      </div>
    </>)}
    {showMock && <Drawer title="模拟顾客消息" onClose={() => setShowMock(false)}><ErrorBox message={error} /><form className="customer-mock-form" onSubmit={event => void sendMock(event)}><Badge tone="orange">模拟接入</Badge><label>平台<select value={mockPlatform} onChange={event => setMockPlatform(event.target.value as CustomerPlatform)}>{customerPlatforms.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label>顾客标识<input required maxLength={128} value={customerId} onChange={event => setCustomerId(event.target.value)} /></label><label>顾客昵称<input required maxLength={80} value={customerName} onChange={event => setCustomerName(event.target.value)} /></label><label>顾客消息<textarea rows={5} required maxLength={4000} value={customerText} onChange={event => setCustomerText(event.target.value)} /></label><label className="customer-checkbox"><input type="checkbox" checked={autoGenerate} onChange={event => setAutoGenerate(event.target.checked)} />自动生成回复</label><button className="button button-primary" disabled={!!busy || !customerText.trim()}><Icon name="arrow" size={16} />{busy === 'mock' ? '处理中…' : '发送模拟消息'}</button></form></Drawer>}
    {showDelete && detail && <Drawer title="删除客户会话" onClose={() => setShowDelete(false)}><ErrorBox message={error} /><p className="customer-delete-text">删除「{detail.customer_name}」的全部对话和客户记忆？</p><div className="form-actions"><button className="button button-ghost" onClick={() => setShowDelete(false)}>取消</button><button className="button button-primary" disabled={!!busy} onClick={() => void action('delete', async () => { await customerApi.remove(detail.id); choose(''); setShowDelete(false); await refresh(''); setNotice('客户会话和记忆已删除。'); })}><Icon name="trash" size={16} />删除会话</button></div></Drawer>}
  </div>;
}
