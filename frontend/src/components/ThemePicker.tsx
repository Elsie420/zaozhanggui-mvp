import type { ThemePreference, ThemeMode } from '../theme';

export function ThemePicker({ preference, onChange, compact = false }: {
  preference: ThemePreference;
  onChange: (preference: ThemePreference) => void;
  compact?: boolean;
}) {
  const activeBase = preference.mode === 'custom' ? preference.customBase : preference.mode;
  function choosePreset(mode: Exclude<ThemeMode, 'custom'>) {
    onChange({ ...preference, mode, customBase: mode });
  }
  return <fieldset className={`theme-picker${compact ? ' theme-picker-compact' : ''}`}>
    <legend>界面配色</legend>
    <div className="theme-picker-options">
      <button type="button" aria-pressed={preference.mode === 'green'} className={preference.mode === 'green' ? 'active' : ''} onClick={() => choosePreset('green')}>
        <span className="theme-swatch theme-swatch-green" />清雅绿
      </button>
      <button type="button" aria-pressed={preference.mode === 'warm'} className={preference.mode === 'warm' ? 'active' : ''} onClick={() => choosePreset('warm')}>
        <span className="theme-swatch theme-swatch-warm" />暖米杏
      </button>
      <label className={`theme-custom-option${preference.mode === 'custom' ? ' active' : ''}`}>
        <input
          type="color"
          aria-label="选择自定义画布色"
          value={preference.customColor}
          onChange={event => onChange({ mode: 'custom', customColor: event.target.value, customBase: activeBase })}
        />
        <span>自定义</span>
      </label>
    </div>
  </fieldset>;
}
