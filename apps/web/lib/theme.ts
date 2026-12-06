export const THEME_STORAGE_KEY = "ingest.theme";

export const THEME_INIT = `try {
  if (localStorage.getItem(${JSON.stringify(THEME_STORAGE_KEY)}) === "dark") {
    document.documentElement.dataset.theme = "dark";
  }
} catch {}`;
