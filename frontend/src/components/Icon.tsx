export type IconName = 'home' | 'package' | 'link' | 'arrow' | 'refresh' | 'chevron' | 'close' | 'check' | 'clock' | 'leaf' | 'spark' | 'logout' | 'download' | 'plus' | 'trash' | 'receipt' | 'bell' | 'help' | 'shield' | 'menu' | 'chart';
const paths: Record<IconName, string> = {
  home: 'm3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z',
  package: 'm12 3 9 5v9l-9 5-9-5V8l9-5Zm-9 5 9 5 9-5M12 13v9M7.5 5.5l9 5',
  link: 'm10 13 4-4M8 15l-1 1a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0m0 4 1-1a4 4 0 0 1 6 6l-5 5a4 4 0 0 1-6 0',
  arrow: 'M5 12h14m-6-6 6 6-6 6', refresh: 'M20 7v5h-5M4 17v-5h5M5.2 8a7 7 0 0 1 11.6-3L20 8M4 16l3.2 3A7 7 0 0 0 18.8 16',
  chevron: 'm9 5 7 7-7 7', close: 'm6 6 12 12M6 18 18 6', check: 'm5 12 4 4L19 6', clock: 'M12 8v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  leaf: 'M20 3C9 2 3 6 5 14c3 9 16 4 15-11ZM5 21l10-11', spark: 'm12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z',
  logout: 'M9 4H4v16h5m5-12 4 4-4 4m-6-4h10', download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5', plus: 'M12 5v14M5 12h14', trash: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  receipt: 'M5 3v18l3-2 4 2 4-2 3 2V3H5Zm4 5h6m-6 4h6', bell: 'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4', help: 'M9 9a3 3 0 0 1 6 0c0 2-3 2-3 4m0 3h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z', shield: 'm12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Zm-4 9 3 3 5-6', menu: 'M4 6h16M4 12h16M4 18h16', chart: 'M4 20V4m0 16h16M8 16v-4m5 4V8m5 8V5',
};
export function Icon({ name, size = 20, className = '' }: { name: IconName; size?: number; className?: string }) {
  return <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>;
}
