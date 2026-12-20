"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

interface InstallPrompt extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

type PwaContextValue = {
  prompt: InstallPrompt | null;
  installed: boolean;
  appInstalledEvent: boolean;
};

const PwaContext = createContext<PwaContextValue>({ prompt: null, installed: false, appInstalledEvent: false });

export function PwaProvider({ children }: { children: ReactNode }) {
  const [prompt, setPrompt] = useState<InstallPrompt | null>(null);
  const [appInstalledEvent, setAppInstalledEvent] = useState(false);
  const [installed, setInstalled] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const standalone = window.matchMedia("(display-mode: standalone)").matches ||
        Boolean((navigator as Navigator & { standalone?: boolean }).standalone);
      setInstalled(standalone);
    }, 0);
    const onPrompt = (event: Event) => {
      event.preventDefault();
      setPrompt(event as InstallPrompt);
    };
    const onInstalled = () => {
      setAppInstalledEvent(true);
      setInstalled(true);
      setPrompt(null);
    };
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    if (window.isSecureContext && "serviceWorker" in navigator) {
      void navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" }).catch(() => {});
    }
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  return <PwaContext.Provider value={{ prompt, installed, appInstalledEvent }}>{children}</PwaContext.Provider>;
}

export function usePwa() {
  return useContext(PwaContext);
}
