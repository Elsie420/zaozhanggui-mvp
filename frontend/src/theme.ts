export type ThemeMode = 'green' | 'warm' | 'custom';
export type ThemeBase = 'green' | 'warm';

export interface ThemePreference {
  mode: ThemeMode;
  customColor: string;
  customBase: ThemeBase;
}

interface ThemeStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

interface ThemeRoot {
  dataset: { [key: string]: string | undefined };
  style: { setProperty(name: string, value: string): void };
}

export const THEME_STORAGE_KEY = 'zaozhanggui.theme.v1';
export const DEFAULT_THEME_PREFERENCE: ThemePreference = {
  mode: 'green',
  customColor: '#ead7bd',
  customBase: 'green',
};

function normalizePreference(value: unknown): ThemePreference {
  if (!value || typeof value !== 'object') return { ...DEFAULT_THEME_PREFERENCE };
  const record = value as Record<string, unknown>;
  if (record.mode !== 'green' && record.mode !== 'warm' && record.mode !== 'custom') return { ...DEFAULT_THEME_PREFERENCE };
  const customColor = typeof record.customColor === 'string' && /^#[0-9a-f]{6}$/i.test(record.customColor)
    ? record.customColor.toLowerCase()
    : null;
  const customBase = record.customBase === 'warm' ? 'warm' : record.customBase === 'green' ? 'green' : null;
  if (record.mode === 'custom' && (!customColor || !customBase)) return { ...DEFAULT_THEME_PREFERENCE };
  return {
    mode: record.mode,
    customColor: customColor ?? DEFAULT_THEME_PREFERENCE.customColor,
    customBase: customBase ?? (record.mode === 'warm' ? 'warm' : 'green'),
  };
}

export function parseThemePreference(serialized: string | null): ThemePreference {
  if (!serialized) return { ...DEFAULT_THEME_PREFERENCE };
  try {
    return normalizePreference(JSON.parse(serialized));
  } catch {
    return { ...DEFAULT_THEME_PREFERENCE };
  }
}

export function readThemePreference(storage: ThemeStorage): ThemePreference {
  try {
    return parseThemePreference(storage.getItem(THEME_STORAGE_KEY));
  } catch {
    return { ...DEFAULT_THEME_PREFERENCE };
  }
}

export function saveThemePreference(storage: ThemeStorage, preference: ThemePreference): void {
  const normalized = normalizePreference(preference);
  try {
    storage.setItem(THEME_STORAGE_KEY, JSON.stringify(normalized));
  } catch {
    // Theme persistence is a convenience; a restricted browser storage must not break the app.
  }
}

export function applyThemePreference(preference: ThemePreference, root: ThemeRoot): void {
  const normalized = normalizePreference(preference);
  root.dataset.theme = normalized.mode === 'custom' ? normalized.customBase : normalized.mode;
  root.dataset.canvas = normalized.mode === 'custom' ? 'custom' : 'preset';
  root.style.setProperty('--custom-canvas-color', normalized.customColor);
}
