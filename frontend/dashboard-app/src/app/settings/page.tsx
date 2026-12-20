"use client";

import { useEffect, useState } from "react";
import { Camera, Database, Info, MapPin, ShieldCheck, Sparkles, Upload, Download } from "lucide-react";
import AppShell from "@/components/app-shell";
import InstallApp from "@/components/install-app";
import { savedLanguage } from "@/lib/i18n";

type PermissionStatus = "unknown" | "granted" | "prompt" | "denied" | "unsupported";

export default function SettingsPage(){
  const [language,setLanguage]=useState<"en"|"hi">("en");
  const [locationPermission,setLocationPermission]=useState<PermissionStatus>("unknown");
  const [cameraPermission,setCameraPermission]=useState<PermissionStatus>("unknown");
  useEffect(()=>{
    const timer=window.setTimeout(()=>setLanguage(savedLanguage()),0);
    return()=>window.clearTimeout(timer);
  },[]);
  useEffect(()=>{
    let active=true;
    async function read(name:"geolocation"|"camera",setter:(value:PermissionStatus)=>void){
      if(!navigator.permissions) { setter("unsupported"); return; }
      try {
        const permission=await navigator.permissions.query({name} as PermissionDescriptor);
        if(active)setter(permission.state);
        permission.addEventListener("change",()=>{if(active)setter(permission.state);});
      } catch { if(active)setter("unsupported"); }
    }
    void read("geolocation",setLocationPermission);
    void read("camera",setCameraPermission);
    return()=>{active=false;};
  },[]);
  const hi=language==="hi";
  const permissionText=(value:PermissionStatus)=>{
    const labels:Record<PermissionStatus,[string,string]>={
      unknown:["Checking","जाँच जारी"],granted:[hi?"Allowed":"Allowed",hi?"अनुमति है":"अनुमति है"],
      prompt:[hi?"Permission needed":"Permission needed",hi?"अनुमति आवश्यक":"अनुमति आवश्यक"],
      denied:["Denied","अस्वीकृत"],unsupported:["Not available","उपलब्ध नहीं"],
    };
    return hi?labels[value][1]:labels[value][0];
  };
  return <AppShell title={hi?"सेटिंग्स / सहायता":"Settings / Help"}>
    <div className="settings-grid">
      <article className="settings-card"><MapPin /><div><h2>{hi?"स्थान अनुमति":"Location permission"}</h2><p>{permissionText(locationPermission)}</p><small>{hi?"ब्राउज़र सेटिंग में स्थान अनुमति प्रबंधित करें।":"Manage location access in browser/site settings."}</small></div></article>
      <article className="settings-card"><Camera /><div><h2>{hi?"कैमरा अनुमति":"Camera permission"}</h2><p>{permissionText(cameraPermission)}</p><small>{hi?"कैमरा केवल फोटो लेते समय उपयोग होता है।":"Camera access is requested only for taking a photo."}</small></div></article>
      <article className="settings-card"><ShieldCheck /><div><h2>{hi?"गोपनीयता":"Privacy"}</h2><p>{hi?"मूल फोटो निजी रहती है। सार्वजनिक उपयोग से पहले अनुमोदित सुरक्षित फोटो की समीक्षा करें।":"Original photos stay private. Review the protected candidate before further use."}</p></div></article>
      <article className="settings-card"><Database /><div><h2>{hi?"डेटा स्रोत":"Data sources"}</h2><p>{hi?"मौसम और वायु डेटा Open-Meteo अनुमान हैं।":"Weather and air-quality readings are Open-Meteo model estimates."}</p></div></article>
      <article className="settings-card"><Sparkles /><div><h2>{hi?"पर्यावरण श्रेणियाँ":"Environmental categories"}</h2><p>{hi?"धुआँ, स्मॉग, धूल, कुहरा और धुंध अलग अवलोकन श्रेणियाँ हैं; अनिश्चित डेटा अनुमान नहीं है।":"Smoke, smog, dust, fog and mist are observation categories; uncertain data is not assumed."}</p></div></article>
      <article className="settings-card"><Info /><div><h2>{hi?"AI विश्वास":"AI confidence"}</h2><p>{hi?"स्कोर उपलब्ध हो तभी दिखाया जाता है और वैज्ञानिक सत्यापन नहीं है।":"A score is shown only when available; it is not scientific verification."}</p></div></article>
      <article className="settings-card"><Upload /><div><h2>{hi?"अवलोकन कैसे भेजें":"How to submit"}</h2><p>{hi?"कैमरा या गैलरी से फोटो लें, स्थान पुष्टि करें और AeroNishaan स्वचालित रूप से जाँच करके रिपोर्ट सहेजेगा। रिपोर्ट और साक्ष्य मेरी रिपोर्टें में मिलेंगे।":"Capture or choose a photo, confirm the location, and AeroNishaan processes it automatically. Find reports and evidence in My Reports."}</p></div></article>
      <article className="settings-card install-card"><Download /><div><h2>{hi?"AeroNishaan इंस्टॉल करें":"Install AeroNishaan"}</h2><InstallApp /></div></article>
    </div>
  </AppShell>;
}
