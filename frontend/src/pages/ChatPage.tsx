import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError, errorMessage } from '../api';
import { chatPending, shouldSendChat } from '../chat';
import type { ChatSend, ChatStatus, Conversation, ConversationDetail } from '../chat';
import type { DataMode, Draft, PlatformFilter, Report } from '../types';
import { platformLabel } from '../lib/platform';
import { dateTime, modeLabel } from '../lib/format';
import { Icon } from '../components/Icon';
import { ErrorBox, Loading } from '../components/UI';
import { ChatMessageView } from '../components/ChatMessages';
import { DraftEditor } from '../components/DraftEditor';
import { EvidenceDrawer } from '../components/EvidenceDrawer';

const suggestions = ['帮我看看经营情况', '同步全部平台经营数据', '帮我测算套餐'];
interface PendingSend { conversationId: string; body: ChatSend; key: string }

export function ChatPage({ storeId, storeName, platform, mode, onChanged }: {
  storeId: string; storeName: string; platform: PlatformFilter; mode: DataMode; onChanged: () => void;
}) {
  const storageKey = `zaozhanggui-chat:${storeId}`;
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState('');
  const active = useRef('');
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [status, setStatus] = useState<ChatStatus | null>(null);
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [confirming, setConfirming] = useState('');
  const [retry, setRetry] = useState<PendingSend | null>(null);
  const sendingRef = useRef(false);
  const createKey = useRef(crypto.randomUUID());
  const actionKeys = useRef(new Map<string, string>());
  const [draft, setDraft] = useState<Draft | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const messagesEnd = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const onChangedRef = useRef(onChanged);
  onChangedRef.current = onChanged;
  const wasPending = useRef(false);
  const busy = (detail?.messages ?? []).some(chatPending);

  const select = useCallback((id: string) => {
    active.current = id; setActiveId(id); setDetail(null); setError(''); setText('');
    try { if (id) localStorage.setItem(storageKey, id); else localStorage.removeItem(storageKey); } catch { /* History remains available from server. */ }
  }, [storageKey]);

  const update = useCallback((value: ConversationDetail) => {
    if (active.current !== value.id) return;
    setDetail(value);
    setConversations(items => [value, ...items.filter(item => item.id !== value.id)]);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    api.chatConversations(controller.signal).then(items => {
      if (controller.signal.aborted) return;
      setConversations(items);
      let saved = ''; try { saved = localStorage.getItem(storageKey) ?? ''; } catch { /* Server history still works. */ }
      select(items.some(item => item.id === saved) ? saved : items[0]?.id ?? '');
    }).catch(reason => { if (!controller.signal.aborted) setError(errorMessage(reason)); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    api.chatStatus().then(value => { if (!controller.signal.aborted) setStatus(value); }).catch(() => {});
    return () => controller.abort();
  }, [storageKey, select]);

  useEffect(() => {
    if (!activeId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const value = await api.chatConversation(activeId, controller.signal);
        if (controller.signal.aborted || active.current !== activeId) return;
        update(value);
        if (value.messages.some(chatPending)) timer = setTimeout(() => void load(), 1500);
      } catch (reason) { if (!controller.signal.aborted) setError(errorMessage(reason)); }
    };
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [activeId, sending, confirming, update]);

  useEffect(() => {
    if (wasPending.current && !busy) onChangedRef.current();
    wasPending.current = busy;
  }, [busy]);
  useEffect(() => { messagesEnd.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }, [detail?.messages.length, busy]);

  async function submit(value = text, existing?: PendingSend) {
    const content = value.trim();
    if (!content || sendingRef.current || busy || confirming || (retry && !existing)) return;
    sendingRef.current = true; setSending(true); setError('');
    let operation = existing;
    try {
      let id = operation?.conversationId ?? active.current;
      if (!id) {
        const conversation = await api.chatCreate(createKey.current);
        id = conversation.id; select(id); setConversations(items => [conversation, ...items]);
        createKey.current = crypto.randomUUID();
      }
      operation ??= { conversationId: id, body: { text: content, platform, mode }, key: crypto.randomUUID() };
      await api.chatSend(id, operation.body, operation.key);
      setText(''); setRetry(null);
      update(await api.chatConversation(id));
    } catch (reason) {
      setError(errorMessage(reason));
      if (operation && (!(reason instanceof ApiError) || reason.status === 0 || reason.status >= 500)) setRetry(operation);
      else setRetry(null);
    } finally { sendingRef.current = false; setSending(false); }
  }

  async function confirm(actionId: string) {
    if (confirming || busy || sendingRef.current || retry) return;
    setConfirming(actionId); setError('');
    const key = actionKeys.current.get(actionId) ?? crypto.randomUUID(); actionKeys.current.set(actionId, key);
    try { await api.chatConfirm(actionId, key); if (active.current) update(await api.chatConversation(active.current)); onChangedRef.current(); }
    catch (reason) { setError(errorMessage(reason)); }
    finally { setConfirming(''); }
  }

  async function openDraft(id: string) {
    setError('');
    try { setDraft(await api.draft(id)); } catch (reason) { setError(errorMessage(reason)); }
  }
  async function refresh() {
    setError('');
    try { if (active.current) update(await api.chatConversation(active.current)); else setConversations(await api.chatConversations()); }
    catch (reason) { setError(errorMessage(reason)); }
  }

  return <>
    <div className="page-heading chat-heading"><div><span className="eyebrow">有事，和小灶说说</span><h1>对话小灶<span className="heading-dot">.</span></h1><p>一起看经营、算套餐，把每一步决定落到实处。</p></div><span className="pill-note"><Icon name="shield" size={15} />重要变更由你确认</span></div>
    <section className="chat-shell" aria-label="小灶经营对话">
      <header className="chat-toolbar"><div><span className="chat-online-dot" /><strong>{storeName}</strong><span>{platformLabel(platform)} · {modeLabel(mode)}</span></div><div><label className="sr-only" htmlFor="chat-history">历史对话</label><select id="chat-history" aria-label="历史对话" value={activeId} disabled={sending || !!retry || !!confirming} onChange={event => select(event.target.value)}><option value="">新对话</option>{conversations.map(item => <option key={item.id} value={item.id}>{item.title || '经营对话'} · {dateTime(item.updated_at)}</option>)}</select><button className="button button-secondary" onClick={() => select('')} disabled={sending || !!retry || !!confirming}><Icon name="plus" size={16} />新对话</button></div></header>
      <div className="chat-scroll" role="log" aria-label="对话消息" aria-busy={busy || sending}>
        {loading ? <Loading text="正在读取对话…" /> : !detail?.messages.length ? <div className="chat-welcome"><span className="chat-welcome-mark"><Icon name="leaf" size={34} /></span><span className="eyebrow">掌柜，我在呢</span><h2>今天从哪件事开始？</h2><p>读懂一份日报，算清一份套餐。<br />先看已有资料，缺什么我们再一起补齐。</p><div className="chat-suggestions">{suggestions.map((value, index) => <button key={value} disabled={sending || !!retry} onClick={() => { setText(value); composer.current?.focus(); }}><Icon name={index === 0 ? 'chart' : index === 1 ? 'refresh' : 'package'} size={19} /><span>{value}</span><Icon name="arrow" size={15} /></button>)}</div></div> : detail.messages.map(message => <ChatMessageView key={message.id} message={message} busy={busy || sending || !!confirming || !!retry} onConfirm={id => void confirm(id)} onChoose={value => void submit(value)} onDraft={id => void openDraft(id)} onReport={setReport} />)}
        <div ref={messagesEnd} />
      </div>
      <div className="chat-bottom"><ErrorBox message={error} onRetry={() => void refresh()} />{retry && <div className="chat-send-recovery" role="status"><span>发送结果待确认，重试可恢复这条消息。</span><button className="text-button" disabled={sending} onClick={() => void submit(retry.body.text, retry)}>重试发送</button></div>}<form className="chat-composer" onSubmit={event => { event.preventDefault(); void submit(); }}><label className="sr-only" htmlFor="chat-input">给小灶的经营任务</label><textarea id="chat-input" ref={composer} value={text} rows={2} maxLength={4000} disabled={sending || !!retry} placeholder={busy ? '这轮还在处理，完成后可以继续交代…' : '例如：帮我看看各平台经营，或者测算双人餐…'} onChange={event => setText(event.target.value)} onKeyDown={event => { if (shouldSendChat({ key: event.key, shiftKey: event.shiftKey, isComposing: event.nativeEvent.isComposing, keyCode: event.nativeEvent.keyCode })) { event.preventDefault(); void submit(); } }} /><div className="chat-composer-footer"><span><Icon name="spark" size={13} />{status?.model_available ? '模型优先 · 超时自动兜底' : status ? '规则模式可用' : '支持查询、同步与套餐测算'}</span><button className="button button-primary" type="submit" disabled={!text.trim() || sending || busy || !!retry || !!confirming}>{sending ? '正在发送' : busy ? '处理中' : '发送'}<Icon name="arrow" size={17} /></button></div></form><p className="chat-footnote">Enter 发送 · Shift + Enter 换行<span>当前 {platformLabel(platform)} · {modeLabel(mode)}，历史消息保留原范围</span></p></div>
    </section>
    {draft && <DraftEditor key={draft.id} initialDraft={draft} onClose={() => setDraft(null)} onChanged={onChanged} />}
    {report && <EvidenceDrawer report={report} metricKey="paid_sales_fen" title="支付销售额" onClose={() => setReport(null)} />}
  </>;
}
