import { useCallback, useEffect, useState } from 'react';
import { api, errorMessage } from '../api';
import type { AdminRuntimeStatus, Session } from '../types';
import { Icon } from '../components/Icon';
import { ErrorBox, Loading } from '../components/UI';
import { ModelConfigPanel } from './ModelConfigPanel';
import { MediaModelConfigPanel } from './MediaModelConfigPanel';
import { ThemePicker } from '../components/ThemePicker';
import type { ThemePreference } from '../theme';
import { BRAND } from '../brand';

export function AdminStatusPage({ session, logoutBusy, onLogout, themePreference, onThemeChange }: {
  session: Session;
  logoutBusy: boolean;
  onLogout: () => void;
  themePreference: ThemePreference;
  onThemeChange: (preference: ThemePreference) => void;
}) {
  const [status, setStatus] = useState<AdminRuntimeStatus | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError('');
    try { setStatus(await api.adminStatus()); }
    catch (reason) { setError(errorMessage(reason)); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const checks = status ? [
    { label: '数据库连接', ready: status.database },
    { label: '数据库迁移', ready: status.migration },
    { label: '后台 Worker', ready: status.worker },
  ] : [];

  return <div className="admin-shell">
    <header className="admin-topbar">
      <a href="#" className="brand" onClick={event => event.preventDefault()}>
        <span className="brand-mark"><Icon name="home" size={26} /></span>
        <span>{BRAND.name}<small>运行状态与模型设置</small></span>
      </a>
      <div className="admin-account">
        <span><strong>{session.user.display_name}</strong><small>平台管理员</small></span>
        <ThemePicker preference={themePreference} onChange={onThemeChange} compact />
        <button className="button button-secondary" onClick={onLogout} disabled={logoutBusy}>
          <Icon name="logout" size={17} />{logoutBusy ? '正在退出…' : '退出登录'}
        </button>
      </div>
    </header>

    <main className="admin-content">
      <div className="page-heading">
        <div><span className="eyebrow">只读监控</span><h1>运行状态</h1><p>查看服务、数据库迁移与后台任务是否就绪。</p></div>
        <button className="button button-primary" onClick={() => void refresh()} disabled={loading}>
          <Icon name="clock" size={17} />{loading ? '正在刷新…' : '刷新状态'}
        </button>
      </div>

      <ErrorBox message={error} onRetry={() => void refresh()} />
      {!status && loading && <Loading text="正在读取服务状态…" />}
      {status && <>
        <section className={`admin-overall ${status.status === 'ok' ? 'is-ready' : 'is-unready'}`} aria-live="polite">
          <span className="admin-overall-icon"><Icon name={status.status === 'ok' ? 'check' : 'help'} size={24} /></span>
          <div><span className="eyebrow">应用服务</span><h2>{status.status === 'ok' ? '运行正常' : '部分服务尚未就绪'}</h2></div>
          <span className={`badge ${status.status === 'ok' ? 'badge-green' : 'badge-orange'}`}>
            <span className="badge-dot" />{status.status === 'ok' ? '就绪' : '需检查'}
          </span>
        </section>

        <section className="admin-checks" aria-label="运行检查">
          {checks.map(check => <article className="admin-check" key={check.label}>
            <span className={`admin-check-mark ${check.ready ? 'ready' : ''}`}><Icon name={check.ready ? 'check' : 'help'} size={19} /></span>
            <div><h3>{check.label}</h3><p>{check.ready ? '正常' : '未就绪'}</p></div>
          </article>)}
        </section>

        <section className="admin-demo-note">
          <span className="admin-check-mark ready"><Icon name="shield" size={19} /></span>
          <div><h3>当前运行模式</h3><p>{status.demo_only ? '演示模式，真实平台操作已关闭' : '正式模式'}</p></div>
        </section>
      </>}
      <ModelConfigPanel />
      <MediaModelConfigPanel />
    </main>
    <footer className="admin-footer">{BRAND.name} · 运行状态与模型设置</footer>
  </div>;
}
