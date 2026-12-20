"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BarChart3, FileText, HelpCircle, Home, User, Wind } from "lucide-react";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { savedLanguage, translations, type Language } from "@/lib/i18n";

const items = [
  { href: "/", label: "Live map", icon: Home },
  { href: "/reports", label: "My reports", icon: FileText },
  { href: "/weather", label: "Weather & air", icon: BarChart3 },
  { href: "/forecast", label: "Weather forecast", icon: Wind },
  { href: "/account", label: "Account", icon: User },
  { href: "/settings", label: "Settings / Help", icon: HelpCircle },
];

export default function AppShell({ title, children }: { title: string; children: ReactNode }) {
  const pathname = usePathname();
  const [language, setLanguage] = useState<Language>("en");
  useEffect(() => { const timer=window.setTimeout(()=>setLanguage(savedLanguage()),0); return()=>window.clearTimeout(timer); }, []);
  const t=translations[language];
  const localized = [t.liveMap,t.myReports,t.weatherAir,t.forecast,t.account,t.settings];
  const localizedTitle = title === "My reports" ? t.myReports :
    title === "Weather & air" ? t.weatherAir :
    title === "Weather forecast" ? t.forecast :
    title === "Evidence reports" ? t.evidence :
    title === "Account" ? t.account :
    title === "Settings / Help" ? t.settings : title;
  return (
    <div className="content-app">
      <aside className="content-nav">
        <Link href="/" className="content-brand"><span><Wind /></span><strong>AeroNishaan</strong></Link>
        <nav>{items.map((item,index) => <Link key={item.href} href={item.href} className={pathname === item.href ? "active" : ""}><item.icon />{localized[index]}</Link>)}</nav>
      </aside>
      <main className="content-main">
        <header className="content-header"><div><Link href="/">← {t.liveMap}</Link><h1>{localizedTitle}</h1></div><div className="content-language"><button type="button" onClick={()=>{setLanguage("en");localStorage.setItem("aero_language","en");window.dispatchEvent(new Event("aero-language-change"));}}>EN</button><button type="button" onClick={()=>{setLanguage("hi");localStorage.setItem("aero_language","hi");window.dispatchEvent(new Event("aero-language-change"));}}>हिन्दी</button></div></header>
        {children}
      </main>
    </div>
  );
}
