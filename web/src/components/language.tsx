"use client";

import { Fragment, useLayoutEffect, useSyncExternalStore } from "react";

import { applyLang, getDir, readLang, setLang, subscribeLang, tr, type Lang } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { Toaster } from "@/components/ui/sonner";

const useLang = () => useSyncExternalStore<Lang>(subscribeLang, readLang, () => "he");

/** Sets the language and page direction. A change remounts the page, so every string is read again. */
export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const lang = useLang();
  applyLang(lang);

  useLayoutEffect(() => {
    const html = document.documentElement;
    html.lang = lang;
    html.dir = getDir();
    delete html.dataset.langPending;
  }, [lang]);

  return (
    <>
      <Fragment key={lang}>{children}</Fragment>
      <Toaster position={lang === "he" ? "bottom-left" : "bottom-right"} richColors />
    </>
  );
}

const OPTIONS: { lang: Lang; short: string; name: string }[] = [
  { lang: "he", short: "עב", name: "עברית" },
  { lang: "en", short: "EN", name: "English" },
];

export function LanguageSwitch() {
  const lang = useLang();
  return (
    <div role="group" aria-label={tr("שפת הממשק")} className="ms-auto flex rounded-md bg-sidebar-accent/60 p-0.5 text-xs">
      {OPTIONS.map((o) => (
        <button
          key={o.lang}
          type="button"
          lang={o.lang}
          title={o.name}
          aria-label={o.name}
          aria-pressed={lang === o.lang}
          onClick={() => setLang(o.lang)}
          className={cn(
            "rounded px-1.5 py-1 leading-none transition-colors",
            lang === o.lang
              ? "bg-sidebar-primary font-medium text-sidebar-primary-foreground"
              : "text-sidebar-foreground/70 hover:text-sidebar-foreground",
          )}
        >
          {o.short}
        </button>
      ))}
    </div>
  );
}
