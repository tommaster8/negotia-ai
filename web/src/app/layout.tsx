import type { Metadata } from "next";
import { Suspense } from "react";
import { Heebo, Geist_Mono } from "next/font/google";
import "./globals.css";

import { LanguageProvider } from "@/components/language";
import { AppShell } from "@/components/app-shell";
import { TooltipProvider } from "@/components/ui/tooltip";

const heebo = Heebo({ variable: "--font-heebo", subsets: ["hebrew", "latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Negotia",
  description: "ניהול משא ומתן אוטונומי מול ספקים לפריטי מדף",
};

/** Before the first paint: a saved English choice sets the direction and hides the Hebrew server HTML until React swaps it. */
const LANG_SCRIPT = `try{if(localStorage.getItem("negotia:lang")==="en"){var d=document.documentElement;d.lang="en";d.dir="ltr";d.dataset.langPending=""}}catch(e){}`;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="he" dir="rtl" suppressHydrationWarning className={`${heebo.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full">
        <script dangerouslySetInnerHTML={{ __html: LANG_SCRIPT }} />
        <LanguageProvider>
          <TooltipProvider>
            {/* AppShell reads the current URL (usePathname), which must sit inside Suspense */}
            <Suspense>
              <AppShell>{children}</AppShell>
            </Suspense>
          </TooltipProvider>
        </LanguageProvider>
      </body>
    </html>
  );
}
