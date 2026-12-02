import { useState, type FormEvent } from 'react';
import { api, errorMessage } from '../api';
import type { Session } from '../types';
import { Icon } from '../components/Icon';
import { ErrorBox } from '../components/UI';
import { ThemePicker } from '../components/ThemePicker';
import type { ThemePreference } from '../theme';
import { BRAND } from '../brand';

export function LoginPage({ onLogin, themePreference, onThemeChange }: { onLogin: (session: Session) => void; themePreference: ThemePreference; onThemeChange: (preference: ThemePreference) => void }) {
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('');
    try { onLogin(await api.login(name.trim(), password)); }
    catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); }
  }
  return <div className="login-layout">
    <section className="login-story">
      <a className="brand" href="#"><span className="brand-mark"><Icon name="home" size={26} /></span><span>{BRAND.name}<small>{BRAND.tagline}</small></span></a>
      <div className="login-copy"><span className="eyebrow">餐饮到店经营工作台</span><h1>餐饮到店，<br />经营心里有数。</h1><p>汇总销售、退款与投放数据，<br />算清套餐成本，安排下一步经营。</p><div className="login-features"><span><Icon name="chart" />查看多平台经营</span><span><Icon name="package" />核算套餐收益</span><span><Icon name="receipt" />导入经营报表</span></div></div>
      <div className="login-art" aria-hidden="true"><span className="art-circle art-circle-one" /><span className="art-circle art-circle-two" /><Icon name="chart" size={180} /><div className="art-caption">每个平台，一本经营账。</div></div>
      <p className="login-footer">餐饮到店经营工作台 · 多平台经营数据汇总</p>
    </section>
    <main className="login-main">
      <div className="login-theme-control"><ThemePicker preference={themePreference} onChange={onThemeChange} /></div>
      <div className="login-card"><span className="eyebrow">欢迎回来</span><h2>登录{BRAND.name}</h2><p className="muted">老板进入经营工作台，管理员查看运行状态。</p><form onSubmit={submit}><label htmlFor="login-name">登录账号</label><input id="login-name" autoComplete="username" value={name} onChange={event => setName(event.target.value)} placeholder="输入老板或管理员账号" required maxLength={100} /><label htmlFor="login-password">登录密码</label><input id="login-password" type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} placeholder="输入登录密码" required /><ErrorBox message={error} /><button className="button button-primary full" disabled={busy || !name.trim() || !password}>{busy ? '正在登录…' : '登录'}<Icon name="arrow" size={18} /></button></form><p className="login-note"><Icon name="shield" size={16} />登录后将根据账号角色进入对应页面。</p></div>
      <span className="login-small-brand">{BRAND.name} · {BRAND.tagline}</span>
    </main>
  </div>;
}
