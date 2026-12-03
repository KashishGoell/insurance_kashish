import { useCallback, useEffect, useState } from "react";

export type Theme = "dark" | "light";
const KEY = "insureco.theme";

export function readTheme(): Theme {
  try {
    const t = localStorage.getItem(KEY);
    if (t === "dark" || t === "light") return t;
  } catch {
    /* storage unavailable */
  }
  return "dark";
}

export function applyTheme(t: Theme) {
  document.documentElement.dataset.theme = t;
}

/** Shared across components via a window event so every toggle stays in sync. */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(readTheme);
  useEffect(() => {
    const sync = () => setTheme(readTheme());
    window.addEventListener("insureco-theme", sync);
    return () => window.removeEventListener("insureco-theme", sync);
  }, []);
  const toggle = useCallback(() => {
    const next: Theme = readTheme() === "dark" ? "light" : "dark";
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* storage unavailable */
    }
    applyTheme(next);
    window.dispatchEvent(new Event("insureco-theme"));
  }, []);
  return [theme, toggle];
}
