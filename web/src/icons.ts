import type { IconSpec } from "./protocol";

const iconImageCache = new Map<string, HTMLImageElement>();
const tintedCanvasCache = new Map<string, HTMLCanvasElement>();
const loadCallbacks = new Set<() => void>();
let iconGeneration = 0;

export function getIconGeneration(): number {
  return iconGeneration;
}

function buildHighResIconSrc(icon: IconSpec): string {
  if (icon.kind === "svg" && icon.svg) {
    const hiSvg = icon.svg.replace(/<svg\b([^>]*)>/i, (_full, attrs: string) => {
      const cleaned = attrs
        .replace(/\swidth="[^"]*"/gi, "")
        .replace(/\sheight="[^"]*"/gi, "");
      return `<svg${cleaned} width="256" height="256">`;
    });
    if (typeof btoa === "function" && typeof TextEncoder !== "undefined") {
      try {
        const bytes = new TextEncoder().encode(hiSvg);
        let bin = "";
        bytes.forEach((b) => {
          bin += String.fromCharCode(b);
        });
        return `data:image/svg+xml;base64,${btoa(bin)}`;
      } catch {
        // Fallback to original data_uri
      }
    }
  }
  return icon.data_uri;
}

export function preloadIcons(
  icons: Record<string, IconSpec> | undefined,
  onReady?: () => void,
): void {
  if (!icons || typeof Image === "undefined") return;
  if (onReady) {
    loadCallbacks.add(onReady);
  }
  for (const ic of Object.values(icons)) {
    if (!ic.data_uri || iconImageCache.has(ic.id)) continue;
    const img = new Image();
    img.onload = () => {
      iconGeneration += 1;
      for (const cb of loadCallbacks) {
        cb();
      }
    };
    img.src = buildHighResIconSrc(ic);
    iconImageCache.set(ic.id, img);
  }
}

function getOrLoadIconImage(icon: IconSpec): HTMLImageElement | null {
  if (typeof Image === "undefined" || !icon.data_uri) return null;
  let img = iconImageCache.get(icon.id);
  if (!img) {
    img = new Image();
    img.onload = () => {
      iconGeneration += 1;
      for (const cb of loadCallbacks) {
        cb();
      }
    };
    img.src = buildHighResIconSrc(icon);
    iconImageCache.set(icon.id, img);
  }
  return img.complete && img.naturalWidth > 0 ? img : null;
}

function getTintedIconCanvas(
  icon: IconSpec,
  img: HTMLImageElement,
  tintColor: string,
  pxSize: number,
): HTMLCanvasElement | null {
  if (typeof document === "undefined") return null;
  const qSize = Math.min(512, Math.max(16, Math.ceil(pxSize / 8) * 8));
  const key = `${icon.id}|${tintColor}|${qSize}`;
  let cnv = tintedCanvasCache.get(key);
  if (cnv) return cnv;

  if (tintedCanvasCache.size > 256) {
    tintedCanvasCache.clear();
  }
  cnv = document.createElement("canvas");
  cnv.width = qSize;
  cnv.height = qSize;
  const cctx = cnv.getContext("2d");
  if (!cctx) return null;

  cctx.clearRect(0, 0, qSize, qSize);
  cctx.drawImage(img, 0, 0, qSize, qSize);
  cctx.globalCompositeOperation = "source-in";
  cctx.fillStyle = tintColor;
  cctx.fillRect(0, 0, qSize, qSize);
  cctx.globalCompositeOperation = "source-over";
  tintedCanvasCache.set(key, cnv);
  return cnv;
}

export function resolveIconTint(
  icon: IconSpec,
  targetColor: string,
): string | null {
  if (typeof icon.force_color === "string" && icon.force_color.trim()) {
    return icon.force_color;
  }
  if (icon.force_color === true) {
    return targetColor;
  }
  return null;
}

export function drawIconCanvas(
  ctx: CanvasRenderingContext2D,
  icon: IconSpec,
  cx: number,
  cy: number,
  baseRadius: number,
  targetColor: string,
  alpha = 1.0,
  ignoreAnchor = false,
  dpr = 1,
): void {
  const halfSz = Math.max(2.5, baseRadius * icon.scale * 1.25);
  const dy = ignoreAnchor
    ? 0
    : icon.anchor === "bottom"
      ? -halfSz
      : icon.anchor === "top"
        ? halfSz
        : 0;
  const icCx = cx;
  const icCy = cy + dy;

  ctx.save();
  ctx.globalAlpha *= Math.max(0.05, Math.min(1, alpha));

  if (icon.badge) {
    const bR = halfSz * 1.18;
    const hex = icon.badge.trim();
    let isDarkBadge = false;
    if (/^#[0-9a-fA-F]{6}$/.test(hex)) {
      const rv = parseInt(hex.slice(1, 3), 16);
      const gv = parseInt(hex.slice(3, 5), 16);
      const bv = parseInt(hex.slice(5, 7), 16);
      isDarkBadge = 0.299 * rv + 0.587 * gv + 0.114 * bv < 72;
    }
    ctx.beginPath();
    ctx.arc(icCx, icCy, bR, 0, Math.PI * 2);
    ctx.fillStyle = icon.badge;
    ctx.fill();
    ctx.lineWidth = isDarkBadge ? 1.4 : 1;
    ctx.strokeStyle = isDarkBadge ? targetColor : "rgba(9, 13, 22, 0.45)";
    ctx.stroke();
  }

  ctx.globalAlpha *= icon.opacity;
  ctx.translate(icCx, icCy);
  if (Math.abs(icon.rotate) > 1e-3) {
    ctx.rotate((icon.rotate * Math.PI) / 180);
  }

  const glyphHalf = icon.badge ? halfSz * 0.76 : halfSz;
  const img = getOrLoadIconImage(icon);
  const tint = resolveIconTint(icon, targetColor);
  let effScale = dpr;
  if (typeof ctx.getTransform === "function") {
    const m = ctx.getTransform();
    effScale = Math.max(dpr, Math.hypot(m.a, m.b));
  }
  if (img) {
    if (tint) {
      const tinted = getTintedIconCanvas(
        icon,
        img,
        tint,
        glyphHalf * 2 * effScale,
      );
      if (tinted) {
        ctx.drawImage(tinted, -glyphHalf, -glyphHalf, glyphHalf * 2, glyphHalf * 2);
        ctx.restore();
        return;
      }
    }
    ctx.drawImage(img, -glyphHalf, -glyphHalf, glyphHalf * 2, glyphHalf * 2);
  } else {
    // Immediate placeholder on frame 0 before async data-URI decode completes
    ctx.beginPath();
    ctx.arc(0, 0, glyphHalf * 0.78, 0, Math.PI * 2);
    ctx.fillStyle = tint ?? targetColor;
    ctx.fill();
  }
  ctx.restore();
}
