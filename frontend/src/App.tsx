import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError, errorMessage, setAuthToken, setCsrfToken } from './api';
import type { Connection, DataMode, Draft, Notice, Page, Platform, PlatformFilter, Product, Report, Session, Task } from './types';
import { Icon, type IconName } from './components/Icon';
import { Badge, Drawer, EmptyState, ErrorBox, Loading } from './components/UI';
import { TaskDrawer, useTaskMonitor } from './components/TaskDrawer';
import { LoginPage } from './pages/LoginPage';
import { OverviewPage } from './pages/OverviewPage';
import { ProductsPage } from './pages/ProductsPage';
import { ConnectionPage } from './pages/ConnectionPage';
import { AdminStatusPage } from './pages/AdminStatusPage';
import { MediaPage } from './pages/MediaPage';
import { CustomerServicePage } from './pages/CustomerServicePage';
import { ChatPage } from './pages/ChatPage';
import { dateTime, isTerminal, modeLabel, statusLabel } from './lib/format';
import './styles.css';
import './chat.css';
import { SyncGroup } from './components/SyncGroup';
import { connectionPlatform, platformLabel, platforms, syncTargets } from './lib/platform';
import { ThemePicker } from './components/ThemePicker';
import { applyThemePreference, readThemePreference, saveThemePreference, type ThemePreference } from './theme';
import { BRAND } from './brand';

const navigation: { page: Page; label: string; icon: IconName; description: string }[] = [{ page: 'chat', label: BRAND.assistant, icon: 'spark', description: '查询、同步与经营决策' }, { page: 'overview', label: '经营分析', icon: 'chart', description: '销售、退款、投放与收益' }, { page: 'products', label: '套餐核算', icon: 'package', description: '成本、扣费与利润' }, { page: 'media', label: '内容创作', icon: 'spark', description: '门店内容与营销素材' }, { page: 'customer-service', label: '智能客服', icon: 'help', description: '会话与客户记忆' }, { page: 'connection', label: '商家连接', icon: 'link', description: '连接各平台经营数据' }];
export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [restoring, setRestoring] = useState(true);
  const [restoreError, setRestoreError] = useState('');
  const [page, setPage] = useState<Page>('overview');
  const [themePreference, setThemePreference] = useState<ThemePreference>(() => readThemePreference({ getItem: key => window.localStorage.getItem(key), setItem: (key, value) => window.localStorage.setItem(key, value) }));
  const [connections, setConnections] = useState<Connection[]>([]);
  const [platform, setPlatform] = useState<PlatformFilter>('ALL');
  const [mode, setMode] = useState<DataMode>('MOCK');
  const [connectionPlatformFilter, setConnectionPlatformFilter] = useState<Platform>('DOUYIN_LIFE');
  const connection = connections.find(value => connectionPlatform(value) === (platform === 'ALL' ? connectionPlatformFilter : platform)) ?? null;
  const [report, setReport] = useState<Report | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [notices, setNotices] = useState<Notice[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [dataError, setDataError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);
  const [task, setTask] = useState<Task | null>(null);
  const [taskOpen, setTaskOpen] = useState(false);
  const [noticeOpen, setNoticeOpen] = useState(false);
  const [logoutBusy, setLogoutBusy] = useState(false);
  const taskAction = useRef<{ execute: () => Promise<Task>; page: Page } | null>(null);
  const sessionGeneration = useRef(0);
  const refreshSequence = useRef(0);
  const acceptSession = useCallback((value: Session) => { if (value.token) setAuthToken(value.token); sessionGeneration.current += 1; setCsrfToken(value.csrf_token); setSession(value); setRestoreError(''); }, []);
  const changeTheme = useCallback((preference: ThemePreference) => {
    setThemePreference(preference);
    saveThemePreference({ getItem: key => window.localStorage.getItem(key), setItem: (key, value) => window.localStorage.setItem(key, value) }, preference);
    applyThemePreference(preference, document.documentElement);
  }, []);
  const restore = useCallback(async () => { setRestoring(true); setRestoreError(''); try { acceptSession(await api.me()); } catch (reason) { if (reason instanceof ApiError && reason.status === 401) setAuthToken(''); else setRestoreError(errorMessage(reason)); } finally { setRestoring(false); } }, [acceptSession]);
  useEffect(() => { void restore(); }, [restore]);
  useEffect(() => { applyThemePreference(themePreference, document.documentElement); }, [themePreference]);
  const refresh = useCallback(async () => {
    const generation = sessionGeneration.current;
    const sequence = ++refreshSequence.current;
    const results = await Promise.allSettled([api.connections(), api.report(platform, mode), api.products(platform, mode), api.drafts(platform, mode), api.notices()] as const);
    if (generation !== sessionGeneration.current || sequence !== refreshSequence.current) return;
    const failures = results.filter(result => result.status === 'rejected');
    setDataError(failures.map(result => result.status === 'rejected' ? errorMessage(result.reason) : '').filter((value, index, values) => values.indexOf(value) === index).join(' '));
    if (results[0].status === 'fulfilled') setConnections(results[0].value); else setConnections([]);
    if (results[1].status === 'fulfilled') setReport(results[1].value); else setReport(null);
    if (results[2].status === 'fulfilled') setProducts(results[2].value); else setProducts([]);
    if (results[3].status === 'fulfilled') setDrafts(results[3].value); else setDrafts([]);
    if (results[4].status === 'fulfilled') setNotices(results[4].value); else setNotices([]);
    setLoaded(true); setRefreshKey(value => value + 1);
  }, [platform, mode]);
  useEffect(() => { setLoaded(false); if (session?.role === 'OWNER') void refresh(); }, [session, refresh]);
  const monitor = useTaskMonitor(task, setTask, () => void refresh());
  function startTask(value: Task, execute: () => Promise<Task>, resultPage: Page) { taskAction.current = { execute, page: resultPage }; setTask(value); setTaskOpen(true); }
  async function retryTask() { if (!taskAction.current) return; setDataError(''); try { const next = await taskAction.current.execute(); setTask(next); setTaskOpen(true); } catch (reason) { setDataError(errorMessage(reason)); setTaskOpen(false); } }
  async function logout() { setLogoutBusy(true); try { await api.logout(); } catch (reason) { setDataError(errorMessage(reason)); } finally { setAuthToken(''); sessionGeneration.current += 1; setCsrfToken(''); setSession(null); setLoaded(false); setTask(null); setConnections([]); setReport(null); setProducts([]); setDrafts([]); setNotices([]); setTaskOpen(false); setNoticeOpen(false); setPage('overview'); setLogoutBusy(false); } }
  if (restoring) return <div className="app-loading"><span className="brand-mark"><Icon name="home" size={27} /></span><Loading text="正在准备你的经营工作台…" /></div>;
  if (!session) return <><LoginPage onLogin={acceptSession} themePreference={themePreference} onThemeChange={changeTheme} />{restoreError && <div className="restore-error"><ErrorBox message={restoreError} onRetry={() => void restore()} /></div>}</>;
  if (session.role === 'ADMIN') return <AdminStatusPage session={session} logoutBusy={logoutBusy} onLogout={() => void logout()} themePreference={themePreference} onThemeChange={changeTheme} />;
  const activeNav = navigation.find(item => item.page === page)!;
  return <div className="app-shell">
    <aside className="sidebar">
      <a href="#" className="brand" onClick={event => { event.preventDefault(); setPage('overview'); }}><span className="brand-mark"><Icon name="home" size={26} /></span><span>{BRAND.name}<small>{BRAND.tagline}</small></span></a>
      <div className="sidebar-store"><span className="store-avatar"><Icon name="home" size={21} /></span><div><strong>{session.store.name}</strong><span>{BRAND.descriptor}</span></div></div>
      <div className="nav-label">我的经营</div>
      <nav className="desktop-nav" aria-label="主导航">{navigation.map(item => <button className={page === item.page ? 'active' : ''} onClick={() => setPage(item.page)} key={item.page}><Icon name={item.icon} size={21} /><span>{item.label}<small>{item.description}</small></span>{page === item.page && <span className="nav-active-dot" />}</button>)}</nav>
      <div className="sidebar-tip"><span className="tip-art"><Icon name="chart" size={23} /></span><strong>每个平台，一本经营账</strong><p>看销售与退款，<br />看投放与费用，<br />看清每一步收益。</p><span className="tip-line" /></div>
      <div className="sidebar-bottom"><div className="user-avatar">{session.user.display_name.slice(0, 1)}</div><div><strong>{session.user.display_name}</strong><span>门店经营者</span></div><button className="icon-button" aria-label="退出登录" onClick={() => void logout()} disabled={logoutBusy}><Icon name="logout" size={18} /></button></div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div className="breadcrumb"><span className="desktop-only">我的工作台</span><span className="desktop-only breadcrumb-divider">/</span><strong>{activeNav.label}</strong></div><div className="topbar-actions"><ThemePicker preference={themePreference} onChange={changeTheme} compact />{page !== 'media' && page !== 'customer-service' && <Badge tone={mode === 'MOCK' ? 'orange' : 'green'}>{modeLabel(mode)}</Badge>}<button className={`task-trigger ${task && !isTerminal(task.status) ? 'task-running' : ''}`} onClick={() => setTaskOpen(true)} disabled={!task} aria-label="查看任务进度"><Icon name="clock" size={19} /><span>{task ? statusLabel(task.status) : '任务进度'}</span>{task && !isTerminal(task.status) && <span className="running-dot" />}</button><button className="icon-button notice-trigger" onClick={() => setNoticeOpen(true)} aria-label="查看站内通知"><Icon name="bell" size={21} />{notices.some(notice => !notice.read_at) && <span className="notification-dot" />}</button><button className="icon-button mobile-only" aria-label="退出登录" onClick={() => void logout()} disabled={logoutBusy}><Icon name="logout" size={19} /></button></div></header>
      <main className="main-content">
        {page !== 'connection' && page !== 'media' && page !== 'customer-service' && <section className="scope-toolbar" aria-label="经营数据筛选"><div className="tabs">{(['ALL', ...platforms] as PlatformFilter[]).map(value => <button key={value} className={platform === value ? 'active' : ''} onClick={() => setPlatform(value)}>{platformLabel(value)}</button>)}</div><label>数据范围 <select aria-label="数据模式" value={mode} onChange={event => setMode(event.target.value as DataMode)}><option value="MOCK">模拟数据</option><option value="LIVE">真实数据</option></select></label><span className="small muted">两种模式独立统计</span></section>}
        <div className="sync-controls" style={{ display: page === 'overview' && loaded ? undefined : 'none' }}><SyncGroup targets={syncTargets(connections, platform, mode)} mode={mode} onFinished={() => void refresh()} onTask={startTask} /></div>
        {page !== 'media' && page !== 'customer-service' && <ErrorBox message={dataError} onRetry={() => void refresh()} />}
        {page === 'chat' ? <ChatPage key={session.store.id} storeId={session.store.id} storeName={session.store.name} platform={platform} mode={mode} onChanged={() => void refresh()} /> : page === 'media' ? <MediaPage key={session.store.id} storeId={session.store.id} drafts={drafts} /> : page === 'customer-service' ? <CustomerServicePage key={session.store.id} storeId={session.store.id} /> : page === 'overview' ? <OverviewPage key={session.store.id} platform={platform} mode={mode} connections={connections} onRefresh={() => void refresh()} report={report} connection={connection} products={products} refreshKey={refreshKey} onTask={startTask} onNavigate={setPage} /> : !loaded ? <Loading /> : page === 'products' ? <ProductsPage key={`${platform}:${mode}`} mode={mode} storeId={session.store.id} products={products} drafts={drafts} connection={connection} onRefresh={() => void refresh()} onTask={startTask} onNavigate={setPage} /> : <ConnectionPage key={connectionPlatformFilter} selectedPlatform={connectionPlatformFilter} onSelectPlatform={setConnectionPlatformFilter} connections={connections} connection={connections.find(value => connectionPlatform(value) === connectionPlatformFilter) ?? null} lastTask={task} onRefresh={() => void refresh()} onTask={startTask} />}
      </main>
      <footer className="app-footer"><span>{BRAND.name} · {BRAND.tagline}</span><span>经营数据汇总，决策由你确认。</span></footer>
    </div>
    <nav className="mobile-nav" aria-label="移动主导航">{navigation.map(item => <button className={page === item.page ? 'active' : ''} key={item.page} onClick={() => setPage(item.page)}><Icon name={item.icon} size={21} /><span>{item.label}</span></button>)}</nav>
    {taskOpen && task && <TaskDrawer task={task} events={monitor.events} error={monitor.error} onRetry={monitor.retry} onClose={() => setTaskOpen(false)} onRetryTask={() => void retryTask()} onOpenResult={() => { setPage(taskAction.current?.page ?? 'overview'); setTaskOpen(false); }} />}
    {noticeOpen && <Drawer title="站内通知" eyebrow="经营消息" onClose={() => setNoticeOpen(false)}>{notices.length ? <div className="notification-list">{notices.map(notice => <article key={notice.id}><span className="mini-icon"><Icon name="bell" size={18} /></span><div><h3>{notice.title ?? '经营通知'}</h3><p>{notice.message}</p><time>{dateTime(notice.created_at)}</time></div></article>)}</div> : <EmptyState icon="bell" title="暂时没有新消息">日报和经营任务的通知会出现在这里。</EmptyState>}</Drawer>}
  </div>;
}
