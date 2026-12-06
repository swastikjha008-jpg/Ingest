"use client";

import { Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";
import { THEME_STORAGE_KEY } from "@/lib/theme";

function subscribe(onChange: () => void) {
  const root = document.documentElement;
  const observer = new MutationObserver(onChange);
  observer.observe(root, { attributeFilter: ["data-theme"] });

  function syncTheme(event: StorageEvent) {
    if (event.key === THEME_STORAGE_KEY || event.key === null) {
      root.dataset.theme = event.newValue === "dark" ? "dark" : "light";
    }
  }
  window.addEventListener("storage", syncTheme);
  return () => {
    observer.disconnect();
    window.removeEventListener("storage", syncTheme);
  };
}

const isDark = () => document.documentElement.dataset.theme === "dark";
const serverTheme = () => false;

export function ThemeToggle() {
  const dark = useSyncExternalStore(subscribe, isDark, serverTheme);

  function toggleTheme() {
    const theme = isDark() ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // The current page can still switch themes when storage is unavailable.
    }
  }

  return (
    <button type="button" role="switch" aria-label="Dark mode" aria-checked={dark} title="Toggle dark mode" className="theme-toggle" onClick={toggleTheme}>
      <Moon className="theme-moon" size={18} aria-hidden="true" />
      <Sun className="theme-sun" size={18} aria-hidden="true" />
    </button>
  );
}
