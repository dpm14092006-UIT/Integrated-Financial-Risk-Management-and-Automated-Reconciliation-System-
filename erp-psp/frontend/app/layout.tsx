import "./globals.css";
import type { Metadata } from "next";
import { IBM_Plex_Mono, Syne } from "next/font/google";

import Providers from "./providers";

const plexMono = IBM_Plex_Mono({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500"],
  variable: "--font-mono",
  display: "swap",
});

const syne = Syne({
  subsets: ["latin"],
  weight: ["400", "500", "700"],
  variable: "--font-display",
  display: "swap",
});

export const metadata: Metadata = {
  title: "SENTINEL ERP — PSP",
  description: "Finance operations console for PSP reconciliation and AML risk.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="vi" className={`${plexMono.variable} ${syne.variable}`}>
      <body className="font-mono">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
