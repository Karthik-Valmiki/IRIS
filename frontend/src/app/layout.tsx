import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "IRIS — LMPC Compliance Inspection System",
  description: "Legal Metrology Packaged Commodities Automated Inspection & Audit Portal",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
