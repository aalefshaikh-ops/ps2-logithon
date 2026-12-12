import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { AppShell } from "@/components/app-shell";
import "./globals.css";

const inter = Inter({subsets:["latin"], variable:"--font-inter", display:"swap"});
export const metadata: Metadata = {title:"XportPRO / ExportAlpha", description:"Export documentation workspace"};

export default function RootLayout({children}: {children: React.ReactNode}) {
  return <html lang="en" className={inter.variable}><body><AppShell>{children}</AppShell></body></html>;
}
