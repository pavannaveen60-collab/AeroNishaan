"use client";
import { Bell, BellOff, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cloudAuth, getNearbyCommunityAlerts, getCommunityAlertStatus, setCommunityAlertSharing, type NearbyCommunityAlert } from "@/lib/api";
import styles from "./nearby-alerts.module.css";

type Position = {latitude: number; longitude: number};
const categoryLabel = (value: string) => value.replace(/_/g, " ").replace(/^./, first => first.toUpperCase());

export default function NearbyAlerts({signedIn}: {signedIn: boolean}) {
  const [enabled, setEnabled] = useState(false);
  const [open, setOpen] = useState(false);
  const [alerts, setAlerts] = useState<NearbyCommunityAlert[]>([]);
  const [status, setStatus] = useState("");
  const location = useRef<Position | null>(null);
  const seen = useRef(new Set<string>());
  const [newMessage, setNewMessage] = useState("");
  const canUse = !cloudAuth || signedIn;

  useEffect(() => {
    if (!enabled || !canUse) return;
    let active = true;
    let busy = false;
    let lastPoll = 0;
    let watch: number | undefined;
    async function poll() {
      if (!active || busy || !location.current || document.visibilityState !== "visible" || Date.now() - lastPoll < 19000) return;
      lastPoll = Date.now();
      busy = true;
      try {
        const result = await getNearbyCommunityAlerts(location.current.latitude, location.current.longitude);
        if (!active || !location.current) return;
        setAlerts(result);
        if (!result.length) setNewMessage("");
        setStatus("Checking nearby reports every 20 seconds while this screen is open.");
        const fresh = result.filter(alert => !seen.current.has(alert.id));
        if (fresh.length) {
          for (const alert of fresh) seen.current.add(alert.id);
          setNewMessage(fresh.length === 1 ? `New report: possible ${categoryLabel(fresh[0].category).toLowerCase()} within approximately ${fresh[0].distance_km.toFixed(1)} km.` : `${fresh.length} new nearby observations.`);
          setOpen(true);
        }
      } catch (error) {
        if (active) {
          setStatus(error instanceof Error ? error.message : "Unable to check alerts.");
          setAlerts([]);
        }
      } finally { busy = false; }
    }
    if (!navigator.geolocation) {
      window.setTimeout(() => { if (active) setStatus("Location is not available on this device."); }, 0);
      return () => { active = false; };
    }
    watch = navigator.geolocation.watchPosition(({coords}) => {
      if (!active) return;
      // Approximate GPS stays in memory and is never stored in the backend.
      location.current = {latitude: Number(coords.latitude.toFixed(3)), longitude: Number(coords.longitude.toFixed(3))};
      void poll();
    }, () => {
      if (active) {
        location.current = null;
        setNewMessage("");
        setStatus("Location unavailable. Allow location access to receive nearby alerts.");
        setAlerts([]);
      }
    }, {enableHighAccuracy: false, maximumAge: 60000, timeout: 15000});
    const timer = window.setInterval(() => void poll(), 20000);
    const foreground = () => { if (document.visibilityState === "visible") void poll(); };
    document.addEventListener("visibilitychange", foreground);
    return () => {
      active = false;
      location.current = null;
      if (watch !== undefined) navigator.geolocation.clearWatch(watch);
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", foreground);
    };
  }, [enabled, canUse]);

  function toggle() {
    if (enabled) {
      setEnabled(false); setAlerts([]); setStatus(""); setNewMessage(""); seen.current.clear();
    } else {
      setEnabled(true); setStatus("Requesting approximate location…");
    }
  }

  return <div className={styles.root}>
    {open && <section className={styles.panel} aria-label="Nearby environmental alerts">
      <header className={styles.header}><strong><Bell size={19}/> AeroAlert · 2 km</strong><button type="button" onClick={() => {setOpen(false);setNewMessage("");}} aria-label="Close alerts"><X size={19}/></button></header>
      <p>See community reports within approximately 2 km of your device. These are unverified observations, not emergency warnings.</p>
      {!canUse ? <p>Sign in on the menu to enable nearby alerts.</p> : <>
        <button type="button" className={styles.primary} onClick={toggle}>{enabled ? "Disable nearby alerts" : "Enable nearby alerts"}</button>
        {enabled && <p role="status">{status}</p>}
        {enabled && newMessage && <p className={styles.notice} role="status">{newMessage}</p>}
        {enabled && alerts.length > 0 && <ul className={styles.list}>{alerts.map(alert => <li key={alert.id}>
          <strong>Possible {categoryLabel(alert.category).toLowerCase()}</strong>
          <span>Approx. {alert.distance_km.toFixed(1)} km away · {new Date(alert.observed_at).toLocaleTimeString([], {hour:"numeric", minute:"2-digit"})}</span>
        </li>)}</ul>}
        {enabled && alerts.length === 0 && <p>No nearby shared reports returned yet.</p>}
        <small>Location is not saved. Alerts work while the map screen is open; no background push.</small>
      </>}
    </section>}
    <button className={styles.trigger} type="button" onClick={() => setOpen(value => !value)} aria-expanded={open} aria-label="Nearby alerts">
      {enabled && canUse ? <Bell size={20}/> : <BellOff size={20}/>}
      <span>AeroAlert</span>{enabled && canUse && alerts.length > 0 && <b>{alerts.length}</b>}
    </button>
  </div>;
}

export function ShareCommunityAlert({reportId}: {reportId: string}) {
  const [shared, setShared] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    let active = true;
    void getCommunityAlertStatus(reportId).then(value => {if (active) setShared(value);}).catch(() => {});
    return () => {active = false;};
  }, [reportId]);
  async function share() {
    if (busy) return;
    setBusy(true); setMessage("");
    try {
      const next = await setCommunityAlertSharing(reportId, !shared);
      setShared(next);
      setMessage(next ? "Shared with nearby opted-in users for up to two hours." : "Community alert withdrawn.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Unable to update sharing."); }
    finally {setBusy(false);}
  }
  return <section className={styles.share}>
    <p>Share the category and approximate area only. Photos, identity and full reports remain private. Other users will see an unverified observation.</p>
    <button type="button" className={styles.primary} disabled={busy} onClick={() => void share()}>{busy ? "Working…" : shared ? "Withdraw nearby alert" : "Alert nearby users (2 km)"}</button>
    {message && <p role="status">{message}</p>}
  </section>;
}
