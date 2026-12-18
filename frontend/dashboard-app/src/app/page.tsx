"use client";

import dynamic from "next/dynamic";
import Image from "next/image";
import { jsPDF } from "jspdf";
import {
  Activity, AlertCircle, ArrowDownRight, ArrowRight, ArrowUpRight, Bell,
  Check, ChevronDown, CircleHelp, Clock3, CloudSun, Download, FileText,
  LayoutDashboard, LocateFixed, Map, MapPin, Menu, Plus, Search, ShieldCheck,
  Sparkles, Thermometer, UploadCloud, Wind, X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { fetchDashboardData, requestIncidentPdf } from "@/lib/api";
import { DEMO_ENVIRONMENT, DEMO_INCIDENTS } from "@/lib/demo-data";
import type { ApiConnection, EnvironmentReading, Incident, ReportCategory } from "@/lib/types";

const IncidentMap = dynamic(() => import("@/components/incident-map"), {
  ssr: false,
  loading: () => <div className="map-loading"><span className="spinner" /> Loading map…</div>,
});

const categoryOptions: Array<{ label: string; value: ReportCategory | "all" }> = [
  { label: "All reports", value: "all" },
  { label: "Fog", value: "fog" },
  { label: "Smog", value: "smog" },
  { label: "Smoke", value: "smoke" },
  { label: "Dust", value: "dust" },
];

function formatTime(value: string) {
  if (!value) return "Time unavailable";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en", { hour: "numeric", minute: "2-digit", timeZone: "UTC", timeZoneName: "short" }).format(date);
}

function formatAgo(value: string) {
  if (!value) return "Recently";
  return formatTime(value);
}

function categoryLabel(category: ReportCategory) {
  return category.charAt(0).toUpperCase() + category.slice(1);
}

function downloadBlob(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fileName;
  anchor.click();
  URL.revokeObjectURL(url);
}

function buildDemoPdf(incident: Incident) {
  const pdf = new jsPDF();
  pdf.setFillColor(241, 247, 241);
  pdf.rect(0, 0, 210, 48, "F");
  pdf.setTextColor(33, 75, 58);
  pdf.setFont("helvetica", "bold");
  pdf.setFontSize(20);
  pdf.text("AeroNishaan", 18, 24);
  pdf.setFontSize(10);
  pdf.setFont("helvetica", "normal");
  pdf.text("COMMUNITY AIR OBSERVATION · SIMULATED PREVIEW", 18, 35);
  pdf.setTextColor(39, 49, 43);
  pdf.setFontSize(16);
  pdf.setFont("helvetica", "bold");
  pdf.text(incident.title, 18, 67);
  pdf.setFont("helvetica", "normal");
  pdf.setFontSize(11);
  pdf.text(`Category: ${categoryLabel(incident.category)}`, 18, 82);
  pdf.text(`Status: ${incident.status}`, 18, 91);
  pdf.text(`Location: ${incident.location}`, 18, 100);
  pdf.text(`Reported: ${incident.createdAt ? formatTime(incident.createdAt) : "Simulated preview"}`, 18, 109);
  pdf.text("AI-assisted triage (not scientific verification)", 18, 128);
  pdf.setTextColor(83, 91, 85);
  pdf.text(pdf.splitTextToSize(incident.summary, 172), 18, 139);
  pdf.setDrawColor(218, 227, 219);
  pdf.line(18, 178, 192, 178);
  pdf.setFontSize(9);
  pdf.text("This document contains simulated demonstration data. It is not official evidence.", 18, 190);
  pdf.text("Public locations are approximate. No private original image is included.", 18, 197);
  return pdf;
}

export default function Home() {
  const [incidents, setIncidents] = useState<Incident[]>(DEMO_INCIDENTS);
  const [environment, setEnvironment] = useState<EnvironmentReading>(DEMO_ENVIRONMENT);
  const [connection, setConnection] = useState<ApiConnection>("checking");
  const [selectedId, setSelectedId] = useState(DEMO_INCIDENTS[0].id);
  const [filter, setFilter] = useState<ReportCategory | "all">("all");
  const [photo, setPhoto] = useState<File | null>(null);
  const [photoUrl, setPhotoUrl] = useState("");
  const [uploadNotice, setUploadNotice] = useState("");
  const [pdfBusy, setPdfBusy] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let mounted = true;
    void fetchDashboardData().then((result) => {
      if (!mounted) return;
      setConnection(result.connected ? "connected" : "demo");
      setIncidents(result.connected ? result.incidents : DEMO_INCIDENTS);
      if (result.environment) setEnvironment(result.environment);
      else if (result.connected) setEnvironment({});
      if (result.connected && result.incidents[0]) setSelectedId(result.incidents[0].id);
    });
    return () => { mounted = false; };
  }, []);

  useEffect(() => () => {
    if (photoUrl) URL.revokeObjectURL(photoUrl);
  }, [photoUrl]);

  const filteredIncidents = useMemo(
    () => filter === "all" ? incidents : incidents.filter((incident) => incident.category === filter),
    [filter, incidents],
  );
  const selectedIncident = incidents.find((incident) => incident.id === selectedId) ?? incidents[0];
  const selectIncident = useCallback((id: string) => setSelectedId(id), []);

  function choosePhoto(file?: File) {
    setUploadNotice("");
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setUploadNotice("Choose an image file to continue.");
      return;
    }
    if (file.size > 12 * 1024 * 1024) {
      setUploadNotice("That image is larger than 12 MB. Choose a smaller file.");
      return;
    }
    setPhoto(file);
    setPhotoUrl(URL.createObjectURL(file));
  }

  function clearPhoto() {
    setPhoto(null);
    setPhotoUrl("");
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    choosePhoto(event.target.files?.[0]);
    event.target.value = "";
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    choosePhoto(event.dataTransfer.files[0]);
  }

  async function handlePdfDownload() {
    if (!selectedIncident) return;
    setPdfBusy(true);
    try {
      if (connection === "connected" && selectedIncident.source === "api") {
        const blob = await requestIncidentPdf(selectedIncident.id);
        if (!blob.type.includes("pdf")) throw new Error("The API response was not a PDF.");
        downloadBlob(blob, `aeronishaan-${selectedIncident.id}.pdf`);
      } else {
        buildDemoPdf(selectedIncident).save(`aeronishaan-${selectedIncident.id}-simulated.pdf`);
      }
    } catch (error) {
      setUploadNotice(error instanceof Error ? error.message : "Unable to create the evidence PDF.");
    } finally {
      setPdfBusy(false);
    }
  }

  function handlePrepareUpload() {
    if (!photo) return;
    setUploadNotice("Image preview is ready. It stays on this device; upload is paused until the /uploads request schema and Cognito session are connected.");
  }

  const aqi = environment.aqi;
  const aqiTone = aqi === undefined ? "neutral" : aqi <= 50 ? "good" : aqi <= 100 ? "moderate" : "poor";
  const updatedAt = environment.timestamp ? formatTime(environment.timestamp) : "Not provided";
  const isDemo = connection === "demo";

  return (
    <div className="app-shell">
      <aside className={`sidebar${mobileNavOpen ? " sidebar-open" : ""}`}>
        <a className="brand" href="#overview" aria-label="AeroNishaan home">
          <span className="brand-mark"><Wind size={19} strokeWidth={2.2} /></span>
          <span className="brand-name">aero<span>nishaan</span></span>
        </a>
        <div className="workspace-switcher">
          <span className="workspace-avatar">D</span>
          <span className="workspace-copy"><strong>Delhi NCR</strong><small>Community workspace</small></span>
          <ChevronDown size={15} />
        </div>
        <p className="nav-caption">WORKSPACE</p>
        <nav className="side-nav" aria-label="Main navigation">
          <a className="nav-link active" href="#overview" onClick={() => setMobileNavOpen(false)}><LayoutDashboard size={17} /> Overview</a>
          <a className="nav-link" href="#map-section" onClick={() => setMobileNavOpen(false)}><Map size={17} /> Live map <span className="nav-count">{incidents.length}</span></a>
          <a className="nav-link" href="#reports" onClick={() => setMobileNavOpen(false)}><FileText size={17} /> Reports</a>
          <a className="nav-link" href="#upload" onClick={() => setMobileNavOpen(false)}><UploadCloud size={17} /> Submit a report</a>
        </nav>
        <div className="sidebar-bottom">
          <div className="privacy-note"><ShieldCheck size={17} /><span><strong>Privacy first</strong><small>Locations are approximate.<br />Original photos stay private.</small></span></div>
          <button className="nav-link help-link" type="button"><CircleHelp size={17} /> Help &amp; guidance</button>
          <div className="profile-row"><span className="profile-avatar">H</span><span className="profile-copy"><strong>Hemanth</strong><small>Community member</small></span><ChevronDown size={15} /></div>
        </div>
      </aside>

      <main className="dashboard-main" id="overview">
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><span className="crumb-slash">/</span><strong>Overview</strong></div>
          <div className="topbar-actions">
            <button type="button" className="icon-button mobile-menu" onClick={() => setMobileNavOpen((open) => !open)} aria-label="Toggle navigation"><Menu size={19} /></button>
            <span className={`connection-pill ${connection}`}><span className="status-dot" />{connection === "checking" ? "Connecting" : connection === "connected" ? "API connected" : "Demo preview"}</span>
            <button type="button" className="icon-button search-trigger" aria-label="Search"><Search size={18} /></button>
            <button type="button" className="icon-button notification-button" aria-label="Notifications"><Bell size={18} /><i /></button>
            <span className="topbar-date">Thursday, 18 December</span>
          </div>
        </header>

        <div className="page-content">
          {isDemo && <div className="demo-banner"><AlertCircle size={16} /><span><strong>Preview mode.</strong> The API is not connected, so the weather and reports below are simulated examples.</span><button type="button" onClick={() => window.location.reload()} aria-label="Retry API connection"><span>Try again</span><ArrowRight size={14} /></button></div>}

          <section className="welcome-row">
            <div><p className="eyebrow">THURSDAY · DELHI NCR</p><h1>A clearer view of your air.</h1><p className="welcome-subtitle">Local conditions and community observations, all in one place.</p></div>
            <button type="button" className="button button-primary" onClick={() => document.getElementById("upload")?.scrollIntoView({ behavior: "smooth" })}><Plus size={17} /> New observation</button>
          </section>

          <section className="overview-grid" aria-label="Environment overview">
            <article className="weather-card">
              <div className="weather-topline"><span className="card-kicker"><CloudSun size={16} /> WEATHER</span><span className="weather-location"><MapPin size={13} /> Delhi, India <ChevronDown size={13} /></span></div>
              <div className="weather-body"><div className="temperature-block"><span className="temperature-value">{environment.temperature ?? "—"}<sup>{environment.temperature === undefined ? "" : "°"}</sup></span><span className="condition-text">{environment.condition ?? "Conditions unavailable"}</span></div><div className="weather-icon"><CloudSun size={47} strokeWidth={1.5} /></div></div>
              <div className="weather-metrics"><div><Thermometer size={14} /><span>Humidity</span><strong>{environment.humidity === undefined ? "—" : `${environment.humidity}%`}</strong></div><div><Wind size={14} /><span>Wind</span><strong>{environment.windSpeed === undefined ? "—" : `${environment.windSpeed} km/h`}</strong></div><div><Clock3 size={14} /><span>Updated</span><strong>{updatedAt}</strong></div></div>
              <p className="source-note">Source: {environment.source ?? "Not provided"}{isDemo ? " · Simulated" : ""}</p>
            </article>
            <article className={`aqi-card aqi-${aqiTone}`}>
              <div className="aqi-heading"><span className="card-kicker"><Activity size={16} /> AIR QUALITY INDEX</span><button type="button" className="subtle-icon" aria-label="About air quality"><CircleHelp size={16} /></button></div>
              <div className="aqi-content"><div><div className="aqi-value">{aqi ?? "—"}<span>{aqi === undefined ? "" : " AQI"}</span></div><span className="aqi-label">{aqi === undefined ? "Reading unavailable" : aqi <= 50 ? "Good" : aqi <= 100 ? "Moderate" : "Needs attention"}</span></div><div className="aqi-ring"><span>{aqi === undefined ? "—" : aqi <= 50 ? "☺" : aqi <= 100 ? "◒" : "!"}</span></div></div>
              <div className="aqi-scale"><span /><span /><span /><span /><span /></div>
              <div className="aqi-scale-labels"><span>Good</span><span>Moderate</span><span>Poor</span></div>
              <div className="aqi-footer"><span><span className="metric-dot" /> PM2.5</span><strong>{environment.pm25 === undefined ? "—" : `${environment.pm25} µg/m³`}</strong><span className="trend-down"><ArrowDownRight size={14} /> 8% <small>vs. yesterday</small></span></div>
              <p className="source-note">Source: {environment.source ?? "Not provided"}{isDemo ? " · Simulated" : ""}</p>
            </article>
            <article className="community-card"><div className="community-header"><span className="card-kicker"><MapPin size={16} /> COMMUNITY PULSE</span><span className="pulse-live"><i /> TODAY</span></div><div className="pulse-count">{incidents.length}<span> reports</span></div><p>observations shared nearby</p><div className="pulse-divider" /><div className="pulse-bottom"><div className="avatar-stack"><span>R</span><span>A</span><span>M</span><span>+</span></div><span>People looking out<br />for cleaner air</span><ArrowUpRight size={16} /></div></article>
          </section>

          <section className="main-grid">
            <article className="map-card" id="map-section">
              <div className="section-card-header"><div><div className="title-with-icon"><span className="title-icon"><Map size={17} /></span><h2>Community incident map</h2></div><p>Explore air quality observations around your area.</p></div><button type="button" className="button button-secondary map-locate" onClick={() => selectIncident(incidents[0]?.id ?? "")}><LocateFixed size={15} /> My area</button></div>
              <div className="map-filters" role="group" aria-label="Filter reports by category">{categoryOptions.map((option) => <button key={option.value} className={filter === option.value ? "filter-chip selected" : "filter-chip"} type="button" onClick={() => setFilter(option.value)}>{option.label}{option.value === "all" && <span>{incidents.length}</span>}</button>)}</div>
              <div className="map-frame"><IncidentMap incidents={filteredIncidents} selectedIncidentId={selectedId} onSelectIncident={selectIncident} />{filteredIncidents.length === 0 && <div className="map-empty">No {filter} observations in this view.</div>}<div className="map-overlay-label"><span className="map-legend-dot" /> Reports shown at approximate locations</div></div>
              <div className="map-card-footer"><span><span className="map-legend-dot" /> Air quality report</span><span className="map-provider">Map data © OpenStreetMap contributors</span><button type="button" className="text-button" onClick={() => document.getElementById("reports")?.scrollIntoView({ behavior: "smooth" })}>View reports <ArrowRight size={14} /></button></div>
            </article>

            <aside className="right-rail">
              <article className="analysis-card">
                <div className="rail-card-header"><div className="title-with-icon"><span className="sparkle-icon"><Sparkles size={16} /></span><h2>AI observation</h2></div><span className="ai-tag">ASSISTED</span></div>
                {selectedIncident ? <>
                  <div className="analysis-category"><span className={`category-dot ${selectedIncident.category}`} />{categoryLabel(selectedIncident.category)} <span className="analysis-status">· {selectedIncident.status}</span></div>
                  <h3>{selectedIncident.title}</h3>
                  <p className="analysis-description">{selectedIncident.summary}</p>
                  <div className="confidence-row"><span>Model confidence</span><strong>{selectedIncident.confidence === undefined ? "Not provided" : `${Math.round(selectedIncident.confidence * 100)}%`}</strong></div>
                  {selectedIncident.confidence !== undefined && (
                    <div className="confidence-track">
                      <span style={{ width: `${Math.min(100, Math.max(0, selectedIncident.confidence * 100))}%` }} />
                    </div>
                  )}
                  <p className="ai-disclaimer">AI-assisted triage is not scientific verification.</p>
                  <div className="analysis-location"><MapPin size={14} /><span>{selectedIncident.location}</span><span className="analysis-time">{formatAgo(selectedIncident.createdAt)}</span></div>
                  <button type="button" className="pdf-button" onClick={handlePdfDownload} disabled={pdfBusy}><FileText size={16} />{pdfBusy ? "Preparing PDF…" : selectedIncident.source === "api" ? "Download evidence PDF" : "Download sample PDF"}<Download size={15} className="pdf-download-icon" /></button>
                  {selectedIncident.source === "simulated" && <p className="pdf-note">Sample PDF is clearly marked simulated and is not official evidence.</p>}
                </> : <div className="empty-selection">Select a map pin to view the observation.</div>}
              </article>

              <article className="upload-card" id="upload">
                <div className="rail-card-header"><div className="title-with-icon"><span className="upload-icon"><UploadCloud size={16} /></span><h2>Share an observation</h2></div><span className="optional-tag">OPTIONAL</span></div>
                <p className="upload-intro">A photo can help the community understand what you’re seeing.</p>
                <input ref={fileInputRef} className="visually-hidden" type="file" accept="image/*" onChange={onFileChange} aria-label="Choose an environmental photo" />
                <div className={`drop-zone${photo ? " has-photo" : ""}`} onDragOver={(event) => event.preventDefault()} onDrop={onDrop}>
                  {photo && photoUrl ? <div className="photo-preview"><Image src={photoUrl} alt="Local preview of the selected environmental observation" width={680} height={125} unoptimized /><button type="button" className="remove-photo" onClick={clearPhoto} aria-label="Remove photo"><X size={14} /></button></div> : <><span className="drop-icon"><UploadCloud size={18} /></span><strong>Drop a photo here</strong><span>or <button type="button" className="inline-link" onClick={() => fileInputRef.current?.click()}>browse files</button></span><small>JPG, PNG or HEIC · Up to 12 MB</small></>}
                </div>
                {photo && <div className="selected-file"><span><Check size={14} />{photo.name}</span><button type="button" onClick={clearPhoto} aria-label="Remove selected image"><X size={14} /></button></div>}
                <p className="privacy-caption"><ShieldCheck size={14} /> Your image stays on this device in preview mode.</p>
                <button type="button" className="button button-primary upload-submit" onClick={handlePrepareUpload} disabled={!photo}><span>{photo ? "Prepare report" : "Choose a photo to continue"}</span><ArrowRight size={15} /></button>
                {uploadNotice && <p className="upload-notice" role="status">{uploadNotice}</p>}
              </article>
            </aside>
          </section>

          <section className="reports-section" id="reports">
            <div className="reports-heading"><div><p className="eyebrow">NEARBY OBSERVATIONS</p><h2>Recent reports <span>{incidents.length}</span></h2></div><button type="button" className="button button-secondary" onClick={() => setFilter("all")}>All reports <ArrowRight size={15} /></button></div>
            <div className="reports-table-wrap"><table className="reports-table"><thead><tr><th>Observation</th><th>Category</th><th>Approximate area</th><th>Status</th><th>Reported</th><th><span className="visually-hidden">Open report</span></th></tr></thead><tbody>
              {incidents.map((incident) => <tr key={incident.id} className={selectedId === incident.id ? "selected-row" : ""} onClick={() => selectIncident(incident.id)} tabIndex={0} onKeyDown={(event) => { if (event.key === "Enter") selectIncident(incident.id); }}>
                <td><span className={`report-glyph ${incident.category}`}><Wind size={15} /></span><span className="report-name"><strong>{incident.title}</strong><small>{incident.id.startsWith("demo-") ? "Community report" : `Report ${incident.id}`}{incident.source === "simulated" && <em>Simulated</em>}</small></span></td>
                <td><span className="table-category"><i className={`category-dot ${incident.category}`} />{categoryLabel(incident.category)}</span></td><td>{incident.location}</td><td><span className={`status-tag ${incident.status}`}>{incident.status}</span></td><td>{formatAgo(incident.createdAt)}</td><td><button className="row-arrow" type="button" aria-label={`View ${incident.title}`} onClick={(event) => { event.stopPropagation(); selectIncident(incident.id); document.getElementById("map-section")?.scrollIntoView({ behavior: "smooth" }); }}><ArrowRight size={15} /></button></td>
              </tr>)}
              {incidents.length === 0 && <tr><td colSpan={6} className="no-reports">No reports were returned by the API.</td></tr>}
            </tbody></table></div>
            <div className="table-footnote"><ShieldCheck size={14} /> Public locations are approximate. Data is shown with its source and timestamp when available.</div>
          </section>

          <footer className="page-footer"><span>© 2026 AeroNishaan · Community-led environmental awareness</span><span><a href="#upload">Privacy</a><a href="#overview">Data sources</a><a href="#overview">About</a></span></footer>
        </div>
      </main>
      {mobileNavOpen && <button className="sidebar-scrim" type="button" onClick={() => setMobileNavOpen(false)} aria-label="Close navigation" />}
    </div>
  );
}
