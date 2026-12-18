import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AeroNishaan | Community air quality",
  description: "Local air quality, environmental observations, and community incident mapping.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full">{children}</body>
    </html>
  );
}
