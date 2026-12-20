"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import AppShell from "@/components/app-shell";
import { fetchReports, fetchReport, fetchSanitizedReportImage, deleteReport, isSignedIn, requestReportPdf, savePdf, signIn } from "@/lib/api";
import { duplicateLabel, formatObservationDate, humanLabel, locationLabel } from "@/lib/report-format";
import { savedLanguage } from "@/lib/i18n";
import { MoreHorizontal, Trash2, X } from "lucide-react";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type ReportRow = Record<string, any>;
const categories=["fog","mist","smoke","smog","haze","dust","open_waste_burning","industrial_emissions","vehicle_smoke","unclear","irrelevant"];
const categoryTitle = (row:ReportRow) => `${humanLabel(row.analysis?.category || row.category || "unclear")} Environmental Observation`;
const reportLocation = (row:ReportRow) => row.public_location ? locationLabel(row.public_location.latitude,row.public_location.longitude) : "Location unavailable";

export default function ReportsPage(){
  return <Suspense fallback={<AppShell title="My reports"><p className="reports-feedback">Loading reports…</p></AppShell>}><ReportsContent /></Suspense>;
}

function ReportsContent(){
  const router=useRouter();
  const reportId=useSearchParams().get("report") || "";
  const [rows,setRows]=useState<ReportRow[]>([]);
  const [filter,setFilter]=useState("all");
  const [signedIn,setSignedIn]=useState<boolean|null>(null);
  const [language,setLanguage]=useState<"en"|"hi">("en");
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState("");
  const [refresh,setRefresh]=useState(0);
  const [thumbnails,setThumbnails]=useState<Record<string,string>>({});
  const [menuId,setMenuId]=useState("");
  const [confirmId,setConfirmId]=useState("");
  const [deleting,setDeleting]=useState(false);
  const [notice,setNotice]=useState("");
  const [pdfId,setPdfId]=useState("");
  const pdfInProgress=useRef(false);
  const [detail,setDetail]=useState<{id:string;data?:ReportRow;error?:string}|null>(null);
  const text=(english:string,hindi:string)=>language==="hi"?hindi:english;

  useEffect(()=>{
    const timer=window.setTimeout(()=>{setLanguage(savedLanguage());setSignedIn(isSignedIn());},0);
    const updateLanguage=()=>setLanguage(savedLanguage());
    window.addEventListener("aero-language-change",updateLanguage);
    return()=>{window.clearTimeout(timer);window.removeEventListener("aero-language-change",updateLanguage);};
  },[]);
  useEffect(()=>{
    if(!signedIn)return;
    let active=true;
    const allocated:string[]=[];
    void fetchReports().then(data=>{
      if(!active)return;
      setRows(data);setLoading(false);setError("");
      return Promise.all(data.map(async row=>{
        try{
          const url=await fetchSanitizedReportImage(row.id);
          if(!active){URL.revokeObjectURL(url);return [row.id,""] as const;}
          allocated.push(url);return [row.id,url] as const;
        }catch{return [row.id,""] as const;}
      })).then(entries=>{if(active)setThumbnails(Object.fromEntries(entries.filter(([,url])=>url)));});
    }).catch(err=>{if(active){setLoading(false);setError(err instanceof Error?err.message:"Unable to load reports.");}});
    return()=>{active=false;allocated.forEach(url=>URL.revokeObjectURL(url));};
  },[signedIn,refresh]);

  useEffect(()=>{
    if(!reportId||!signedIn)return;
    let active=true;
    void fetchReport(reportId).then(data=>{if(active)setDetail({id:reportId,data});}).catch(err=>{
      if(active)setDetail({id:reportId,error:err instanceof Error?err.message:"Unable to load report."});
    });
    return()=>{active=false;};
  },[reportId,signedIn,refresh]);
  useEffect(()=>{
    if(!reportId)return;
    const close=(event:KeyboardEvent)=>{if(event.key==="Escape")router.replace("/reports");};
    window.addEventListener("keydown",close);
    return()=>window.removeEventListener("keydown",close);
  },[reportId,router]);

  const filtered=rows.filter(row=>filter==="all"||row.category===filter)
    .sort((a,b)=>new Date(b.observed_at||b.created_at||b.updated_at||0).getTime()-new Date(a.observed_at||a.created_at||a.updated_at||0).getTime());
  const currentDetail=detail?.id===reportId?detail:null;
  const currentRow=currentDetail?.data;
  const classification=(row:ReportRow)=>row.analysis?.category ? humanLabel(row.analysis.category) :
    row.category && row.category!=="unclear" ? text("Category saved · analysis details unavailable","श्रेणी सुरक्षित · विश्लेषण विवरण उपलब्ध नहीं") :
    text("Analysis pending","विश्लेषण प्रतीक्षित");

  async function downloadReport(id:string){
    if(pdfInProgress.current)return;
    pdfInProgress.current=true;setPdfId(id);setNotice("");
    try{savePdf(await requestReportPdf(id),id);}
    catch(err){setNotice(err instanceof Error?err.message:text("Unable to download PDF.","PDF डाउनलोड नहीं हो सकी।"));}
    finally{pdfInProgress.current=false;setPdfId("");}
  }

  async function confirmDelete(){
    if(!confirmId||deleting)return;
    setDeleting(true);
    try{
      await deleteReport(confirmId);
      setRows(current=>current.filter(row=>row.id!==confirmId));
      setThumbnails(current=>{const next={...current};if(next[confirmId])URL.revokeObjectURL(next[confirmId]);delete next[confirmId];return next;});
      if(reportId===confirmId)router.replace("/reports");
      setNotice(text("Report deleted successfully.","रिपोर्ट सफलतापूर्वक हटाई गई।"));
      setConfirmId("");
    }catch(err){setNotice(err instanceof Error?err.message:text("Unable to delete report.","रिपोर्ट हटाने में विफल।"));}
    finally{setDeleting(false);}
  }

  return <AppShell title="My reports">
    {signedIn===null ? <p className="reports-feedback">{text("Loading reports…","रिपोर्ट लोड हो रही हैं…")}</p> : !signedIn ? <section className="guest-panel"><h2>{text("Sign in to view your reports","अपनी रिपोर्ट देखने के लिए साइन इन करें")}</h2><button type="button" onClick={()=>signIn()}>{text("Sign in","साइन इन")}</button></section> :
    <><div className="page-toolbar"><label>{text("Category","श्रेणी")}<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">{text("All categories","सभी श्रेणियाँ")}</option>{categories.map(c=><option key={c} value={c}>{humanLabel(c)}</option>)}</select></label></div>
      {error ? <section className="info-panel"><p role="alert">{error}</p><button onClick={()=>{setLoading(true);setError("");setRefresh(n=>n+1);}}>{text("Retry","पुनः प्रयास करें")}</button></section> : loading ? <p className="reports-feedback">{text("Loading reports…","रिपोर्ट लोड हो रही हैं…")}</p> :
      filtered.length?<section className="report-list professional">{filtered.map(row=>{
        const title=categoryTitle(row);
        return <article key={row.id}>
          <button type="button" className="report-card-menu" aria-label={text("Report actions","रिपोर्ट विकल्प")} onClick={()=>setMenuId(menuId===row.id?"":row.id)}><MoreHorizontal /></button>
          {menuId===row.id&&<div className="report-card-menu-popover"><button type="button" onClick={()=>{setMenuId("");setConfirmId(row.id);}}><Trash2 />{text("Delete Report","रिपोर्ट हटाएं")}</button></div>}
          {thumbnails[row.id] ? <img className="report-card-thumbnail" src={thumbnails[row.id]} alt={title} /> : <div className="report-card-thumbnail unavailable">{text("Photo unavailable","फोटो उपलब्ध नहीं")}</div>}
          <div className="professional-report-main"><small>{humanLabel(row.status)}</small><h2>{title}</h2><p>{reportLocation(row)}</p><time>{formatObservationDate(row.observed_at||row.created_at||row.updated_at,language)}</time></div>
          <dl><dt>{text("Status","स्थिति")}</dt><dd>{humanLabel(row.status)}</dd><dt>{text("Privacy","गोपनीयता")}</dt><dd>{humanLabel(row.privacy_status)}</dd><dt>{text("Classification","वर्गीकरण")}</dt><dd>{classification(row)}</dd></dl>
          <details className="technical-report-id"><summary>{text("Technical details","तकनीकी विवरण")}</summary><code>{row.id}</code></details>
          <div className="report-card-actions"><button type="button" onClick={()=>router.push(`/reports?report=${encodeURIComponent(row.id)}`)}>{text("View Report","रिपोर्ट देखें")}</button><button type="button" disabled={!!pdfId} onClick={()=>void downloadReport(row.id)}>{pdfId===row.id?text("Preparing PDF…","PDF तैयार हो रही है…"):text("Download PDF","PDF डाउनलोड करें")}</button></div>
        </article>;
      })}</section>:<section className="info-panel"><p>{text("No matching reports.","कोई रिपोर्ट नहीं मिली।")}</p></section>}
    </>}
    {signedIn&&reportId&&<div className="report-view-backdrop" onClick={()=>router.replace("/reports")}>
      <section className="report-view-dialog" role="dialog" aria-modal="true" aria-labelledby="report-view-title" onClick={event=>event.stopPropagation()}>
        <header><h2 id="report-view-title">{currentRow?categoryTitle(currentRow):text("Report details","रिपोर्ट विवरण")}</h2><button autoFocus className="report-view-close" aria-label={text("Close report","रिपोर्ट बंद करें")} onClick={()=>router.replace("/reports")}><X /></button></header>
        {currentDetail?.error?<p role="alert">{currentDetail.error}</p>:!currentRow?<p role="status">{text("Loading report…","रिपोर्ट लोड हो रही है…")}</p>:<>
          {thumbnails[reportId]?<img className="report-view-photo" src={thumbnails[reportId]} alt={text("Sanitized observation","गोपनीयता-सुरक्षित अवलोकन")}/>:<p>{text("Photo unavailable or loading","फोटो उपलब्ध नहीं या लोड हो रही है")}</p>}
          <p><strong>{reportLocation(currentRow)}</strong><br/>{formatObservationDate(currentRow.observed_at||currentRow.created_at,language)}</p>
          <div className="report-view-meta">
            <div><span>{text("Classification","वर्गीकरण")}</span><strong>{classification(currentRow)}</strong></div>
            <div><span>{text("Privacy","गोपनीयता")}</span><strong>{humanLabel(currentRow.privacy_status)}</strong></div>
            <div><span>{text("Duplicate check","डुप्लिकेट जाँच")}</span><strong>{duplicateLabel(currentRow.processing?.duplicate)}</strong></div>
            <div><span>{text("AI provider","AI प्रदाता")}</span><strong>{currentRow.analysis?.provider ? humanLabel(currentRow.analysis.provider) : text("Unavailable","उपलब्ध नहीं")}</strong></div>
          </div>
          {currentRow.analysis?.summary && <section><h3>{text("AI assessment","AI आकलन")}</h3><p>{currentRow.analysis.summary}</p></section>}
          {Array.isArray(currentRow.analysis?.limitations)&&currentRow.analysis.limitations.length>0&&<section><h3>{text("Limitations","सीमाएँ")}</h3><ul>{currentRow.analysis.limitations.map((item:string,index:number)=><li key={index}>{item}</li>)}</ul></section>}
          <button className="report-view-download" disabled={!!pdfId} onClick={()=>void downloadReport(reportId)}>{pdfId===reportId?text("Preparing PDF…","PDF तैयार हो रही है…"):text("Download evidence PDF","साक्ष्य PDF डाउनलोड करें")}</button>
        </>}
      </section>
    </div>}
    {notice&&<div className="report-delete-notice" role="status">{notice}<button type="button" onClick={()=>setNotice("")} aria-label="Dismiss">×</button></div>}
    {confirmId&&<div className="delete-confirm-backdrop" role="presentation"><section className="delete-confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-title"><h2 id="delete-title">{text("Delete Report?","रिपोर्ट हटाएं?")}</h2><p>{text("This report and its associated evidence will be removed from this account.","यह रिपोर्ट और संबंधित साक्ष्य इस खाते से हटा दिए जाएंगे।")}</p><div><button type="button" onClick={()=>setConfirmId("")} disabled={deleting}>{text("Cancel","रद्द करें")}</button><button type="button" className="danger" onClick={()=>void confirmDelete()} disabled={deleting}>{deleting?text("Deleting…","हटाया जा रहा है…"):text("Delete","हटाएं")}</button></div></section></div>}
  </AppShell>;
}
