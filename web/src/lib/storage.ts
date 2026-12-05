"use client";

import { useCallback, useSyncExternalStore } from "react";

/**
 * UI preferences in localStorage (theme, sidebar state, selected workspace, last project). Never credentials or
 * secrets. Read through useSyncExternalStore so components stay consistent across tabs and between server and client
 * renders (the server snapshot is always null).
 */
const EVENT = "bs-storage";

function subscribe(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener(EVENT, callback);
  return () => {
    window.removeEventListener("storage", callback);
    window.removeEventListener(EVENT, callback);
  };
}

export function readPreference(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writePreference(key: string, value: string | null) {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // storage unavailable (private mode): the preference simply is not remembered
  }
  window.dispatchEvent(new Event(EVENT));
}

export function usePreference(key: string): [string | null, (value: string | null) => void] {
  const value = useSyncExternalStore(subscribe, () => readPreference(key), () => null);
  const set = useCallback((v: string | null) => writePreference(key, v), [key]);
  return [value, set];
}
