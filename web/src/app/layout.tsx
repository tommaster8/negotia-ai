import type { Metadata } from "next";
import { Suspense } from "react";
import { Heebo, Geist_Mono } from "next/font/google";
import "./globals.css";

import { AppShell } from "@/components/app-shell";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";

const heebo = Heebo({ variable: "--font-heebo", subsets: ["hebrew", "latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Negotia",
  description: "ניהול משא ומתן אוטונומי מול ספקים לפריטי מדף",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="he" dir="rtl" className={`${heebo.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full">
        <TooltipProvider>
          {/* AppShell reads the current URL (usePathname), which must sit inside Suspense */}
          <Suspense>
            <AppShell>{children}</AppShell>
          </Suspense>
        </TooltipProvider>
        <Toaster position="bottom-left" richColors />
      </body>
    </html>
  );
}
