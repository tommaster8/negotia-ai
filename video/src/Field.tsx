import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import React, { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import data from "./field.json";
import { mix } from "./kit";

// One bar per simulated purchase: [first offer / market, closed?, negotiated price / market, closed?]
const D = data as unknown as [number, number, number | null, number][];
const height = (ratio: number) => Math.max(0.15, (ratio - 0.8) * 12); // 1.0 = market, 1.1 = red line
export const RED_Y = height(1.1);
const col = { lit: new THREE.Color("#f4f0e8"), dead: new THREE.Color("#35302b"), over: new THREE.Color("#b0123a"), won: new THREE.Color("#ff5500") };

export type View = { pos: [number, number, number]; look: [number, number, number] };
export type FieldProps = { width: number; height: number; grow: number; judge: number; settle: number; red: number; wide: number; view: View };

const Camera: React.FC<{ v: View }> = ({ v }) => { const { camera } = useThree(); useLayoutEffect(() => { camera.position.set(...v.pos); camera.lookAt(...v.look); camera.updateProjectionMatrix(); }); return null; };

const Bars: React.FC<FieldProps> = ({ grow, judge, settle, wide }) => {
  const ref = useRef<THREE.InstancedMesh>(null); const TX = 6, TZ = 4; // 24 tiles of 400 = 9,600 order lines
  const cells = useMemo(() => { const a: { x: number; z: number; d: (typeof D)[0]; r: number; tile: number }[] = [];
    for (let tz = 0; tz < TZ; tz++) for (let tx = 0; tx < TX; tx++) for (let i = 0; i < 400; i++) {
      const k = (i * 173 + (tx * 57 + tz * 91)) % 400, gx = i % 20, gz = Math.floor(i / 20), x = (gx - 9.5) + (tx - 2) * 20, z = (gz - 9.5) - tz * 20 + (tz === 3 ? 80 : 0);
      a.push({ x, z, d: D[k], r: ((i * 7919) % 400) / 400, tile: tx === 2 && tz === 0 ? 0 : 1 }); } return a; }, []);
  useLayoutEffect(() => {
    const m = ref.current!, o = new THREE.Object3D(), c = new THREE.Color(), sm = (v: number) => { v = Math.min(1, Math.max(0, v)); return v * v * (3 - 2 * v); };
    cells.forEach((b, i) => {
      const dist = Math.hypot(b.x, b.z); const g = b.tile ? sm(wide * 4.2 - dist / 28) : sm(grow * 2.1 - dist / 14 + b.r * 0.1);
      const st = b.tile ? 1 : sm(settle * 1.9 - b.r * 0.9), j = b.tile ? 1 : sm(judge * 1.8 - b.r * 0.8);
      const h0 = height(b.d[0]), h1 = b.d[2] ? height(b.d[2]) : height(1.13); const y = mix(h0, h1, st) * g;
      o.position.set(b.x, y / 2, b.z); const q = Math.min(1, g * 6) * 0.5; o.scale.set(Math.max(1e-4, q), Math.max(1e-4, y), Math.max(1e-4, q)); o.updateMatrix(); m.setMatrixAt(i, o.matrix);
      c.copy(col.lit).lerp(b.d[1] ? col.lit : b.d[0] > 1.1 ? col.over : col.dead, j); c.lerp(b.d[3] ? col.won : col.dead, st); m.setColorAt(i, c);
    });
    m.instanceMatrix.needsUpdate = true; if (m.instanceColor) m.instanceColor.needsUpdate = true;
  });
  return <instancedMesh ref={ref} args={[undefined, undefined, cells.length]} frustumCulled={false}><boxGeometry /><meshStandardMaterial roughness={0.42} metalness={0.25} /></instancedMesh>;
};

export const Field: React.FC<FieldProps> = (p) => (
  <ThreeCanvas width={p.width} height={p.height} camera={{ fov: 32, near: 0.1, far: 400 }} gl={{ antialias: true }}>
    <color attach="background" args={["#141414"]} /><fog attach="fog" args={["#141414", 36 + p.wide * 45, 78 + p.wide * 120]} />
    <Camera v={p.view} />
    <ambientLight intensity={0.3} /><directionalLight position={[-16, 26, -6]} intensity={2.4} /><directionalLight position={[20, 8, -16]} intensity={1.6} color="#ffb380" />
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.01, 0]}><planeGeometry args={[400, 400]} /><meshStandardMaterial color="#171614" roughness={0.9} /></mesh>
    <Bars {...p} />
    {p.red > 0 && <group position={[0, RED_Y, 0]}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[-10.6 + 10.6 * p.red, 0, 0]}><planeGeometry args={[21.2 * p.red, 21.2]} /><meshBasicMaterial color="#ff2d5b" transparent opacity={0.08} side={THREE.DoubleSide} depthWrite={false} /></mesh>
      {[-10.6, 10.6].map((z) => <mesh key={z} position={[-10.6 + 10.6 * p.red, 0, z]}><boxGeometry args={[21.2 * p.red, 0.07, 0.07]} /><meshBasicMaterial color="#ff2d5b" /></mesh>)}
      <mesh position={[-10.6, 0, 0]}><boxGeometry args={[0.07, 0.07, 21.2]} /><meshBasicMaterial color="#ff2d5b" /></mesh>
      {p.red > 0.99 && <mesh position={[10.6, 0, 0]}><boxGeometry args={[0.07, 0.07, 21.2]} /><meshBasicMaterial color="#ff2d5b" /></mesh>}
    </group>}
  </ThreeCanvas>);
