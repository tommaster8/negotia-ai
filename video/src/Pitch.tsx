import React from "react";
import { AbsoluteFill, Audio, Img, Sequence, staticFile, useCurrentFrame } from "remotion";
import { Field, View } from "./Field";
import { C, Fade, IO, Note, Rise, Scene, Slab, mix, useP } from "./kit";
import T from "./times.json";

const lerpV = (a: View, b: View, t: number): View => ({ pos: a.pos.map((v, i) => mix(v, b.pos[i], t)) as any, look: a.look.map((v, i) => mix(v, b.look[i], t)) as any });
const big = (n: number): React.CSSProperties => ({ fontSize: n, fontWeight: 600, letterSpacing: "-0.035em", lineHeight: 1.04 });
const abs = (o: React.CSSProperties): React.CSSProperties => ({ position: "absolute", ...o });
const num = { fontVariantNumeric: "tabular-nums" } as const;
const lin = (x: number) => x;
const F = { width: 1920, height: 1080 };

// Lines 1 and 2: the field of 400 purchases, one continuous shot.
const Problem: React.FC<{ d1: number }> = ({ d1 }) => {
  const p = useP(), f = useCurrentFrame() / 30, t2 = d1 / 30; // t2: when line 2 starts
  const A: View = { pos: [-21, 3.4, 25], look: [-7.5, 3.4, 0] }, B: View = { pos: [-17, 11, 27], look: [-7.5, 0.2, 0] };
  const c = p(t2 - 0.9, 3.4, IO), v = lerpV({ ...A, pos: [A.pos[0] + f * 0.28, A.pos[1], A.pos[2] - f * 0.16] }, { ...B, pos: [B.pos[0] + (f - t2) * 0.25, B.pos[1], B.pos[2]] }, c);
  return <AbsoluteFill>
    <Field {...F} grow={p(0.1, 3.2, lin)} judge={p(t2 + 6.9, 1.8, lin)} settle={0} red={p(t2 + 2.4, 1.6, IO)} wide={0} view={v} />
    <AbsoluteFill style={{ background: `linear-gradient(90deg, rgba(20,20,20,.96) 0%, rgba(20,20,20,.86) 40%, rgba(20,20,20,0) 68%), linear-gradient(0deg, rgba(20,20,20,.9) 0%, rgba(20,20,20,0) 16%)` }} />
    <div style={abs({ left: 120, top: 330 })}>
      <Rise at={1.3} out={t2 - 0.6} style={big(132)}>The first price wins.</Rise>
      <Rise at={4.0} out={t2 - 0.6} style={{ ...big(58), color: C.dim, fontWeight: 400, marginTop: 34 }}>Not because it's fair.</Rise>
      <Rise at={4.95} out={t2 - 0.6} style={{ ...big(58), marginTop: 12 }}>Because no one has time to negotiate.</Rise></div>
    <div style={abs({ left: 120, top: 230 })}>
      <Rise at={t2 + 4.9} style={{ ...big(210), ...num }}>+{(7.7 * p(t2 + 5.1, 1.4)).toFixed(1)}%</Rise>
      <Fade at={t2 + 5.4} style={{ fontSize: 40, color: C.dim }}>above market when a first offer is accepted</Fade>
      <Rise at={t2 + 8.1} style={{ ...big(150), ...num, color: C.red, marginTop: 70 }}>{(72.5 * p(t2 + 8.2, 1.4)).toFixed(1)}%</Rise>
      <Fade at={t2 + 8.6} style={{ fontSize: 40, color: C.dim }}>of purchases left without a viable deal</Fade></div>
    <Note at={t2 + 1.4}>Each bar is one purchase in our simulation. 400 purchases, synthetic data. Red plane: the buyer's price limit.</Note>
  </AbsoluteFill>;
};

const Beam: React.FC<{ y: number; k: number; from?: "left" | "center"; hit?: number }> = ({ y, k, from = "left", hit = 0 }) =>
  <div style={abs({ left: 0, right: 0, top: y, height: 3 + hit * 5, background: C.red, transform: `scaleX(${k})`, transformOrigin: from, boxShadow: `0 0 ${26 + hit * 70}px rgba(255,45,91,${0.55 + hit * 0.4})` })} />;

// The logo file cut into its parts (percent of the image), so each part can enter on its own.
const PARTS = {
  mark: "polygon(0 0, 16.5% 0, 16.5% 28.6%, 20% 28.6%, 22% 24.5%, 34.8% 24.5%, 30% 86.6%, 19% 86.6%, 19% 89.6%, 15.3% 89.6%, 15.3% 100%, 0 100%)",
  trail: "polygon(16.5% 0, 28.45% 0, 28.45% 24.5%, 22% 24.5%, 20% 28.6%, 16.5% 28.6%)",
  plane: "polygon(28.45% 0, 43% 0, 43% 24.5%, 28.45% 24.5%)",
  word: "polygon(34.8% 24.5%, 100% 24.5%, 100% 86.6%, 30% 86.6%)",
  tag: "polygon(15.3% 89.6%, 19% 89.6%, 19% 86.6%, 100% 86.6%, 100% 100%, 15.3% 100%)",
};
const Logo: React.FC<{ w: number; at: number; step?: number; tagAt?: number }> = ({ w, at, step = 0.4, tagAt }) => { const p = useP();
  const part = (k: keyof typeof PARTS, style: React.CSSProperties) => <div style={{ position: "absolute", inset: 0, ...style }}><Img src={staticFile("logo.png")} style={{ width: "100%", clipPath: PARTS[k] }} /></div>;
  const m = p(at, 1), pl = p(at + step, 1), wd = p(at + step, 1.1), tg = p(tagAt ?? at + step * 2, 1);
  return <div style={{ position: "relative", width: w, height: (w * 520) / 1705 }}>
    {part("mark", { opacity: m, transform: `scale(${mix(0.9, 1, m)})`, transformOrigin: "17% 62%" })}
    {part("trail", { clipPath: `inset(0 ${100 - mix(17.6, 28.6, pl)}% 0 0)` })}
    {part("plane", { opacity: Math.min(1, pl * 3), transform: `translate(${mix(-11, 0, pl)}%, ${mix(13, 0, pl)}%)` })}
    {part("word", { opacity: wd, transform: `translateX(${mix(-3, 0, wd)}%)` })}
    {part("tag", { clipPath: `inset(0 ${mix(100, 0, tg)}% 0 0)` })}
  </div>; };
const PAPER = { background: C.ink, color: C.bg } as const; // the logo is made for a light background

const Reveal = () => { const f = useCurrentFrame();
  return <AbsoluteFill style={PAPER}><AbsoluteFill style={{ alignItems: "center", justifyContent: "center", transform: `scale(${1 + f * 0.00022})` }}>
    <Logo w={1500} at={0.15} step={0.55} tagAt={2.3} /></AbsoluteFill></AbsoluteFill>; };

const STEPS = ["Request", "Screen", "Negotiate", "Rank", "Approve"];
const Rail: React.FC<{ times: [number, number][] }> = ({ times }) => { const p = useP(); const cur = times.reduce((a, [i, t]) => a + (i - a) * p(t, 0.7, IO), times[0][0]);
  return <div style={abs({ left: 120, right: 120, top: 64, display: "flex" })}>{STEPS.map((x, i) => { const on = Math.max(0, 1 - Math.abs(cur - i)), done = Math.min(1, Math.max(0, cur - i + 1));
    return <div key={x} style={{ flex: 1, paddingRight: 24 }}><div style={{ height: 2, background: C.line }}><div style={{ height: 2, width: `${done * 100}%`, background: C.ink }} /></div>
      <div style={{ marginTop: 14, fontSize: 27, fontWeight: 500, color: C.ink, opacity: 0.38 + on * 0.62 }}>{x}</div></div>; })}</div>; };

const Limit: React.FC<{ at: number; label: string; v: string; c: string }> = ({ at, label, v, c }) =>
  <Fade at={at} style={{ display: "flex", alignItems: "baseline", gap: 26, marginTop: 24 }}><div style={{ width: 210, fontSize: 38, color: C.dim }}>{label}</div><div style={{ ...big(84), ...num, color: c }}>{v}</div></Fade>;

const Request = () => { const p = useP(), cut = 5.15; return <AbsoluteFill>
  <Slab src="request" crop={[1056, 0]} w={384} h={700} out={cut} cams={[{ t: 0, fx: 192, fy: 350, z: 1.12, x: 640, y: 620, ry: -24, rx: 8 }, { t: 2.8, fx: 192, fy: 350, z: 1.26, x: 500, y: 612, ry: 9, rx: 2 }]} />
  <div style={abs({ left: 900, top: 330 })}><Rise at={1.15} out={cut} style={big(96)}>One purchase request</Rise>
    <Fade at={1.7} out={cut} style={{ fontSize: 38, color: C.dim, marginTop: 10 }}>600 hex head bolts, needed in 90 days</Fade>
    <Fade at={0} out={cut} y={0} style={{ marginTop: 34 }}><Limit at={3.3} label="Target" v="$5.89" c={C.ok} /><Limit at={4.2} label="Red line" v="$7.04" c={C.red} /></Fade></div>
  <Slab src="suppliers" crop={[280, 129]} w={775} h={394} at={cut + 0.05} cams={[{ t: cut, fx: 387, fy: 197, z: 1.19, x: 1310, y: 620, ry: -17, rx: 8 }, { t: cut + 3, fx: 387, fy: 197, z: 1.36, x: 1315, y: 600, ry: -4, rx: 2 }]} />
  <div style={abs({ left: 120, top: 400, width: 640 })}><Rise at={cut + 0.35} style={big(92)}>Every supplier<br />screened</Rise>
    <Fade at={cut + 1.5} style={{ fontSize: 36, color: C.dim, marginTop: 26, lineHeight: 1.4 }}>Uncertified or restricted sources<br />are never contacted</Fade></div>
  <Rail times={[[0, 0], [1, cut]]} /></AbsoluteFill>; };

// Real offers produced by the engine in the demo run (USD per unit)
const O = { a: [8.1465, 8.1363, 8.0723, 7.9102, 7.6089], b: [7.7218, 7.5271, 7.3324, 7.1377, 6.9431], c: [6.7418, 6.2549, 6.0746, 5.9396, 5.8279], u: [5.5387, 5.7666, 5.7819, 5.8279] };
const Chart: React.FC<{ at: number }> = ({ at }) => { const p = useP(), X = (r: number) => 230 + r * 205, Y = (v: number) => 940 - (v - 5.3) * 232; const foc = p(at + 3.9, 0.8);
  const L = (k: keyof typeof O, c: string, w: number, off: number, op = 1) => <g opacity={op}>{O[k].map((v, i) => { const t = at + 0.35 + (i + off) * 0.62, d = p(t, 0.35), g = p(t - 0.5, 0.5, IO), x0 = X(i - 1 + off), y0 = Y(O[k][i - 1] ?? v);
    return <g key={i}>{i > 0 && g > 0 && <line x1={x0} y1={y0} x2={mix(x0, X(i + off), g)} y2={mix(y0, Y(v), g)} stroke={c} strokeWidth={w} strokeLinecap="round" />}<circle cx={X(i + off)} cy={Y(v)} r={w * 1.7 * d} fill={c} /></g>; })}</g>;
  const tx = (x: number, y: number, t: string, c: string, a: number, anchor: "start" | "end" = "start") => <text x={x} y={y} fill={c} fontSize={29} fontWeight={500} textAnchor={anchor} opacity={p(a)}>{t}</text>;
  return <svg width={1920} height={1080} style={abs({ left: 0, top: 0 })}>
    {[5.5, 6, 6.5, 7.5, 8].map((v) => <g key={v} opacity={p(at) * 0.9}><line x1={230} x2={1800} y1={Y(v)} y2={Y(v)} stroke="rgba(255,255,255,.06)" />{tx(200, Y(v) + 9, "$" + v.toFixed(2), "#8a8175", at, "end")}</g>)}
    <line x1={230} x2={mix(230, 1800, p(at, 1, IO))} y1={Y(5.888)} y2={Y(5.888)} stroke={C.ok} strokeWidth={2.5} strokeDasharray="10 9" opacity={p(at)} />
    <line x1={230} x2={mix(230, 1800, p(at, 1, IO))} y1={Y(7.04)} y2={Y(7.04)} stroke={C.red} strokeWidth={3.5} opacity={p(at)} />
    {tx(1800, Y(7.04) - 18, "Red line", C.red, at + 0.7, "end")}{tx(1800, Y(5.888) - 16, "Target", C.ok, at + 0.7, "end")}
    {L("a", "#8a8175", 4, 0, 1 - foc * 0.75)}{L("b", "#8a8175", 4, 0, 1 - foc * 0.75)}{L("c", C.sup, 8, 0)}{L("u", C.agent, 8, 0.5)}
    {tx(X(0) + 18, Y(O.a[0]) - 20, "Supplier A", "#b5ab9d", at + 0.4)}{tx(X(0) + 18, Y(O.b[0]) - 20, "Supplier B", "#b5ab9d", at + 0.4)}{tx(X(0) + 26, Y(O.c[0]) - 8, "Supplier C", C.sup, at + 0.4)}{tx(X(0.5) + 10, Y(O.u[0]) + 50, "NegotIAI", C.agent, at + 0.8)}
    <circle cx={X(4)} cy={Y(5.8279)} r={mix(80, 30, p(at + 5.4, 0.7))} fill="none" stroke="#fff" strokeWidth={3} opacity={p(at + 5.4, 0.5)} /></svg>; };

const Negotiate = () => { const p = useP(), f = useCurrentFrame() / 30, cut = 5.5; const price = mix(6.7418, 5.8279, p(11.1, 1.1));
  return <AbsoluteFill><Slab src="neg3_full" crop={[280, 580]} w={756} h={1520} out={cut} cams={[{ t: 0, fx: 385, fy: 260, z: 1.3, x: 1330, y: 560, ry: -15, rx: 8 }, { t: 5.6, fx: 385, fy: 860, z: 1.3, x: 1330, y: 640, ry: -9, rx: 4 }]} />
    <AbsoluteFill style={{ background: "linear-gradient(180deg, #141414 12%, rgba(20,20,20,0) 24%, rgba(20,20,20,0) 84%, #141414 100%)", opacity: 1 - p(cut, 0.5) }} />
    <div style={abs({ left: 120, top: 330 })}><Rise at={0.35} out={cut - 0.1} style={big(120)}>By email.</Rise><Rise at={1.2} out={cut - 0.1} style={big(120)}>In parallel.</Rise>
      <Fade at={3.6} out={cut - 0.1} style={{ fontSize: 40, color: C.dim, marginTop: 26, lineHeight: 1.4 }}>Every free-text reply is read<br />and turned into structured terms</Fade></div>
    <AbsoluteFill style={{ transform: `scale(${1 + Math.max(0, f - cut) * 0.0035})`, transformOrigin: "58% 78%" }}><Chart at={cut + 0.15} /></AbsoluteFill>
    <div style={abs({ left: 1130, top: 215 })}><Rise at={9.9} style={{ ...big(104), ...num }}><span style={{ color: C.sup }}>$6.74</span><span style={{ color: C.dim, fontWeight: 300 }}> to </span><span style={{ color: C.agent }}>${price.toFixed(2)}</span></Rise>
      <Fade at={12} style={{ fontSize: 38, color: C.ink, marginTop: 6 }}>13.6% below the first quote</Fade></div>
    <Rail times={[[1, -1], [2, 0]]} /><Fade at={cut + 0.6} style={abs({ left: 230, bottom: 40, fontSize: 24, color: C.dim })}>Live engine output against simulated suppliers</Fade></AbsoluteFill>; };

const Chip: React.FC<{ v: string; x: number; top: number; c: string; bg: string; o: number }> = ({ v, x, top, c, bg, o }) =>
  <div style={abs({ left: x, top, ...big(70), ...num, padding: "14px 36px 18px", borderRadius: 18, color: c, background: bg, opacity: o })}>{v}</div>;
const Guard = () => { const p = useP(), f = useCurrentFrame() / 30, y = 640, hitT = 7.0; const up = p(hitT - 0.45, 0.45, (x) => x * x * x), back = p(hitT, 0.9), blocked = f >= hitT; const hit = blocked ? Math.exp(-(f - hitT) * 5) : 0;
  return <AbsoluteFill>
    <div style={abs({ left: 120, top: 130, width: 800 })}><Fade at={0.3} style={{ fontSize: 36, color: C.dim }}>The language model</Fade><Rise at={0.75} style={big(112)}>Reads. Writes.</Rise><Rise at={2.6} style={{ ...big(50), color: C.dim, fontWeight: 400, marginTop: 10 }}>Never sets the price.</Rise></div>
    <div style={abs({ left: 1000, top: 130, width: 860 })}><Fade at={4.1} style={{ fontSize: 36, color: C.dim }}>The code</Fade><Rise at={4.2} style={big(112)}>Decides.</Rise>
      <Fade at={4.6} style={{ fontFamily: "Geist Mono", fontSize: 25, color: "#d8d0c3", marginTop: 26, whiteSpace: "pre", lineHeight: 1.5 }}>{"price = "}<span style={{ color: C.agent }}>min</span>{"(offer.unit_price, "}<span style={{ color: C.red }}>item.red_line_price</span>{")"}</Fade></div>
    <Beam y={y} k={p(0.7, 2.2, IO)} hit={hit} /><Fade at={2} style={abs({ left: 120, top: y - 62, fontSize: 34, fontWeight: 500, color: C.red })}>Red line $7.04</Fade>
    <Chip v="$5.83" x={420} top={mix(960, 790, p(5.2, 0.9))} c={C.bg} bg={C.agent} o={p(5.2, 0.5)} /><Fade at={6} style={abs({ left: 712, top: 812, fontSize: 46, fontWeight: 500, color: C.peach })}>Sent</Fade>
    <Chip v="$7.31" x={1080} top={blocked ? mix(y + 8, 790, back) : mix(960, y + 8, up)} c={blocked ? "#fff" : C.bg} bg={blocked ? "#c4103c" : C.ink} o={p(5.5, 0.5)} /><Fade at={hitT + 0.2} style={abs({ left: 1372, top: 812, fontSize: 46, fontWeight: 500, color: C.red })}>Blocked</Fade></AbsoluteFill>; };

const Decide = () => { const p = useP(), cut = 2.75, click = 4.7; const x = mix(480, 975, p(cut + 0.6, 1.3, IO)), y = mix(500, 366, p(cut + 0.6, 1.3, IO)), d = p(click - 0.12, 0.12) - p(click, 0.15);
  return <AbsoluteFill>
    <Slab src="report_full" crop={[424, 1962]} w={848} h={404} out={cut} cams={[{ t: 0, fx: 424, fy: 200, z: 1.24, x: 1270, y: 600, ry: -13, rx: 7 }, { t: 2.9, fx: 424, fy: 190, z: 1.32, x: 1270, y: 600, ry: -6, rx: 3 }]} />
    <div style={abs({ left: 120, top: 400 })}><Rise at={0.4} out={cut} style={big(104)}>Ranked.</Rise><Rise at={1.4} out={cut} style={big(104)}>Explained.</Rise></div>
    <Slab src="appr1" crop={[280, 129]} w={1136} h={410} at={cut} cams={[{ t: cut, fx: 568, fy: 205, z: 0.94, x: 1260, y: 640, ry: -15, rx: 8 }, { t: cut + 1.8, fx: 1136, fy: 205, z: 1.5, x: 1850, y: 600, ry: -3, rx: 1 }]}>
      <svg width={44} height={52} viewBox="0 0 24 28" style={abs({ left: x, top: y, transform: `scale(${1 - d * 0.2})` })}><path d="M3 2v20l5.5-5 3.5 8 3.6-1.6-3.5-7.8H20z" fill="#141414" stroke="#fff" strokeWidth="1.6" /></svg></Slab>
    <AbsoluteFill style={{ background: "linear-gradient(90deg, rgba(20,20,20,1) 28%, rgba(20,20,20,.9) 38%, rgba(20,20,20,.45) 50%, rgba(20,20,20,0) 63%)", opacity: p(cut + 0.5, 1.2, IO) }} />
    <div style={abs({ left: 120, top: 400 })}><Rise at={3.75} style={big(104)}>A human<br />signs.</Rise><Fade at={click + 0.4} style={{ fontSize: 40, color: C.ok, marginTop: 24 }}>Approved and sent</Fade></div>
    <Rail times={[[2, -1], [3, 0], [4, cut]]} /></AbsoluteFill>; };

const Metric: React.FC<{ at: number; v: string; a: string; b: string; c?: string }> = ({ at, v, a, b, c }) => <div style={{ width: 520 }}><Rise at={at} style={{ ...big(136), ...num, color: c }}>{v}</Rise><Fade at={at + 0.35} style={{ fontSize: 36, lineHeight: 1.35 }}>{a}<div style={{ color: C.dim }}>{b}</div></Fade></div>;

// Lines 8 and 9: the same field, renegotiated, then scaled out.
const Proof: React.FC<{ d1: number }> = ({ d1 }) => { const p = useP(), f = useCurrentFrame() / 30, t2 = d1 / 30, w = p(t2 - 0.3, 5.6, IO);
  const v = lerpV({ pos: [-20 + f * 0.4, 14, 33], look: [0, -5, 0] }, { pos: [-30 + (f - t2) * 1.1, 40, 84], look: [4, 6, -8] }, w);
  return <AbsoluteFill><Field {...F} grow={1} judge={1} settle={p(2.4, 3.2, lin)} red={1 - p(t2 - 0.6, 0.8)} wide={p(t2, 4.4, lin)} view={v} />
    <AbsoluteFill style={{ background: "linear-gradient(0deg, rgba(20,20,20,.97) 14%, rgba(20,20,20,.88) 44%, rgba(20,20,20,0) 62%)", opacity: 1 - p(t2 - 0.5, 0.8) }} />
    <Fade at={0.3} out={t2 - 0.5} style={abs({ left: 120, top: 585, fontSize: 44, fontWeight: 500 })}>The same 400 purchases, negotiated</Fade>
    <Fade at={0} out={t2 - 0.5} y={0} style={abs({ left: 120, right: 120, top: 668, display: "flex", justifyContent: "space-between" })}>
      <Metric at={4.6} v={`\u2212${(4.9 * p(4.7, 1.2)).toFixed(1)}%`} a="Price against market" b="was +7.7%" c={C.agent} /><Metric at={6.8} v={`${Math.round(mix(27.5, 81, p(6.9, 1.4)))}%`} a="Closed within limits" b="was 27.5%" /><Metric at={9.3} v={`\u2212${Math.round(77 * p(9.7, 1.1))}%`} a="Human approvals" b="23.1 to 5.3 per purchase" /></Fade>
    <Fade at={1} out={t2 - 0.5} style={abs({ left: 120, bottom: 44, fontSize: 24, color: C.dim })}>Simulation, 400 purchases, synthetic data. Approvals compared with a buyer reviewing every message.</Fade>
    <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(20,20,20,1) 0%, rgba(20,20,20,.8) 34%, rgba(20,20,20,0) 52%), linear-gradient(0deg, rgba(20,20,20,.95) 3%, rgba(20,20,20,0) 18%)", opacity: p(t2) }} />
    <div style={abs({ left: 120, top: 100 })}><Rise at={t2 + 0.35} style={big(128)}>One part.</Rise><Rise at={t2 + 2.1} style={{ ...big(128), color: C.agent }}>9,600 order lines.</Rise></div>
    <div style={abs({ right: 120, top: 112, textAlign: "right" })}><Fade at={t2 + 3.5} style={{ fontSize: 36, color: C.dim }}>AI in procurement</Fade><Rise at={t2 + 4.4} style={{ ...big(76), ...num }}>$2.86B to $7.86B</Rise><Fade at={t2 + 4.9} style={{ fontSize: 36, color: C.dim }}>2025 to 2030</Fade></div>
    <Fade at={t2 + 1} style={abs({ left: 120, bottom: 44, fontSize: 24, color: C.dim })}>Illustration of one organization's yearly volume, from a synthetic order history. Market: The Business Research Company, 2026.</Fade></AbsoluteFill>; };

const Close = () => { const p = useP(), f = useCurrentFrame(); return <AbsoluteFill style={PAPER}><AbsoluteFill style={{ transform: `scale(${1 + f * 0.0003})` }}>
  <div style={abs({ left: 0, right: 0, top: 150, textAlign: "center" })}><Rise at={1.25} style={big(126)}>The first offer</Rise><Rise at={1.8} style={big(126)}>is only the beginning.</Rise></div>
  <div style={abs({ left: 660, right: 660, top: 492, height: 4, background: C.agent, transform: `scaleX(${p(0.9, 1.6, IO)})` })} />
  <div style={abs({ left: 0, right: 0, top: 556, display: "flex", justifyContent: "center" })}><Logo w={940} at={0.15} step={0.25} /></div>
  <Fade at={2.6} style={abs({ left: 0, right: 0, top: 902, textAlign: "center", fontSize: 38, fontWeight: 500 })}>Tom Rubin</Fade></AbsoluteFill></AbsoluteFill>; };

export const Pitch: React.FC = () => { const d = (i: number) => T[i].end - T[i].start;
  const el = (i: number, c: React.ReactNode, n = 1, o = {}) => { const dur = T[i + n - 1].end - T[i].start; return <Sequence from={T[i].start} durationInFrames={dur}><Scene dur={dur} {...o}>{c}</Scene></Sequence>; };
  return <AbsoluteFill style={{ background: C.bg, color: C.ink, fontFamily: "Geist, sans-serif" }}>
    {el(0, <Problem d1={d(0)} />, 2, { inS: 1 })}{el(2, <Reveal />)}{el(3, <Request />)}{el(4, <Negotiate />)}{el(5, <Guard />)}{el(6, <Decide />)}{el(7, <Proof d1={d(7)} />, 2)}{el(9, <Close />, 1, { outS: 0.9 })}
    <Audio src={staticFile("mix.wav")} /></AbsoluteFill>; };
