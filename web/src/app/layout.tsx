import "./globals.css";
import "@/components/focused/focused.css";

import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: { default: "BuildSphere", template: "%s · BuildSphere" },
  description: "BuildSphere: understand the software you build through guided, source-backed explanations.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { themeColor: "#0b0d10", colorScheme: "dark light" };

// Applies the saved theme before first paint (no flash). A UI preference only.
const THEME_SCRIPT = `try{var t=localStorage.getItem("bs.theme");document.documentElement.dataset.theme=t==="light"?"light":"dark"}catch(e){document.documentElement.dataset.theme="dark"}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2">
          Skip to content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
