"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/app-shell";
import { isSignedIn, signIn, signOut } from "@/lib/api";

export default function AccountPage(){
 const [signedIn,setSignedIn]=useState(false);
 useEffect(() => {
   const timer=window.setTimeout(()=>setSignedIn(isSignedIn()),0);
   return()=>window.clearTimeout(timer);
 },[]);
 function profileEmail(){
  const token=sessionStorage.getItem("aero_id_token");
  if(!token)return "";
  try{const payload=JSON.parse(atob(token.split(".")[1].replace(/-/g,"+").replace(/_/g,"/")));return payload.email??"";}catch{return "";}
 }
 return <AppShell title="Account">
  <section className="account-card"><small>Authentication status</small><h2>{signedIn?"Signed in":"Guest"}</h2>{signedIn&&profileEmail()&&<p>{profileEmail()}</p>}<p>{signedIn?"Your private reports are isolated to your authenticated account.":"Public weather and the live map remain available to guests."}</p>
  {signedIn?<><Link href="/reports">My reports</Link><button type="button" onClick={()=>{signOut();setSignedIn(false);}}>Sign out</button></>:<button type="button" onClick={()=>signIn()}>Sign in</button>}</section>
  <section className="info-panel"><h2>Privacy</h2><p>Original uploads remain private. Public incident locations are approximate. AeroNishaan does not publish precise private coordinates.</p></section>
 </AppShell>;
}
