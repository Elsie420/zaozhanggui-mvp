import { useEffect, useRef, useState } from 'react';
import { api, errorMessage } from '../api';
import type { DataMode, Page, Platform, Task } from '../types';
import { modeLabel, isTerminal, statusLabel } from '../lib/format';
import { platformLabel } from '../lib/platform';
import { ErrorBox } from './UI';
import { Icon } from './Icon';

interface Entry { platform: Platform; task?: Task; error?: string }
export function SyncGroup({ targets, mode, onFinished, onTask }: { targets: Platform[]; mode: DataMode; onFinished: () => void; onTask: (task: Task, retry: () => Promise<Task>, page: Page) => void }) {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [groupMode, setGroupMode] = useState<DataMode>(mode);
  const [busy, setBusy] = useState(false);
  const refresh = useRef(onFinished); refresh.current = onFinished;
  const generation = useRef(0);
  const [pollRetry, setPollRetry] = useState(0);
  const pending = entries.filter(entry => entry.task && !isTerminal(entry.task.status)).map(entry => entry.task!.task_id).join(',');
  useEffect(() => {
    if (!pending) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const results = await Promise.allSettled(pending.split(',').map(taskId => api.task(taskId)));
      if (stopped) return;
      const finished = results.some(result => result.status === 'fulfilled' && isTerminal(result.value.status));
      setEntries(current => current.map(entry => {
        const index = pending.split(',').indexOf(entry.task?.task_id ?? '');
        if (index < 0) return entry;
        const result = results[index];
        if (result.status === 'rejected') return { ...entry, error: errorMessage(result.reason) };
        return { ...entry, task: result.value, error: '' };
      }));
      if (finished) refresh.current();
      timer = setTimeout(poll, 1500);
    }
    void poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [pending, pollRetry]);
  useEffect(() => () => { generation.current += 1; }, []);
  async function syncPlatform(platform: Platform, expectedMode: DataMode) {
    const connection = await api.connection(platform);
    if (connection.active_source?.mode !== expectedMode) throw new Error(`${platformLabel(platform)}当前数据模式已变更，请回到对应模式重新同步。`);
    return api.sync(platform);
  }
  async function submit(platform: Platform, currentGeneration: number, expectedMode: DataMode) {
    try { const task = await syncPlatform(platform, expectedMode); if (generation.current === currentGeneration) { setEntries(current => current.map(entry => entry.platform === platform ? { platform, task } : entry)); if (isTerminal(task.status)) refresh.current(); } }
    catch (reason) { if (generation.current === currentGeneration) setEntries(current => current.map(entry => entry.platform === platform ? { platform, error: errorMessage(reason) } : entry)); }
  }
  async function start() { const currentGeneration = ++generation.current; setGroupMode(mode); setEntries(targets.map(platform => ({ platform }))); setBusy(true); await Promise.allSettled(targets.map(platform => submit(platform, currentGeneration, mode))); if (generation.current === currentGeneration) setBusy(false); }
  const running = entries.some(entry => entry.task && !isTerminal(entry.task.status));
  return <div className="sync-group"><button className="button button-primary" onClick={() => void start()} disabled={busy || running || !targets.length}><Icon name="refresh" size={18} />{busy ? '正在发起…' : running ? '正在同步各平台…' : targets.length > 1 ? '同步全部平台' : '同步并生成日报'}</button>{entries.length > 0 && <section className="sync-group-panel" aria-label="各平台同步进度"><strong>{modeLabel(groupMode)} · 分平台任务</strong>{entries.map(entry => { const failed = !!entry.error && !entry.task || !!entry.task && ['failed', 'blocked', 'cancelled', 'timed_out', 'partial'].includes(entry.task.status); const percent = typeof entry.task?.progress === 'number' ? entry.task.progress : entry.task?.progress?.percent; return <div className="sync-group-row" key={entry.platform}><span>{platformLabel(entry.platform)}</span><span>{entry.task ? statusLabel(entry.task.status) : entry.error ? '发起失败' : '正在发起'}{typeof percent === 'number' ? ` ${percent}%` : ''}</span>{entry.task && <button className="text-button" onClick={() => onTask(entry.task!, () => syncPlatform(entry.platform, groupMode), 'overview')}>详情</button>}{failed && <button className="text-button" disabled={busy} onClick={() => { setEntries(current => current.map(value => value.platform === entry.platform ? { platform: entry.platform } : value)); void submit(entry.platform, generation.current, groupMode); }}>重试此平台</button>}{entry.error && <ErrorBox message={entry.error} onRetry={() => setPollRetry(value => value + 1)} />}{entry.task?.error && <p className="small orange-text">{typeof entry.task.error === 'string' ? entry.task.error : String(entry.task.error.message ?? entry.task.error.reason ?? '请查看任务详情')}</p>}</div>; })}</section>}</div>;
}
