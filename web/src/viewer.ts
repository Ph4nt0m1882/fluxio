import {
  clickLegendItem,
  hitTestLegendItem,
  isAnyAxis2DAutoScrolling,
  isAnyLegendTransitioning,
  isAxis2DPannedOrZoomed,
  isAxis2DPanZoomEnabled,
  isAxis2DPointInPlotArea,
  panAxis2DData,
  resetAllAxis2DPanZooms,
  resetAllLegendFilters,
  resetAxis2DPanZoom,
  scrollAxis2DDataByWheel,
  stepAxis2DAutoScrolls,
  stepLegendTransitions,
} from "./charts/axis2d";
import {
  addTableColumn,
  addTableRow,
  consumeTableHoverChanged,
  deleteTableRow,
  editTableCellValue,
  hitTestTableTarget,
  loadCsvIntoTable,
  scrollTableByWheel,
  setActiveTableEdit,
  setActiveTableHover,
  sortTableByColumn,
  type TableHitTarget,
} from "./charts/table";
import { hitTestTracesTarget, toggleTraceSpanCollapse } from "./charts/traces";
import { hitTestFlameGraphTarget, zoomFlameGraphFrame } from "./charts/flame_graph";
import { dragPavageHandleToWorld, hitTestPavageHandle, type PavageHandleHit } from "./charts/pavage";
import {
  hitTestDataLink,
  hitTestUniversalLink,
  openFluxioLink,
} from "./charts/base";
import { consumeTexHoverChanged, setActiveTexHoverLink } from "./charts/tex";
import {
  hitTestTexCalculatorTarget,
  recomputeTexCalculatorCell,
} from "./charts/tex_calculator";
import { parseTexAstClient } from "./charts/tex_parser";
import {
  hitTestField2DToggle,
  isAnyField2DCameraAnimating,
  isField2DCellIn3D,
  orbitField2DCamera,
  toggleField2DCamera,
} from "./charts/field2d";
import { isAnyHexIconZoomAnimating } from "./charts/hexbin";
import {
  clickDynamicImageLoupe,
  hitTestImageCompareHandle,
  preloadCellImages,
  syncDynamicImageBars,
  updateImageCompareFromPointer,
} from "./charts/image";
import {
  dragGraphNodeToWorld,
  hitTestDraggableGraphNode,
} from "./charts/node_graph";
import {
  applyCellOfflineFrame,
  isAnyChartAnimating,
} from "./charts/registry";
import {
  hitTestSpecgramScrollbar,
  isSpecgramScrollable,
  scrollSpecgramByPx,
  scrollSpecgramByWheel,
  seekSpecgramScrollbar,
} from "./charts/specgram";
import {
  isTriplotMathZoomed,
  panTriplotMath,
  resetTriplotMathZoom,
  zoomTriplotMathAt,
} from "./charts/triplot";
import { preloadIcons } from "./icons";
import {
  createInitialViewport,
  hitTestCell,
  panViewport,
  screenToWorld,
  worldToScreen,
  zoomViewportAt,
  type GridRect,
  type Viewport,
} from "./layout";
import {
  applyTickMessage,
  parseFigureSpec,
  type Field2DBaseFields,
  type FigureSpec,
  type ServerMessage,
  type Space3DBaseFields,
} from "./protocol";
import {
  renderFigureToCanvas,
  TOOLBAR_ICONS,
  type CellLayerCacheEntry,
} from "./renderer";
import { resolveTheme, stepHoverMap, type ThemeSpec } from "./themes";

export type ToolbarVisibility = "always" | "hover" | "none";

export interface MountOptions {
  wsUrl?: string;
  embed?: boolean;
  noBg?: boolean;
  frameless?: boolean;
  toolbar?: ToolbarVisibility;
  stopWheelPropagation?: boolean;
  stopPointerPropagation?: boolean;
  themeOverride?: Partial<ThemeSpec> & { name?: string };
  autoplay?: boolean;
}

export function mapClientToLocalCanvas(
  clientX: number,
  clientY: number,
  rect: { left: number; top: number; width: number; height: number },
  logicalWidth: number,
  logicalHeight: number,
): { x: number; y: number; scaleX: number; scaleY: number } {
  const lw = logicalWidth > 0 ? logicalWidth : rect.width || 1;
  const lh = logicalHeight > 0 ? logicalHeight : rect.height || 1;
  const scaleX = rect.width > 0 && lw > 0 ? rect.width / lw : 1;
  const scaleY = rect.height > 0 && lh > 0 ? rect.height / lh : 1;
  return {
    x: (clientX - rect.left) / scaleX,
    y: (clientY - rect.top) / scaleY,
    scaleX,
    scaleY,
  };
}

const VIEWER_CSS = `
.fx-root {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 220px;
  overflow: hidden;
  user-select: none;
  -webkit-user-select: none;
  touch-action: none;
  box-sizing: border-box;
  border-radius: 12px;
}
.fx-root.fx-embed {
  min-height: 120px;
  border-radius: 0;
  background: transparent !important;
}
.fx-root.fx-embed .fx-canvas {
  background: transparent !important;
}
.fx-root.fx-toolbar-hover .fx-toolbar {
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.18s ease;
}
.fx-root.fx-toolbar-hover:hover .fx-toolbar {
  opacity: 0.94;
  pointer-events: auto;
}
.fx-canvas {
  display: block;
  width: 100%;
  height: 100%;
  cursor: grab;
}
.fx-canvas.fx-dragging {
  cursor: grabbing;
}
.fx-toolbar {
  position: absolute;
  top: 12px;
  right: 12px;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 6px;
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.92);
  border: 1px solid rgba(148, 163, 184, 0.28);
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.28);
  opacity: 0.86;
  transition: opacity 0.15s ease;
  z-index: 10;
  font-family: Inter, system-ui, -apple-system, sans-serif;
}
.fx-toolbar:hover {
  opacity: 1;
}
.fx-btn {
  appearance: none;
  border: none;
  background: transparent;
  color: #f8fafc;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1;
  min-height: 26px;
  padding: 5px 7px;
  border-radius: 6px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background 0.12s ease, color 0.12s ease;
}
.fx-btn:hover {
  background: rgba(255, 255, 255, 0.14);
}
.fx-sep {
  width: 1px;
  height: 16px;
  background: rgba(148, 163, 184, 0.3);
  margin: 0 2px;
}
.fx-toast {
  position: absolute;
  bottom: 14px;
  right: 14px;
  padding: 7px 12px;
  border-radius: 8px;
  background: rgba(15, 23, 42, 0.9);
  color: #f8fafc;
  font-family: Inter, system-ui, sans-serif;
  font-size: 12px;
  border: 1px solid rgba(56, 189, 248, 0.45);
  pointer-events: none;
  opacity: 0;
  transition: opacity 0.2s ease;
  z-index: 12;
}
.fx-toast.fx-visible {
  opacity: 1;
}
.fx-calc-bar {
  position: absolute;
  bottom: 12px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.96);
  border: 1px solid rgba(56, 189, 248, 0.6);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.42);
  z-index: 20;
  font-family: 'JetBrains Mono', ui-monospace, monospace;
  font-size: 13px;
  color: #f8fafc;
  max-width: calc(100% - 28px);
}
.fx-calc-prefix {
  padding: 3px 7px;
  border-radius: 6px;
  background: rgba(56, 189, 248, 0.16);
  color: #7dd3fc;
  font-weight: 700;
  white-space: pre;
}
.fx-calc-input {
  background: rgba(30, 41, 59, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.35);
  border-radius: 6px;
  color: #f8fafc;
  font-family: inherit;
  font-size: 13px;
  padding: 4px 8px;
  min-width: 180px;
  outline: none;
}
.fx-calc-input:focus {
  border-color: #38bdf8;
}
.fx-calc-ok {
  border: none;
  border-radius: 6px;
  background: #38bdf8;
  color: #090d16;
  font-weight: 700;
  font-size: 11.5px;
  padding: 5px 10px;
  cursor: pointer;
}
.fx-loupe-bar {
  position: absolute;
  transform: translate(-50%, -100%);
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  border-radius: 8px;
  background: rgba(15, 23, 42, 0.92);
  border: 1px solid rgba(56, 189, 248, 0.42);
  box-shadow: 0 4px 12px rgba(2, 6, 23, 0.45);
  z-index: 11;
  font-family: Inter, system-ui, -apple-system, sans-serif;
  user-select: text;
  -webkit-user-select: text;
}
.fx-loupe-field {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 10.5px;
  font-weight: 600;
  color: #94a3b8;
}
.fx-loupe-input {
  width: 46px;
  padding: 2px 4px;
  border-radius: 5px;
  border: 1px solid rgba(148, 163, 184, 0.35);
  background: rgba(2, 6, 23, 0.78);
  color: #f8fafc;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px;
  line-height: 1.2;
  outline: none;
}
.fx-loupe-input:focus {
  border-color: #38bdf8;
}
`;

let stylesInjected = false;
function ensureStyles(): void {
  if (stylesInjected || typeof document === "undefined") return;
  const styleEl = document.createElement("style");
  styleEl.setAttribute("data-fluxio-styles", "true");
  styleEl.textContent = VIEWER_CSS;
  document.head.appendChild(styleEl);
  stylesInjected = true;
}

export class FluxioViewer {
  private container: HTMLElement;
  private root: HTMLDivElement;
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D;
  private toastEl: HTMLDivElement;
  private playBtn: HTMLButtonElement | null = null;
  private zoomResetBtn: HTMLButtonElement | null = null;

  private spec: FigureSpec;
  private baseTheme: ThemeSpec;
  private mountOpts: MountOptions;
  private viewport: Viewport = createInitialViewport();
  private rects: GridRect[] = [];
  private hoveredCellId: string | null = null;
  private hoverProgress = new Map<string, number>();
  private hoverAnimating = false;
  private pointerWorld: { x: number; y: number } | null = null;
  private bgImage: HTMLImageElement | null = null;

  private playing = true;
  private ws: WebSocket | null = null;
  private wsConnected = false;
  private rafId: number | null = null;
  private dirty = false;
  private fullPaintNeeded = true;
  private cachedWidth = 0;
  private cachedHeight = 0;
  private cssScale = 1;
  private bgCache: { canvas: HTMLCanvasElement; key: string } | null = null;
  private cellCache = new Map<string, CellLayerCacheEntry>();
  private startPerfTime = 0;
  private lastFramePerfTime = 0;
  private pausedElapsed = 0;
  private resizeObserver: ResizeObserver | null = null;

  constructor(container: HTMLElement, rawSpec: unknown, options?: MountOptions) {
    ensureStyles();
    this.container = container;
    this.mountOpts = options ? { ...options } : {};
    this.spec = parseFigureSpec(rawSpec);
    this.baseTheme = this.spec.theme;
    if (this.mountOpts.themeOverride) {
      this.spec.theme = resolveTheme(this.mountOpts.themeOverride);
    } else if (this.mountOpts.noBg || this.mountOpts.frameless) {
      this.spec.theme = resolveTheme({
        ...this.baseTheme,
        no_bg: true,
        ...(this.mountOpts.frameless ? { frameless: true } : {}),
      });
    }

    const isEmbed = Boolean(this.mountOpts.embed);
    const tbMode: ToolbarVisibility =
      this.mountOpts.toolbar ?? (isEmbed ? "hover" : "always");

    this.root = document.createElement("div");
    this.root.className = "fx-root";
    if (isEmbed) {
      this.root.classList.add("fx-embed");
    }
    if (tbMode === "hover") {
      this.root.classList.add("fx-toolbar-hover");
    }

    this.canvas = document.createElement("canvas");
    this.canvas.className = "fx-canvas";
    const ctx =
      this.canvas.getContext("2d", { alpha: true }) ??
      this.canvas.getContext("2d");
    if (!ctx) {
      throw new Error("Canvas 2D context unavailable");
    }
    this.ctx = ctx;
    this.root.appendChild(this.canvas);

    this.toastEl = document.createElement("div");
    this.toastEl.className = "fx-toast";
    this.root.appendChild(this.toastEl);

    if (this.spec.toolbar.enabled && tbMode !== "none") {
      this.buildToolbar();
    }

    this.container.innerHTML = "";
    this.container.appendChild(this.root);

    this.playing = this.mountOpts.autoplay !== false;
    if (this.playBtn) {
      this.playBtn.innerHTML = this.playing
        ? TOOLBAR_ICONS.pause
        : TOOLBAR_ICONS.play;
    }

    this.prepareBackgroundImage();
    this.bindInteractions();
    const now = performance.now();
    this.startPerfTime = now;
    this.lastFramePerfTime = now;

    if (this.mountOpts.wsUrl) {
      this.connectWebSocket(this.mountOpts.wsUrl);
    }

    if (this.spec.dynamic && this.playing) {
      this.ensureLoopRunning();
    } else {
      this.drawNow();
    }
  }

  private prepareBackgroundImage(): void {
    const bg = this.spec.theme.background_spec;
    this.bgCache = null;
    this.cellCache.clear();
    preloadIcons(this.spec.icons, () => {
      this.cellCache.clear();
      this.scheduleDraw(true);
    });
    preloadCellImages(this.spec.cells, () => {
      this.cellCache.clear();
      this.scheduleDraw(true);
    });
    if (bg.type === "image" && bg.data_url && typeof Image !== "undefined") {
      const img = new Image();
      img.onload = () => {
        this.bgImage = img;
        this.bgCache = null;
        this.scheduleDraw();
      };
      img.src = bg.data_url;
      this.bgImage = img;
    } else {
      this.bgImage = null;
    }
  }

  private buildToolbar(): void {
    const bar = document.createElement("div");
    bar.className = "fx-toolbar";
    const tb = this.spec.toolbar;

    const addBtn = (
      contentHtml: string,
      title: string,
      onClick: () => void,
      isText = false,
    ): HTMLButtonElement => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "fx-btn";
      if (isText) {
        btn.textContent = contentHtml;
      } else {
        btn.innerHTML = contentHtml;
      }
      btn.title = title;
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        onClick();
      });
      bar.appendChild(btn);
      return btn;
    };

    const addSep = (): void => {
      const sep = document.createElement("div");
      sep.className = "fx-sep";
      bar.appendChild(sep);
    };

    if (tb.playback && this.spec.dynamic) {
      this.playBtn = addBtn(TOOLBAR_ICONS.pause, "Pause / Lecture", () =>
        this.togglePlay(),
      );
      addBtn(TOOLBAR_ICONS.replay, "Réinitialiser l'animation", () =>
        this.resetPlayback(),
      );
      addSep();
    }

    if (tb.zoom) {
      addBtn(TOOLBAR_ICONS.zoomOut, "Dézoomer", () =>
        this.zoomCenter(1 / 1.25),
      );
      this.zoomResetBtn = addBtn(
        "100%",
        "Réinitialiser le zoom (double-clic)",
        () => this.resetViewport(),
        true,
      );
      addBtn(TOOLBAR_ICONS.zoomIn, "Zoomer", () => this.zoomCenter(1.25));
      addSep();
    }

    if (tb.capture) {
      addBtn(TOOLBAR_ICONS.camera, "Capturer en PNG", () =>
        this.captureScreenshot(),
      );
    }

    if (tb.fullscreen) {
      addBtn(TOOLBAR_ICONS.fullscreen, "Plein écran", () =>
        this.toggleFullscreen(),
      );
    }

    this.root.appendChild(bar);
  }

  private setHoveredCell(nextId: string | null): void {
    if (nextId === this.hoveredCellId) return;
    this.hoveredCellId = nextId;
    this.hoverAnimating = true;
    this.fullPaintNeeded = true;
    this.ensureLoopRunning();
  }

  private getLocalPointer(
    clientX: number,
    clientY: number,
  ): { x: number; y: number; scaleX: number; scaleY: number } {
    const rect = this.canvas.getBoundingClientRect();
    const cw = this.root.clientWidth;
    const ch = this.root.clientHeight;
    if (
      cw > 0 &&
      ch > 0 &&
      (Math.abs(this.cachedWidth - cw) > 1 ||
        Math.abs(this.cachedHeight - ch) > 1)
    ) {
      this.cachedWidth = cw;
      this.cachedHeight = ch;
      if (rect.width > 0) {
        this.cssScale = rect.width / cw;
      }
      this.drawNow();
    }
    const lw = this.cachedWidth || cw || rect.width;
    const lh = this.cachedHeight || ch || rect.height;
    const mapped = mapClientToLocalCanvas(clientX, clientY, rect, lw, lh);
    this.cssScale = Math.max(mapped.scaleX, mapped.scaleY) || 1;
    return mapped;
  }

  private bindInteractions(): void {
    let dragging = false;
    let orbitingCellId: string | null = null;
    let mathPanningCellId: string | null = null;
    let specScrollDrag: { cellId: string; fromScrollbar: boolean } | null = null;
    let comparingCellId: string | null = null;
    let axis2DPanningCellId: string | null = null;
    let draggingGraphNode: { cellId: string; nodeId: string } | null = null;
    let draggingPavageHandle: PavageHandleHit | null = null;
    let downClientX = 0;
    let downClientY = 0;
    let lastX = 0;
    let lastY = 0;
    const stopPtr = Boolean(
      this.mountOpts.stopPointerPropagation ?? this.mountOpts.embed,
    );
    const stopWheel = Boolean(
      this.mountOpts.stopWheelPropagation ?? this.mountOpts.embed,
    );

    const has3DCamera = (
      c: FigureSpec["cells"][number] | undefined,
    ): c is Extract<FigureSpec["cells"][number], Field2DBaseFields | Space3DBaseFields> =>
      Boolean(
        c &&
          "allow_3d" in c &&
          c.allow_3d &&
          !(c.kind === "model" && c.exposition === "static"),
      );

    this.canvas.addEventListener("contextmenu", (e) => {
      const { x: sx, y: sy } = this.getLocalPointer(e.clientX, e.clientY);
      const hit = hitTestCell(this.rects, this.viewport, sx, sy);
      const cell = hit ? this.spec.cells.find((c) => c.id === hit) : undefined;
      if (has3DCamera(cell)) {
        e.preventDefault();
      }
    });

    this.canvas.addEventListener("pointerdown", (e) => {
      if (stopPtr) {
        e.stopPropagation();
      }
      const { x: sx, y: sy } = this.getLocalPointer(e.clientX, e.clientY);
      const worldPt = screenToWorld(this.viewport, sx, sy);

      if (e.button === 0) {
        const cmpId = hitTestImageCompareHandle(worldPt.x, worldPt.y);
        if (cmpId) {
          comparingCellId = cmpId;
          downClientX = e.clientX;
          downClientY = e.clientY;
          this.canvas.style.cursor = "ew-resize";
          this.canvas.setPointerCapture(e.pointerId);
          return;
        }
        const pavHit = hitTestPavageHandle(worldPt.x, worldPt.y);
        if (pavHit) {
          draggingPavageHandle = pavHit;
          downClientX = e.clientX;
          downClientY = e.clientY;
          this.canvas.style.cursor = "grabbing";
          this.canvas.setPointerCapture(e.pointerId);
          return;
        }
        const gnHit = hitTestDraggableGraphNode(worldPt.x, worldPt.y);
        if (gnHit) {
          draggingGraphNode = gnHit;
          downClientX = e.clientX;
          downClientY = e.clientY;
          this.canvas.style.cursor = "grabbing";
          this.canvas.setPointerCapture(e.pointerId);
          return;
        }
        const toggleId = hitTestField2DToggle(worldPt.x, worldPt.y);
        if (toggleId) {
          const tCell = this.spec.cells.find((c) => c.id === toggleId);
          const defElev = has3DCamera(tCell) ? tCell.elev : 38;
          const defAzim = has3DCamera(tCell) ? tCell.azim : -52;
          toggleField2DCamera(toggleId, defElev, defAzim);
          this.scheduleDraw(true);
          return;
        }
        const legHit = hitTestLegendItem(worldPt.x, worldPt.y, this.rects);
        if (legHit) {
          e.preventDefault();
          const multi = e.ctrlKey || e.metaKey || e.shiftKey;
          if (clickLegendItem(legHit.cellId, legHit.label, multi)) {
            this.cellCache.clear();
            this.scheduleDraw(true);
          }
          return;
        }
        const linkHit = hitTestUniversalLink(worldPt.x, worldPt.y);
        if (linkHit) {
          e.preventDefault();
          openFluxioLink(linkHit.url);
          return;
        }
        const fgHit = hitTestFlameGraphTarget(worldPt.x, worldPt.y);
        if (fgHit) {
          e.preventDefault();
          if (fgHit.kind === "reset") {
            zoomFlameGraphFrame(fgHit.cellId, null);
            this.cellCache.clear();
            this.scheduleDraw(true);
          } else if (fgHit.kind === "frame") {
            if ((e.ctrlKey || e.metaKey) && fgHit.link) {
              openFluxioLink(fgHit.link);
            } else {
              zoomFlameGraphFrame(fgHit.cellId, fgHit.frameId);
              this.cellCache.clear();
              this.scheduleDraw(true);
            }
          }
          return;
        }
        const trHit = hitTestTracesTarget(worldPt.x, worldPt.y);
        if (trHit) {
          e.preventDefault();
          if (trHit.kind === "toggle") {
            toggleTraceSpanCollapse(trHit.cellId, trHit.spanId);
            this.cellCache.clear();
            this.scheduleDraw(true);
          } else if (trHit.kind === "link") {
            openFluxioLink(trHit.url);
          }
          return;
        }
        const dataLinkHit = hitTestDataLink(worldPt.x, worldPt.y);
        if (dataLinkHit) {
          e.preventDefault();
          openFluxioLink(dataLinkHit.url);
          return;
        }
        const tblHit = hitTestTableTarget(worldPt.x, worldPt.y);
        if (tblHit) {
          e.preventDefault();
          const tCell = this.spec.cells.find((c) => c.id === tblHit.cellId);
          if (tCell && tCell.kind === "table") {
            if (tblHit.kind === "header") {
              sortTableByColumn(tCell, tblHit.colIdx);
              this.cellCache.clear();
              this.scheduleDraw(true);
            } else if (tblHit.kind === "add_row") {
              addTableRow(tCell);
              this.cellCache.clear();
              this.scheduleDraw(true);
            } else if (tblHit.kind === "add_col") {
              addTableColumn(tCell);
              this.cellCache.clear();
              this.scheduleDraw(true);
            } else if (tblHit.kind === "import_csv") {
              const fileInput = document.createElement("input");
              fileInput.type = "file";
              fileInput.accept = ".csv,.tsv,.txt,text/csv";
              fileInput.style.display = "none";
              fileInput.addEventListener("change", () => {
                const file = fileInput.files?.[0];
                fileInput.remove();
                if (!file) return;
                const reader = new FileReader();
                reader.onload = () => {
                  const txt = typeof reader.result === "string" ? reader.result : "";
                  if (loadCsvIntoTable(tCell, txt)) {
                    this.closeTableCellEditor();
                    this.cellCache.clear();
                    this.scheduleDraw(true);
                  }
                };
                reader.readAsText(file);
              });
              document.body.appendChild(fileInput);
              fileInput.click();
            } else if (tblHit.kind === "delete_row") {
              this.closeTableCellEditor();
              deleteTableRow(tCell, tblHit.rowIdx);
              this.cellCache.clear();
              this.scheduleDraw(true);
            } else if (tblHit.kind === "cell" && tCell.editable) {
              this.openTableCellEditor(tCell.id, tblHit.rowIdx, tblHit.colIdx, tblHit);
            }
          }
          return;
        }
        const calcHit = hitTestTexCalculatorTarget(worldPt.x, worldPt.y);
        if (calcHit) {
          e.preventDefault();
          const cCell = this.spec.cells.find((c) => c.id === calcHit.cellId);
          if (cCell && cCell.kind === "tex_calculator") {
            if (calcHit.kind === "delete" && cCell.lines[calcHit.lineIndex]?.user_added) {
              cCell.lines.splice(calcHit.lineIndex, 1);
              recomputeTexCalculatorCell(cCell);
              this.cellCache.clear();
              this.scheduleDraw(true);
            } else if (calcHit.kind === "add" && cCell.add) {
              const newIdx = cCell.lines.length;
              cCell.lines.push({
                id: `calc_user_${Date.now()}_${newIdx}`,
                index: newIdx,
                default: "",
                edited: "",
                editable: true,
                calculated: null,
                committed: false,
                user_added: true,
                raw: "",
                display_raw: "",
                ast: parseTexAstClient(""),
                semantic: null,
                note: "",
                color: null,
                highlighted: false,
              });
              recomputeTexCalculatorCell(cCell);
              this.openTexCalculatorBar(cCell.id, newIdx);
              this.scheduleDraw(true);
            } else if (calcHit.kind === "line") {
              this.openTexCalculatorBar(cCell.id, calcHit.lineIndex);
            }
          }
          return;
        }
        const spHit = hitTestSpecgramScrollbar(worldPt.x, worldPt.y);
        if (spHit) {
          if (spHit.part === "track") {
            seekSpecgramScrollbar(spHit.cellId, worldPt.x);
            this.scheduleDraw(true);
          }
          specScrollDrag = { cellId: spHit.cellId, fromScrollbar: true };
          lastX = e.clientX;
          lastY = e.clientY;
          this.canvas.classList.add("fx-dragging");
          this.canvas.setPointerCapture(e.pointerId);
          return;
        }
      }

      const hit = hitTestCell(this.rects, this.viewport, sx, sy);
      const hitCell = hit ? this.spec.cells.find((c) => c.id === hit) : undefined;
      if (
        has3DCamera(hitCell) &&
        (e.button === 2 ||
          (e.button === 0 && (e.shiftKey || isField2DCellIn3D(hitCell.id))))
      ) {
        e.preventDefault();
        orbitingCellId = hitCell.id;
        lastX = e.clientX;
        lastY = e.clientY;
        this.canvas.classList.add("fx-dragging");
        this.canvas.setPointerCapture(e.pointerId);
        return;
      }

      if (
        hitCell &&
        hitCell.kind === "triplot" &&
        hitCell.math_zoom &&
        e.button === 0 &&
        (isTriplotMathZoomed(hitCell.id) || hitCell.subdivide !== null)
      ) {
        e.preventDefault();
        mathPanningCellId = hitCell.id;
        lastX = e.clientX;
        lastY = e.clientY;
        this.canvas.classList.add("fx-dragging");
        this.canvas.setPointerCapture(e.pointerId);
        return;
      }

      if (
        hitCell &&
        hitCell.kind === "specgram" &&
        e.button === 0 &&
        !isField2DCellIn3D(hitCell.id) &&
        isSpecgramScrollable(hitCell.id)
      ) {
        e.preventDefault();
        specScrollDrag = { cellId: hitCell.id, fromScrollbar: false };
        lastX = e.clientX;
        lastY = e.clientY;
        this.canvas.classList.add("fx-dragging");
        this.canvas.setPointerCapture(e.pointerId);
        return;
      }

      if (
        hitCell &&
        (hitCell.kind === "plot" || hitCell.kind === "scatter") &&
        e.button === 0 &&
        isAxis2DPanZoomEnabled(hitCell.id) &&
        isAxis2DPointInPlotArea(hitCell.id, worldPt.x, worldPt.y)
      ) {
        e.preventDefault();
        axis2DPanningCellId = hitCell.id;
        lastX = e.clientX;
        lastY = e.clientY;
        this.canvas.classList.add("fx-dragging");
        this.canvas.setPointerCapture(e.pointerId);
        return;
      }

      if (e.button !== 0) return;
      dragging = true;
      downClientX = e.clientX;
      downClientY = e.clientY;
      lastX = e.clientX;
      lastY = e.clientY;
      this.canvas.classList.add("fx-dragging");
      this.canvas.setPointerCapture(e.pointerId);
    });

    this.canvas.addEventListener("pointermove", (e) => {
      const { x: sx, y: sy, scaleX, scaleY } = this.getLocalPointer(
        e.clientX,
        e.clientY,
      );

      if (comparingCellId) {
        if (stopPtr) e.stopPropagation();
        this.pointerWorld = screenToWorld(this.viewport, sx, sy);
        const cmpCell = this.spec.cells.find((c) => c.id === comparingCellId);
        if (cmpCell && cmpCell.kind === "image") {
          updateImageCompareFromPointer(cmpCell, this.pointerWorld.x);
          this.cellCache.clear();
          this.scheduleDraw(true);
        }
      } else if (draggingPavageHandle) {
        const { x: sx, y: sy } = this.getLocalPointer(e.clientX, e.clientY);
        const worldPt = screenToWorld(this.viewport, sx, sy);
        const pCell = this.spec.cells.find(
          (c) => c.id === draggingPavageHandle!.cellId,
        );
        if (
          pCell &&
          pCell.kind === "pavage" &&
          dragPavageHandleToWorld(
            pCell,
            draggingPavageHandle.edge,
            draggingPavageHandle.index,
            worldPt.x,
            worldPt.y,
          )
        ) {
          this.cellCache.clear();
          this.scheduleDraw(true);
        }
      } else if (draggingGraphNode) {
        if (stopPtr) e.stopPropagation();
        this.pointerWorld = screenToWorld(this.viewport, sx, sy);
        const gnCell = this.spec.cells.find(
          (c) => c.id === draggingGraphNode!.cellId,
        );
        if (gnCell && gnCell.kind === "node_graph") {
          dragGraphNodeToWorld(
            gnCell,
            draggingGraphNode.nodeId,
            this.pointerWorld.x,
            this.pointerWorld.y,
          );
          this.cellCache.clear();
          this.scheduleDraw(true);
        }
      } else if (orbitingCellId) {
        if (stopPtr) e.stopPropagation();
        const dx = (e.clientX - lastX) / (scaleX || 1);
        const dy = (e.clientY - lastY) / (scaleY || 1);
        lastX = e.clientX;
        lastY = e.clientY;
        const oCell = this.spec.cells.find((c) => c.id === orbitingCellId);
        const defElev = has3DCamera(oCell) ? oCell.elev : 38;
        const defAzim = has3DCamera(oCell) ? oCell.azim : -52;
        orbitField2DCamera(orbitingCellId, dx, dy, defElev, defAzim);
        this.pointerWorld = screenToWorld(this.viewport, sx, sy);
        this.scheduleDraw(true);
      } else if (specScrollDrag) {
        if (stopPtr) e.stopPropagation();
        const dx = (e.clientX - lastX) / ((scaleX || 1) * this.viewport.scale);
        lastX = e.clientX;
        lastY = e.clientY;
        scrollSpecgramByPx(specScrollDrag.cellId, dx, specScrollDrag.fromScrollbar);
        this.pointerWorld = screenToWorld(this.viewport, sx, sy);
        this.scheduleDraw(true);
      } else if (mathPanningCellId) {
        if (stopPtr) e.stopPropagation();
        const dx = (e.clientX - lastX) / ((scaleX || 1) * this.viewport.scale);
        const dy = (e.clientY - lastY) / ((scaleY || 1) * this.viewport.scale);
        lastX = e.clientX;
        lastY = e.clientY;
        panTriplotMath(mathPanningCellId, dx, dy);
        this.pointerWorld = screenToWorld(this.viewport, sx, sy);
        this.scheduleDraw(true);
      } else if (axis2DPanningCellId) {
        if (stopPtr) e.stopPropagation();
        const dx = (e.clientX - lastX) / ((scaleX || 1) * this.viewport.scale);
        const dy = (e.clientY - lastY) / ((scaleY || 1) * this.viewport.scale);
        lastX = e.clientX;
        lastY = e.clientY;
        panAxis2DData(axis2DPanningCellId, dx, dy);
        this.pointerWorld = screenToWorld(this.viewport, sx, sy);
        this.scheduleDraw(true);
      } else if (dragging) {
        if (stopPtr) e.stopPropagation();
        const dx = (e.clientX - lastX) / (scaleX || 1);
        const dy = (e.clientY - lastY) / (scaleY || 1);
        lastX = e.clientX;
        lastY = e.clientY;
        this.viewport = panViewport(this.viewport, dx, dy);
        this.pointerWorld = screenToWorld(this.viewport, sx, sy);
        this.scheduleDraw(true);
      } else {
        this.pointerWorld = screenToWorld(this.viewport, sx, sy);
        const overCompare = Boolean(
          hitTestImageCompareHandle(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overGraphNode = Boolean(
          hitTestDraggableGraphNode(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overPavageHandle = Boolean(
          hitTestPavageHandle(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overToggle = Boolean(
          hitTestField2DToggle(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overCalc = Boolean(
          hitTestTexCalculatorTarget(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overTable = Boolean(
          hitTestTableTarget(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overTraces = Boolean(
          hitTestTracesTarget(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overFlame = Boolean(
          hitTestFlameGraphTarget(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overLink = Boolean(
          hitTestUniversalLink(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overDataLink = Boolean(
          hitTestDataLink(this.pointerWorld.x, this.pointerWorld.y),
        );
        const overLegend = Boolean(
          hitTestLegendItem(this.pointerWorld.x, this.pointerWorld.y, this.rects),
        );
        this.canvas.style.cursor = overCompare
          ? "ew-resize"
          : overPavageHandle
            ? "grab"
            : overDataLink || overToggle || overCalc || overTable || overTraces || overFlame || overLink || overLegend
              ? "pointer"
              : overGraphNode
                ? "grab"
                : "";
        const hit = hitTestCell(this.rects, this.viewport, sx, sy);
        const prevHit = this.hoveredCellId;
        this.setHoveredCell(hit);
        if (hit && hit === prevHit && !this.hoverAnimating) {
          this.scheduleDraw(true);
        }
      }
    });

    this.canvas.addEventListener("pointerleave", () => {
      this.pointerWorld = null;
      setActiveTexHoverLink(null);
      setActiveTableHover(null);
      this.setHoveredCell(null);
    });

    const endDrag = (e: PointerEvent): void => {
      if (
        !dragging &&
        !orbitingCellId &&
        !mathPanningCellId &&
        !axis2DPanningCellId &&
        !specScrollDrag &&
        !comparingCellId &&
        !draggingGraphNode &&
        !draggingPavageHandle
      ) {
        return;
      }
      if (stopPtr) e.stopPropagation();
      const wasCleanClick =
        dragging &&
        Math.hypot(e.clientX - downClientX, e.clientY - downClientY) < 4;
      dragging = false;
      orbitingCellId = null;
      mathPanningCellId = null;
      axis2DPanningCellId = null;
      specScrollDrag = null;
      comparingCellId = null;
      const wasGraphCleanClick =
        Boolean(draggingGraphNode) &&
        Math.hypot(e.clientX - downClientX, e.clientY - downClientY) < 4;
      if (draggingPavageHandle) {
        draggingPavageHandle = null;
        this.canvas.style.cursor = "grab";
      }
      if (draggingGraphNode) {
        draggingGraphNode = null;
        this.canvas.style.cursor = "grab";
      }
      this.canvas.classList.remove("fx-dragging");
      try {
        this.canvas.releasePointerCapture(e.pointerId);
      } catch {
        // Ignore if not captured
      }
      if (wasGraphCleanClick && e.type === "pointerup") {
        const { x: sx, y: sy } = this.getLocalPointer(e.clientX, e.clientY);
        const worldPt = screenToWorld(this.viewport, sx, sy);
        const dlHit = hitTestDataLink(worldPt.x, worldPt.y);
        if (dlHit) {
          openFluxioLink(dlHit.url);
          return;
        }
      }
      if (wasCleanClick && e.type === "pointerup") {
        const { x: sx, y: sy } = this.getLocalPointer(e.clientX, e.clientY);
        const worldPt = screenToWorld(this.viewport, sx, sy);
        const hit = hitTestCell(this.rects, this.viewport, sx, sy);
        const hitCell = hit ? this.spec.cells.find((c) => c.id === hit) : undefined;
        if (
          hitCell &&
          hitCell.kind === "image" &&
          clickDynamicImageLoupe(hitCell, worldPt.x, worldPt.y, this.root)
        ) {
          this.cellCache.clear();
          this.scheduleDraw(true);
        }
      }
    };

    this.canvas.addEventListener("pointerup", endDrag);
    this.canvas.addEventListener("pointercancel", endDrag);

    this.canvas.addEventListener("dblclick", (e) => {
      if (stopPtr) e.stopPropagation();
      const { x: sx, y: sy } = this.getLocalPointer(e.clientX, e.clientY);
      const hit = hitTestCell(this.rects, this.viewport, sx, sy);
      const hitCell = hit ? this.spec.cells.find((c) => c.id === hit) : undefined;
      if (hitCell && hitCell.kind === "triplot" && hitCell.math_zoom) {
        resetTriplotMathZoom(hitCell.id);
        this.scheduleDraw(true);
        return;
      }
      if (
        hitCell &&
        (hitCell.kind === "plot" || hitCell.kind === "scatter") &&
        isAxis2DPannedOrZoomed(hitCell.id)
      ) {
        resetAxis2DPanZoom(hitCell.id);
        this.scheduleDraw(true);
        return;
      }
      this.resetViewport();
    });

    this.canvas.addEventListener(
      "wheel",
      (e) => {
        const { x: sx, y: sy } = this.getLocalPointer(e.clientX, e.clientY);
        const worldPt = screenToWorld(this.viewport, sx, sy);
        const hit = hitTestCell(this.rects, this.viewport, sx, sy);
        const hitCell = hit ? this.spec.cells.find((c) => c.id === hit) : undefined;
        if (hitCell && hitCell.kind === "table") {
          if (scrollTableByWheel(hitCell.id, e.deltaY)) {
            e.preventDefault();
            if (stopWheel) e.stopPropagation();
            this.scheduleDraw(true);
            return;
          }
        }
        if (hitCell && hitCell.kind === "triplot" && hitCell.math_zoom) {
          const factor = e.deltaY < 0 ? 1.22 : 1 / 1.22;
          if (zoomTriplotMathAt(hitCell.id, worldPt.x, worldPt.y, factor)) {
            e.preventDefault();
            if (stopWheel) e.stopPropagation();
            this.scheduleDraw(true);
            return;
          }
        }
        if (
          hitCell &&
          hitCell.kind === "specgram" &&
          !isField2DCellIn3D(hitCell.id) &&
          isSpecgramScrollable(hitCell.id)
        ) {
          const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
          if (scrollSpecgramByWheel(hitCell.id, delta)) {
            e.preventDefault();
            if (stopWheel) e.stopPropagation();
            this.scheduleDraw(true);
            return;
          }
        }
        if (
          hitCell &&
          (hitCell.kind === "plot" || hitCell.kind === "scatter") &&
          isAxis2DPanZoomEnabled(hitCell.id) &&
          isAxis2DPointInPlotArea(hitCell.id, worldPt.x, worldPt.y)
        ) {
          if (
            scrollAxis2DDataByWheel(
              hitCell.id,
              e.deltaX,
              e.deltaY,
              worldPt.x,
              worldPt.y,
              e.shiftKey,
            )
          ) {
            e.preventDefault();
            if (stopWheel) e.stopPropagation();
            this.scheduleDraw(true);
            return;
          }
        }
        if (!this.spec.toolbar.zoom) return;
        e.preventDefault();
        if (stopWheel) e.stopPropagation();
        const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
        this.viewport = zoomViewportAt(this.viewport, factor, sx, sy);
        this.updateZoomLabel();
        this.scheduleDraw(true);
      },
      { passive: false },
    );

    if (typeof ResizeObserver !== "undefined") {
      this.resizeObserver = new ResizeObserver((entries) => {
        const cr = entries[0]?.contentRect;
        if (cr && cr.width > 0 && cr.height > 0) {
          this.cachedWidth = cr.width;
          this.cachedHeight = cr.height;
          const rect = this.root.getBoundingClientRect();
          if (rect.width > 0) {
            this.cssScale = rect.width / cr.width;
          }
        }
        this.scheduleDraw(true);
      });
      this.resizeObserver.observe(this.root);
    } else {
      window.addEventListener("resize", () => {
        this.cachedWidth = 0;
        this.cachedHeight = 0;
        this.scheduleDraw(true);
      });
    }
  }

  private zoomCenter(factor: number): void {
    const w = this.cachedWidth || this.canvas.getBoundingClientRect().width;
    const h = this.cachedHeight || this.canvas.getBoundingClientRect().height;
    this.viewport = zoomViewportAt(this.viewport, factor, w / 2, h / 2);
    this.updateZoomLabel();
    this.scheduleDraw(true);
  }

  private resetViewport(): void {
    this.viewport = createInitialViewport();
    resetAllAxis2DPanZooms();
    resetAllLegendFilters();
    this.cellCache.clear();
    this.updateZoomLabel();
    this.scheduleDraw(true);
  }

  private updateZoomLabel(): void {
    if (this.zoomResetBtn) {
      this.zoomResetBtn.textContent = `${Math.round(this.viewport.scale * 100)}%`;
    }
  }

  private togglePlay(): void {
    this.setPlaying(!this.playing, true);
  }

  private setPlaying(next: boolean, notifyServer: boolean): void {
    if (this.playing === next) return;
    if (!next) {
      this.pausedElapsed += (performance.now() - this.startPerfTime) / 1000;
    } else {
      this.startPerfTime = performance.now();
    }
    this.playing = next;
    if (this.playBtn) {
      this.playBtn.innerHTML = this.playing
        ? TOOLBAR_ICONS.pause
        : TOOLBAR_ICONS.play;
    }
    if (notifyServer && this.ws && this.wsConnected) {
      this.ws.send(
        JSON.stringify({
          type: "control",
          action: this.playing ? "play" : "pause",
        }),
      );
    }
    if (this.playing && this.spec.dynamic) {
      this.fullPaintNeeded = true;
      this.ensureLoopRunning();
    } else {
      this.scheduleDraw(true);
    }
  }

  private resetPlayback(): void {
    this.pausedElapsed = 0;
    this.startPerfTime = performance.now();
    if (this.ws && this.wsConnected) {
      this.ws.send(JSON.stringify({ type: "control", action: "reset" }));
    }
    this.updateOfflineFrames(0);
    this.scheduleDraw();
  }

  private captureScreenshot(): void {
    this.drawNow();
    const dataUrl = this.canvas.toDataURL("image/png");

    if (this.ws && this.wsConnected) {
      this.ws.send(JSON.stringify({ type: "capture", data_url: dataUrl }));
    }

    const a = document.createElement("a");
    const slug = (this.spec.title || "fluxio-capture")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
    a.download = `${slug || "fluxio-capture"}.png`;
    a.href = dataUrl;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    this.showToast("Capture PNG enregistrée");
  }

  private toggleFullscreen(): void {
    if (!document.fullscreenElement) {
      this.root.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  }

  private calcBarEl: HTMLDivElement | null = null;

  private closeTexCalculatorBar(commit = true): void {
    if (this.calcBarEl) {
      const cellId = this.calcBarEl.dataset.cellId;
      if (commit && cellId) {
        const c = this.spec.cells.find((it) => it.id === cellId);
        if (c && c.kind === "tex_calculator") {
          for (const ln of c.lines) ln.committed = true;
          recomputeTexCalculatorCell(c);
        }
      }
      this.calcBarEl.remove();
      this.calcBarEl = null;
      this.cellCache.clear();
      this.scheduleDraw(true);
    }
  }

  private tableEditEl: HTMLInputElement | null = null;

  private closeTableCellEditor(): void {
    if (this.tableEditEl) {
      this.tableEditEl.remove();
      this.tableEditEl = null;
    }
    setActiveTableEdit(null);
  }

  private openTableCellEditor(
    cellId: string,
    rowIdx: number,
    colIdx: number,
    hit: TableHitTarget,
  ): void {
    this.closeTableCellEditor();
    const cell = this.spec.cells.find((c) => c.id === cellId);
    if (!cell || cell.kind !== "table" || !cell.editable) return;
    const row = cell.rows[rowIdx];
    if (!row) return;
    const origVal = row[colIdx] !== undefined ? String(row[colIdx]) : "";

    const tl = worldToScreen(this.viewport, hit.x, hit.y);
    const br = worldToScreen(this.viewport, hit.x + hit.width, hit.y + hit.height);
    const input = document.createElement("input");
    input.type = "text";
    input.value = origVal;
    input.style.position = "absolute";
    input.style.left = `${tl.x + 1}px`;
    input.style.top = `${tl.y + 1}px`;
    input.style.width = `${Math.max(40, br.x - tl.x - 2)}px`;
    input.style.height = `${Math.max(20, br.y - tl.y - 2)}px`;
    input.style.zIndex = "30";
    input.style.boxSizing = "border-box";
    input.style.padding = "0 8px";
    input.style.borderRadius = "4px";
    input.style.border = "1.5px solid #38bdf8";
    input.style.background = "rgba(15, 23, 42, 0.96)";
    input.style.color = "#f8fafc";
    input.style.fontFamily = "ui-monospace, SFMono-Regular, Menlo, monospace";
    input.style.fontSize = "12px";
    input.style.outline = "none";

    setActiveTableEdit(cellId, rowIdx, colIdx);
    this.tableEditEl = input;
    this.root.appendChild(input);
    input.focus();
    input.select();

    const applyVal = (raw: string): void => {
      editTableCellValue(cell, rowIdx, colIdx, raw);
      this.cellCache.clear();
      this.scheduleDraw(true);
    };

    input.addEventListener("input", () => applyVal(input.value));
    input.addEventListener("keydown", (ev) => {
      ev.stopPropagation();
      if (ev.key === "Enter") {
        ev.preventDefault();
        applyVal(input.value);
        this.closeTableCellEditor();
        this.scheduleDraw(true);
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        applyVal(origVal);
        this.closeTableCellEditor();
        this.scheduleDraw(true);
      } else if (ev.key === "Tab") {
        ev.preventDefault();
        applyVal(input.value);
        const nextCol = (colIdx + 1) % cell.columns.length;
        const nextRow = nextCol === 0 ? rowIdx + 1 : rowIdx;
        this.closeTableCellEditor();
        if (nextRow < cell.rows.length) {
          const nextX =
            nextCol === 0
              ? hit.x - colIdx * hit.width
              : hit.x + hit.width;
          const nextY = nextCol === 0 ? hit.y + hit.height : hit.y;
          this.openTableCellEditor(cellId, nextRow, nextCol, {
            ...hit,
            rowIdx: nextRow,
            colIdx: nextCol,
            x: nextX,
            y: nextY,
          });
        }
        this.scheduleDraw(true);
      }
    });
    input.addEventListener("blur", () => {
      if (this.tableEditEl === input) {
        this.closeTableCellEditor();
        this.scheduleDraw(true);
      }
    });
  }

  private openTexCalculatorBar(cellId: string, lineIndex: number): void {
    this.closeTexCalculatorBar(true);
    const cell = this.spec.cells.find((c) => c.id === cellId);
    if (!cell || cell.kind !== "tex_calculator") return;
    const line = cell.lines[lineIndex];
    if (!line || !line.editable) return;

    const bar = document.createElement("div");
    bar.className = "fx-calc-bar";
    bar.dataset.cellId = cellId;

    if (line.default) {
      const pref = document.createElement("span");
      pref.className = "fx-calc-prefix";
      pref.textContent = line.default;
      bar.appendChild(pref);
    }

    const input = document.createElement("input");
    input.type = "text";
    input.className = "fx-calc-input";
    input.value = line.edited;
    input.placeholder = line.default ? "type expression…" : "e.g. f(3) =  or  5 + 2 =";
    bar.appendChild(input);

    const okBtn = document.createElement("button");
    okBtn.type = "button";
    okBtn.className = "fx-calc-ok";
    okBtn.textContent = "↵";
    okBtn.title = "Commit (Enter)";
    bar.appendChild(okBtn);

    const syncLive = (committed: boolean): void => {
      line.edited = input.value;
      for (const ln of cell.lines) ln.committed = committed;
      recomputeTexCalculatorCell(cell, true);
      this.cellCache.clear();
      this.scheduleDraw(true);
    };

    input.addEventListener("input", () => syncLive(false));
    input.addEventListener("keydown", (ev) => {
      ev.stopPropagation();
      if (ev.key === "Enter") {
        ev.preventDefault();
        syncLive(true);
        this.closeTexCalculatorBar(true);
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        this.closeTexCalculatorBar(true);
      }
    });
    input.addEventListener("keyup", (ev) => ev.stopPropagation());
    input.addEventListener("keypress", (ev) => ev.stopPropagation());
    okBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      syncLive(true);
      this.closeTexCalculatorBar(true);
    });
    bar.addEventListener("pointerdown", (ev) => ev.stopPropagation());

    this.root.appendChild(bar);
    this.calcBarEl = bar;
    window.setTimeout(() => {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }, 0);
  }

  private showToast(text: string): void {
    this.toastEl.textContent = text;
    this.toastEl.classList.add("fx-visible");
    window.setTimeout(() => {
      this.toastEl.classList.remove("fx-visible");
    }, 2200);
  }

  private connectWebSocket(wsUrl: string): void {
    try {
      const ws = new WebSocket(wsUrl);
      this.ws = ws;

      ws.addEventListener("open", () => {
        this.wsConnected = true;
      });

      ws.addEventListener("message", (ev) => {
        try {
          const msg = JSON.parse(String(ev.data)) as ServerMessage;
          if (msg.type === "snapshot") {
            this.spec = parseFigureSpec(msg.spec);
            this.prepareBackgroundImage();
            this.scheduleDraw(true);
          } else if (msg.type === "tick") {
            applyTickMessage(this.spec, msg);
            preloadCellImages(this.spec.cells, () => {
              this.cellCache.clear();
              this.scheduleDraw(true);
            });
            this.scheduleDraw(false);
          } else if (msg.type === "state") {
            this.setPlaying(msg.playing, false);
          } else if (msg.type === "capture_saved") {
            this.showToast(`Enregistré : ${msg.path}`);
          }
        } catch {
          // Ignore malformed message
        }
      });

      ws.addEventListener("close", () => {
        this.wsConnected = false;
      });
    } catch {
      this.wsConnected = false;
    }
  }

  private updateOfflineFrames(elapsedSec: number): void {
    if (this.wsConnected) return;
    for (const cell of this.spec.cells) {
      if (!cell.dynamic) continue;
      applyCellOfflineFrame(cell, elapsedSec, this.spec.fps);
    }
  }

  private scheduleDraw(fullPaint = false): void {
    this.dirty = true;
    if (fullPaint) this.fullPaintNeeded = true;
    this.ensureLoopRunning();
  }

  private ensureLoopRunning(): void {
    if (this.rafId !== null) return;
    this.lastFramePerfTime = performance.now();

    const step = (now: number): void => {
      this.rafId = null;
      this.dirty = false;
      const dt = Math.min(0.05, Math.max(0.001, (now - this.lastFramePerfTime) / 1000));
      this.lastFramePerfTime = now;

      const elapsed = this.playing
        ? this.pausedElapsed + (now - this.startPerfTime) / 1000
        : this.pausedElapsed;

      if (this.hoverAnimating) {
        this.fullPaintNeeded = true;
        const ids = this.spec.cells.map((c) => c.id);
        this.hoverAnimating = stepHoverMap(
          this.hoverProgress,
          ids,
          this.hoveredCellId,
          dt,
          this.spec.theme.hover_ms,
        );
      }

      const offlineAnimating =
        this.spec.dynamic && this.playing && !this.wsConnected;
      if (offlineAnimating) {
        this.updateOfflineFrames(elapsed);
      }

      const autoScrolling = stepAxis2DAutoScrolls();
      const legendAnim = stepLegendTransitions(dt);
      if (legendAnim) {
        this.cellCache.clear();
      }
      const camAnim =
        isAnyField2DCameraAnimating() ||
        isAnyHexIconZoomAnimating() ||
        autoScrolling ||
        legendAnim;
      if (camAnim) {
        this.fullPaintNeeded = true;
      }
      const canPartial =
        !this.fullPaintNeeded &&
        !this.hoverAnimating &&
        !camAnim &&
        this.hoveredCellId === null;
      this.drawNow(elapsed, canPartial);
      this.fullPaintNeeded = false;

      const texLinkUpdated = consumeTexHoverChanged() || consumeTableHoverChanged();
      if (texLinkUpdated) {
        this.cellCache.clear();
        this.fullPaintNeeded = true;
      }

      if (
        this.hoverAnimating ||
        offlineAnimating ||
        this.dirty ||
        texLinkUpdated ||
        legendAnim ||
        isAnyLegendTransitioning() ||
        isAnyAxis2DAutoScrolling() ||
        isAnyChartAnimating()
      ) {
        this.rafId = window.requestAnimationFrame(step);
      }
    };

    this.rafId = window.requestAnimationFrame(step);
  }

  public setThemeOverride(
    override: (Partial<ThemeSpec> & { name?: string }) | null,
  ): void {
    this.mountOpts.themeOverride = override ?? undefined;
    this.spec.theme = override ? resolveTheme(override) : this.baseTheme;
    this.prepareBackgroundImage();
    this.scheduleDraw(true);
  }

  public setSpec(rawSpec: unknown): void {
    this.spec = parseFigureSpec(rawSpec);
    this.baseTheme = this.spec.theme;
    if (this.mountOpts.themeOverride) {
      this.spec.theme = resolveTheme(this.mountOpts.themeOverride);
    } else if (this.mountOpts.noBg || this.mountOpts.frameless) {
      this.spec.theme = resolveTheme({
        ...this.baseTheme,
        no_bg: true,
        ...(this.mountOpts.frameless ? { frameless: true } : {}),
      });
    }
    this.prepareBackgroundImage();
    this.scheduleDraw(true);
  }

  public getSpec(): FigureSpec {
    return this.spec;
  }

  public restartAnimation(autoPlay = true): void {
    this.pausedElapsed = 0;
    this.startPerfTime = performance.now();
    this.updateOfflineFrames(0);
    this.setPlaying(autoPlay, false);
    this.refreshLayout();
  }

  public setPaused(paused: boolean): void {
    this.setPlaying(!paused, false);
  }

  public refreshLayout(): void {
    const cw = this.root.clientWidth;
    const ch = this.root.clientHeight;
    const rect = this.root.getBoundingClientRect();
    if (cw > 0 && ch > 0) {
      this.cachedWidth = cw;
      this.cachedHeight = ch;
      if (rect.width > 0) {
        this.cssScale = rect.width / cw;
      }
    } else if (rect.width > 0 && rect.height > 0) {
      this.cachedWidth = rect.width;
      this.cachedHeight = rect.height;
      this.cssScale = 1;
    }
    this.scheduleDraw(true);
  }

  public draw(elapsed = 0): void {
    this.fullPaintNeeded = true;
    this.drawNow(elapsed, false);
    this.fullPaintNeeded = false;
  }

  private drawNow(elapsed = 0, partialDynamicOnly = false): void {
    if (this.cachedWidth <= 0 || this.cachedHeight <= 0) {
      const cw = this.root.clientWidth;
      const ch = this.root.clientHeight;
      const rect = this.root.getBoundingClientRect();
      if (cw > 0 && ch > 0) {
        this.cachedWidth = cw;
        this.cachedHeight = ch;
        if (rect.width > 0) {
          this.cssScale = rect.width / cw;
        }
      } else {
        this.cachedWidth = rect.width;
        this.cachedHeight = rect.height;
      }
    }
    const logicalW = Math.max(160, this.cachedWidth || this.spec.size[0]);
    const logicalH = Math.max(120, this.cachedHeight || this.spec.size[1]);
    const rawDpr = (window.devicePixelRatio || 1) * Math.max(1, this.cssScale);
    // Use native 1:1 DPR on large QHD/4K windows (>1.2 MP) so software-rasterized WebKit2GTK stays locked at 60 FPS
    const dpr =
      logicalW * logicalH > 1_200_000 ? 1 : Math.min(2.25, rawDpr);

    const targetW = Math.round(logicalW * dpr);
    const targetH = Math.round(logicalH * dpr);
    let forceFull = !partialDynamicOnly;
    if (this.canvas.width !== targetW || this.canvas.height !== targetH) {
      this.canvas.width = targetW;
      this.canvas.height = targetH;
      this.cellCache.clear();
      forceFull = true;
    }

    if (!this.bgCache && typeof document !== "undefined") {
      this.bgCache = {
        canvas: document.createElement("canvas"),
        key: "",
      };
    }

    this.rects = renderFigureToCanvas(this.ctx, logicalW, logicalH, dpr, {
      spec: this.spec,
      viewport: this.viewport,
      hoverProgress: this.hoverProgress,
      pointerWorld: this.pointerWorld,
      playing: this.playing,
      elapsedSeconds: elapsed,
      bgImage: this.bgImage,
      bgCache: this.bgCache,
      cellCache: this.cellCache,
      partialDynamicOnly: !forceFull,
    });
    syncDynamicImageBars(
      this.root,
      this.spec.cells,
      this.rects,
      this.viewport,
      () => {
        this.cellCache.clear();
        this.scheduleDraw(true);
      },
    );
  }

  public destroy(): void {
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    this.resizeObserver?.disconnect();
    this.ws?.close();
  }
}
