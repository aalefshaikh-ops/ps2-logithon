import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Sora } from "next/font/google";
import { AppShell } from "@/components/app-shell";
import "./globals.css";

const inter = Inter({subsets:["latin"], variable:"--font-inter", display:"swap"});
const sora = Sora({subsets:["latin"], weight:["600","700"], variable:"--font-sora", display:"swap"});
const mono = JetBrains_Mono({subsets:["latin"], weight:["400","500","600"], variable:"--font-mono", display:"swap"});
export const metadata: Metadata = {title:"XportPRO / ExportAlpha", description:"Export documentation workspace"};

const themeScript = "(function(){try{var t=localStorage.getItem('theme');if(t!=='light'&&t!=='dark'){t=window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}document.documentElement.setAttribute('data-theme',t);}catch(e){document.documentElement.setAttribute('data-theme','dark');}})();";
export default function RootLayout({children}: {children: React.ReactNode}) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning className={`${inter.variable} ${sora.variable} ${mono.variable}`}>
      <head><script dangerouslySetInnerHTML={{__html: themeScript}} /></head>
      <body><AppShell>{children}</AppShell></body>
    </html>
  );
}
