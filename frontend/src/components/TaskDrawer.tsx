import { useEffect, useRef, useState } from 'react';
import { api, errorMessage } from '../api';
import type { Task, TaskEvent } from '../types';
import { dateTime, isTerminal, readable, statusLabel } from '../lib/format';
import { Badge, Drawer, ErrorBox } from './UI';
import { Icon } from './Icon';

export function useTaskMonitor(task: Task | null, setTask: (task: Task) => void, onFinished: () => void) {
  const finishedAction = useRef(onFinished); finishedAction.current = onFinished;
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const taskId = task?.task_id;
  useEffect(() => {
    if (!taskId) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    setEvents([]); setError('');
    async function poll() {
      const [next, logs] = await Promise.allSettled([api.task(taskId!), api.events(taskId!)]);
      if (stopped) return;
      if (logs.status === 'fulfilled') setEvents(logs.value.events);
      if (next.status === 'fulfilled') {
        setTask(next.value); setError(logs.status === 'rejected' ? `进度日志暂不可用：${errorMessage(logs.reason)}` : '');
        if (isTerminal(next.value.status)) { finishedAction.current(); return; }
      } else setError(errorMessage(next.reason));
      timer = setTimeout(poll, next.status === 'rejected' ? 3500 : 1200);
    }
    void poll();
    return () => { stopped = true; clearTimeout(timer); };
    // A task owns one polling loop; status updates must not restart it.
  }, [taskId, retry]);
  return { events, error, retry: () => setRetry(value => value + 1) };
}

export function TaskDrawer({ task, events, error, onClose, onRetry, onOpenResult, onRetryTask }: { task: Task; events: TaskEvent[]; error: string; onClose: () => void; onRetry: () => void; onOpenResult: () => void; onRetryTask: () => void }) {
  const terminal = isTerminal(task.status);
  const failed = ['failed', 'blocked', 'cancelled', 'timed_out'].includes(task.status);
  const progress = typeof task.progress === 'number' ? task.progress : typeof task.progress?.percent === 'number' ? task.progress.percent : null;
  const labels: Record<string, string> = { sync_store: '同步并生成经营日报', build_daily_report: '生成经营日报', report_sync: '同步并生成经营日报', sync_report: '同步并生成经营日报', check_connection: '检查商家连接', connection_check: '检查商家连接', demo_reset: '准备演示门店', propose_package: '测算套餐并生成建议', product_proposal: '测算套餐并生成建议', propose: '测算套餐并生成建议', mode_switch: '切换数据源' };
  const result = task.result && typeof task.result === 'object' ? task.result : null;
  const summary = typeof task.result === 'string' ? task.result : typeof result?.message === 'string' ? result.message : typeof result?.reason === 'string' ? result.reason : terminal && !failed ? '本次处理已结束，可以打开当前页面查看交付结果。' : '';
  return <Drawer title="小灶正在帮你处理" eyebrow="任务进度" onClose={onClose}>
    <div className={`task-status ${failed ? 'task-failed' : ''}`}><span className={terminal ? 'task-state-icon' : 'spinner'}>{terminal && <Icon name={failed ? 'help' : 'check'} size={24} />}</span><div><h3>{labels[task.task_type] ?? task.task_type}</h3><Badge tone={failed ? 'red' : terminal ? 'green' : 'orange'}>{statusLabel(task.status)}</Badge></div></div>
    {progress !== null && <div className="progress-track"><span style={{ width: `${Math.max(0, Math.min(100, progress))}%` }} /></div>}
    <p className="muted small">任务创建于 {dateTime(task.created_at)} · 进度自动更新</p>
    <ErrorBox message={error} onRetry={onRetry} />
    <div className="timeline">{events.length ? events.map(event => <div className="timeline-item" key={event.id}><span className="timeline-dot" /><div><p>{event.message}</p><time>{dateTime(event.created_at)}</time></div></div>) : <p className="muted">等待服务返回执行步骤…</p>}</div>
    {task.error && <div className="error-box"><div><strong>任务未完成</strong><p className="preserve-lines">{readable(task.error)}</p></div></div>}
    {summary && <section className="subtle-panel"><span className="eyebrow">处理结果</span><p className="preserve-lines">{summary}</p></section>}
    {terminal && <button className="button button-primary full" onClick={failed ? onRetryTask : onOpenResult}>{failed ? '重新发起操作' : '查看处理结果'}<Icon name="arrow" size={18} /></button>}
    <details className="technical-details"><summary>任务标识与数据范围</summary><p>任务：{task.task_id}</p><p>数据源：{task.source_scope_id ?? '尚未分配'}</p><p>最后更新：{dateTime(task.updated_at)}</p>{task.result && <pre>{readable(task.result)}</pre>}</details>
  </Drawer>;
}
