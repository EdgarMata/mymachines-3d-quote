import { useSyncExternalStore } from "react";

export type Appearance = "system" | "light" | "dark";
type ResolvedAppearance = Exclude<Appearance, "system">;

declare global {
  interface Window {
    myMachinesAppearance: {
      preference: () => Appearance;
      mode: () => ResolvedAppearance;
      subscribe: (listener: () => void) => () => void;
      select: (value: Appearance) => void;
    };
  }
}

export const appearance = window.myMachinesAppearance;

export function useAppearance() {
  return useSyncExternalStore(appearance.subscribe, appearance.preference);
}

export function useResolvedAppearance() {
  return useSyncExternalStore(appearance.subscribe, appearance.mode);
}
