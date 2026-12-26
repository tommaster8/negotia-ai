import React from "react";
import { AbsoluteFill, Easing, Img, continueRender, delayRender, interpolate, staticFile, useCurrentFrame } from "remotion";

// Brand: cream #F4F0E8, peach #FFB380, orange #FF5500, black #141414. The price limit is crimson, so it never reads as the brand orange.
export const C = { bg: "#141414", ink: "#f4f0e8", dim: "#a59c8f", line: "rgba(244,240,232,.16)", red: "#ff2d5b", sup: "#f4f0e8", agent: "#ff5500", peach: "#ffb380", ok: "#4cc98f" };
export const OUT = Easing.bezier(0.16, 1, 0.3, 1);
export const IO = Easing.bezier(0.7, 0, 0.2, 1);
export const s = (sec: number) => sec * 30;

const h = delayRender("fonts");
Promise.all([["Geist", "geist-latin-wght-normal"], ["Geist Mono", "geist-mono-latin-wght-normal"]].map(async ([f, u]) => {
  const x = new FontFace(f, `url(${staticFile(u + ".woff2")})`, { weight: "100 900" }); await x.load(); (document.fonts as any).add(x);
})).then(() => continueRender(h));

/** 0..1 progress from `at` seconds over `d` seconds, relative to the current Sequence. */
export const useP = () => { const f = useCurrentFrame(); return (at: number, d = 0.9, e: (x: number) => number = OUT) => interpolate(f, [s(at), s(at + d)], [0, 1], { easing: e, extrapolateLeft: "clamp", extrapolateRight: "clamp" }); };
export const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/** Text that rises out of a mask. */
export const Rise: React.FC<{ at: number; out?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ at, out, children, style }) => {
  const p = useP(); const i = p(at, 1.1), o = out ? p(out, 0.45) : 0;
  return <div style={{ overflow: "hidden", padding: "0.06em 0 0.2em", marginBottom: "-0.14em", ...style }}><div style={{ transform: `translateY(${(1 - i) * 125}%)`, opacity: 1 - o }}>{children}</div></div>;
};
export const Fade: React.FC<{ at: number; out?: number; children: React.ReactNode; style?: React.CSSProperties; y?: number }> = ({ at, out, children, style, y = 18 }) => {
  const p = useP(); return <div style={{ ...style, opacity: p(at) * (1 - (out ? p(out, 0.4) : 0)), transform: `translateY(${(1 - p(at)) * y}px)` }}>{children}</div>;
};
export const Note: React.FC<{ at?: number; children: React.ReactNode }> = ({ at = 0.6, children }) =>
  <Fade at={at} style={{ position: "absolute", left: 120, bottom: 56, fontSize: 24, color: C.dim }}>{children}</Fade>;

/** A scene that fades itself at both ends so cuts breathe. */
export const Scene: React.FC<{ dur: number; children: React.ReactNode; inS?: number; outS?: number }> = ({ dur, children, inS = 0.3, outS = 0.35 }) => {
  const f = useCurrentFrame();
  return <AbsoluteFill style={{ opacity: interpolate(f, [0, s(inS), dur - s(outS), dur], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) }}>{children}</AbsoluteFill>;
};

export type Cam = { t: number; fx: number; fy: number; z: number; x: number; y: number; ry?: number; rx?: number };
/** The real product screen as a lit slab in space. (fx, fy) in the screenshot lands on (x, y) of the frame. */
export const Slab: React.FC<{ src: string; w?: number; h: number; crop?: [number, number]; cams: Cam[]; at?: number; out?: number; children?: React.ReactNode; swap?: { src: string; at: number } }> = ({ src, w = 1440, h, crop = [0, 0], cams, at = 0, out, children, swap }) => {
  const p = useP(); const f = useCurrentFrame() / 30;
  const v = (k: keyof Cam) => { let r = (cams[0][k] ?? 0) as number; for (let i = 1; i < cams.length; i++) { const a = cams[i - 1], b = cams[i]; r = mix(r, (b[k] ?? 0) as number, p(a.t, b.t - a.t, IO)); } return r; };
  const a = p(at, 1.2), o = out ? p(out, 0.5) : 0, fx = v("fx"), fy = v("fy");
  const im = (x: string, op = 1) => <Img src={staticFile(`ui/${x}.jpg`)} style={{ position: "absolute", left: -crop[0], top: -crop[1], width: 1440, opacity: op }} />;
  return <AbsoluteFill style={{ perspective: 2400, opacity: a * (1 - o) }}>
    <div style={{ position: "absolute", left: v("x") - fx, top: v("y") - fy + (1 - a) * 90, width: w, height: h, transformOrigin: `${fx}px ${fy}px`, transform: `scale(${v("z")}) rotateX(${v("rx") + (1 - a) * 10}deg) rotateY(${v("ry") + Math.sin(f * 0.5) * 0.5}deg)`,
      borderRadius: 16, overflow: "hidden", background: "#fffefb", boxShadow: "0 0 0 1px rgba(255,255,255,.22), 0 60px 140px rgba(0,0,0,.75), 0 0 180px rgba(255,120,40,.13)" }}>
      {im(src)}{swap && im(swap.src, p(swap.at, 0.12))}{children}
    </div></AbsoluteFill>;
};
