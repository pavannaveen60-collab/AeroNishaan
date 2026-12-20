"use client";

import dynamic from "next/dynamic";
import NearbyAlerts, { ShareCommunityAlert } from "@/components/nearby-alerts";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  BarChart3, Camera, ChevronDown, ChevronUp, FileText, HelpCircle,
  Home, LocateFixed, MapPin, Menu, Plus, Search, Settings, User, Wind, X,
  ZoomIn, ZoomOut,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import InstallApp from "@/components/install-app";
import { cloudAuth, fetchDashboardData, fetchReport, fetchSanitizedReportImage, isSignedIn, requestIncidentPdf, savePdf, retryReportAnalysis, signIn, signOut, submitPhoto } from "@/lib/api";
import { CITIES, DEFAULT_AREA, detectedArea, type Area } from "@/lib/locations";
import type { EnvironmentReading, Incident } from "@/lib/types";
import { savedLanguage, translations, type Language } from "@/lib/i18n";
import { duplicateLabel, formatObservationDate, humanLabel, locationLabel, relevanceLabel } from "@/lib/report-format";
import { clearReportDraft, readReportDraft, saveReportDraft } from "@/lib/report-draft";
import { prepareImage } from "@/lib/image-processing";

const IncidentMap = dynamic(() => import("@/components/incident-map"), { ssr: false });

function aqiLabel(value?: number) {
  if (value === undefined) return "Unavailable";
  if (value <= 50) return "Good";
  if (value <= 100) return "Moderate";
  if (value <= 150) return "Sensitive";
  if (value <= 200) return "Unhealthy";
  return "Very unhealthy";
}

export default function HomePage() {
  const router = useRouter();
  const [area, setArea] = useState<Area>(DEFAULT_AREA);
  const [gpsArea, setGpsArea] = useState<Area | null>(null);
  const [accuracy, setAccuracy] = useState<number>();
  const [environment, setEnvironment] = useState<EnvironmentReading>({});
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [sheetExpanded, setSheetExpanded] = useState(false);
  const [cityOpen, setCityOpen] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);
  const [photoUrl, setPhotoUrl] = useState("");
  const [notice, setNotice] = useState("");
  const [uploading, setUploading] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [recenter, setRecenter] = useState(0);
  const [mapZoom, setMapZoom] = useState(11);
  const cameraRef = useRef<HTMLInputElement>(null);
  const galleryRef = useRef<HTMLInputElement>(null);
  const liveVideoRef = useRef<HTMLVideoElement>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraFacing, setCameraFacing] = useState<"environment" | "user">("environment");
  const cameraStreamRef = useRef<MediaStream | null>(null);
  const [cameraError, setCameraError] = useState("");
  const [observationConfirmed, setObservationConfirmed] = useState(false);
  const [observationLat, setObservationLat] = useState(String(DEFAULT_AREA.latitude));
  const [observationLon, setObservationLon] = useState(String(DEFAULT_AREA.longitude));
  const locationRequestSequence = useRef(0);
  const environmentRequestSequence = useRef(0);
  const [, setLocationMode] = useState<"gps" | "manual" | "none">("none");
  const [language, setLanguage] = useState<Language>("en");
  const [refresh, setRefresh] = useState(0);
  const submissionInProgress = useRef(false);
  const submissionGeneration = useRef(0);
  const detailRequestGeneration = useRef(0);
  const [processingStage, setProcessingStage] = useState("");
  const [submissionResult, setSubmissionResult] = useState<Record<string, unknown> | null>(null);
  const [submissionError, setSubmissionError] = useState("");
  const [savedToast, setSavedToast] = useState("");
  const [pendingFocusIncidentId, setPendingFocusIncidentId] = useState("");
  const [reportDetail, setReportDetail] = useState<Record<string, unknown> | null>(null);
  const [sanitizedImageUrl, setSanitizedImageUrl] = useState("");
  const [pdfError, setPdfError] = useState("");
  const [pdfBusy, setPdfBusy] = useState(false);
  const [detailEnvironment, setDetailEnvironment] = useState<EnvironmentReading>({});
  const selected = useMemo(() => incidents.find(item => item.id === selectedId), [incidents, selectedId]);

  useEffect(() => {
    const generation = ++detailRequestGeneration.current;
    if (!selected) return;
    let active = true;
    const reportId = selected.reportId;
    if (!reportId) return;
    const timer = window.setTimeout(() => {
      setReportDetail(null);
      setPdfError("");
      setSanitizedImageUrl("");
      void fetchReport(reportId).then(detail => { if (active && generation === detailRequestGeneration.current) setReportDetail(detail); }).catch(() => {});
      void fetchSanitizedReportImage(reportId).then(url => { if (active && generation === detailRequestGeneration.current) setSanitizedImageUrl(url); else URL.revokeObjectURL(url); }).catch(() => {});
      void fetchDashboardData({id:"observation",label:selected.location,latitude:selected.latitude,longitude:selected.longitude}).then(result => { if (active && generation === detailRequestGeneration.current) setDetailEnvironment(result.environment ?? {}); });
    }, 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [selected]);

  function closeReportPanel() {
    detailRequestGeneration.current++;
    setSelectedId("");
    setReportDetail(null);
    if (sanitizedImageUrl) URL.revokeObjectURL(sanitizedImageUrl);
    setSanitizedImageUrl("");
  }

  async function retrySelectedAnalysis() {
    if (!selected?.reportId) return;
    try {
      const analysis = await retryReportAnalysis(selected.reportId);
      setReportDetail(detail => detail ? ({...detail, analysis}) : detail);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Analysis retry failed.");
    }
  }
  const t = translations[language];
  useEffect(() => {
    const timer = window.setTimeout(() => setLanguage(savedLanguage()), 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => setSignedIn(isSignedIn()), 0);
    return () => window.clearTimeout(timer);
  }, []);

  const locate = useCallback((activateGps = true) => {
    if (!navigator.geolocation) {
      setNotice("Location unavailable. Choose a city manually.");
      return;
    }
    const request = ++locationRequestSequence.current;
    navigator.geolocation.getCurrentPosition((position) => {
      if (request !== locationRequestSequence.current) return;
      const next = detectedArea(position.coords.latitude, position.coords.longitude);
      setGpsArea(next);
      setAccuracy(position.coords.accuracy);
      if (activateGps) {
        setLocationMode("gps");
        setArea(next);
        localStorage.setItem("aero_area", JSON.stringify(next));
        localStorage.setItem("aero_location_mode", "gps");
        setObservationLat(String(next.latitude));
        setObservationLon(String(next.longitude));
        setObservationConfirmed(false);
        setRecenter(n => n + 1);
      }
    }, () => {
      if (request === locationRequestSequence.current) setNotice("Location permission unavailable. Choose a city manually.");
    }, {
      enableHighAccuracy: false, timeout: 12000, maximumAge: 60000,
    });
  }, []);

  useEffect(() => {
    let saved: Area | null = null;
    let savedMode = "manual";
    try {
      saved = JSON.parse(localStorage.getItem("aero_area") || "null") as Area | null;
      if (!saved) {
        saved = JSON.parse(sessionStorage.getItem("aero_area") || "null") as Area | null;
        if (saved) localStorage.setItem("aero_area", JSON.stringify(saved));
      }
      savedMode = localStorage.getItem("aero_location_mode") || "manual";
    } catch {}
    const timer = window.setTimeout(() => {
      if (saved) {
        setLocationMode(savedMode === "gps" ? "gps" : "manual");
        setArea(saved);
        setObservationLat(String(saved.latitude));
        setObservationLon(String(saved.longitude));
        setObservationConfirmed(false);
      } else {
        setLocationMode("none");
        locate(true);
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, [locate]);

  useEffect(() => {
    let active = true;
    const request = ++environmentRequestSequence.current;
    fetchDashboardData(area).then((result) => {
      if (!active || request !== environmentRequestSequence.current) return;
      setEnvironment(result.environment ?? {});
      setIncidents(result.incidents);
      if (pendingFocusIncidentId && result.incidents.some(item => item.id === pendingFocusIncidentId)) {
        setSelectedId(pendingFocusIncidentId);
        setRecenter(n => n + 1);
        setPendingFocusIncidentId("");
      }
      setSignedIn(isSignedIn());
      if (isSignedIn()) {
        void readReportDraft().then(async (draft) => {
          if (!draft || !active) return;
          const file = new File([draft.file], draft.name, { type: draft.type });
          setPhoto(file);
          setPhotoUrl(URL.createObjectURL(file));
          setObservationLat(String(draft.latitude));
          setObservationLon(String(draft.longitude));
          setObservationConfirmed(true);
          setSubmitOpen(true);
          await clearReportDraft();
        });
      }
    });
    return () => { active = false; };
  }, [area, refresh, pendingFocusIncidentId]);

  useEffect(() => {
    if (!photo || !observationConfirmed || submissionInProgress.current) return;
    if (cloudAuth && !signedIn) {
      void prepareAuthentication();
      return;
    }
    const generation = ++submissionGeneration.current;
    const timer = window.setTimeout(() => {
      if (generation !== submissionGeneration.current) return;
      submissionInProgress.current = true;
      setUploading(true);
      setProcessingStage(t.uploadingPhoto);
      setNotice(t.processing);
      void submitPhoto(photo, Number(observationLat), Number(observationLon)).then((result) => {
        if (generation !== submissionGeneration.current) return;
        setProcessingStage(t.processing);
        setSubmissionResult(result);
        setSubmissionError("");
        setNotice("");
        setSavedToast(result.duplicate ? (language === "hi" ? "यह फोटो पहले से रिपोर्ट की गई है। मौजूदा रिपोर्ट दिखाई जा रही है।" : "Photo already reported. Showing the existing observation.") : t.submitted);
        if (result.incidentId) setPendingFocusIncidentId(result.incidentId);
        setSubmitOpen(false);
        resetObservation(true);
        setRefresh(n => n + 1);
        setProcessingStage("");
        window.setTimeout(() => setSavedToast(""), 4500);
      }).catch((error) => {
        if (generation !== submissionGeneration.current) return;
        const message = error instanceof Error ? error.message : t.unavailable;
        setSubmissionError(message);
        setNotice(message);
        setProcessingStage("");
      }).finally(() => {
        if (generation === submissionGeneration.current) {
          submissionInProgress.current = false;
          setUploading(false);
        }
      });
    }, 0);
    return () => window.clearTimeout(timer);
  }, [photo, observationConfirmed, signedIn, cloudAuth, observationLat, observationLon, t.processing, t.submitted, t.bedrockPending, t.unavailable]);

  useEffect(() => () => { if (photoUrl) URL.revokeObjectURL(photoUrl); }, [photoUrl]);
  useEffect(() => () => { if (sanitizedImageUrl) URL.revokeObjectURL(sanitizedImageUrl); }, [sanitizedImageUrl]);
  useEffect(() => () => { cameraStreamRef.current?.getTracks().forEach(track => track.stop()); }, []);
  useEffect(() => {
    if (!submitOpen) {
      stopCamera();
    }
  }, [submitOpen]);

  function stopCamera() {
    cameraStreamRef.current?.getTracks().forEach(track => track.stop());
    cameraStreamRef.current = null;
  }

  async function startCamera(facing: "environment" | "user" = cameraFacing) {
    stopCamera();
    setCameraError("");
    setCameraOpen(true);
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Live camera is not supported. Choose from gallery instead.");
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: facing } }, audio: false });
      cameraStreamRef.current = stream;
      if (liveVideoRef.current) { liveVideoRef.current.srcObject = stream; await liveVideoRef.current.play(); }
    } catch (error) {
      setCameraError(error instanceof Error ? error.message : "Camera unavailable.");
    }
  }

  function closeCamera() {
    stopCamera();
    setCameraOpen(false);
  }

  async function switchCamera() {
    const facing = cameraFacing === "environment" ? "user" : "environment";
    setCameraFacing(facing);
    await startCamera(facing);
  }

  function capturePhoto() {
    const video = liveVideoRef.current;
    if (!video || video.readyState < 2) { setCameraError("Camera is not ready yet."); return; }
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.drawImage(video, 0, 0);
    canvas.toBlob(blob => {
      if (!blob) { setCameraError("Unable to capture photo."); return; }
      if (blob.size > 3 * 1024 * 1024) { setCameraError("Captured image exceeds 3 MB."); return; }
      const file = new File([blob], `aeronishaan-${Date.now()}.jpg`, { type: "image/jpeg" });
      void choosePhoto(file);
      stopCamera();
      setCameraOpen(false);
    }, "image/jpeg", 0.9);
  }

  const aqi = environment.aqi;

  function selectArea(next: Area) {
    locationRequestSequence.current++;
    setLocationMode("manual");
    setArea(next);
    localStorage.setItem("aero_area", JSON.stringify(next));
    localStorage.setItem("aero_location_mode", "manual");
    setObservationLat(String(next.latitude));
    setObservationLon(String(next.longitude));
    setObservationConfirmed(false);
    setCityOpen(false);
    setRecenter(n => n + 1);
  }

  function activateMyLocation() {
    setLocationMode("gps");
    setCityOpen(false);
    locate(true);
  }

  function resetObservation(cancel = true) {
    if (cancel) {
      submissionGeneration.current++;
      submissionInProgress.current = false;
      setUploading(false);
    }
    stopCamera();
    setCameraOpen(false);
    setPhoto(null);
    setPhotoUrl("");
    setObservationConfirmed(false);
    setProcessingStage("");
    if (cancel) setSubmissionResult(null);
  }

  function openObservation() {
    resetObservation();
    setNotice("");
    setSubmitOpen(true);
  }

  function closeObservation() {
    resetObservation();
    setNotice("");
    setSubmitOpen(false);
  }

  async function downloadSelectedPdf() {
    if (!selected || pdfBusy) return;
    setPdfBusy(true);
    setPdfError("");
    try {
      const blob = await requestIncidentPdf(selected.id);
      savePdf(blob, selected.reportId || selected.id);
    } catch (error) {
      setPdfError(error instanceof Error ? error.message : "PDF download failed.");
    } finally { setPdfBusy(false); }
  }

  async function choosePhoto(file?: File) {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setNotice("Choose an image file.");
      return;
    }
    setProcessingStage(t.preparingPhoto);
    setNotice(t.preparingPhoto);
    try {
      const prepared = await prepareImage(file);
      setPhoto(prepared);
      setPhotoUrl(URL.createObjectURL(prepared));
      setNotice("");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Photo preparation failed.");
    } finally {
      setProcessingStage("");
    }
  }

  async function prepareAuthentication() {
    if (!photo) return;
    await saveReportDraft({
      id: crypto.randomUUID(),
      file: photo,
      name: photo.name,
      type: photo.type,
      latitude: Number(observationLat),
      longitude: Number(observationLon),
    });
    signIn();
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    void choosePhoto(event.target.files?.[0]);
    event.target.value = "";
  }


  const navItems = [
    { href: "/", label: "Live map", icon: Home },
    { href: "/reports", label: "My reports", icon: FileText },
    { href: "/weather", label: "Weather & air", icon: BarChart3 },
    { href: "/forecast", label: "Weather forecast", icon: Wind },
    { href: "/account", label: "Account", icon: User },
    { href: "/settings", label: "Settings / Help", icon: Settings },
  ];

  return (
    <main className="map-app">
      {savedToast && <div className="saved-toast" role="status">{savedToast}</div>}
      <IncidentMap
        area={area}
        incidents={incidents}
        selectedIncidentId={selectedId}
        onSelectIncident={setSelectedId}
        currentArea={gpsArea}
        locationAccuracy={accuracy}
        recenterSignal={recenter}
        zoomSignal={mapZoom}
      />

      <button className="menu-button floating-control" type="button" onClick={() => setDrawerOpen(true)} aria-label="Open navigation"><Menu /></button>

      <section className="location-search floating-control">
        <button type="button" className="location-name" onClick={() => setCityOpen(value => !value)}>
          <MapPin size={17} />
          <span>{area.label}</span>
          <ChevronDown size={16} />
        </button>
        {cityOpen && <div className="city-menu">
          {CITIES.map(city => <button type="button" key={city.id} onClick={() => selectArea(city)}>{city.label}</button>)}
          <button type="button" onClick={activateMyLocation}>My location</button>
        </div>}
        <button type="button" className="search-button" aria-label="Choose a city" onClick={() => setCityOpen(true)}><Search /></button>
      </section>
      <div className="language-switch floating-control">
        <button type="button" className={language === "en" ? "active" : ""} onClick={() => { setLanguage("en"); localStorage.setItem("aero_language", "en"); }}>EN</button>
        <button type="button" className={language === "hi" ? "active" : ""} onClick={() => { setLanguage("hi"); localStorage.setItem("aero_language", "hi"); }}>हिन्दी</button>
      </div>

      <section className="aqi-control floating-control" aria-label="Current environmental status">
        <div className={`aqi-dot ${aqi === undefined ? "" : aqi <= 50 ? "good" : "moderate"}`} />
        <div><strong>{aqi ?? "—"} <small>US AQI</small></strong><span>{aqiLabel(aqi)}</span></div>
        <div className="temperature">{environment.temperature === undefined ? "—" : `${environment.temperature}°`}<small> {environment.condition ?? ""}</small></div>
      </section>

      <div className="map-actions">
        <button type="button" onClick={activateMyLocation} aria-label="Recenter on my location"><LocateFixed /></button>
        <div>
          <button type="button" onClick={() => setMapZoom(z => z + 1)} aria-label="Zoom in"><ZoomIn /></button>
          <button type="button" onClick={() => setMapZoom(z => z - 1)} aria-label="Zoom out"><ZoomOut /></button>
        </div>
      </div>

      <NearbyAlerts signedIn={signedIn} />
      <button className="report-fab" type="button" onClick={openObservation} aria-label={t.addObservation}><Plus /></button>

      <section className={`environment-sheet ${sheetExpanded ? "expanded" : ""}`} aria-label="Environmental details">
        <button type="button" className="sheet-grab" onClick={() => setSheetExpanded(value => !value)} aria-expanded={sheetExpanded}>
          <span />
          <span className="sheet-summary">{environment.temperature === undefined ? "—" : `${environment.temperature}°`} · AQI {aqi ?? "—"} · {environment.condition ?? "Conditions unavailable"}</span>
          {sheetExpanded ? <ChevronDown /> : <ChevronUp />}
        </button>
        {sheetExpanded && <div className="sheet-content">
          <div className="metric-grid">
            <div><small>Humidity</small><strong>{environment.humidity === undefined ? "—" : `${environment.humidity}%`}</strong></div>
            <div><small>Wind</small><strong>{environment.windSpeed === undefined ? "—" : `${environment.windSpeed} km/h`}</strong></div>
            <div><small>Visibility</small><strong>{environment.visibility === undefined ? "—" : `${environment.visibility.toFixed(1)} km`}</strong></div>
            <div><small>PM2.5</small><strong>{environment.pm25 === undefined ? "—" : `${environment.pm25} µg/m³`}</strong></div>
            <div><small>PM10</small><strong>{environment.pm10 === undefined ? "—" : `${environment.pm10} µg/m³`}</strong></div>
          </div>
          <h3>Upcoming forecast</h3>
          {environment.forecast?.length ? <div className="forecast-strip">
            {environment.forecast.slice(0, 6).map(item => <div key={item.timestamp}>
              <small>{new Date(item.timestamp).toLocaleTimeString([], { hour: "numeric" })}</small>
              <strong>{item.temperature === undefined ? "—" : `${item.temperature}°`}</strong>
            </div>)}
          </div> : <p>Forecast unavailable.</p>}
          <p className="source">Source: {environment.source || "Not provided"}</p>
        </div>}
      </section>

      {selected && (() => {
        const processing = (reportDetail?.processing as Record<string, unknown>) || {};
        const privacy = (processing.privacy as Record<string, unknown>) || {};
        const relevance = (privacy.environmental_relevance as Record<string, unknown>) || {};
        const duplicate = (processing.duplicate as Record<string, unknown>) || {};
        const integrity = (processing.integrity as Record<string, unknown>) || {};
        const category = reportDetail?.category ?? selected.category;
        const pending = !reportDetail?.analysis;
        const city = locationLabel(selected.latitude, selected.longitude, area.label);
        const overlapping = incidents.filter(item => item.latitude.toFixed(3) === selected.latitude.toFixed(3) && item.longitude.toFixed(3) === selected.longitude.toFixed(3));
        return <aside className="incident-panel report-detail-sheet">
          <div className="report-sheet-grab" />
          <div className="report-detail-header">
            <h2>{humanLabel(category) === "Unclear" ? t.observation : `${humanLabel(category)} ${t.observation.toLowerCase()}`}</h2>
            <button type="button" onClick={closeReportPanel} aria-label="Close incident details"><X /></button>
          </div>
          {overlapping.length > 1 && <div className="grouped-observations">
            <label htmlFor="overlapping-observation">{language === "hi" ? "इस स्थान की रिपोर्टें" : "Reports at this location"} ({overlapping.length})</label>
            <select id="overlapping-observation" value={selected.id} onChange={event => setSelectedId(event.target.value)}>
              {overlapping.map(item => <option key={item.id} value={item.id}>{humanLabel(item.category)} · {formatObservationDate(item.createdAt, language)}</option>)}
            </select>
          </div>}
          {pending ? <div className="status-badge pending">{t.pendingShort}</div> : <div className="status-badge">{t.ai}</div>}
          {pending && <p className="pending-explanation">{t.observationSaved}</p>}
          {pending && <button className="retry-analysis" type="button" onClick={() => void retrySelectedAnalysis()}>{t.retryAnalysis}</button>}
          {sanitizedImageUrl ? <img className="incident-sanitized-image" src={sanitizedImageUrl} alt="Approved sanitized observation" /> : <div className="image-unavailable">Sanitized photograph unavailable</div>}
          <div className="report-location-block"><strong>{city}</strong><time dateTime={selected.createdAt}>{formatObservationDate(selected.createdAt, language)}</time><details><summary>{t.reportDetails}</summary><span>{selected.latitude.toFixed(2)}, {selected.longitude.toFixed(2)} (approx.)</span></details></div>
          <section className="report-metrics">
            <div><small>Temperature</small><strong>{detailEnvironment.temperature === undefined ? "Unavailable" : `${detailEnvironment.temperature} °C`}</strong></div>
            <div><small>US AQI</small><strong>{detailEnvironment.aqi ?? "Unavailable"}</strong></div>
            <div><small>Humidity</small><strong>{detailEnvironment.humidity === undefined ? "Unavailable" : `${detailEnvironment.humidity} %`}</strong></div>
            <div><small>Wind</small><strong>{detailEnvironment.windSpeed === undefined ? "Unavailable" : `${detailEnvironment.windSpeed} km/h`}</strong></div>
            <div><small>Visibility</small><strong>{detailEnvironment.visibility === undefined ? "Unavailable" : `${detailEnvironment.visibility.toFixed(1)} km`}</strong></div>
          </section>
          <div className="evidence-checks">
            <div><span>{t.relevance}</span><strong>{relevance.status ? relevanceLabel(relevance.status) : "Check unavailable"}</strong></div>
            <div><span>{t.privacyProtection}</span><strong>{privacy.status ? `${humanLabel(privacy.status)}${privacy.face_count !== undefined ? ` · ${privacy.face_count} face regions · ${privacy.text_region_count ?? "?"} text regions` : ""}` : "Check unavailable"}</strong></div>
            <div><span>{t.duplicateCheck}</span><strong>{duplicateLabel(Object.keys(duplicate).length ? duplicate : undefined)}</strong></div>
            <div><span>{t.integrity}</span><strong>{integrity.status ? humanLabel(integrity.status) : "Authenticity unverified"}</strong></div>
            <div><span>{t.aiClassification}</span><strong>{reportDetail?.analysis ? humanLabel((reportDetail.analysis as Record<string,unknown>).category) : t.pendingShort}</strong></div>
          </div>
          {selected.reportId && selected.source === "api" && selected.category !== "irrelevant" && selected.category !== "unclear" && <ShareCommunityAlert key={selected.reportId} reportId={selected.reportId} />}
          <div className="incident-actions">
            <button type="button" onClick={() => router.push(`/reports?report=${selected.reportId || ""}`)}>{t.viewFull}</button>
            <button type="button" disabled={pdfBusy} onClick={() => void downloadSelectedPdf()}>{pdfBusy ? (language === "hi" ? "PDF तैयार हो रही है…" : "Preparing PDF…") : t.evidencePdf}</button>
          </div>
          {pdfError && <p className="report-error" role="alert">{pdfError}</p>}
        </aside>;
      })()}

      {drawerOpen && <><button className="drawer-backdrop" type="button" onClick={() => setDrawerOpen(false)} aria-label="Close navigation" />
        <aside className="nav-drawer">
          <div className="drawer-brand"><span className="brand-mark"><Wind /></span><strong>AeroNishaan</strong><button type="button" onClick={() => setDrawerOpen(false)} aria-label="Close"><X /></button></div>
          <nav>{navItems.map(item => <Link key={item.href} href={item.href} onClick={() => setDrawerOpen(false)} className={item.href === "/" ? "active" : ""}><item.icon />{item.label}</Link>)}</nav>
          <div className="drawer-account">
            {cloudAuth && (signedIn ? <><button type="button" onClick={() => { signOut(); setSignedIn(false); }}>Sign out</button></> : <button type="button" onClick={() => signIn()}>Sign in</button>)}
            <InstallApp />
            <p><HelpCircle /> Local information is approximate. No precise private locations are published.</p>
          </div>
        </aside>
      </>}

      {submitOpen && <><button className="sheet-backdrop" type="button" onClick={closeObservation} aria-label="Close report sheet" />
        <section className="submit-sheet" role="dialog" aria-modal="true" aria-label="Submit environmental report">
          <div className="submit-grab" />
          <div className="submit-heading"><div><small>PRIVATE REPORT</small><h2>{t.addObservation}</h2></div><button type="button" onClick={closeObservation} aria-label="Close"><X /></button></div>
          {submissionResult ? <div className="submission-result">
            <small>PRIVATE OBSERVATION</small>
            <h2>{t.submitted}</h2>
            <p>Report ID: {String((submissionResult.report as {id?:string})?.id || submissionResult.id || "Unavailable")}</p>
            <p>AI analysis: {t.pending}</p>
            <button className="primary-action" type="button" onClick={() => { setRefresh(n=>n+1); closeObservation(); }}>View on map</button>
            <button className="cancel-action" type="button" onClick={() => router.push("/evidence")}>View evidence report</button>
          </div> : <>
            {cameraOpen ? <div className="live-camera">
              <video ref={liveVideoRef} autoPlay playsInline muted />
              {cameraError && <p className="submit-notice" role="status">{cameraError}</p>}
              <div><button type="button" onClick={closeCamera}>Cancel</button><button type="button" className="capture-button" onClick={capturePhoto} aria-label="Capture photo" /><button type="button" onClick={() => void switchCamera()}>Switch</button></div>
            </div> : !photoUrl ? <div className="photo-options">
              <button type="button" onClick={() => void startCamera()}><Camera /><span><strong>{t.takePhoto}</strong><small>Use device camera</small></span></button>
              <button type="button" onClick={() => galleryRef.current?.click()}><FileText /><span><strong>{t.gallery}</strong><small>Photo library</small></span></button>
            </div> : <div className="photo-preview"><img src={photoUrl} alt="Selected observation preview" /><button type="button" onClick={() => { setPhoto(null); setPhotoUrl(""); }}>Remove</button></div>}
            <input ref={cameraRef} className="visually-hidden" type="file" accept="image/*" capture="environment" onChange={onFileChange} />
            <input ref={galleryRef} className="visually-hidden" type="file" accept="image/*" onChange={onFileChange} />
            <div className="observation-location"><MapPin /><div><small>Approximate observation location</small><strong>{area.label}</strong></div></div>
            <div className="coordinate-fields"><label>Latitude<input type="number" min="-90" max="90" value={observationLat} onChange={event=>{setObservationLat(event.target.value);setObservationConfirmed(false);}} /></label><label>Longitude<input type="number" min="-180" max="180" value={observationLon} onChange={event=>{setObservationLon(event.target.value);setObservationConfirmed(false);}} /></label></div>
            <label className="location-confirm"><input type="checkbox" checked={observationConfirmed} onChange={event=>setObservationConfirmed(event.target.checked)} /> {t.confirmLocation}</label>
            <p className="privacy-copy">Original images remain private. Processing proceeds automatically.</p>
            {notice && <p className="submit-notice" role="status">{notice}</p>}
            {uploading && <p className="submit-notice" role="status">{processingStage || t.processing}</p>}
            {submissionError && <button type="button" className="primary-action" onClick={() => {
              submissionInProgress.current = false;
              setSubmissionError("");
              setObservationConfirmed(false);
              window.setTimeout(()=>setObservationConfirmed(true),0);
            }}>Retry</button>}
            <button className="cancel-action" type="button" onClick={closeObservation}>Cancel</button>
          </>}
        </section>
      </>}
    </main>
  );
}
