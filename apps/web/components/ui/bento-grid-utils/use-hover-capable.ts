import { useSyncExternalStore } from "react";
const query = "(hover: hover) and (pointer: fine)";
function subscribe(change: () => void) {
  const media = window.matchMedia(query);
  media.addEventListener("change", change);
  return () => media.removeEventListener("change", change);
}
export function useHoverCapable() {
  return useSyncExternalStore(subscribe, () => window.matchMedia(query).matches, () => false);
}
