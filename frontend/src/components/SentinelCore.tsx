import { useEffect, useRef } from 'react';

interface SentinelCoreProps {
  criticalCount: number;
  openCount: number;
  totalIncidents: number;
  ollamaReady: boolean;
  onCoreClick?: () => void;
}

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

interface OrbitalRing {
  radius: number;
  tiltX: number;
  tiltZ: number;
  speed: number;
  color: string;
  satellites: number;
  dash: boolean;
}

/**
 * Lightweight 3D projected Canvas Sentinel AI Intelligence Core.
 * Zero Three.js dependency, capped DPR, visibility-aware, reduced-motion safe.
 */
export function SentinelCore({
  criticalCount,
  openCount,
  totalIncidents,
  ollamaReady,
  onCoreClick,
}: SentinelCoreProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const pointerRef = useRef({ targetX: 0, targetY: 0, x: 0, y: 0, hovering: false });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    // Build Fibonacci-sphere neural lattice nodes (124 nodes — silky fast on iGPU).
    const nodeCount = 124;
    const baseRadius = 112;
    const goldenAngle = Math.PI * (3 - Math.sqrt(5));
    const nodes: Vec3[] = [];
    for (let i = 0; i < nodeCount; i += 1) {
      const y = 1 - (i / (nodeCount - 1)) * 2;
      const r = Math.sqrt(1 - y * y);
      const theta = goldenAngle * i;
      nodes.push({
        x: Math.cos(theta) * r * baseRadius,
        y: y * baseRadius,
        z: Math.sin(theta) * r * baseRadius,
      });
    }

    // Precompute sparse nearest-neighbor filaments.
    const edges: [number, number][] = [];
    for (let i = 0; i < nodes.length; i += 1) {
      for (let j = i + 1; j < nodes.length; j += 1) {
        const dx = nodes[i].x - nodes[j].x;
        const dy = nodes[i].y - nodes[j].y;
        const dz = nodes[i].z - nodes[j].z;
        const dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 46 && edges.length < 240) {
          edges.push([i, j]);
        }
      }
    }

    // Ambient floating data particles.
    const particles: { angle: number; radius: number; y: number; speed: number; size: number; hue: string }[] = [];
    for (let i = 0; i < 42; i += 1) {
      const seed = (i * 9301 + 49297) % 233280;
      const rnd = seed / 233280;
      particles.push({
        angle: (i / 42) * Math.PI * 2,
        radius: 145 + rnd * 85,
        y: (Math.sin(i * 1.7) * 95),
        speed: 0.0022 + (i % 5) * 0.00055,
        size: 1 + (i % 3) * 0.55,
        hue: i % 4 === 0 ? '139,92,246' : i % 3 === 0 ? '59,130,246' : '34,211,238',
      });
    }

    const rings: OrbitalRing[] = [
      { radius: 158, tiltX: 1.18, tiltZ: 0.24, speed: 0.35, color: 'rgba(34, 211, 238, 0.52)', satellites: 2, dash: false },
      { radius: 186, tiltX: 1.38, tiltZ: -0.46, speed: -0.22, color: 'rgba(59, 130, 246, 0.40)', satellites: 2, dash: true },
      { radius: 214, tiltX: 0.96, tiltZ: 0.62, speed: 0.15, color: 'rgba(139, 92, 246, 0.32)', satellites: 1, dash: false },
    ];

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      const size = Math.max(260, Math.round(rect.width || 480));
      canvas.width = size * dpr;
      canvas.height = size * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();

    const ro = new ResizeObserver(resize);
    ro.observe(canvas);

    const rotPoint = (p: Vec3, rx: number, ry: number, rz = 0): Vec3 => {
      // Rotate Y
      const cy = Math.cos(ry);
      const sy = Math.sin(ry);
      const x1 = p.x * cy - p.z * sy;
      const z1 = p.x * sy + p.z * cy;
      // Rotate X
      const cx = Math.cos(rx);
      const sx = Math.sin(rx);
      const y2 = p.y * cx - z1 * sx;
      const z2 = p.y * sx + z1 * cx;
      // Rotate Z
      if (rz === 0) return { x: x1, y: y2, z: z2 };
      const cz = Math.cos(rz);
      const sz = Math.sin(rz);
      return { x: x1 * cz - y2 * sz, y: x1 * sz + y2 * cz, z: z2 };
    };

    const critRatio = totalIncidents > 0 ? Math.min(1, criticalCount / totalIncidents) : 0;

    let rafId = 0;
    let time = 0;
    let paused = false;

    const draw = () => {
      const w = canvas.width / dpr;
      const h = canvas.height / dpr;
      const scale = Math.min(w, h) / 480;
      const cx = w / 2;
      const cy = h / 2;
      const fov = 560;

      // Smooth pointer parallax easing
      const ptr = pointerRef.current;
      ptr.x += (ptr.targetX - ptr.x) * 0.06;
      ptr.y += (ptr.targetY - ptr.y) * 0.06;

      ctx.clearRect(0, 0, w, h);

      // Outer atmospheric volumetric halo
      const halo = ctx.createRadialGradient(cx, cy, 18 * scale, cx, cy, 232 * scale);
      halo.addColorStop(0, ollamaReady ? 'rgba(16, 185, 129, 0.24)' : 'rgba(34, 211, 238, 0.22)');
      halo.addColorStop(0.32, 'rgba(37, 99, 235, 0.16)');
      halo.addColorStop(0.62, 'rgba(139, 92, 246, 0.07)');
      halo.addColorStop(1, 'rgba(3, 6, 14, 0)');
      ctx.fillStyle = halo;
      ctx.fillRect(0, 0, w, h);

      // Core plasma nucleus
      const breath = 1 + Math.sin(time * 1.4) * 0.035 + (ptr.hovering ? 0.04 : 0);
      const coreR = 54 * scale * breath;
      const nucleus = ctx.createRadialGradient(cx - 12 * scale, cy - 12 * scale, 4 * scale, cx, cy, coreR * 1.35);
      nucleus.addColorStop(0, 'rgba(224, 242, 254, 0.92)');
      nucleus.addColorStop(0.26, 'rgba(34, 211, 238, 0.65)');
      nucleus.addColorStop(0.62, 'rgba(29, 78, 216, 0.28)');
      nucleus.addColorStop(1, 'rgba(139, 92, 246, 0)');
      ctx.beginPath();
      ctx.arc(cx, cy, coreR * 1.35, 0, Math.PI * 2);
      ctx.fillStyle = nucleus;
      ctx.fill();

      // Subtle concentric radar crosshair
      ctx.save();
      ctx.strokeStyle = 'rgba(56, 189, 248, 0.09)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(cx, cy, 224 * scale, 0, Math.PI * 2);
      ctx.stroke();
      ctx.setLineDash([2, 8]);
      ctx.beginPath();
      ctx.arc(cx, cy, 134 * scale, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      const ry = time * 0.24 + ptr.x * 0.45;
      const rx = 0.28 + Math.sin(time * 0.17) * 0.1 + ptr.y * 0.35;

      // Project sphere nodes
      const projected = nodes.map((n, i) => {
        const pulse = 1 + Math.sin(time * 1.9 + i * 0.37) * 0.028;
        const r3 = rotPoint({ x: n.x * pulse * scale, y: n.y * pulse * scale, z: n.z * pulse * scale }, rx, ry);
        const persp = fov / (fov + r3.z);
        return {
          x: cx + r3.x * persp,
          y: cy + r3.y * persp,
          z: r3.z,
          persp,
          depth: Math.max(0.12, Math.min(1, (baseRadius * scale - r3.z) / (2 * baseRadius * scale))),
        };
      });

      // Synaptic lattice connections
      ctx.lineWidth = 0.8;
      for (let e = 0; e < edges.length; e += 1) {
        const a = projected[edges[e][0]];
        const b = projected[edges[e][1]];
        const depthAvg = (a.depth + b.depth) * 0.5;
        if (depthAvg < 0.25) continue;
        ctx.strokeStyle = `rgba(56, 189, 248, ${(depthAvg * 0.28).toFixed(3)})`;
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
      }

      // Draw tilted 3D orbital rings + orbiting telemetry satellites
      rings.forEach((ring, rIdx) => {
        const segs = 96;
        ctx.save();
        ctx.strokeStyle = ring.color;
        ctx.lineWidth = rIdx === 0 ? 1.35 : 1;
        if (ring.dash) ctx.setLineDash([5, 6]);
        ctx.beginPath();
        for (let s = 0; s <= segs; s += 1) {
          const theta = (s / segs) * Math.PI * 2;
          const p = rotPoint(
            { x: Math.cos(theta) * ring.radius * scale, y: Math.sin(theta) * ring.radius * scale, z: 0 },
            ring.tiltX + ptr.y * 0.18,
            ptr.x * 0.22,
            ring.tiltZ + time * ring.speed * 0.25
          );
          const persp = fov / (fov + p.z);
          const px = cx + p.x * persp;
          const py = cy + p.y * persp;
          if (s === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.stroke();
        ctx.restore();

        // Satellites orbiting along each ring
        for (let k = 0; k < ring.satellites; k += 1) {
          const theta = time * ring.speed * 1.45 + (k * Math.PI * 2) / ring.satellites;
          const p = rotPoint(
            { x: Math.cos(theta) * ring.radius * scale, y: Math.sin(theta) * ring.radius * scale, z: 0 },
            ring.tiltX + ptr.y * 0.18,
            ptr.x * 0.22,
            ring.tiltZ + time * ring.speed * 0.25
          );
          const persp = fov / (fov + p.z);
          const sx = cx + p.x * persp;
          const sy = cy + p.y * persp;
          const sr = 3.2 * persp * scale;
          const glow = ctx.createRadialGradient(sx, sy, 0, sx, sy, sr * 4.2);
          const satColor = rIdx === 2 ? '139,92,246' : rIdx === 1 ? '59,130,246' : '34,211,238';
          glow.addColorStop(0, `rgba(240,249,255,0.95)`);
          glow.addColorStop(0.35, `rgba(${satColor},0.75)`);
          glow.addColorStop(1, `rgba(${satColor},0)`);
          ctx.fillStyle = glow;
          ctx.beginPath();
          ctx.arc(sx, sy, sr * 4.2, 0, Math.PI * 2);
          ctx.fill();
        }
      });

      // Depth-sorted sphere data nodes
      const order = projected.map((p, i) => ({ p, i })).sort((a, b) => b.p.z - a.p.z);
      for (let k = 0; k < order.length; k += 1) {
        const { p, i } = order[k];
        const isAlert = critRatio > 0 && (i % Math.max(4, Math.round(14 - critRatio * 9)) === 0) && openCount >= 0;
        const size = (1.1 + p.depth * 2.15) * scale;
        ctx.beginPath();
        ctx.arc(p.x, p.y, size, 0, Math.PI * 2);
        if (isAlert && p.depth > 0.45) {
          ctx.fillStyle = `rgba(244, 63, 94, ${(0.35 + p.depth * 0.6).toFixed(3)})`;
        } else if (i % 7 === 0) {
          ctx.fillStyle = `rgba(167, 139, 250, ${(0.22 + p.depth * 0.72).toFixed(3)})`;
        } else {
          ctx.fillStyle = `rgba(34, 211, 238, ${(0.2 + p.depth * 0.76).toFixed(3)})`;
        }
        ctx.fill();
      }

      // Floating ambient particle drift
      for (const pt of particles) {
        const a = pt.angle + time * pt.speed * 18;
        const r3 = rotPoint(
          { x: Math.cos(a) * pt.radius * scale, y: pt.y * scale, z: Math.sin(a) * pt.radius * scale },
          ptr.y * 0.14,
          ptr.x * 0.14
        );
        const persp = fov / (fov + r3.z);
        const px = cx + r3.x * persp;
        const py = cy + r3.y * persp;
        const alpha = Math.max(0.08, Math.min(0.68, persp * 0.42));
        ctx.fillStyle = `rgba(${pt.hue}, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(px, py, pt.size * persp * scale, 0, Math.PI * 2);
        ctx.fill();
      }

      if (!prefersReduced && !paused) {
        time += ptr.hovering ? 0.014 : 0.0085;
        rafId = requestAnimationFrame(draw);
      }
    };

    const onVisibility = () => {
      paused = document.hidden;
      if (!paused && !prefersReduced) {
        rafId = requestAnimationFrame(draw);
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    draw();

    return () => {
      cancelAnimationFrame(rafId);
      ro.disconnect();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [criticalCount, openCount, totalIncidents, ollamaReady]);

  const handleMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const nx = ((e.clientX - rect.left) / rect.width - 0.5) * 2;
    const ny = ((e.clientY - rect.top) / rect.height - 0.5) * 2;
    pointerRef.current.targetX = Math.max(-1, Math.min(1, nx));
    pointerRef.current.targetY = Math.max(-1, Math.min(1, ny));
  };

  return (
    <div
      className="core-canvas-wrap"
      onMouseMove={handleMove}
      onMouseEnter={() => { pointerRef.current.hovering = true; }}
      onMouseLeave={() => {
        pointerRef.current.hovering = false;
        pointerRef.current.targetX = 0;
        pointerRef.current.targetY = 0;
      }}
      onClick={onCoreClick}
      role={onCoreClick ? 'button' : undefined}
      tabIndex={onCoreClick ? 0 : undefined}
      onKeyDown={(e) => { if (onCoreClick && (e.key === 'Enter' || e.key === ' ')) onCoreClick(); }}
      title="Sentinel Core — click to open active incidents"
      style={{ cursor: onCoreClick ? 'pointer' : 'default' }}
    >
      <canvas
        ref={canvasRef}
        style={{ width: '100%', height: '100%', display: 'block' }}
        aria-label="3D Sentinel AI Intelligence Core visualization"
      />
      <span className="core-hud-tag tl">TX·ENGINE // ONLINE</span>
      <span className="core-hud-tag tr">RAG·FTS5 // INDEXED</span>
      <span className="core-hud-tag bl">LOG·CORR // ACTIVE</span>
      <span className="core-hud-tag br">
        {ollamaReady ? 'LLM·3B // LINKED' : 'SYNTH // DETERMINISTIC'}
      </span>
    </div>
  );
}
