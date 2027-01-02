// Dosya Yolu: REPO_ROOT/webui/src/useAppearance.ts
// Amac: Tek React gorunum durumu ve etkin tema aboneligi
// Modul - View TypeScript React
// Version: 0.1.0
// Aciklama: Secim/etkin tema ayrimi, canli gecis, kalici tarayici tercihi
// Bagimli Oldugu Katman: React | theme.ts

import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { applyTheme, isThemePreference, persistThemePreference,
  readThemePreference, resolveCurrentTheme, watchThemeEnvironment } from "./theme";
import type { LiveAppearance, NovaTheme, ThemePreference } from "./theme";

export type AppearanceControls = {
  preference: ThemePreference;
  effective: LiveAppearance;
  persisted: boolean;
  changePreference: (next: ThemePreference) => void;
  selectTheme: (next: NovaTheme) => void;
};

export function useAppearance(): AppearanceControls {
  const [preference, setPreference] = useState(readThemePreference);
  const [effective, setEffective] = useState(() => resolveCurrentTheme(preference));
  const [persisted, setPersisted] = useState(true);

  // Only an actual selection/schedule change (or first legacy migration)
  // persists preference; applying a theme never changes the choice.
  useEffect(() => { setPersisted(persistThemePreference(preference)); }, [preference]);
  useLayoutEffect(() => watchThemeEnvironment(() => {
    const next = resolveCurrentTheme(preference);
    applyTheme(next.theme);
    setEffective(old => old.theme === next.theme && old.fallback === next.fallback &&
      old.systemAvailable === next.systemAvailable ? old : next);
  }), [preference]);

  const changePreference = useCallback((next: ThemePreference) => {
    if (isThemePreference(next)) setPreference({ ...next });
  }, []);
  const selectTheme = useCallback((next: NovaTheme) => {
    setPreference(current => ({ ...current, selection: next }));
  }, []);
  return { preference, effective, persisted, changePreference, selectTheme };
}
