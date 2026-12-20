"use client";

import { Download, CheckCircle2 } from "lucide-react";
import { useMemo, useState } from "react";
import { usePwa } from "./pwa-provider";

export default function InstallApp() {
  const { prompt, installed, appInstalledEvent } = usePwa();
  const [showInstructions, setShowInstructions] = useState(false);
  const [message, setMessage] = useState("");
  const platform = useMemo(() => {
    const ua = navigator.userAgent;
    if (/iPhone|iPad|iPod/i.test(ua)) return "ios";
    if (/Android/i.test(ua)) return "android";
    if (/Macintosh/i.test(ua)) return "mac";
    return "other";
  }, []);

  async function install() {
    if (!prompt) {
      setShowInstructions(true);
      return;
    }
    try {
      await prompt.prompt();
      const choice = await prompt.userChoice;
      setMessage(choice.outcome === "accepted" ? "Installation started." : "Installation was cancelled.");
    } catch {
      setShowInstructions(true);
      setMessage("Installation could not be started automatically.");
    }
  }

  if (installed || appInstalledEvent) {
    return <div className="app-install installed"><CheckCircle2 /><div><strong>Already Installed</strong><small>AeroNishaan is open in standalone mode.</small></div></div>;
  }

  return <div className="app-install">
    {prompt ? <button className="button button-secondary location-button" type="button" onClick={() => void install()}><Download size={15}/> Install App</button>
      : <button className="button button-secondary location-button" type="button" onClick={() => setShowInstructions(value => !value)}><Download size={15}/> Installation instructions</button>}
    {showInstructions && <div className="install-instructions" role="status">
      {platform === "ios" ? "On iPhone or iPad: open AeroNishaan in Safari, tap Share, then Add to Home Screen."
        : platform === "android" ? "In Chrome on Android: open the browser menu and choose Install app or Add to Home screen."
        : platform === "mac" ? "In Chrome on macOS: open the Chrome menu and choose Cast, save and share → Install AeroNishaan, or look for the install icon in the address bar."
        : "Open this site in Chrome or Safari and use the browser menu to install or add AeroNishaan to your home screen."}
    </div>}
    {message && <p className="location-notice" role="status">{message}</p>}
  </div>;
}
