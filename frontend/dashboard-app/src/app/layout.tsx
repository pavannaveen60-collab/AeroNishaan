import type { Metadata, Viewport } from "next";
import "./globals.css";
import { PwaProvider } from "@/components/pwa-provider";

export const metadata: Metadata = {
  title: "AeroNishaan | Community air quality",
  description: "Local air quality, environmental observations, and community incident mapping.",
  appleWebApp: { capable: true, title: "AeroNishaan", statusBarStyle: "default" },
};

export const viewport: Viewport = { themeColor: "#326b4d" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full"><PwaProvider>{children}</PwaProvider></body>
    </html>
  );
}
