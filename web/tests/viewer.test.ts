import { describe, expect, it } from "vitest";
import {
  resolveTheme,
  resolveCellStyle,
  SLIDEV_DARK_THEME,
  SLIDEV_LIGHT_THEME,
  resolveSlidevTheme,
  lerpRgba,
  stepHoverMap,
  smoothstep,
} from "../src/themes";
import { mapClientToLocalCanvas } from "../src/viewer";
import {
  computeGridRects,
  createInitialViewport,
  panViewport,
  screenToWorld,
  worldToScreen,
  zoomViewportAt,
  hitTestCell,
} from "../src/layout";
import { parseFigureSpec, applyTickMessage, formatNumberValue } from "../src/protocol";
import {
  buildTaperedAccentSvgPath,
  computeFigureUiScale,
  TOOLBAR_ICONS,
} from "../src/renderer";
import { computeCardUiScale } from "../src/charts/base";
import {
  clusterScatterPoints,
  findNearestScatterCluster,
} from "../src/charts/scatter";
import { renderBlockDigits } from "../src/text_digits";
import {
  addTableColumn,
  addTableRow,
  deleteTableRow,
  editTableCellValue,
  fitTableCurveClient,
  getLiveTableColumn,
  loadCsvIntoTable,
  sortTableByColumn,
  syncLiveTable,
} from "../src/charts/table";
import {
  clearStickyHoverTarget,
  clickLegendItem,
  getLegendItemVisibility,
  hasActiveLegendFilter,
  hitTestLegendItem,
  isAnyLegendTransitioning,
  isLegendItemHidden,
  registerLegendHitBoxes,
  resetAllLegendFilters,
  stepLegendTransitions,
  computeAxis2DBounds,
  computeAxisTicks,
  computeNiceTicks,
  findNearestPlotPoint,
  lightenHex,
  resolveStickyHoverTarget,
} from "../src/charts/axis2d";
import {
  computePlacedCanvasBars,
  stepBarRaceSlots,
} from "../src/charts/bar";
import { computeStemBounds } from "../src/charts/stem";
import { buildStepGeometry, computeStepBounds } from "../src/charts/step";
import { buildFillBetweenPolygons, computeStackedBands } from "../src/charts/plot";
import {
  computeExternalCircleTangents,
  computeFittedImageRect,
  resolveLoupeScreenGeometry,
} from "../src/charts/image";
import {
  computeClosedCatmullBeziers,
  radarPolarXY,
  radarSlotToDeg,
} from "../src/charts/radar";
import {
  clipRayFromNode,
  computeEdgeCurveGeometry,
  evalQuadBezier,
} from "../src/charts/node_graph";
import { iterColormeshCells } from "../src/charts/colormesh";
import { computeMatrixSquareLayout } from "../src/charts/matrix";
import { computeSparseLayout } from "../src/charts/sparse";
import { sampleContourBilinear } from "../src/charts/contour";
import { computeQuiverArrowGeom } from "../src/charts/quiver";
import { sampleStreamplotVelocity } from "../src/charts/streamplot";
import {
  computeBackCorner,
  lambertShadeFactor,
  projectSpace3DPoint,
} from "../src/charts/space3d";
import { sampleTricontourBarycentric } from "../src/charts/tricontour";
import {
  getTriplotMathZoomState,
  getTriplotZoomFactor,
  resetAllTriplotMathZooms,
  subdivideVisibleTriangles,
  zoomTriplotMathAt,
} from "../src/charts/triplot";
import {
  computeSphereViewport as computeSphereVpTest,
  getField2DCameraState as getCamTest,
  orbitField2DCamera as orbitCamTest,
  projectSpherePoint as projSphereTest,
  resetAllField2DCameras as resetCamsTest,
  unprojectSpherePoint as unprojSphereTest,
} from "../src/charts/field2d";
import {
  projectFieldPoint3D,
  sampleFieldColormap,
  toggleField2DCamera,
  orbitField2DCamera,
  getField2DCameraState,
  resetAllField2DCameras,
} from "../src/charts/field2d";
import { computeHistBounds } from "../src/charts/hist";
import { stepHexIconZoom, resetHexIconZoomState } from "../src/charts/hexbin";
import { CHART_REGISTRY, applyCellOfflineFrame } from "../src/charts/registry";
import { pointInRing } from "../src/charts/geomap";

describe("Fluxio TypeScript Viewer Core, Variants & Customization", () => {
  it("resolves built-in themes and adaptive translucent card veil", () => {
    const dark = resolveTheme({ name: "dark" });
    expect(dark.background).toBe("#0b1120");
    expect(dark.surface.toLowerCase()).toBe("#ffffff");
    expect(dark.variant).toBe("classic");

    const ppt = resolveTheme({
      name: "presentation",
      accent: "#e11d48",
      transparent: true,
    });
    expect(ppt.name).toBe("presentation");
    expect(ppt.surface.toLowerCase()).toBe("#0f172a");
    expect(ppt.accent).toBe("#e11d48");
    expect(ppt.transparent).toBe(true);
  });

  it("supports classic, reverse, and text variants in global and per-cell cascade", () => {
    const theme = resolveTheme({
      name: "dark",
      accent: "#2563eb",
      accent_side: "left",
      radius: 16,
    });

    const revCell = resolveCellStyle(theme, {
      variant: "reverse",
      accent: "#dc2626",
    });
    expect(revCell.variant).toBe("reverse");
    expect(revCell.accent).toBe("#dc2626");
    // Reverse defaults to ~0.90 text_opacity when not explicitly specified
    expect(revCell.text_opacity).toBeCloseTo(0.9, 2);

    const brightRev = resolveCellStyle(theme, {
      variant: "reverse",
      accent: "#fde047", // Bright yellow -> dark contrast ink!
      text_opacity: 0.85,
    });
    expect(brightRev.reverse_ink).toBe("#090d16");
    expect(brightRev.text_opacity).toBeCloseTo(0.85, 3);

    const textTheme = resolveTheme({ variant: "text" });
    expect(textTheme.variant).toBe("text");
  });

  it("renders 3-row btop-style Unicode block digits cleanly", () => {
    const lines = renderBlockDigits("42.5");
    expect(lines).not.toBeNull();
    expect(lines).toHaveLength(3);
    expect(lines![0]!.length).toBe(lines![1]!.length);
    expect(lines![1]!.length).toBe(lines![2]!.length);
    expect(lines!.join("")).toMatch(/[█▀▄]/);
  });

  it("interpolates hover border progressively without popping", () => {
    const progress = new Map<string, number>();
    const active1 = stepHoverMap(progress, ["c0", "c1"], "c0", 0.05, 200);
    expect(active1).toBe(true);
    const pMid = progress.get("c0") ?? 0;
    expect(pMid).toBeGreaterThan(0.15);
    expect(pMid).toBeLessThan(0.45);
    expect(smoothstep(pMid)).toBeGreaterThan(0.05);
    expect(lerpRgba("#ffffff", 0.16, "#38bdf8", 1.0, 0.5)).toContain("0.58");

    stepHoverMap(progress, ["c0", "c1"], "c0", 0.25, 200);
    expect(stepHoverMap(progress, ["c0", "c1"], "c0", 0.016, 200)).toBe(false);
  });

  it("builds CSS-like tapered crescent paths and clean Material SVG toolbar icons", () => {
    const rect = { id: "c0", x: 10, y: 20, width: 200, height: 120 };
    for (const side of ["left", "right", "top", "bottom"] as const) {
      const d = buildTaperedAccentSvgPath(rect, 20, side, 6);
      expect(d.match(/Z/g)?.length).toBe(2);
    }
    expect(buildTaperedAccentSvgPath(rect, 20, "none", 6)).toBe("");
    for (const svg of Object.values(TOOLBAR_ICONS)) {
      expect(svg).toContain("<svg");
    }
  });

  it("computes grid cell rectangles, viewport transforms, and parses FigureSpec", () => {
    const rects = computeGridRects({
      width: 1000,
      height: 600,
      rows: 2,
      cols: 2,
      padding: 20,
      gap: 10,
      headerHeight: 50,
      cells: [
        { id: "c0", row: 0, col: 0, row_span: 1, col_span: 2 },
        { id: "c1", row: 1, col: 0, row_span: 1, col_span: 1 },
        { id: "c2", row: 1, col: 1, row_span: 1, col_span: 1 },
      ],
    });
    expect(rects[0]!.width).toBeCloseTo(960, 3);

    let vp = createInitialViewport();
    vp = zoomViewportAt(vp, 2.0, 400, 300);
    vp = panViewport(vp, 50, -30);
    const screenPt = worldToScreen(vp, 100, 200);
    expect(screenToWorld(vp, screenPt.x, screenPt.y).x).toBeCloseTo(100, 5);
    expect(hitTestCell(rects, vp, worldToScreen(vp, 120, 90).x, worldToScreen(vp, 120, 90).y)).toBe("c0");

    const spec = parseFigureSpec({
      version: "0.1",
      id: "fig_1",
      title: "Corporate",
      rows: 1,
      cols: 1,
      size: [800, 450],
      fps: 20,
      dynamic: true,
      theme: { name: "dark", variant: "reverse" },
      cells: [
        {
          id: "c_0_0",
          row: 0,
          col: 0,
          row_span: 1,
          col_span: 1,
          kind: "number",
          label: "KPI",
          value: 42,
          formatted: "42.0",
          unit: "%",
          precision: 1,
          prefix: "",
          style: { accent_side: "left", accent: "#f59e0b" },
          dynamic: true,
        },
      ],
    });
    expect(spec.theme.variant).toBe("reverse");
    applyTickMessage(spec, {
      type: "tick",
      t: 0.5,
      updates: [{ id: "c_0_0", value: 77.25, formatted: "77.2" }],
    });
    expect(spec.cells[0]?.kind === "number" && spec.cells[0].value).toBe(77.25);
    expect(formatNumberValue(12.3456, 2, "$")).toBe("$12.35");
  });

  it("computes nice Axis2D ticks, parses Plot specs, and snaps hover tooltips", () => {
    const ticks = computeNiceTicks(2, 98, 5);
    expect(ticks.length).toBeGreaterThanOrEqual(3);
    expect(ticks[0]!).toBeLessThanOrEqual(2);
    expect(ticks[ticks.length - 1]!).toBeGreaterThanOrEqual(98);

    const plotSpec = parseFigureSpec({
      version: "0.1",
      id: "fig_plot",
      title: "Plot Test",
      rows: 1,
      cols: 1,
      size: [800, 450],
      fps: 24,
      dynamic: true,
      theme: { name: "dark" },
      cells: [
        {
          id: "p_0_0",
          row: 0,
          col: 0,
          row_span: 1,
          col_span: 1,
          kind: "plot",
          label: "Courbe",
          xlabel: "Temps",
          ylabel: "Valeur",
          grid: true,
          legend: true,
          dynamic: true,
          series: [
            {
              label: "S1",
              x: [0, 1, 2],
              y: [10, 20, 15],
              color: "#38bdf8",
              linewidth: 2.4,
              linestyle: "solid",
              marker: "circle",
              fill_alpha: 0.12,
            },
          ],
        },
      ],
    });

    const pCell = plotSpec.cells[0]!;
    expect(pCell.kind).toBe("plot");

    applyTickMessage(plotSpec, {
      type: "tick",
      t: 1.0,
      updates: [
        {
          id: "p_0_0",
          series_data: [{ x: [1, 2, 3], y: [20, 15, 35] }],
        },
      ],
    });
    if (pCell.kind === "plot") {
      expect(pCell.series[0]?.y).toEqual([20, 15, 35]);
      const nearest = findNearestPlotPoint(
        pCell,
        { x: 50, y: 50, width: 400, height: 200 },
        { xMin: 1, xMax: 3, yMin: 10, yMax: 40 },
        250, // midpoint X -> x = 2 -> y = 15
        160,
      );
      expect(nearest).not.toBeNull();
      expect(nearest!.dataX).toBe(2);
      expect(nearest!.dataY).toBe(15);
    }

    // Explicit xmin/xmax + xstep=2 & partial ymin=0
    const steppedBounds = computeAxis2DBounds(
      [{ x: [0, 5, 10], y: [15, 65, 40] }],
      null,
      null,
      0,
      10,
      0,
      null,
    );
    expect(steppedBounds.xMin).toBe(0);
    expect(steppedBounds.xMax).toBe(10);
    expect(steppedBounds.yMin).toBe(0);
    expect(steppedBounds.yMax).toBeGreaterThan(65);
    expect(computeAxisTicks(0, 10, 5, 2, 0)).toEqual([0, 2, 4, 6, 8, 10]);

    // Responsive typography scale stays 1.0 on normal windows and scales smoothly on QHD/4K
    expect(computeFigureUiScale(900, 520)).toBe(1.0);
    expect(computeFigureUiScale(2560, 1440)).toBeGreaterThan(1.7);
    expect(computeCardUiScale(420, 260)).toBe(1.0);
    expect(computeCardUiScale(1800, 900)).toBeGreaterThan(1.7);
  });

  it("parses Scatter specs, normalizes 6 marker shapes, and fuses overlapping points into radial clusters", () => {
    const scatSpec = parseFigureSpec({
      version: "0.1",
      id: "fig_scat",
      title: "Scatter Test",
      rows: 1,
      cols: 1,
      size: [800, 450],
      fps: 60,
      dynamic: false,
      theme: { name: "dark" },
      cells: [
        {
          id: "s_0_0",
          row: 0,
          col: 0,
          row_span: 1,
          col_span: 1,
          kind: "scatter",
          label: "Fusion",
          xlabel: "X",
          ylabel: "Y",
          merge_overlaps: true,
          series: [
            {
              label: "Cluster",
              x: [2, 2, 2, 2, 6],
              y: [3, 3, 3, 3, 7],
              sizes: [10, 12, 10, 14, 8],
              colors: ["#38bdf8", "#f97316", "#22c55e", "#ef4444", "#a855f7"],
              markers: ["o", "d", "+", "x", "s"],
              marker: "o",
              alpha: 0.9,
            },
          ],
        },
      ],
    });

    const sCell = scatSpec.cells[0]!;
    expect(sCell.kind).toBe("scatter");
    if (sCell.kind === "scatter") {
      expect(sCell.series[0]!.markers).toEqual([
        "circle",
        "diamond",
        "plus",
        "cross",
        "square",
      ]);
      const cs = resolveCellStyle(scatSpec.theme, null, null);
      const area = { x: 60, y: 60, width: 400, height: 240 };
      const bounds = { xMin: 0, xMax: 10, yMin: 0, yMax: 10 };
      const clusters = clusterScatterPoints(sCell, cs, area, bounds, 1.0);
      // 4 points at (2, 3) fuse into 1 cluster of 4 slices, plus 1 singleton at (6, 7)
      expect(clusters.length).toBe(2);
      expect(clusters[0]!.length).toBe(4);
      expect(clusters[1]!.length).toBe(1);

      const hit = findNearestScatterCluster(
        clusters,
        area,
        clusters[0]![0]!.canvasX + 3,
        clusters[0]![0]!.canvasY - 2,
      );
      expect(hit).not.toBeNull();
      expect(hit!.length).toBe(4);
    }
  });

  it("parses deduplicated fx.Icon specs and clusters custom SVG icon markers", () => {
    const iconSpecFig = parseFigureSpec({
      version: "0.1",
      id: "fig_icons",
      title: "Fast-Food Icons",
      rows: 1,
      cols: 1,
      size: [800, 450],
      fps: 60,
      dynamic: false,
      theme: { name: "dark" },
      icons: {
        icon_burger: {
          id: "icon_burger",
          kind: "svg",
          svg: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="#000"/></svg>',
          data_uri: "data:image/svg+xml;base64,PHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiPjwvc3ZnPg==",
          view_box: [0, 0, 24, 24],
          force_color: true,
          scale: 1.2,
          rotate: 0,
          opacity: 1.0,
          anchor: "center",
          badge: null,
          symbol: "🍔",
        },
        icon_pizza: {
          id: "icon_pizza",
          kind: "svg",
          svg: '<svg viewBox="0 0 24 24"><polygon points="12,2 22,20 2,20" fill="#000"/></svg>',
          data_uri: "data:image/svg+xml;base64,PHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiPjwvc3ZnPg==",
          view_box: [0, 0, 24, 24],
          force_color: "#ef4444",
          scale: 1.1,
          rotate: 15,
          opacity: 0.95,
          anchor: "bottom",
          badge: "#ffffff",
          symbol: "🍕",
        },
      },
      cells: [
        {
          id: "s_ic",
          row: 0,
          col: 0,
          row_span: 1,
          col_span: 1,
          kind: "scatter",
          label: "Burger vs Pizza",
          merge_overlaps: true,
          series: [
            {
              label: "Restaurants",
              x: [3, 3, 7],
              y: [4, 4, 8],
              sizes: [12, 12, 14],
              colors: ["#f97316", "#eab308", "#22c55e"],
              markers: ["icon_burger", "icon_pizza", "icon_burger"],
              marker: "icon_burger",
              alpha: 0.95,
            },
          ],
        },
      ],
    });

    expect(Object.keys(iconSpecFig.icons)).toEqual(["icon_burger", "icon_pizza"]);
    expect(iconSpecFig.icons["icon_burger"]!.force_color).toBe(true);
    expect(iconSpecFig.icons["icon_pizza"]!.force_color).toBe("#ef4444");
    expect(iconSpecFig.icons["icon_pizza"]!.anchor).toBe("bottom");
    expect(iconSpecFig.icons["icon_pizza"]!.badge).toBe("#ffffff");

    const cell = iconSpecFig.cells[0]!;
    expect(cell.kind).toBe("scatter");
    if (cell.kind === "scatter") {
      expect(cell.series[0]!.markers).toEqual([
        "icon_burger",
        "icon_pizza",
        "icon_burger",
      ]);
      const cs = resolveCellStyle(iconSpecFig.theme, null, null);
      const area = { x: 60, y: 60, width: 400, height: 240 };
      const bounds = { xMin: 0, xMax: 10, yMin: 0, yMax: 10 };
      const clusters = clusterScatterPoints(
        cell,
        cs,
        area,
        bounds,
        1.0,
        1.6,
        iconSpecFig.icons,
      );
      expect(clusters.length).toBe(2);
      expect(clusters[0]!.length).toBe(2);
      expect(clusters[0]![0]!.icon?.id).toBe("icon_burger");
      expect(clusters[0]![1]!.icon?.id).toBe("icon_pizza");
      // Pizza has fixed force_color="#ef4444", while Burger tints to point color "#f97316"
      expect(clusters[0]![0]!.color).toBe("#f97316");
      expect(clusters[0]![1]!.color).toBe("#ef4444");
    }
  });

  it("parses Axis2D thresholds (lines, bands, polygons, declarative zones) on Plot & Scatter", () => {
    const thFig = parseFigureSpec({
      version: "0.1",
      id: "fig_th",
      title: "Thresholds Test",
      rows: 1,
      cols: 2,
      size: [900, 420],
      fps: 60,
      dynamic: false,
      theme: { name: "dark" },
      cells: [
        {
          id: "p_0",
          row: 0,
          col: 0,
          row_span: 1,
          col_span: 1,
          kind: "plot",
          label: "Plot With Threshold",
          series: [{ label: "S1", x: [0, 5], y: [20, 90] }],
          thresholds: [
            {
              label: "Critical > 80",
              in_legend: true,
              color: "#ef4444",
              linestyle: "dashed",
              linewidth: 1.8,
              alpha: 0.9,
              fill_alpha: 0.14,
              fill_polygons: [
                [
                  [0, 80],
                  [5, 80],
                  [5, 100],
                  [0, 100],
                ],
              ],
              contour_lines: [
                [
                  [0, 80],
                  [5, 80],
                ],
              ],
              label_anchor: [4.8, 80],
            },
          ],
        },
        {
          id: "s_1",
          row: 0,
          col: 1,
          row_span: 1,
          col_span: 1,
          kind: "scatter",
          label: "Scatter With Zone",
          series: [{ label: "Pts", x: [1, 4], y: [2, 6], sizes: [8, 8], colors: [null, null], markers: ["o", "s"], marker: "o", alpha: 0.9 }],
          thresholds: [
            {
              label: "Safe Zone",
              in_legend: false,
              color: "#22c55e",
              linestyle: "solid",
              linewidth: 1.6,
              alpha: 0.85,
              fill_alpha: 0.16,
              fill_polygons: [
                [
                  [1, 1],
                  [3, 1],
                  [3, 4],
                  [1, 4],
                ],
              ],
              contour_lines: [
                [
                  [1, 1],
                  [3, 1],
                  [3, 4],
                  [1, 4],
                  [1, 1],
                ],
              ],
              label_anchor: [2, 4],
            },
          ],
        },
      ],
    });

    const pCell = thFig.cells[0]!;
    const sCell = thFig.cells[1]!;
    expect(pCell.kind).toBe("plot");
    expect(sCell.kind).toBe("scatter");
    if (pCell.kind === "plot" && sCell.kind === "scatter") {
      expect(pCell.thresholds.length).toBe(1);
      expect(pCell.thresholds[0]!.label).toBe("Critical > 80");
      expect(pCell.thresholds[0]!.in_legend).toBe(true);
      expect(pCell.thresholds[0]!.fill_polygons[0]!.length).toBe(4);
      expect(sCell.thresholds.length).toBe(1);
      expect(sCell.thresholds[0]!.contour_lines[0]!.length).toBe(5);
    }
  });

  it("parses unified Bar specs (vertical & horizontal, grouped/stacked/percent, icons & values)", () => {
    const barFig = parseFigureSpec({
      version: "0.1",
      id: "fig_bar",
      title: "Bar & Barh Test",
      rows: 1,
      cols: 2,
      size: [920, 420],
      fps: 60,
      dynamic: false,
      theme: { name: "dark" },
      icons: {
        icon_ai: {
          id: "icon_ai",
          kind: "svg",
          svg: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" fill="#38bdf8"/></svg>',
          data_uri: "data:image/svg+xml;base64,PHN2ZyB2aWV3Qm94PSIwIDAgMjQgMjQiPjwvc3ZnPg==",
          view_box: [0, 0, 24, 24],
          force_color: false,
          scale: 1,
          rotate: 0,
          opacity: 1,
          anchor: "bottom",
          badge: "#ffffff",
          symbol: "🤖",
        },
      },
      cells: [
        {
          id: "b_v",
          row: 0,
          col: 0,
          row_span: 1,
          col_span: 1,
          kind: "bar",
          orientation: "v",
          mode: "grouped",
          categories: ["Gemini", "Claude"],
          bar_width: 0.72,
          bar_radius: 6,
          show_values: true,
          unit: "%",
          precision: 1,
          series: [
            {
              label: "MMLU",
              values: [92.6, 89.4],
              colors: ["#38bdf8", "#f97316"],
              icons: ["icon_ai", "icon_ai"],
              color: null,
              icon: "icon_ai",
              alpha: 0.92,
            },
          ],
        },
        {
          id: "b_h",
          row: 0,
          col: 1,
          row_span: 1,
          col_span: 1,
          kind: "bar",
          orientation: "h",
          mode: "percent",
          categories: ["Paris", "Lyon"],
          bar_width: 0.75,
          bar_radius: 5,
          show_values: false,
          unit: "%",
          precision: 0,
          series: [
            { label: "Burger", values: [60, 40], colors: [null, null], icons: [null, null], color: "#f97316", icon: null, alpha: 0.9 },
            { label: "Pizza", values: [40, 60], colors: [null, null], icons: [null, null], color: "#ef4444", icon: null, alpha: 0.9 },
          ],
        },
      ],
    });

    const c0 = barFig.cells[0]!;
    const c1 = barFig.cells[1]!;
    expect(c0.kind).toBe("bar");
    expect(c1.kind).toBe("bar");
    if (c0.kind === "bar" && c1.kind === "bar") {
      expect(c0.orientation).toBe("v");
      expect(c0.mode).toBe("grouped");
      expect(c0.categories).toEqual(["Gemini", "Claude"]);
      expect(c0.show_values).toBe(true);
      expect(c0.series[0]!.icons).toEqual(["icon_ai", "icon_ai"]);
      expect(c1.orientation).toBe("h");
      expect(c1.mode).toBe("percent");
      expect(c1.series.length).toBe(2);
    }
  });

  it("supports Bar waterfall bridges, floating base, track, gradient, and smooth race slot interpolation", () => {
    const wfFig = parseFigureSpec({
      version: "0.1",
      id: "fig_wf",
      rows: 1,
      cols: 1,
      size: [840, 420],
      fps: 60,
      dynamic: true,
      theme: { name: "dark" },
      cells: [
        {
          id: "b_wf",
          row: 0,
          col: 0,
          row_span: 1,
          col_span: 1,
          kind: "bar",
          orientation: "v",
          mode: "waterfall",
          categories: ["Start", "Gain", "Cost", "Net"],
          sort: "desc",
          track: 200,
          gradient: true,
          show_values: true,
          unit: " k€",
          series: [
            {
              label: "Bridge",
              values: [100, 50, -30, 0],
              bases: [0, 0, 0, 0],
              totals: [false, false, false, true],
              colors: [null, null, null, null],
              icons: [null, null, null, null],
              color: null,
              icon: null,
              alpha: 0.92,
            },
          ],
        },
      ],
    });

    const wfCell = wfFig.cells[0]!;
    expect(wfCell.kind).toBe("bar");
    if (wfCell.kind === "bar") {
      expect(wfCell.mode).toBe("waterfall");
      expect(wfCell.sort).toBe("desc");
      expect(wfCell.track).toBe(200);
      expect(wfCell.gradient).toBe(true);
      const cs = resolveCellStyle(wfFig.theme, null, null);
      const placed = computePlacedCanvasBars(wfCell, cs, {});
      expect(placed.length).toBe(4);
      expect([placed[0]!.valV0, placed[0]!.valV1]).toEqual([0, 100]);
      expect([placed[1]!.valV0, placed[1]!.valV1]).toEqual([100, 150]);
      expect([placed[2]!.valV0, placed[2]!.valV1]).toEqual([150, 120]);
      expect([placed[3]!.valV0, placed[3]!.valV1]).toEqual([0, 120]);

      // Smooth Bar Chart Race slot interpolation across rank swap
      const s0 = stepBarRaceSlots("race_1", ["Alpha", "Beta"], "h", 1000);
      expect(s0.slots.get("Alpha")).toBe(1);
      expect(s0.slots.get("Beta")).toBe(0);

      // Beta overtakes Alpha 60ms later -> smoothly partway between 0 and 1!
      const s1 = stepBarRaceSlots("race_1", ["Beta", "Alpha"], "h", 1060);
      expect(s1.animating).toBe(true);
      expect(s1.slots.get("Beta")!).toBeGreaterThan(0.1);
      expect(s1.slots.get("Beta")!).toBeLessThan(0.95);
    }
  });

  it("parses Stem specs (numeric & categorical lollipop, baseline, orientation, and bounds)", () => {
    const stemFig = parseFigureSpec({
      version: "0.1",
      id: "fig_stem",
      rows: 1,
      cols: 2,
      size: [920, 420],
      fps: 60,
      dynamic: false,
      theme: { name: "dark" },
      cells: [
        {
          id: "st_num",
          row: 0,
          col: 0,
          row_span: 1,
          col_span: 1,
          kind: "stem",
          orientation: "v",
          baseline: 0.5,
          sort: null,
          categories: null,
          show_values: false,
          series: [
            {
              label: "Impulse",
              x: [0, 1, 2],
              y: [1.5, -0.5, 2.0],
              sizes: [7, 7, 8],
              colors: ["#22c55e", "#ef4444", "#22c55e"],
              markers: ["o", "d", "^"],
              marker: "o",
              linestyle: "dashed",
              linewidth: 2,
            },
          ],
        },
        {
          id: "st_cat",
          row: 0,
          col: 1,
          row_span: 1,
          col_span: 1,
          kind: "stem",
          orientation: "h",
          baseline: 0,
          sort: "desc",
          categories: ["lr", "dropout"],
          show_values: true,
          series: [
            {
              label: "SHAP",
              x: [0, 1],
              y: [0.42, -0.28],
              sizes: [7, 7],
              colors: ["#22c55e", "#ef4444"],
              markers: ["circle", "circle"],
              marker: "circle",
              linestyle: "solid",
              linewidth: 2,
            },
          ],
        },
      ],
    });

    const cNum = stemFig.cells[0]!;
    const cCat = stemFig.cells[1]!;
    expect(cNum.kind).toBe("stem");
    expect(cCat.kind).toBe("stem");
    if (cNum.kind === "stem" && cCat.kind === "stem") {
      expect(cNum.baseline).toBe(0.5);
      expect(cNum.categories).toBeNull();
      expect(cNum.series[0]!.markers).toEqual(["circle", "diamond", "triangle"]);
      expect(cNum.series[0]!.linestyle).toBe("dashed");
      const bNum = computeStemBounds(cNum);
      expect(bNum.yMin).toBeLessThan(-0.5);
      expect(bNum.yMax).toBeGreaterThan(2.0);

      expect(cCat.orientation).toBe("h");
      expect(cCat.categories).toEqual(["lr", "dropout"]);
      expect(cCat.sort).toBe("desc");
    }
  });

  it("keeps animated tooltips locked onto a moving point until the cursor moves", () => {
    clearStickyHoverTarget("cell_anim");
    let framePoints = [
      { id: "A", x: 100, y: 100, val: 1.2 },
      { id: "B", x: 240, y: 180, val: -0.5 },
    ];
    const hitAt = (wx: number, wy: number) => {
      for (const p of framePoints) {
        if (Math.hypot(p.x - wx, p.y - wy) < 30) {
          return { id: p.id, target: p };
        }
      }
      return null;
    };
    const byId = (id: string) => framePoints.find((p) => p.id === id) ?? null;

    // 1. Cursor lands on point A at (105, 102)
    const t0 = resolveStickyHoverTarget("cell_anim", { x: 105, y: 102 }, hitAt, byId);
    expect(t0?.id).toBe("A");

    // 2. Point A animates 220px away while point B passes right under the stationary cursor!
    // Even with a 0.8px optical-mouse micro-jitter, tooltip stays glued to point A!
    framePoints = [
      { id: "A", x: 325, y: 260, val: 4.8 },
      { id: "B", x: 105, y: 102, val: -0.9 },
    ];
    const t1 = resolveStickyHoverTarget("cell_anim", { x: 105.6, y: 102.4 }, hitAt, byId);
    expect(t1?.id).toBe("A");
    expect(t1?.x).toBe(325);
    expect(t1?.val).toBe(4.8);

    // 3. User moves cursor (> 1.5px) into empty space at (160, 160) -> tooltip immediately disappears!
    const t2 = resolveStickyHoverTarget("cell_anim", { x: 160, y: 160 }, hitAt, byId);
    expect(t2).toBeNull();

    // 4. Point B flies right under the stationary cursor at (160, 160) -> catches B and tracks it!
    framePoints = [
      { id: "A", x: 340, y: 270, val: 5.1 },
      { id: "B", x: 162, y: 158, val: -1.1 },
    ];
    const t3 = resolveStickyHoverTarget("cell_anim", { x: 160, y: 160 }, hitAt, byId);
    expect(t3?.id).toBe("B");
  });

  it("parses unified Step and stairs specs and computes exact plateaus, risers and bounds", () => {
    const stepFig = parseFigureSpec({
      version: "0.1",
      id: "fig_step",
      rows: 1,
      cols: 2,
      cells: [
        {
          id: "c_step",
          row: 0,
          col: 0,
          kind: "step",
          orientation: "v",
          series: [
            {
              mode: "step",
              where: "post",
              label: "StepLR",
              x: [0, 10, 20],
              y: [0.1, 0.03, 0.01],
              riser_style: "dashed",
              fill: true,
              baseline: 0,
            },
          ],
        },
        {
          id: "c_stairs",
          row: 0,
          col: 1,
          kind: "step",
          orientation: "h",
          series: [
            {
              mode: "stairs",
              where: "post",
              label: "Bins",
              x: [0, 25, 60, 100],
              y: [12, 38, 19],
              fill: true,
              baseline: 0,
            },
          ],
        },
      ],
    });

    const cStep = stepFig.cells[0]!;
    const cStairs = stepFig.cells[1]!;
    expect(cStep.kind).toBe("step");
    expect(cStairs.kind).toBe("step");

    if (cStep.kind === "step" && cStairs.kind === "step") {
      expect(cStep.series[0]!.where).toBe("post");
      expect(cStep.series[0]!.riser_style).toBe("dashed");
      const geomStep = buildStepGeometry(
        cStep.series[0]!.mode,
        cStep.series[0]!.where,
        cStep.series[0]!.x,
        cStep.series[0]!.y,
        null,
      );
      expect(geomStep.plateaus).toHaveLength(2);
      expect(geomStep.plateaus[0]).toMatchObject({ c0: 0, c1: 10, val: 0.1 });
      expect(geomStep.risers).toEqual([
        { c: 10, v0: 0.1, v1: 0.03 },
        { c: 20, v0: 0.03, v1: 0.01 },
      ]);

      const geomStairs = buildStepGeometry(
        cStairs.series[0]!.mode,
        cStairs.series[0]!.where,
        cStairs.series[0]!.x,
        cStairs.series[0]!.y,
        0,
      );
      expect(geomStairs.plateaus).toHaveLength(3);
      expect(geomStairs.risers).toHaveLength(4); // outer drops at 0 and 100 + 2 inner jumps

      const bHoriz = computeStepBounds(cStairs);
      expect(bHoriz.xMin).toBeLessThanOrEqual(0);
      expect(bHoriz.xMax).toBeGreaterThan(38);
      expect(bHoriz.yMin).toBeLessThanOrEqual(0);
      expect(bHoriz.yMax).toBeGreaterThanOrEqual(100);

      applyTickMessage(stepFig, {
        type: "tick",
        t: 0.5,
        updates: [
          {
            id: "c_stairs",
            series_data: [{ x: [0, 25, 60, 100], y: [20, 45, 9] }],
          },
        ],
      });
      expect(cStairs.series[0]!.y).toEqual([20, 45, 9]);
    }
  });

  it("parses Plot stack modes (normal, percent, sym) and computes cumulative stacked bands", () => {
    const stackFig = parseFigureSpec({
      version: "0.1",
      id: "fig_stack",
      rows: 1,
      cols: 2,
      cells: [
        {
          id: "c_norm",
          row: 0,
          col: 0,
          kind: "plot",
          stack: "normal",
          unit: " GB",
          series: [
            { label: "Weights", x: [0, 1, 2], y: [10, 10, 10] },
            { label: "KV Cache", x: [0, 1, 2], y: [5, 15, 30] },
          ],
        },
        {
          id: "c_pct",
          row: 0,
          col: 1,
          kind: "plot",
          stack: "percent",
          series: [
            { label: "A", x: [0, 2], y: [10, 30] },
            { label: "B", x: [0, 1, 2], y: [30, 20, 10] },
          ],
        },
      ],
    });

    const cNorm = stackFig.cells[0]!;
    const cPct = stackFig.cells[1]!;
    expect(cNorm.kind).toBe("plot");
    expect(cPct.kind).toBe("plot");

    if (cNorm.kind === "plot" && cPct.kind === "plot") {
      expect(cNorm.stack).toBe("normal");
      expect(cNorm.unit).toBe(" GB");
      const bandsNorm = computeStackedBands(cNorm.series, "normal");
      expect(bandsNorm).toHaveLength(2);
      expect(bandsNorm[0]!.lower).toEqual([0, 0, 0]);
      expect(bandsNorm[0]!.upper).toEqual([10, 10, 10]);
      expect(bandsNorm[1]!.lower).toEqual([10, 10, 10]);
      expect(bandsNorm[1]!.upper).toEqual([15, 25, 40]);

      // Async x [0, 2] + [0, 1, 2] interpolated onto [0, 1, 2] and normalized to 100%
      const bandsPct = computeStackedBands(cPct.series, "percent");
      expect(bandsPct[0]!.x).toEqual([0, 1, 2]);
      expect(bandsPct[0]!.upper).toEqual([25, 50, 75]);
      expect(bandsPct[1]!.upper).toEqual([100, 100, 100]);

      const bandsSym = computeStackedBands(cNorm.series, "sym");
      expect(bandsSym[0]!.lower).toEqual([-7.5, -12.5, -20]);
      expect(bandsSym[1]!.upper).toEqual([7.5, 12.5, 20]);
    }
  });

  it("parses fill_between and fill_betweenx bands on Plot with exact crossing interpolation", () => {
    const fbFig = parseFigureSpec({
      version: "0.1",
      id: "fig_fb",
      rows: 1,
      cols: 2,
      cells: [
        {
          id: "c_fb",
          row: 0,
          col: 0,
          kind: "plot",
          series: [{ label: "Mean", x: [0, 2], y: [1, 3], color: "#38bdf8" }],
          bands: [
            {
              axis: "x",
              label: "Surplus",
              c: [0, 2],
              v1: [0, 4],
              v2: [4, 0],
              where: [false, true],
              interpolate: true,
              color: "#22c55e",
              alpha: 0.25,
              linewidth: 0,
              linestyle: "solid",
            },
          ],
        },
        {
          id: "c_fbx",
          row: 0,
          col: 1,
          kind: "plot",
          series: [],
          bands: [
            {
              axis: "y",
              label: "Envelope",
              c: [0, 10, 20],
              v1: [-3, -5, -2],
              v2: [2, 4, 3],
              where: null,
              interpolate: true,
              color: "#a855f7",
              alpha: 0.3,
              linewidth: 1.8,
              linestyle: "dashed",
            },
          ],
        },
      ],
    });

    const cFb = fbFig.cells[0]!;
    const cFbx = fbFig.cells[1]!;
    expect(cFb.kind).toBe("plot");
    expect(cFbx.kind).toBe("plot");

    if (cFb.kind === "plot" && cFbx.kind === "plot") {
      expect(cFb.bands).toHaveLength(1);
      const b0 = cFb.bands[0]!;
      const polys = buildFillBetweenPolygons(b0.axis, b0.c, b0.v1, b0.v2, b0.where, b0.interpolate);
      expect(polys).toHaveLength(1);
      // Crosses exactly at (x=1, y=2)
      expect(polys[0]![0]!.x).toBeCloseTo(1.0, 6);
      expect(polys[0]![0]!.y).toBeCloseTo(2.0, 6);

      const bx0 = cFbx.bands[0]!;
      const polysX = buildFillBetweenPolygons(bx0.axis, bx0.c, bx0.v1, bx0.v2, bx0.where, bx0.interpolate);
      expect(polysX).toHaveLength(1);
      expect(Math.min(...polysX[0]!.map((p) => p.x))).toBe(-5);
      expect(Math.max(...polysX[0]!.map((p) => p.y))).toBe(20);

      applyTickMessage(fbFig, {
        type: "tick",
        t: 0.4,
        updates: [
          {
            id: "c_fbx",
            bands_data: [{ c: [0, 10, 20], v1: [-1, -2, -1], v2: [1, 2, 1] }],
          },
        ],
      });
      expect(cFbx.bands[0]!.v2).toEqual([1, 2, 1]);
    }
  });

  it("parses polygon fill thresholds with icon_id, icon_anchors and vertex_points", () => {
    const polyFig = parseFigureSpec({
      version: "0.1",
      id: "fig_poly",
      rows: 1,
      cols: 1,
      icons: {
        icon_py: {
          id: "icon_py",
          kind: "svg",
          svg: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/></svg>',
          data_uri: "",
          view_box: [0, 0, 24, 24],
          force_color: false,
          scale: 1,
          rotate: 0,
          opacity: 1,
          anchor: "center",
          badge: "#ffffff",
          symbol: "P",
        },
      },
      cells: [
        {
          id: "c_poly",
          row: 0,
          col: 0,
          kind: "plot",
          series: [],
          thresholds: [
            {
              label: "Cluster",
              in_legend: true,
              color: "#38bdf8",
              linestyle: "solid",
              linewidth: 2,
              alpha: 0.9,
              fill_alpha: 0.24,
              fill_polygons: [[[0, 0], [4, 0], [2, 4]]],
              contour_lines: [[[0, 0], [4, 0], [2, 4], [0, 0]]],
              label_anchor: [2, 4],
              icon_id: "icon_py",
              icon_size: 11,
              icon_anchors: [[2, 1.333333]],
              vertex_marker: "circle",
              vertex_points: [[0, 0], [4, 0], [2, 4]],
              bound_hints: [[0, 0], [4, 0], [2, 4]],
            },
          ],
        },
      ],
    });

    const cell = polyFig.cells[0]!;
    expect(cell.kind).toBe("plot");
    if (cell.kind === "plot") {
      const th = cell.thresholds[0]!;
      expect(th.icon_id).toBe("icon_py");
      expect(th.icon_anchors).toEqual([[2, 1.333333]]);
      expect(th.vertex_marker).toBe("circle");
      expect(th.vertex_points).toHaveLength(3);
    }
  });

  it("parses Hist2D specs and guarantees exact 2D <-> 3D orthographic projection continuity", () => {
    resetAllField2DCameras();
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_h2d",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_h2d",
          row: 0,
          col: 0,
          kind: "hist2d",
          label: "Density",
          cmap: "plasma",
          colorbar: true,
          allow_3d: true,
          view: "2d",
          elev: 38,
          azim: -52,
          zscale: 1.0,
          x_edges: [0, 1, 2],
          y_edges: [0, 2, 4],
          grid_values: [
            [3, 7],
            [1, 10],
          ],
          total_samples: 21,
          stat: "count",
        },
      ],
    });

    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("hist2d");
    if (cell.kind === "hist2d") {
      expect(cell.cmap).toBe("plasma");
      expect(cell.allow_3d).toBe(true);
      expect(cell.view).toBe("2d");
      expect(cell.grid_values).toEqual([
        [3, 7],
        [1, 10],
      ]);

      // At elev=90, azim=-90 (pure 2D top-down), projectFieldPoint3D matches exact 2D area corners!
      const area = { x: 40, y: 50, width: 400, height: 260 };
      const pBL = projectFieldPoint3D(-0.5, -0.5, 0.8, area, 90, -90, 1.0);
      const pTR = projectFieldPoint3D(0.5, 0.5, 0.8, area, 90, -90, 1.0);
      expect(pBL.x).toBeCloseTo(40, 5);
      expect(pBL.y).toBeCloseTo(310, 5);
      expect(pTR.x).toBeCloseTo(440, 5);
      expect(pTR.y).toBeCloseTo(50, 5);

      // Toggling 2D -> 3D sets target camera to (38, -52); orbit updates target angles
      toggleField2DCamera(cell.id, cell.elev, cell.azim);
      let cam = getField2DCameraState(cell.id, cell.view, cell.elev, cell.azim);
      expect(cam.mode).toBe("3d");
      expect(cam.targetElev).toBeCloseTo(38);
      expect(cam.targetAzim).toBeCloseTo(-52);

      orbitField2DCamera(cell.id, 20, -10, cell.elev, cell.azim);
      cam = getField2DCameraState(cell.id, cell.view, cell.elev, cell.azim);
      expect(cam.mode).toBe("3d");
      expect(cam.targetAzim).not.toBeCloseTo(-52);

      // Colormap sampling returns crisp hex strings across [0, 1]
      expect(sampleFieldColormap(0.0, "plasma")).toMatch(/^#[0-9a-f]{6}$/);
      expect(sampleFieldColormap(1.0, "plasma")).toMatch(/^#[0-9a-f]{6}$/);
    }
  });

  it("parses 1D Hist specs (bar, stepfilled, stack, dodge, KDE curves, and bounds)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_hist1d",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_hist",
          row: 0,
          col: 0,
          kind: "hist",
          histtype: "stack",
          orientation: "v",
          stat: "count",
          series: [
            {
              label: "A",
              edges: [0, 10, 20, 30],
              values: [4, 12, 6],
              kde_x: [0, 15, 30],
              kde_y: [1.5, 11.2, 2.0],
              color: "#38bdf8",
              alpha: 0.72,
            },
            {
              label: "B",
              edges: [0, 10, 20, 30],
              values: [3, 8, 5],
              kde_x: [],
              kde_y: [],
              color: "#f97316",
              alpha: 0.72,
            },
          ],
        },
      ],
    });

    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("hist");
    if (cell.kind === "hist") {
      expect(cell.histtype).toBe("stack");
      expect(cell.series).toHaveLength(2);
      expect(cell.series[0]!.kde_y).toEqual([1.5, 11.2, 2.0]);
      const b = computeHistBounds(cell);
      expect(b.xMin).toBeCloseTo(0);
      expect(b.xMax).toBeCloseTo(30);
      // Stacked peak at bin 1 is 12 + 8 = 20 (+ headroom)
      expect(b.yMax).toBeGreaterThanOrEqual(20);
    }
  });

  it("parses Hexbin specs and smoothly magnifies icon-bearing hexagons on hover", () => {
    resetHexIconZoomState();
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_hex",
      rows: 1,
      cols: 1,
      icons: {
        icon_nv: {
          id: "icon_nv",
          kind: "svg",
          svg: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/></svg>',
          data_uri: "",
          view_box: [0, 0, 24, 24],
          force_color: false,
          scale: 1,
          rotate: 0,
          opacity: 1,
          anchor: "center",
          badge: "#ffffff",
          symbol: "N",
        },
      },
      cells: [
        {
          id: "c_hex",
          row: 0,
          col: 0,
          kind: "hexbin",
          cmap: "viridis",
          hover_zoom: 1.5,
          x_domain: [-4, 4],
          y_domain: [-4, 4],
          hex_bins: [
            {
              key: "0_0",
              cx: 0,
              cy: 0,
              val: 18,
              count: 18,
              verts: [
                [0, 0.5],
                [0.43, 0.25],
                [0.43, -0.25],
                [0, -0.5],
                [-0.43, -0.25],
                [-0.43, 0.25],
              ],
              icon_id: "icon_nv",
            },
          ],
        },
      ],
    });

    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("hexbin");
    if (cell.kind === "hexbin") {
      expect(cell.hover_zoom).toBeCloseTo(1.5);
      expect(cell.hex_bins[0]!.icon_id).toBe("icon_nv");

      // Stepping hover zoom with "0_0" active smoothly scales > 1.0 toward 1.5
      const s1 = stepHexIconZoom("c_hex", "0_0", 1.5, 0.05);
      expect(s1.get("0_0") ?? 1).toBeGreaterThan(1.1);
      const s2 = stepHexIconZoom("c_hex", "0_0", 1.5, 0.5);
      expect(s2.get("0_0") ?? 1).toBeCloseTo(1.5, 2);
      // Leaving hover glides smoothly back to 1.0
      const s3 = stepHexIconZoom("c_hex", null, 1.5, 0.6);
      expect(s3.get("0_0") ?? 1).toBeCloseTo(1.0, 2);
    }
  });

  it("parses fractional morphing slots and uids on Bar and Hist for switch() animations", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_morph",
      rows: 1,
      cols: 2,
      cells: [
        {
          id: "c_bar_m",
          row: 0,
          col: 0,
          kind: "bar",
          categories: ["A", "B"],
          series: [
            {
              label: "S",
              values: [10, 30],
              slots: [0.65, 0.35],
              uids: ["u0", "u1"],
            },
          ],
        },
        {
          id: "c_hist_m",
          row: 0,
          col: 1,
          kind: "hist",
          series: [
            {
              label: "H",
              edges: [0, 1, 2],
              values: [5, 12],
              slots: [0.8, 0.2],
              colors: ["#38bdf8", "#f97316"],
            },
          ],
        },
      ],
    });

    const bCell = fig.cells[0]!;
    const hCell = fig.cells[1]!;
    expect(bCell.kind).toBe("bar");
    expect(hCell.kind).toBe("hist");
    if (bCell.kind === "bar" && hCell.kind === "hist") {
      expect(bCell.series[0]!.slots).toEqual([0.65, 0.35]);
      expect(bCell.series[0]!.uids).toEqual(["u0", "u1"]);
      expect(hCell.series[0]!.slots).toEqual([0.8, 0.2]);
      expect(hCell.series[0]!.colors).toEqual(["#38bdf8", "#f97316"]);
    }
  });

  it("parses Boxplot specs (quantiles, notches, jitter points, varwidth, and bounds)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_box",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_box",
          row: 0,
          col: 0,
          kind: "boxplot",
          orientation: "v",
          notch: true,
          showmeans: true,
          points: true,
          varwidth: true,
          categories: ["Fast", "Slow"],
          boxes: [
            {
              uid: "bx_0",
              label: "Fast",
              slot: 0,
              n: 64,
              q1: 10,
              med: 14,
              q3: 19,
              mean: 14.6,
              whislo: 6,
              whishi: 27,
              cilo: 12.2,
              cihi: 15.8,
              fliers: [34],
              flier_count: 1,
              jitter_pts: [[-0.3, 12.5], [0.4, 16.0]],
              color: "#22c55e",
              icon_id: null,
            },
            {
              uid: "bx_1",
              label: "Slow",
              slot: 1,
              n: 16,
              q1: 24,
              med: 31,
              q3: 40,
              mean: 32.1,
              whislo: 18,
              whishi: 54,
              cilo: 24.7,
              cihi: 37.3,
              fliers: [],
              flier_count: 0,
              jitter_pts: [[0.1, 30.0]],
              color: "#ef4444",
              icon_id: null,
            },
          ],
        },
      ],
    });

    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("boxplot");
    if (cell.kind === "boxplot") {
      expect(cell.notch).toBe(true);
      expect(cell.points).toBe(true);
      expect(cell.varwidth).toBe(true);
      expect(cell.boxes).toHaveLength(2);
      expect(cell.boxes[0]!.med).toBe(14);
      expect(cell.boxes[0]!.jitter_pts).toHaveLength(2);
    }
  });

  it("parses Violinplot specs (KDE silhouette, split half-violins, inner modes, and bounds)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_vio",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_vio",
          row: 0,
          col: 0,
          kind: "violinplot",
          orientation: "v",
          inner: "quartiles",
          split: true,
          points: false,
          categories: ["EU"],
          violins: [
            {
              uid: "v_0",
              label: "Before",
              slot: 0,
              side: "left",
              n: 80,
              grid_v: [10, 20, 30],
              dens: [0.1, 1.0, 0.15],
              q1: 16,
              med: 20,
              q3: 24,
              mean: 20.2,
              whislo: 11,
              whishi: 29,
              vmin: 10,
              vmax: 30,
              jitter_pts: [],
              color: "#f97316",
              icon_id: null,
            },
            {
              uid: "v_1",
              label: "After",
              slot: 0,
              side: "right",
              n: 80,
              grid_v: [8, 14, 22],
              dens: [0.15, 1.0, 0.1],
              q1: 11,
              med: 14,
              q3: 17,
              mean: 14.1,
              whislo: 8,
              whishi: 21,
              vmin: 8,
              vmax: 22,
              jitter_pts: [],
              color: "#22c55e",
              icon_id: null,
            },
          ],
        },
      ],
    });

    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("violinplot");
    if (cell.kind === "violinplot") {
      expect(cell.split).toBe(true);
      expect(cell.inner).toBe("quartiles");
      expect(cell.violins).toHaveLength(2);
      expect(cell.violins[0]!.side).toBe("left");
      expect(cell.violins[1]!.side).toBe("right");
    }
  });

  it("parses Errorbar specs (asymmetric xerr/yerr, caps, confidence band, and categories)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_err",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_err",
          row: 0,
          col: 0,
          kind: "errorbar",
          categories: ["A", "B"],
          series: [
            {
              label: "Seeds",
              x: [0, 1],
              y: [15, 25],
              xerr_lo: [0.1, 0.1],
              xerr_hi: [0.1, 0.1],
              yerr_lo: [1.5, 2.0],
              yerr_hi: [3.0, 4.0],
              band: true,
              capsize: 5,
              linestyle: "solid",
              marker: "circle",
            },
          ],
        },
      ],
    });

    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("errorbar");
    if (cell.kind === "errorbar") {
      expect(cell.categories).toEqual(["A", "B"]);
      expect(cell.series).toHaveLength(1);
      expect(cell.series[0]!.yerr_lo).toEqual([1.5, 2.0]);
      expect(cell.series[0]!.yerr_hi).toEqual([3.0, 4.0]);
      expect(cell.series[0]!.band).toBe(true);
    }
  });

  it("parses Eventplot specs (parallel raster lanes, track rails, and burst rate envelope)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_ev",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_ev",
          row: 0,
          col: 0,
          kind: "eventplot",
          orientation: "h",
          track: true,
          rate: true,
          categories: ["API", "DB"],
          rate_x: [0, 5, 10],
          rate_y: [0.2, 1.0, 0.3],
          lanes: [
            {
              uid: "ev_0",
              label: "API",
              slot: 0,
              positions: [1.2, 4.8, 5.1],
              event_colors: null,
              linelength: 0.68,
              color: "#38bdf8",
              icon_id: null,
            },
            {
              uid: "ev_1",
              label: "DB",
              slot: 1,
              positions: [4.9, 8.2],
              event_colors: ["#f97316", "#ef4444"],
              linelength: 0.68,
              color: "#22c55e",
              icon_id: null,
            },
          ],
        },
      ],
    });

    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("eventplot");
    if (cell.kind === "eventplot") {
      expect(cell.track).toBe(true);
      expect(cell.rate).toBe(true);
      expect(cell.lanes).toHaveLength(2);
      expect(cell.lanes[0]!.positions).toEqual([1.2, 4.8, 5.1]);
      expect(cell.lanes[1]!.event_colors).toEqual(["#f97316", "#ef4444"]);
    }
  });

  it("parses Ecdf specs (staircase step mode, R-style points + horizontal segments, and DKW bands)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_ecdf",
      rows: 1,
      cols: 2,
      cells: [
        {
          id: "c_ecdf_step",
          row: 0,
          col: 0,
          kind: "ecdf",
          mode: "step",
          stat: "proportion",
          complementary: false,
          orientation: "v",
          series: [
            {
              label: "Flash",
              n: 4,
              x: [10, 20, 30, 40],
              y: [0.25, 0.5, 0.75, 1.0],
              counts: [1, 2, 3, 4],
              base_val: 0,
              base_ci_lo: 0,
              base_ci_hi: 0.3,
              ci_lo: [0, 0.15, 0.4, 0.7],
              ci_hi: [0.6, 0.85, 1.0, 1.0],
              med_x: 20,
              color: "#38bdf8",
              icon_id: null,
            },
          ],
        },
        {
          id: "c_ecdf_seg",
          row: 0,
          col: 1,
          kind: "ecdf",
          mode: "segments",
          stat: "percent",
          complementary: true,
          orientation: "v",
          series: [
            {
              label: "Tail",
              n: 4,
              x: [10, 20, 30, 40],
              y: [75, 50, 25, 0],
              counts: [1, 2, 3, 4],
              base_val: 100,
              base_ci_lo: null,
              base_ci_hi: null,
              ci_lo: null,
              ci_hi: null,
              med_x: 20,
              color: "#f97316",
              icon_id: null,
            },
          ],
        },
      ],
    });

    const cStep = fig.cells[0]!;
    const cSeg = fig.cells[1]!;
    expect(cStep.kind).toBe("ecdf");
    expect(cSeg.kind).toBe("ecdf");
    if (cStep.kind === "ecdf" && cSeg.kind === "ecdf") {
      expect(cStep.mode).toBe("step");
      expect(cStep.series[0]!.ci_hi).toEqual([0.6, 0.85, 1.0, 1.0]);
      expect(cSeg.mode).toBe("segments");
      expect(cSeg.complementary).toBe(true);
      expect(cSeg.series[0]!.base_val).toBe(100);
    }
  });

  it("parses Pie/Donut specs and smoothly interpolates slice shares without teleportation", async () => {
    const { stepPieAnimationState, resetAllPieAnimations } = await import(
      "../src/charts/pie"
    );
    resetAllPieAnimations();

    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_pie",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_pie",
          row: 0,
          col: 0,
          kind: "pie",
          inner_radius: 0.58,
          start_angle: 90,
          clockwise: true,
          pad_angle: 1.8,
          corner_radius: 5,
          center_label: "Traffic",
          legend: "right",
          slices: [
            {
              uid: "s_api",
              label: "API",
              slot: 0,
              value: 60,
              share: 0.6,
              start_deg: 90,
              end_deg: -126,
              explode: 0,
              color: "#38bdf8",
              icon_id: null,
            },
            {
              uid: "s_db",
              label: "DB",
              slot: 1,
              value: 20,
              share: 0.2,
              start_deg: -126,
              end_deg: -198,
              explode: 0,
              color: "#f97316",
              icon_id: null,
            },
            {
              uid: "s_cache",
              label: "Cache",
              slot: 2,
              value: 20,
              share: 0.2,
              start_deg: -198,
              end_deg: -270,
              explode: 0,
              color: "#22c55e",
              icon_id: null,
            },
          ],
        },
      ],
    });

    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("pie");
    if (cell.kind !== "pie") return;
    expect(cell.inner_radius).toBeCloseTo(0.58);
    expect(cell.legend).toBe("right");

    const s0 = stepPieAnimationState(cell, null, 1000);
    expect(s0.shares[0]).toBeCloseTo(0.6, 4);
    expect(s0.shares[1]).toBeCloseTo(0.2, 4);
    expect(s0.animating).toBe(false);

    cell.slices[0]!.value = 10;
    cell.slices[0]!.share = 0.2;
    cell.slices[1]!.share = 0.4;
    cell.slices[2]!.share = 0.4;

    const s1 = stepPieAnimationState(cell, null, 1032);
    expect(s1.animating).toBe(true);
    expect(s1.shares[0]!).toBeLessThan(0.59);
    expect(s1.shares[0]!).toBeGreaterThan(0.35);
    expect(s1.shares[1]!).toBeGreaterThan(0.205);
    expect(s1.shares[1]!).toBeLessThan(0.35);
    expect(
      s1.shares[0]! + s1.shares[1]! + s1.shares[2]!,
    ).toBeCloseTo(1.0, 5);

    let cur = s1;
    for (let k = 2; k <= 35; k++) {
      cur = stepPieAnimationState(cell, null, 1000 + k * 32);
      expect(
        cur.shares[0]! + cur.shares[1]! + cur.shares[2]!,
      ).toBeCloseTo(1.0, 5);
    }
    expect(cur.shares[0]).toBeCloseTo(0.2, 2);
    expect(cur.shares[1]).toBeCloseTo(0.4, 2);
    expect(cur.shares[2]).toBeCloseTo(0.4, 2);
  });

  it("exposes exhaustive CHART_REGISTRY, offline frame dispatch, and lightenHex helper", () => {
    const expectedKinds = [
      "number",
      "plot",
      "scatter",
      "bar",
      "stem",
      "step",
      "hist2d",
      "hist",
      "hexbin",
      "boxplot",
      "violinplot",
      "errorbar",
      "eventplot",
      "ecdf",
      "pie",
      "geomap",
      "image",
      "radar",
      "node_graph",
      "colormesh",
      "matrix",
      "sparse",
      "contour",
      "quiver",
      "streamplot",
      "triplot",
      "tricontour",
      "plot3d",
      "scatter3d",
      "surface",
      "bar3d",
      "quiver3d",
      "voxels",
      "specgram",
      "psd",
      "spectrum",
      "cross_spectrum",
      "correlogram",
      "polar",
      "tex",
      "tex_calculator",
      "broken_barh",
      "table",
      "gauge",
      "state_timeline",
      "status_history",
      "candlestick",
      "traces",
      "flame_graph",
      "model",
      "pavage",
    ];
    expect(Object.keys(CHART_REGISTRY).sort()).toEqual(expectedKinds.sort());
    expect(lightenHex("#204060", 0.5)).toBe("#90a0b0");
    expect(lightenHex("#38bdf8", 0)).toBe("#38bdf8");

    const fig = parseFigureSpec({
      fps: 10,
      cells: [
        {
          id: "n0",
          kind: "number",
          value: 10,
          dynamic: true,
          frames: [10, 42],
        },
      ],
    });
    const cell = fig.cells[0]!;
    applyCellOfflineFrame(cell, 0.15, fig.fps);
    expect(cell.kind === "number" && cell.value).toBe(42);
  });

  it("supports Slidev dynamic dark/light themes, cascade overrides, and CSS scale mapping", () => {
    expect(SLIDEV_DARK_THEME.transparent).toBe(true);
    expect(SLIDEV_LIGHT_THEME.transparent).toBe(true);

    // 1. Default dynamic switch between Slidev dark and light themes (no_bg=true by default!)
    const defDark = resolveSlidevTheme({ isDark: true });
    const defLight = resolveSlidevTheme({ isDark: false });
    expect(defDark.name).toBe("dark");
    expect(defDark.transparent).toBe(true);
    expect(defDark.no_bg).toBe(true);
    expect(defDark.surface_opacity).toBe(0);
    expect(defDark.text).toBe("#f8fafc");
    expect(defDark.accent).toBe("#38bdf8");

    expect(defLight.name).toBe("light");
    expect(defLight.transparent).toBe(true);
    expect(defLight.no_bg).toBe(true);
    expect(defLight.surface_opacity).toBe(0);
    expect(defLight.text).toBe("#0f172a");
    expect(defLight.accent).toBe("#2563eb");

    // Frameless strips borders, accent crescent, and outer padding
    const flDark = resolveSlidevTheme({ isDark: true, styleOverride: { frameless: true } });
    expect(flDark.frameless).toBe(true);
    expect(flDark.no_bg).toBe(true);
    expect(flDark.border_width).toBe(0);
    expect(flDark.accent_side).toBe("none");

    // 2. Preserves intentional Python fig.style(...) overrides across dark/light toggles
    const parsed = parseFigureSpec({
      theme: { name: "dark", accent: "#10b981", font_scale: 1.15 },
      style_overrides: {
        accent: "#10b981",
        font_scale: 1.15,
        background: "#0b1120",
      },
      cells: [{ id: "c0", kind: "number", value: 99 }],
    });
    expect(parsed.style_overrides?.accent).toBe("#10b981");

    const figDark = resolveSlidevTheme({
      isDark: true,
      specStyleOverrides: parsed.style_overrides,
    });
    const figLight = resolveSlidevTheme({
      isDark: false,
      specStyleOverrides: parsed.style_overrides,
    });
    expect(figDark.accent).toBe("#10b981");
    expect(figLight.accent).toBe("#10b981");
    expect(figDark.font_scale).toBeCloseTo(1.15, 3);
    expect(figLight.font_scale).toBeCloseTo(1.15, 3);
    // Ink & transparency still adapt cleanly to Slidev dark vs light!
    expect(figDark.text).toBe("#f8fafc");
    expect(figLight.text).toBe("#0f172a");
    expect(figDark.transparent).toBe(true);
    expect(figLight.transparent).toBe(true);

    // 3. Custom deck darkTheme/lightTheme + component styleOverride priority
    const customLight = resolveSlidevTheme({
      isDark: false,
      darkTheme: { accent: "#a855f7", padding: 18 },
      lightTheme: { accent: "#7c3aed", padding: 18 },
      specStyleOverrides: { padding: 24 },
      styleOverride: { accent: "#ea580c", transparent: false, background: "#fffbeb" },
    });
    expect(customLight.accent).toBe("#ea580c");
    expect(customLight.padding).toBe(24);
    expect(customLight.transparent).toBe(false);
    expect(customLight.background).toBe("#fffbeb");

    // 4. CSS transform: scale(...) coordinate compensation for Slidev slides
    const mapped = mapClientToLocalCanvas(
      100 + 640,
      50 + 320,
      { left: 100, top: 50, width: 1280, height: 640 },
      800,
      400,
    );
    expect(mapped.x).toBeCloseTo(400, 4);
    expect(mapped.y).toBeCloseTo(200, 4);
    expect(mapped.scaleX).toBeCloseTo(1.6, 4);
    expect(mapped.scaleY).toBeCloseTo(1.6, 4);
  });

  it("parses Geomap specs (global lowpoly/realistic, local streets/2.5D buildings, pins, routes, and arcs)", () => {
    const geoFig = parseFigureSpec({
      fps: 12,
      cells: [
        {
          id: "g0",
          kind: "geomap",
          scope: "local",
          map_style: "buildings",
          bbox: [48.85, 2.34, 48.86, 2.36],
          value_mode: "none",
          cmap: "viridis",
          colorbar: false,
          colorbar_label: "",
          vmin: 0,
          vmax: 1,
          unit: "",
          precision: null,
          scale_bar: true,
          graticule: false,
          countries: [],
          roads: [
            {
              name: "Rue de Rivoli",
              tier: "primary",
              coords: [
                [2.349, 48.853],
                [2.359, 48.853],
              ],
            },
          ],
          buildings: [
            {
              name: "Bloc A",
              height: 24,
              coords: [
                [2.351, 48.854],
                [2.353, 48.854],
                [2.353, 48.855],
                [2.351, 48.855],
                [2.351, 48.854],
              ],
            },
          ],
          parks: [],
          water: [],
          pins: [
            {
              uid: "pin_0",
              lat: 48.853,
              lon: 2.349,
              label: "Tour Eiffel",
              description: "Monument historique",
              category: "Monument",
              address: "Paris",
              rating: 4.7,
              review_count: 392000,
              hours: "09:00 - 23:45",
              website: "https://toureiffel.paris",
              color: "#38bdf8",
              size: 1.0,
              icon_id: null,
              radius_m: 150,
              bubble: "always",
            },
          ],
          routes: [
            {
              uid: "rt_0",
              label: "Itinéraire",
              mode: "driving",
              distance_km: 0.75,
              duration_min: 2.1,
              color: "#10b981",
              linewidth: 3.2,
              animate: true,
              progress: 0.25,
              coords: [
                [2.349, 48.853],
                [2.359, 48.853],
              ],
              frames: [0.1, 0.5, 1.0],
            },
          ],
          arcs: [],
          dynamic: true,
        },
      ],
    });
    const gCell = geoFig.cells[0]!;
    expect(gCell.kind).toBe("geomap");
    if (gCell.kind === "geomap") {
      expect(gCell.map_style).toBe("buildings");
      expect(gCell.buildings).toHaveLength(1);
      expect(gCell.pins[0]!.rating).toBeCloseTo(4.7, 2);
      expect(gCell.routes[0]!.progress).toBeCloseTo(0.25, 2);
      applyCellOfflineFrame(gCell, 0.2, geoFig.fps);
      expect(gCell.routes[0]!.progress).toBeCloseTo(1.0, 2);
    }

    // Verify pointInRing works identically for CW and CCW rings (negative & positive yj - yi) without false hits to the West
    const eastPolyCW: Array<[number, number]> = [
      [500, 100],
      [600, 100],
      [600, 300],
      [500, 300],
      [500, 100],
    ];
    const eastPolyCCW = [...eastPolyCW].reverse();
    expect(pointInRing(550, 200, eastPolyCW)).toBe(true);
    expect(pointInRing(550, 200, eastPolyCCW)).toBe(true);
    // Point over "Poland" (x=320) to the West of "Russia" (x=500..600) must NEVER hit!
    expect(pointInRing(320, 200, eastPolyCW)).toBe(false);
    expect(pointInRing(320, 200, eastPolyCCW)).toBe(false);
  });

  it("parses Image cells, computes exact 20px*5=100px Loupe geometry, tangent callouts, and A/B compare frames", () => {
    const imgFig = parseFigureSpec({
      rows: 1,
      cols: 1,
      fps: 10,
      cells: [
        {
          id: "c_img",
          row: 0,
          col: 0,
          kind: "image",
          source_kind: "scalar",
          data_url: "data:image/png;base64,iVBORw0KGgo=",
          img_width: 200,
          img_height: 150,
          cmap: "gray",
          interpolation: "nearest",
          aspect: "equal",
          compare_data_url: "data:image/png;base64,iVBORw0KGgo=",
          compare_pos: 0.45,
          compare_labels: ["Raw", "Denoised"],
          credit: "Source : Danfoss",
          loupes: [
            {
              uid: "lp_fixed",
              mode: "fixed",
              x: 0.25,
              y: 0.5,
              size: 0.2,
              zoom: 2.5,
              inset: "top-right",
            },
            {
              uid: "lp_dyn",
              mode: "dynamic",
              x: 100,
              y: 999,
              size: 20,
              zoom: 5,
            },
            {
              uid: "lp_follow",
              mode: "follow",
              size: 24,
              zoom: 4,
            },
          ],
          frames: [
            {
              data_url: "data:image/png;base64,frame0=",
              img_width: 200,
              img_height: 150,
              vmin: 0,
              vmax: 1,
              scalar_grid: null,
            },
            {
              data_url: "data:image/png;base64,frame1=",
              img_width: 200,
              img_height: 150,
              vmin: -2,
              vmax: 2,
              scalar_grid: [[1, 2]],
            },
          ],
          dynamic: true,
        },
      ],
    });

    const cImg = imgFig.cells[0]!;
    expect(cImg.kind).toBe("image");
    if (cImg.kind === "image") {
      expect(cImg.cmap).toBe("gray");
      expect(cImg.axes).toBe(true);
      expect(cImg.colorbar).toBe(true);
      expect(cImg.allow_3d).toBe(false);
      expect(cImg.compare_pos).toBeCloseTo(0.45, 3);
      expect(cImg.compare_labels).toEqual(["Raw", "Denoised"]);
      expect(cImg.caption).toBe("Source : Danfoss");
      expect(cImg.loupes).toHaveLength(3);
      // Normalized [0..1] on 200x150 -> (50, 75), size=30; out-of-bounds y=999 -> clamped to 150!
      expect(cImg.loupes[0]!.x).toBeCloseTo(50, 3);
      expect(cImg.loupes[0]!.y).toBeCloseTo(75, 3);
      expect(cImg.loupes[0]!.size).toBeCloseTo(30, 3);
      expect(cImg.loupes[1]!.y).toBeCloseTo(150, 3);

      // Fit 200x150 image inside 300x300 box -> 300x225 centered
      const fit = computeFittedImageRect(
        { x: 10, y: 20, width: 300, height: 300 },
        200,
        150,
        "equal",
      );
      expect(fit.width).toBeCloseTo(300, 3);
      expect(fit.height).toBeCloseTo(225, 3);

      // At 1:1 display scale (200x150 box for 200x150 image): 20px diameter * 5 zoom => 100px lens diameter (rLens = 50, capped only if > 45% of min dim)
      const box1to1 = { x: 0, y: 0, width: 400, height: 300 }; // pxScale = 2 => rSrc = 20, rLens = 100 (or at 1:1 on 400x300 image)
      const geom1to1 = resolveLoupeScreenGeometry(
        cImg.loupes[1]!,
        { x: 0, y: 0, width: 300, height: 240 },
        300,
        240,
      );
      expect(geom1to1.rSrc * 2).toBeCloseTo(20, 4);
      expect(geom1to1.rLens * 2).toBeCloseTo(100, 4);
      expect(box1to1.width).toBe(400);

      // Verify exact external circle tangency: (p1 - p0) is perpendicular to radius normal on both circles
      const tangents = computeExternalCircleTangents(40, 50, 10, 180, 90, 45);
      expect(tangents).toHaveLength(2);
      for (const [p0, p1] of tangents) {
        const nx = (p0.x - 40) / 10;
        const ny = (p0.y - 50) / 10;
        const dot = (p1.x - p0.x) * nx + (p1.y - p0.y) * ny;
        expect(Math.abs(dot)).toBeLessThan(1e-6);
      }

      // Offline frame & live tick update
      applyCellOfflineFrame(cImg, 0.15, imgFig.fps);
      expect(cImg.data_url).toBe("data:image/png;base64,frame1=");
      expect(cImg.vmax).toBeCloseTo(2, 3);

      applyTickMessage(imgFig, {
        type: "tick",
        t: 0.5,
        updates: [{ id: "c_img", data_url: "data:image/png;base64,live=", vmin: -5, vmax: 5 }],
      });
      expect(cImg.data_url).toBe("data:image/png;base64,live=");
      expect(cImg.vmin).toBeCloseTo(-5, 3);
    }
  });

  it("parses Radar cells, computes closed Catmull-Rom Bezier loops, polar angles, and frame/tick updates", () => {
    const radFig = parseFigureSpec({
      rows: 1,
      cols: 1,
      fps: 10,
      cells: [
        {
          id: "c_rad",
          row: 0,
          col: 0,
          kind: "radar",
          start_angle: 90,
          clockwise: true,
          grid_shape: "circle",
          curve: "smooth",
          levels: 5,
          legend: "top",
          unit: "%",
          rmin: 0,
          rmax: 100,
          ring_ticks: [20, 40, 60, 80, 100],
          heterogeneous_ranges: false,
          axes: [
            { uid: "a0", label: "Auth", slot: 0, rmin: 0, rmax: 100, unit: "%" },
            { uid: "a1", label: "Net", slot: 1, rmin: 0, rmax: 100, unit: "%" },
            { uid: "a2", label: "Crypto", slot: 2, rmin: 0, rmax: 100, unit: "%" },
            { uid: "a3", label: "CPU", slot: 3, rmin: 0, rmax: 100, unit: "%" },
          ],
          series: [
            {
              uid: "s0",
              label: "Hardened",
              values: [90, 85, 95, 80],
              norms: [0.9, 0.85, 0.95, 0.8],
              color: "#10b981",
              fill: true,
              fill_alpha: 0.25,
              linewidth: 2.4,
              linestyle: "solid",
              marker: "circle",
              marker_size: 4.5,
              alpha: 0.95,
            },
          ],
          thresholds: [
            {
              uid: "t0",
              label: "SLA",
              values: [80, 80, 80, 80],
              norms: [0.8, 0.8, 0.8, 0.8],
              color: "#f59e0b",
              linestyle: "dashed",
              linewidth: 1.8,
              fill: false,
              fill_alpha: 0.1,
              alpha: 0.9,
            },
          ],
          frames: [
            {
              axes: [
                { uid: "a0", label: "Auth", slot: 0.5, rmin: 0, rmax: 100, unit: "%", icon_id: null },
                { uid: "a1", label: "Net", slot: 0.5, rmin: 0, rmax: 100, unit: "%", icon_id: null },
                { uid: "a2", label: "Crypto", slot: 2, rmin: 0, rmax: 100, unit: "%", icon_id: null },
                { uid: "a3", label: "CPU", slot: 3, rmin: 0, rmax: 100, unit: "%", icon_id: null },
              ],
              series: [
                {
                  uid: "s0",
                  label: "Hardened",
                  values: [95, 88, 96, 84],
                  norms: [0.95, 0.88, 0.96, 0.84],
                  color: "#10b981",
                  fill: true,
                  fill_alpha: 0.25,
                  linewidth: 2.4,
                  linestyle: "solid",
                  marker: "circle",
                  marker_size: 4.5,
                  alpha: 0.95,
                },
              ],
              ring_ticks: [20, 40, 60, 80, 100],
            },
          ],
          dynamic: true,
        },
      ],
    });

    const cRad = radFig.cells[0]!;
    expect(cRad.kind).toBe("radar");
    if (cRad.kind === "radar") {
      expect(cRad.grid_shape).toBe("circle");
      expect(cRad.curve).toBe("smooth");
      expect(cRad.axes).toHaveLength(4);
      expect(cRad.thresholds[0]!.label).toBe("SLA");

      // Slot 0 at 90° -> top (0, -r), Slot 1 at 0° -> right (+r, 0)
      expect(radarSlotToDeg(0, 4, 90, true)).toBeCloseTo(90, 5);
      expect(radarSlotToDeg(1, 4, 90, true)).toBeCloseTo(0, 5);
      const pTop = radarPolarXY(100, 100, 50, 90);
      expect(pTop.x).toBeCloseTo(100, 5);
      expect(pTop.y).toBeCloseTo(50, 5);

      // Closed Catmull-Rom produces N watertight segments where seg[i].b1 === seg[(i+1)%N].b0
      const verts = [0, 1, 2, 3].map((k) =>
        radarPolarXY(100, 100, 50, radarSlotToDeg(k, 4, 90, true)),
      );
      const segs = computeClosedCatmullBeziers(verts);
      expect(segs).toHaveLength(4);
      for (let i = 0; i < 4; i++) {
        expect(segs[i]!.b1.x).toBeCloseTo(segs[(i + 1) % 4]!.b0.x, 6);
        expect(segs[i]!.b1.y).toBeCloseTo(segs[(i + 1) % 4]!.b0.y, 6);
      }

      applyCellOfflineFrame(cRad, 0.05, radFig.fps);
      expect(cRad.axes[0]!.slot).toBeCloseTo(0.5, 4);
      expect(cRad.series[0]!.values[0]).toBeCloseTo(95, 4);

      applyTickMessage(radFig, {
        type: "tick",
        t: 0.2,
        updates: [{ id: "c_rad", ring_ticks: [25, 50, 75, 100] }],
      });
      expect(cRad.ring_ticks).toEqual([25, 50, 75, 100]);
    }
  });

  it("parses NodeGraph topologies, clips Bezier rays to card/circle perimeters, separates bidirectional curves, and updates packet phase", () => {
    const ngFig = parseFigureSpec({
      rows: 1,
      cols: 1,
      fps: 20,
      cells: [
        {
          id: "c_ng",
          row: 0,
          col: 0,
          kind: "node_graph",
          layout: "layered",
          direction: "LR",
          node_shape: "card",
          directed: true,
          draggable: true,
          packet_phase: 0,
          dynamic: true,
          zones: [
            { id: "dmz", label: "DMZ (VLAN 10)", color: "#38bdf8", node_ids: ["fw", "waf"] },
          ],
          nodes: [
            {
              id: "fw",
              label: "Edge Firewall",
              subtitle: "10.0.10.1",
              x: 0.15,
              y: 0.5,
              shape: "card",
              status: "ok",
              status_color: "#10b981",
              zone: "dmz",
              color: "#10b981",
              icon_id: null,
              details: { Vendor: "pfSense" },
            },
            {
              id: "waf",
              label: "WAF Proxy",
              subtitle: "10.0.10.12",
              x: 0.85,
              y: 0.5,
              shape: "circle",
              status: "warn",
              status_color: "#f59e0b",
              zone: "dmz",
              color: "#f59e0b",
              icon_id: null,
              details: {},
            },
          ],
          edges: [
            {
              uid: "e0",
              source: "fw",
              target: "waf",
              label: "TLS 1.3 :443",
              color: "#38bdf8",
              linestyle: "solid",
              linewidth: 2.2,
              directed: true,
              bidirectional: false,
              animate: true,
              curvature: 0.2,
            },
            {
              uid: "e1",
              source: "waf",
              target: "fw",
              label: "Syslog :514",
              color: "#94a3b8",
              linestyle: "dashed",
              linewidth: 1.6,
              directed: true,
              bidirectional: false,
              animate: false,
              curvature: 0.2,
            },
          ],
        },
      ],
    });

    const cNg = ngFig.cells[0]!;
    expect(cNg.kind).toBe("node_graph");
    if (cNg.kind === "node_graph") {
      expect(cNg.nodes).toHaveLength(2);
      expect(cNg.zones[0]!.label).toBe("DMZ (VLAN 10)");
      expect(cNg.nodes[0]!.details.Vendor).toBe("pfSense");

      // Ray clipping hits exact card right edge (cx + hw + pad) and circle perimeter (cx - r - pad)
      const pCard = clipRayFromNode(100, 100, 1, 0, "card", 50, 20, 2);
      expect(pCard.x).toBeCloseTo(152, 5);
      expect(pCard.y).toBeCloseTo(100, 5);
      const pCirc = clipRayFromNode(300, 100, -1, 0, "circle", 24, 24, 2);
      expect(pCirc.x).toBeCloseTo(274, 5);

      // Opposing edges (A->B and B->A) with curvature=0.2 bend to opposite sides of y=100
      const nA = { spec: cNg.nodes[0]!, sx: 100, sy: 100, hw: 50, hh: 20 };
      const nB = { spec: cNg.nodes[1]!, sx: 300, sy: 100, hw: 24, hh: 24 };
      const gAB = computeEdgeCurveGeometry(nA, nB, 0.2, 2, 5);
      const gBA = computeEdgeCurveGeometry(nB, nA, 0.2, 2, 5);
      const midAB = evalQuadBezier(gAB.p0, gAB.ctrl, gAB.p1, 0.5);
      const midBA = evalQuadBezier(gBA.p0, gBA.ctrl, gBA.p1, 0.5);
      expect(midAB.y).toBeGreaterThan(105);
      expect(midBA.y).toBeLessThan(95);

      applyCellOfflineFrame(cNg, 0.5, ngFig.fps);
      expect(cNg.packet_phase).toBeCloseTo(0.275, 4);

      applyTickMessage(ngFig, {
        type: "tick",
        t: 1.0,
        updates: [{ id: "c_ng", packet_phase: 0.75 }],
      });
      expect(cNg.packet_phase).toBeCloseTo(0.75, 5);
    }
  });

  it("parses Colormesh rectilinear & curvilinear quad meshes, skips NaN holes, and applies frames/ticks", () => {
    const cmFig = parseFigureSpec({
      rows: 1,
      cols: 1,
      fps: 10,
      cells: [
        {
          id: "c_cm",
          kind: "colormesh",
          mesh_type: "rectilinear",
          shading: "flat",
          x_edges: [0, 1, 3],
          y_edges: [0, 2, 5],
          values: [
            [1.0, null],
            [3.0, 4.0],
          ],
          x_domain: [0, 3],
          y_domain: [0, 5],
          vmin: 0,
          vmax: 4,
          edgecolors: "#0f172a",
          annotate: ".1f",
          dynamic: true,
          frames: [
            {
              mesh_type: "rectilinear",
              shading: "flat",
              x_edges: [0, 1, 3],
              y_edges: [0, 2, 5],
              values: [
                [2.0, 5.0],
                [6.0, 8.0],
              ],
              x_domain: [0, 3],
              y_domain: [0, 5],
              vmin: 0,
              vmax: 8,
            },
          ],
        },
      ],
    });

    const cCm = cmFig.cells[0]!;
    expect(cCm.kind).toBe("colormesh");
    if (cCm.kind === "colormesh") {
      // 4 grid slots minus 1 null hole => 3 visible quads
      const quads = iterColormeshCells(cCm);
      expect(quads).toHaveLength(3);
      expect(quads[0]!.quad[1].x).toBe(1);
      expect(quads[2]!.quad[1].x).toBe(3);

      applyCellOfflineFrame(cCm, 0.1, cmFig.fps);
      expect(cCm.vmax).toBe(8);
      expect(iterColormeshCells(cCm)).toHaveLength(4);

      applyTickMessage(cmFig, {
        type: "tick",
        t: 0.4,
        updates: [{ id: "c_cm", vmax: 12 }],
      });
      expect(cCm.vmax).toBe(12);
    }
  });

  it("parses Matrix real & complex specs, computes square-cell layout, and applies offline frames/ticks", () => {
    const matFig = parseFigureSpec({
      rows: 1,
      cols: 1,
      fps: 10,
      cells: [
        {
          id: "c_mat",
          kind: "matrix",
          nrows: 2,
          ncols: 2,
          is_complex: true,
          complex_mode: "phase_mag",
          real_values: [
            [1, 0],
            [0, -1],
          ],
          imag_values: [
            [0, 1],
            [-1, 0],
          ],
          cell_colors: [
            ["#ef4444", "#22c55e"],
            ["#8b5cf6", "#06b6d4"],
          ],
          vmin: 0,
          vmax: 1,
          dynamic: true,
          frames: [
            {
              nrows: 2,
              ncols: 2,
              is_complex: true,
              real_values: [
                [2, 0],
                [0, -2],
              ],
              imag_values: [
                [0, 2],
                [-2, 0],
              ],
              cell_colors: [
                ["#f87171", "#4ade80"],
                ["#a78bfa", "#22d3ee"],
              ],
              vmin: 0,
              vmax: 2,
            },
          ],
        },
      ],
    });

    const cMat = matFig.cells[0]!;
    expect(cMat.kind).toBe("matrix");
    if (cMat.kind === "matrix") {
      expect(cMat.allow_3d).toBe(false);
      expect(cMat.is_complex).toBe(true);
      const lay = computeMatrixSquareLayout(
        { id: "c_mat", x: 0, y: 0, width: 400, height: 300 },
        4,
        4,
        true,
        true,
        24,
        1,
      );
      expect(lay.mw).toBeCloseTo(lay.mh, 5);

      applyCellOfflineFrame(cMat, 0.1, matFig.fps);
      expect(cMat.vmax).toBe(2);

      applyTickMessage(matFig, {
        type: "tick",
        t: 0.3,
        updates: [{ id: "c_mat", vmax: 5 }],
      });
      expect(cMat.vmax).toBe(5);
    }
  });

  it("parses Sparse block-density specs, computes square layout with marginals, and applies frames/ticks", () => {
    const spFig = parseFigureSpec({
      rows: 1,
      cols: 1,
      fps: 10,
      cells: [
        {
          id: "c_sp",
          kind: "sparse",
          nrows: 200,
          ncols: 200,
          nnz: 598,
          density: 0.01495,
          sparsity: 0.98505,
          bandwidth: [1, 1],
          pattern: "tridiagonal",
          block_rows: 50,
          block_cols: 50,
          blocks: [
            [0, 0, 10, 0.625],
            [1, 1, 12, 0.75],
          ],
          row_marginal: [0.8, 1.0],
          col_marginal: [0.8, 1.0],
          marginals: true,
          dynamic: true,
          frames: [
            {
              nrows: 200,
              ncols: 200,
              nnz: 200,
              density: 0.005,
              sparsity: 0.995,
              bandwidth: [0, 0],
              pattern: "diagonal",
              block_rows: 50,
              block_cols: 50,
              blocks: [[0, 0, 4, 0.25]],
              row_marginal: [1.0],
              col_marginal: [1.0],
            },
          ],
        },
      ],
    });

    const cSp = spFig.cells[0]!;
    expect(cSp.kind).toBe("sparse");
    if (cSp.kind === "sparse") {
      expect(cSp.allow_3d).toBe(false);
      expect(cSp.pattern).toBe("tridiagonal");
      const lay = computeSparseLayout(
        { id: "c_sp", x: 0, y: 0, width: 400, height: 320 },
        50,
        50,
        true,
        true,
        1,
      );
      expect(lay.mw).toBeCloseTo(lay.mh, 5);
      expect(lay.margPx).toBeGreaterThan(10);

      applyCellOfflineFrame(cSp, 0.1, spFig.fps);
      expect(cSp.nnz).toBe(200);
      expect(cSp.pattern).toBe("diagonal");

      applyTickMessage(spFig, {
        type: "tick",
        t: 0.3,
        updates: [{ id: "c_sp", nnz: 120, pattern: "sparse" }],
      });
      expect(cSp.nnz).toBe(120);
      expect(cSp.pattern).toBe("sparse");
    }
  });

  it("parses Contour & contourf specs, interpolates bilinear hover z, and applies frames/ticks", () => {
    const cFig = parseFigureSpec({
      fps: 10,
      cells: [
        {
          id: "c_ct",
          kind: "contour",
          fill: true,
          lines: true,
          clabel: true,
          nrows: 2,
          ncols: 2,
          x: [0, 2],
          y: [0, 2],
          values: [
            [0, 2],
            [2, 4],
          ],
          x_domain: [0, 2],
          y_domain: [0, 2],
          vmin: 0,
          vmax: 4,
          levels: [0, 2, 4],
          band_colors: ["#440154", "#fde725"],
          isolines: [
            {
              level: 2,
              label: "2",
              color: "#f8fafc",
              paths: [
                [
                  [0, 2],
                  [2, 0],
                ],
              ],
              label_pos: [1, 1, -45],
            },
          ],
          frames: [
            {
              nrows: 2,
              ncols: 2,
              x: [0, 2],
              y: [0, 2],
              values: [
                [0, 2],
                [2, 4],
              ],
              x_domain: [0, 2],
              y_domain: [0, 2],
              vmin: 0,
              vmax: 4,
              levels: [0, 2, 4],
              band_colors: ["#440154", "#fde725"],
              isolines: [],
            },
            {
              nrows: 2,
              ncols: 2,
              x: [0, 2],
              y: [0, 2],
              values: [
                [1, 3],
                [3, 5],
              ],
              x_domain: [0, 2],
              y_domain: [0, 2],
              vmin: 1,
              vmax: 5,
              levels: [1, 3, 5],
              band_colors: ["#3b528b", "#5ec962"],
              isolines: [],
            },
          ],
        },
      ],
    });

    const cCt = cFig.cells[0]!;
    expect(cCt.kind).toBe("contour");
    if (cCt.kind === "contour") {
      expect(cCt.fill).toBe(true);
      expect(cCt.clabel).toBe(true);
      expect(sampleContourBilinear(cCt, 1, 1)).toBeCloseTo(2.0, 5);
      expect(sampleContourBilinear(cCt, 0.5, 0.5)).toBeCloseTo(1.0, 5);

      applyCellOfflineFrame(cCt, 0.1, cFig.fps);
      expect(cCt.vmax).toBe(5);

      applyTickMessage(cFig, {
        type: "tick",
        t: 0.2,
        updates: [{ id: "c_ct", vmin: -1, vmax: 6 }],
      });
      expect(cCt.vmin).toBe(-1);
      expect(cCt.vmax).toBe(6);
    }
  });

  it("parses Quiver vector field specs, computes arrow geometry, and applies frames/ticks", () => {
    const qFig = parseFigureSpec({
      fps: 10,
      cells: [
        {
          id: "c_qv",
          kind: "quiver",
          use_cmap: true,
          normalize: false,
          pivot: "mid",
          scale: 1,
          arrows: [
            [0, 0, 1, 0, 1, 1],
            [1, 1, 0, 2, 2, 2],
          ],
          x_domain: [-1, 2],
          y_domain: [-1, 2],
          cell_dx: 1,
          cell_dy: 1,
          max_mag: 2,
          vmin: 1,
          vmax: 2,
          frames: [
            {
              arrows: [[0, 0, 1, 0, 1, 1]],
              x_domain: [-1, 2],
              y_domain: [-1, 2],
              cell_dx: 1,
              cell_dy: 1,
              max_mag: 1,
              vmin: 0,
              vmax: 1,
            },
            {
              arrows: [[0, 0, 0, 3, 3, 3]],
              x_domain: [-1, 2],
              y_domain: [-1, 2],
              cell_dx: 1,
              cell_dy: 1,
              max_mag: 3,
              vmin: 0,
              vmax: 3,
            },
          ],
        },
      ],
    });

    const cQv = qFig.cells[0]!;
    expect(cQv.kind).toBe("quiver");
    if (cQv.kind === "quiver") {
      expect(cQv.arrows).toHaveLength(2);
      const g = computeQuiverArrowGeom(100, 100, 1, 0, 1, 1, 20, 1, true, "tail");
      expect(g).not.toBeNull();
      expect(g!.x0).toBe(100);
      expect(g!.x1).toBeGreaterThan(100);

      applyCellOfflineFrame(cQv, 0.1, qFig.fps);
      expect(cQv.max_mag).toBe(3);

      applyTickMessage(qFig, {
        type: "tick",
        t: 0.2,
        updates: [{ id: "c_qv", max_mag: 4.5 }],
      });
      expect(cQv.max_mag).toBe(4.5);
    }
  });

  it("parses Streamplot specs, interpolates bilinear hover velocity, and applies frames/ticks", () => {
    const sFig = parseFigureSpec({
      fps: 10,
      cells: [
        {
          id: "c_sp2",
          kind: "streamplot",
          use_cmap: true,
          vary_linewidth: true,
          nrows: 2,
          ncols: 2,
          x: [0, 2],
          y: [0, 2],
          u: [
            [1, 3],
            [1, 3],
          ],
          v: [
            [0, 0],
            [2, 2],
          ],
          x_domain: [0, 2],
          y_domain: [0, 2],
          max_speed: 4,
          vmin: 0,
          vmax: 4,
          streamlines: [
            {
              points: [
                [0, 0, 1, 1],
                [1, 1, 2, 2],
              ],
              arrows: [[0.5, 0.5, 0.707, 0.707, 1.5]],
            },
          ],
          frames: [
            {
              nrows: 2,
              ncols: 2,
              x: [0, 2],
              y: [0, 2],
              u: [
                [1, 3],
                [1, 3],
              ],
              v: [
                [0, 0],
                [2, 2],
              ],
              x_domain: [0, 2],
              y_domain: [0, 2],
              max_speed: 4,
              vmin: 0,
              vmax: 4,
              streamlines: [],
            },
            {
              nrows: 2,
              ncols: 2,
              x: [0, 2],
              y: [0, 2],
              u: [
                [2, 4],
                [2, 4],
              ],
              v: [
                [0, 0],
                [2, 2],
              ],
              x_domain: [0, 2],
              y_domain: [0, 2],
              max_speed: 5,
              vmin: 0,
              vmax: 5,
              streamlines: [],
            },
          ],
        },
      ],
    });

    const cSt = sFig.cells[0]!;
    expect(cSt.kind).toBe("streamplot");
    if (cSt.kind === "streamplot") {
      expect(cSt.vary_linewidth).toBe(true);
      const vel = sampleStreamplotVelocity(cSt, 1, 1);
      expect(vel).not.toBeNull();
      expect(vel!.u).toBeCloseTo(2, 5);
      expect(vel!.v).toBeCloseTo(1, 5);

      applyCellOfflineFrame(cSt, 0.1, sFig.fps);
      expect(cSt.max_speed).toBe(5);

      applyTickMessage(sFig, {
        type: "tick",
        t: 0.2,
        updates: [{ id: "c_sp2", max_speed: 6.2 }],
      });
      expect(cSt.max_speed).toBe(6.2);
    }
  });

  it("supports Field2D spherical geometry projection, inverse ray-hit, and pole-to-pole orbit", () => {
    resetCamsTest();
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_globe",
          kind: "contour",
          geometry: "spherical",
          elev: -25,
          azim: 40,
          x: [-180, 180],
          y: [-90, 90],
          values: [
            [0, 1],
            [1, 2],
          ],
          levels: [0.5, 1.5],
          band_colors: ["#38bdf8"],
          isolines: [],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("contour");
    if (cell.kind === "contour") {
      expect(cell.geometry).toBe("spherical");
      expect(cell.allow_3d).toBe(true);
      expect(cell.view).toBe("3d");
      expect(cell.elev).toBe(-25);

      const vp = computeSphereVpTest({ x: 0, y: 0, width: 300, height: 240 });
      const p = projSphereTest(0.62, 0.35, vp, -25, 40);
      expect(p.z).toBeGreaterThan(0.5);
      const inv = unprojSphereTest(p.x, p.y, vp, -25, 40);
      expect(inv).not.toBeNull();
      expect(inv!.u).toBeCloseTo(0.62, 4);
      expect(inv!.v).toBeCloseTo(0.35, 4);

      const st = getCamTest("c_globe", "3d", -25, 40, true, true);
      expect(st.spherical).toBe(true);
      orbitCamTest("c_globe", 20, -80, -25, 40);
      expect(st.elev).toBeLessThan(-25);
      expect(st.elev).toBeGreaterThanOrEqual(-89.5);
    }
  });

  it("parses Triplot Sierpinski specs and performs frustum-culled mathematical LOD zoom", () => {
    resetAllTriplotMathZooms();
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_tri",
          kind: "triplot",
          subdivide: "sierpinski",
          depth: 4,
          math_zoom: true,
          fill: true,
          use_cmap: true,
          x: [0, 1, 0.5],
          y: [0, 0, 0.866],
          triangles: [[0, 1, 2]],
          tri_values: [0.5],
          base_triangles: [[0, 0, 1, 0, 0.5, 0.866, 0.5]],
          render_triangles: [[0, 0, 1, 0, 0.5, 0.866, 0.5]],
          x_domain: [-0.06, 1.06],
          y_domain: [-0.06, 0.92],
          vmin: 0,
          vmax: 1,
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("triplot");
    if (cell.kind === "triplot") {
      expect(cell.subdivide).toBe("sierpinski");
      expect(cell.math_zoom).toBe(true);

      const mz = getTriplotMathZoomState("c_tri", cell.x_domain, cell.y_domain);
      mz.plotArea = { x: 0, y: 0, width: 300, height: 300 };
      // Zoom 16x into the bottom-left vertex
      for (let i = 0; i < 4; i++) {
        expect(zoomTriplotMathAt("c_tri", 40, 260, 2.0)).toBe(true);
      }
      const zf = getTriplotZoomFactor(mz);
      expect(zf).toBeCloseTo(16, 1);

      const lod = subdivideVisibleTriangles(
        cell.base_triangles,
        "sierpinski",
        cell.depth,
        mz.xMin,
        mz.xMax,
        mz.yMin,
        mz.yMax,
        300,
        300,
        zf,
      );
      expect(lod.maxReachedDepth).toBeGreaterThanOrEqual(8);
      expect(lod.tris.length).toBeGreaterThan(20);
      expect(lod.tris.length).toBeLessThan(1500);
    }
  });

  it("parses Tricontour specs, interpolates barycentric z, and applies tick updates", () => {
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_tc",
          kind: "tricontour",
          fill: true,
          lines: true,
          clabel: true,
          show_mesh: true,
          show_points: true,
          x: [0, 1, 0, 1],
          y: [0, 0, 1, 1],
          z: [0, 1, 1, 2],
          triangles: [
            [0, 1, 2],
            [1, 3, 2],
          ],
          x_domain: [0, 1],
          y_domain: [0, 1],
          vmin: 0,
          vmax: 2,
          levels: [0, 1, 2],
          band_colors: ["#440154", "#fde725"],
          isolines: [
            {
              level: 1,
              label: "1",
              color: "#ffffff",
              paths: [[[0, 1], [1, 0]]],
              label_pos: [0.5, 0.5, 0],
            },
          ],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("tricontour");
    if (cell.kind === "tricontour") {
      expect(cell.fill).toBe(true);
      expect(cell.show_mesh).toBe(true);
      expect(cell.show_points).toBe(true);
      const midZ = sampleTricontourBarycentric(cell, 0.25, 0.25);
      expect(midZ).not.toBeNull();
      expect(midZ!).toBeCloseTo(0.5, 4);
      expect(sampleTricontourBarycentric(cell, 2.0, 2.0)).toBeNull();

      applyTickMessage(fig, {
        type: "tick",
        t: 0.5,
        updates: [{ id: "c_tc", z: [1, 2, 2, 3], vmin: 1, vmax: 3 }],
      });
      expect(cell.z[0]).toBe(1);
      expect(sampleTricontourBarycentric(cell, 0.25, 0.25)!).toBeCloseTo(1.5, 4);
    }
  });

  it("parses all 6 Space3D chart kinds, projects 3D coordinates, and computes back cube corners", () => {
    const pFront = projectSpace3DPoint(0, -0.5, 0, 200, 150, 100, 30, -90, 0.18);
    const pBack = projectSpace3DPoint(0, 0.5, 0, 200, 150, 100, 30, -90, 0.18);
    expect(pFront.z).toBeLessThan(pBack.z);
    expect(pFront.y).toBeGreaterThan(pBack.y);
    expect(pFront.w).toBeGreaterThan(pBack.w);

    const bc = computeBackCorner(26, -58);
    expect([bc.bx, bc.by, bc.bz]).toEqual([0.5, 0.5, -0.5]);
    expect(lambertShadeFactor([0, 0, 0], [1, 0, 0], [0, 1, 0])).toBeGreaterThan(0.95);

    const fig = parseFigureSpec({
      cells: [
        { id: "c1", kind: "plot3d", series: [{ label: "H", color: "#38bdf8", linewidth: 2, x: [0, 1], y: [0, 1], z: [0, 1] }] },
        { id: "c2", kind: "scatter3d", stems: true, series: [{ label: "S", color: "#10b981", x: [0], y: [0], z: [1], sizes: [7] }] },
        { id: "c3", kind: "surface", mesh_mode: "trisurf", x: [0, 1, 0], y: [0, 0, 1], z: [0, 1, 2], faces: [[0, 1, 2]] },
        { id: "c4", kind: "bar3d", bars: [[0, 0, 0, 0.7, 0.7, 3.5, 3.5, null]] },
        { id: "c5", kind: "quiver3d", arrows: [[0, 0, 0, 1, 1, 1, 1.73, 1.73]] },
        { id: "c6", kind: "voxels", shape: [3, 3, 3], active_count: 1, voxels: [[1, 1, 1, 63, 1, "#f97316"]] },
      ],
    });
    expect(fig.cells.map((c) => c.kind)).toEqual([
      "plot3d",
      "scatter3d",
      "surface",
      "bar3d",
      "quiver3d",
      "voxels",
    ]);
    for (const c of fig.cells) {
      expect("allow_3d" in c && c.allow_3d).toBe(true);
    }
  });

  it("parses Specgram specs (STFT & Mel) and applies live tick updates", () => {
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_sp",
          kind: "specgram",
          fs: 16000,
          nfft: 256,
          mode: "mel",
          scale: "db",
          nrows: 2,
          ncols: 2,
          x: [0.01, 0.02],
          y: [100, 1000],
          values: [
            [-40, -20],
            [-30, -10],
          ],
          x_domain: [0, 0.03],
          y_domain: [0, 2000],
          vmin: -80,
          vmax: 0,
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("specgram");
    if (cell.kind === "specgram") {
      expect(cell.mode).toBe("mel");
      expect(cell.allow_3d).toBe(true);
      applyTickMessage(fig, {
        type: "tick",
        t: 0.1,
        updates: [{ id: "c_sp", values: [[-10, -5], [-8, -2]], vmin: -20, vmax: 0 }],
      });
      expect(cell.values[1]![1]).toBe(-2);
    }
  });

  it("parses Psd specs (Welch dB/linear, peaks) and applies live tick updates", () => {
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_psd",
          kind: "psd",
          fs: 2048,
          nfft: 256,
          scale: "db",
          series: [
            {
              label: "Tone",
              color: "#38bdf8",
              freqs: [0, 256, 512],
              values: [-60, -8, -55],
              peaks: [{ freq: 256, value: -8 }],
            },
          ],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("psd");
    if (cell.kind === "psd") {
      expect(cell.series[0]!.peaks[0]!.freq).toBe(256);
      applyTickMessage(fig, {
        type: "tick",
        t: 0.1,
        updates: [
          {
            id: "c_psd",
            series: [
              {
                label: "Tone",
                color: "#38bdf8",
                freqs: [0, 256, 512],
                values: [-50, -3, -45],
                peaks: [{ freq: 256, value: -3 }],
              },
            ],
          } as never,
        ],
      });
      expect(cell.series[0]!.values[1]).toBe(-3);
    }
  });

  it("parses Spectrum, CrossSpectrum, and Correlogram specs and applies live tick updates", () => {
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_spec",
          kind: "spectrum",
          mode: "angle",
          units: "deg",
          series: [
            { label: "Angle", color: "#38bdf8", freqs: [0, 100, 200], values: [0, 90, -90], peaks: [] },
          ],
        },
        {
          id: "c_xspec",
          kind: "cross_spectrum",
          mode: "cohere",
          series: [
            { label: "Coh", color: "#10b981", freqs: [0, 100, 200], values: [0.1, 0.95, 0.2], phase_deg: [0, 45, -10], peaks: [{ freq: 100, value: 0.95 }] },
          ],
        },
        {
          id: "c_corr",
          kind: "correlogram",
          mode: "xcorr",
          lags: [-2, -1, 0, 1, 2],
          x: [-2, -1, 0, 1, 2],
          values: [0.1, 0.2, 0.3, 0.92, 0.15],
          conf_bound: 0.25,
          peak_lag: 1,
          peak_x: 1,
          peak_val: 0.92,
        },
      ],
    });
    expect(fig.cells.map((c) => c.kind)).toEqual(["spectrum", "cross_spectrum", "correlogram"]);
    const corr = fig.cells[2]!;
    if (corr.kind === "correlogram") {
      expect(corr.peak_lag).toBe(1);
      applyTickMessage(fig, {
        type: "tick",
        t: 0.2,
        updates: [{ id: "c_corr", peak_lag: 2, peak_x: 2, peak_val: 0.88 } as never],
      });
      expect(corr.peak_lag).toBe(2);
    }
  });

  it("parses Polar specs (line, bar/wind-rose, scatter, radial thresholds) and applies live tick updates", () => {
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_pol",
          kind: "polar",
          start_angle: 90,
          clockwise: true,
          theta_unit: "deg",
          compass: true,
          layers: [
            {
              type: "bar",
              theta: [0, 90, 180, 270],
              r: [3, 4, 2, 5],
              width: [45, 45, 45, 45],
              color: "#38bdf8",
              label: "Wind",
            },
          ],
          thresholds: [{ r: 4.5, label: "Gale", color: "#f43f5e" }],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("polar");
    if (cell.kind === "polar") {
      expect(cell.compass).toBe(true);
      expect(cell.thresholds[0]!.r).toBe(4.5);
      applyTickMessage(fig, {
        type: "tick",
        t: 0.1,
        updates: [
          {
            id: "c_pol",
            layers: [{ type: "bar", theta: [0, 90], r: [6, 7], width: [45, 45], color: "#38bdf8" }],
          } as never,
        ],
      });
      expect(cell.layers[0]!.r[1]).toBe(7);
    }
  });

  it("parses nonlinear AxisScaleSpec (log10, log2, symlog, sequence, lut) and maps coordinates accurately", async () => {
    const { scaleFraction, computeScaleTicks, formatScaleTick } = await import(
      "../src/charts/scales"
    );
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_log",
          kind: "plot",
          xscale: "log2",
          yscale: "log",
          xscale_spec: { type: "log", base: 2 },
          yscale_spec: { type: "log", base: 10 },
          series: [{ label: "Pow", x: [1, 2, 4, 8], y: [1, 10, 100, 1000] }],
        },
        {
          id: "c_seq",
          kind: "plot",
          xscale: "sequence",
          xscale_spec: { type: "sequence", ticks: [1, 2, 4, 8, 16] },
          series: [{ label: "Seq", x: [1, 4, 16], y: [1, 2, 3] }],
        },
      ],
    });
    const c0 = fig.cells[0]!;
    expect(c0.kind).toBe("plot");
    if (c0.kind === "plot") {
      expect(c0.xscale_spec?.type).toBe("log");
      expect(c0.xscale_spec?.base).toBe(2);
      // On log2 [1, 8], 2 is at 1/3 and 4 is at 2/3!
      expect(scaleFraction(2, 1, 8, c0.xscale_spec)).toBeCloseTo(1 / 3, 5);
      expect(scaleFraction(4, 1, 8, c0.xscale_spec)).toBeCloseTo(2 / 3, 5);
      const { major } = computeScaleTicks(1, 1000, 5, c0.yscale_spec);
      expect(major).toEqual([1, 10, 100, 1000]);
      expect(formatScaleTick(100000, c0.yscale_spec)).toBe("10⁵");
    }
    const c1 = fig.cells[1]!;
    if (c1.kind === "plot") {
      // On sequence [1, 2, 4, 8, 16], 4 is exactly halfway (index 2 of 0..4)!
      expect(scaleFraction(4, 1, 16, c1.xscale_spec)).toBeCloseTo(0.5, 5);
    }
  });

  it("re-clips infinite analytic thresholds dynamically during Axis2D data-space pan and scroll/zoom", async () => {
    const {
      applyAxis2DPanZoom,
      panAxis2DData,
      registerAxis2DPanZoomArea,
      resetAxis2DPanZoom,
      resolveThresholdGeometry,
      scrollAxis2DDataByWheel,
    } = await import("../src/charts/axis2d");

    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_inf_pan",
          kind: "plot",
          series: [{ label: "S", x: [0, 10], y: [0, 10] }],
          thresholds: [
            {
              label: "y = 0.5x",
              color: "#38bdf8",
              analytic: { kind: "line", x1: 0, y1: 0, dx: 1, dy: 0.5 },
              contour_lines: [[[0, 0], [10, 5]]],
            },
            {
              label: "Ray +inf",
              color: "#10b981",
              analytic: { kind: "segments", segments: [[2, 3, "+inf", 3]] },
              contour_lines: [[[2, 3], [10, 3]]],
            },
            {
              label: "Upper +inf",
              color: "#ef4444",
              fill_alpha: 0.15,
              analytic: {
                kind: "axis",
                y_mode: "gt",
                y0: 4,
                y1: null,
                x_mode: null,
                x0: null,
                x1: null,
                fill: true,
              },
              fill_polygons: [[[0, 4], [10, 4], [10, 10], [0, 10]]],
            },
          ],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("plot");
    if (cell.kind === "plot") {
      const baseBounds = { xMin: 0, xMax: 10, yMin: 0, yMax: 10 };
      const area = { x: 50, y: 20, width: 200, height: 200 };
      applyAxis2DPanZoom(cell.id, baseBounds, true);
      registerAxis2DPanZoomArea(cell.id, area, true);

      // Drag left by 200px (= 1 full plot width) -> shifts x window to [10, 20]
      expect(panAxis2DData(cell.id, -200, 0)).toBe(true);
      const panned = applyAxis2DPanZoom(cell.id, baseBounds, true);
      expect(panned.xMin).toBeCloseTo(10, 5);
      expect(panned.xMax).toBeCloseTo(20, 5);

      // Infinite line y = 0.5x now clips cleanly from (10, 5) to (20, 10)
      const gLine = resolveThresholdGeometry(cell.thresholds[0]!, panned);
      expect(gLine.contourLines).toHaveLength(1);
      expect(gLine.contourLines[0]![0]![0]).toBeCloseTo(10, 5);
      expect(gLine.contourLines[0]![0]![1]).toBeCloseTo(5, 5);
      expect(gLine.contourLines[0]![1]![0]).toBeCloseTo(20, 5);
      expect(gLine.contourLines[0]![1]![1]).toBeCloseTo(10, 5);

      // +inf ray extends automatically to xMax = 20
      const gRay = resolveThresholdGeometry(cell.thresholds[1]!, panned);
      expect(gRay.contourLines[0]![1]![0]).toBeCloseTo(20, 5);

      // +inf half-plane spans [10, 20] x [4, 10]
      const gSpan = resolveThresholdGeometry(cell.thresholds[2]!, panned);
      expect(gSpan.fillPolygons[0]![0]![0]).toBeCloseTo(10, 5);
      expect(gSpan.fillPolygons[0]![1]![0]).toBeCloseTo(20, 5);

      // Wheel zoom out inside plot area widens the data window
      expect(scrollAxis2DDataByWheel(cell.id, 0, 120, 150, 120, false)).toBe(true);
      const zoomed = applyAxis2DPanZoom(cell.id, baseBounds, true);
      expect(zoomed.xMax - zoomed.xMin).toBeGreaterThan(10.5);

      // Reset restores original bounds
      expect(resetAxis2DPanZoom(cell.id)).toBe(true);
      const restored = applyAxis2DPanZoom(cell.id, baseBounds, true);
      expect(restored.xMin).toBeCloseTo(0, 5);
      expect(restored.xMax).toBeCloseTo(10, 5);
    }
  });

  it("parses Tex specs (equations, multi-line proofs, matrices) and applies tick/frame updates", () => {
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_tex",
          kind: "tex",
          label: "Gaussian Integral",
          align: "left",
          font_size: 22,
          numbered: true,
          lines: [
            {
              id: "line_0",
              index: 0,
              raw: "f(x) = 5x + 2",
              ast: {
                type: "row",
                items: [
                  { type: "sym", value: "f", style: "italic" },
                  { type: "sym", value: "(", style: "upright" },
                  { type: "sym", value: "x", style: "italic" },
                  { type: "sym", value: ")", style: "upright" },
                  { type: "sym", value: "=", style: "upright", bin: true },
                  { type: "sym", value: "5", style: "upright" },
                  { type: "sym", value: "x", style: "italic" },
                  { type: "sym", value: "+", style: "upright", bin: true },
                  { type: "sym", value: "2", style: "upright" },
                ],
              },
              note: "Linear",
              color: "#38bdf8",
              highlighted: true,
            },
          ],
          frames: null,
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("tex");
    if (cell.kind === "tex") {
      expect(cell.numbered).toBe(true);
      expect(cell.align).toBe("left");
      expect(cell.lines).toHaveLength(1);
      expect(cell.lines[0]!.note).toBe("Linear");
      expect(cell.lines[0]!.highlighted).toBe(true);
      expect(cell.lines[0]!.ast.type).toBe("row");
    }
  });

  it("evaluates TeX math expressions and auto-scrolls linked Plot viewport to hovered fn_eval points", async () => {
    const { evalTexMath, sampleTexFunction } = await import("../src/charts/math_eval");
    const {
      applyAxis2DPanZoom,
      registerAxis2DPanZoomArea,
      scrollAxis2DToPoint,
      stepAxis2DAutoScrolls,
    } = await import("../src/charts/axis2d");
    const {
      consumeTexHoverChanged,
      getActiveTexHoverLink,
      setActiveTexHoverLink,
    } = await import("../src/charts/tex");

    expect(evalTexMath("5x + 2", { x: 5 })).toBeCloseTo(27, 6);
    expect(evalTexMath("\\frac{x^2}{2} + \\sqrt{16}", { x: 4 })).toBeCloseTo(12, 6);
    const sampled = sampleTexFunction("5x + 2", "x", 0, 10, 21);
    expect(sampled.x).toHaveLength(21);
    expect(sampled.y[20]).toBeCloseTo(52, 5);

    // Cross-cell hover link state
    setActiveTexHoverLink({
      texCellId: "c_tex_1",
      lineId: "line_2",
      kind: "fn_eval",
      fnName: "f",
      x: 10,
      y: 52,
    });
    expect(consumeTexHoverChanged()).toBe(true);
    expect(getActiveTexHoverLink()?.x).toBe(10);
    setActiveTexHoverLink(null);

    // Auto-scroll smoothly brings out-of-view (10, 52) into [-2, 6] x [-10, 35]
    const baseBounds = { xMin: -2, xMax: 6, yMin: -10, yMax: 35 };
    applyAxis2DPanZoom("c_plot_linked", baseBounds, true);
    registerAxis2DPanZoomArea("c_plot_linked", { x: 40, y: 20, width: 300, height: 200 }, true);
    expect(scrollAxis2DToPoint("c_plot_linked", 10, 52)).toBe(true);
    for (let i = 0; i < 60; i++) stepAxis2DAutoScrolls();
    const settled = applyAxis2DPanZoom("c_plot_linked", baseBounds, true);
    expect(settled.xMin).toBeLessThan(10);
    expect(settled.xMax).toBeGreaterThan(10);
    expect(settled.yMin).toBeLessThan(52);
    expect(settled.yMax).toBeGreaterThan(52);
  });

  it("parses TexCalculator specs and recomputes live edited expressions & linked functions", async () => {
    const {
      getLiveTexFunctionExpr,
      recomputeTexCalculatorCell,
    } = await import("../src/charts/tex_calculator");

    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_calc",
          kind: "tex_calculator",
          add: true,
          label: "Live Calc",
          lines: [
            { id: "l0", index: 0, default: "f(x) = ", edited: "5x + 2", editable: true, raw: "f(x) = 5x + 2", ast: { type: "row", items: [] } },
            { id: "l1", index: 1, default: "f(5) = ", edited: "", editable: false, raw: "f(5) = ", ast: { type: "row", items: [] } },
            { id: "l2", index: 2, default: "5 + 2 = ", edited: "", editable: true, raw: "5 + 2 = ", ast: { type: "row", items: [] } },
          ],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("tex_calculator");
    if (cell.kind === "tex_calculator") {
      recomputeTexCalculatorCell(cell);
      expect(cell.lines[1]!.calculated).toBe("27");
      expect(cell.lines[2]!.calculated).toBe("7");
      expect(getLiveTexFunctionExpr("c_calc", "f")?.expr).toBe("5x + 2");

      // Simulate user editing f(x) = x^2 - 1 live!
      cell.lines[0]!.edited = "x^2 - 1";
      cell.lines[1]!.committed = false;
      recomputeTexCalculatorCell(cell);
      expect(cell.lines[1]!.calculated).toBe("24");
      expect(cell.lines[1]!.committed).toBe(false);
      expect(getLiveTexFunctionExpr("c_calc", "f")?.expr).toBe("x^2 - 1");

      // Case 1 from screenshot: Unicode superscript `32x³\times5` -> f(5) = 32 * 125 * 5 = 20000
      cell.lines[0]!.edited = "32x³\\times5";
      recomputeTexCalculatorCell(cell, true);
      expect(cell.lines[1]!.calculated).toBe("20000");
      expect(cell.lines[1]!.is_error).toBe(false);

      // Case 2 from screenshot: pole / division by zero `5/x` at x = 0 -> `\text{undefined}`
      cell.lines[0]!.edited = "5/x";
      cell.lines[1]!.default = "f(0) = ";
      recomputeTexCalculatorCell(cell, true);
      expect(cell.lines[1]!.calculated).toBe("\\text{undefined}");
      expect(cell.lines[1]!.is_error).toBe(true);

      // Case 3: malformed syntax `5 *` -> `\text{error}` on definition & `\text{undefined}` on dependent eval
      cell.lines[0]!.edited = "5 *";
      recomputeTexCalculatorCell(cell, true);
      expect(cell.lines[0]!.calculated).toBe("\\text{error}");
      expect(cell.lines[0]!.is_error).toBe(true);
      expect(cell.lines[1]!.calculated).toBe("\\text{undefined}");
    }
  });

  it("parses BrokenBarh (Gantt) specs with lanes, progress, icons, and milestone symbols", () => {
    const fig = parseFigureSpec({
      cells: [
        {
          id: "c_gantt",
          kind: "broken_barh",
          label: "Sprint Roadmap",
          lanes: [
            {
              id: "lane_0",
              index: 0,
              label: "Backend",
              y: 0,
              height: 0.7,
              color: "#38bdf8",
              segments: [
                { start: 0, duration: 3, label: "API", progress: 1.0, group: "Eng" },
                { start: 4, duration: 2.5, label: "Auth", progress: 0.5, group: "Eng" },
              ],
            },
          ],
          milestones: [
            { id: "ms_0", x: 3, y: 0.35, label: "Freeze", symbol: "diamond", color: "#f59e0b", vline: true },
          ],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("broken_barh");
    if (cell.kind === "broken_barh") {
      expect(cell.lanes).toHaveLength(1);
      expect(cell.lanes[0]!.segments).toHaveLength(2);
      expect(cell.lanes[0]!.segments[1]!.progress).toBe(0.5);
      expect(cell.milestones[0]!.symbol).toBe("diamond");
      expect(cell.milestones[0]!.vline).toBe(true);
    }
  });

  it("supports Grafana-style legend filtering (isolate, restore, multi-toggle, reset)", () => {
    resetAllLegendFilters();
    const cellId = "cell_leg_grafana";
    const rects = [
      { id: cellId, row: 0, col: 0, rowSpan: 1, colSpan: 1, x: 40, y: 20, width: 400, height: 260 },
    ];
    registerLegendHitBoxes(cellId, [
      { cellId, label: "Train", relX: 16, relY: 30, width: 60, height: 18 },
      { cellId, label: "Val", relX: 90, relY: 30, width: 50, height: 18 },
      { cellId, label: "Test", relX: 154, relY: 30, width: 55, height: 18 },
    ]);

    // Hit-testing translates cell-local coordinates using live GridRect
    const hitTrain = hitTestLegendItem(40 + 25, 20 + 38, rects);
    expect(hitTrain?.label).toBe("Train");
    expect(hitTestLegendItem(10, 10, rects)).toBeNull();

    // 1. Plain click isolates clicked series (Grafana behavior)
    clickLegendItem(cellId, "Train", false);
    expect(hasActiveLegendFilter(cellId)).toBe(true);
    expect(isLegendItemHidden(cellId, "Train")).toBe(false);
    expect(isLegendItemHidden(cellId, "Val")).toBe(true);
    expect(isLegendItemHidden(cellId, "Test")).toBe(true);

    // 2. Plain click on the already-isolated series restores all
    clickLegendItem(cellId, "Train", false);
    expect(hasActiveLegendFilter(cellId)).toBe(false);
    expect(isLegendItemHidden(cellId, "Train")).toBe(false);
    expect(isLegendItemHidden(cellId, "Val")).toBe(false);
    expect(isLegendItemHidden(cellId, "Test")).toBe(false);

    // 3. Ctrl/Cmd/Shift + click toggles individual items
    clickLegendItem(cellId, "Val", true);
    expect(isLegendItemHidden(cellId, "Train")).toBe(false);
    expect(isLegendItemHidden(cellId, "Val")).toBe(true);
    expect(isLegendItemHidden(cellId, "Test")).toBe(false);

    clickLegendItem(cellId, "Test", true);
    expect(isLegendItemHidden(cellId, "Train")).toBe(false);
    expect(isLegendItemHidden(cellId, "Val")).toBe(true);
    expect(isLegendItemHidden(cellId, "Test")).toBe(true);

    // 4. Multi-toggling off the last remaining visible item restores all
    clickLegendItem(cellId, "Train", true);
    expect(hasActiveLegendFilter(cellId)).toBe(false);
    expect(isLegendItemHidden(cellId, "Train")).toBe(false);
    expect(isLegendItemHidden(cellId, "Val")).toBe(false);
    expect(isLegendItemHidden(cellId, "Test")).toBe(false);

    // 5. Smooth adaptive visibility transition settles cleanly to 0 and 1 (0% idle CPU)
    clickLegendItem(cellId, "Test", false);
    expect(hasActiveLegendFilter(cellId)).toBe(true);
    expect(isAnyLegendTransitioning()).toBe(true);
    // Mid-transition (~130ms): Train is smoothly dropping between 0 and 1
    expect(stepLegendTransitions(0.13)).toBe(true);
    const midVis = getLegendItemVisibility(cellId, "Train");
    expect(midVis).toBeGreaterThan(0.05);
    expect(midVis).toBeLessThan(0.95);
    // After settling (~300ms more): reaches 0 and stops animation loop
    expect(stepLegendTransitions(0.35)).toBe(false);
    expect(getLegendItemVisibility(cellId, "Train")).toBe(0);
    expect(getLegendItemVisibility(cellId, "Test")).toBe(1);
    expect(isAnyLegendTransitioning()).toBe(false);

    // 6. Global reset clears active filters
    resetAllLegendFilters(true);
    expect(hasActiveLegendFilter(cellId)).toBe(false);
    expect(getLegendItemVisibility(cellId, "Train")).toBe(1);
  });

  it("parses Table specs, edits/adds/sorts rows, and fits adaptive curves (1..5+ pts)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_tbl",
      rows: 1,
      cols: 2,
      cells: [
        {
          id: "c_tbl",
          kind: "table",
          label: "Control Points",
          columns: ["x", "y"],
          rows: [
            [0, 1],
            [2, 5],
          ],
          editable: true,
          add_rows: true,
          sortable: true,
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("table");
    if (cell.kind === "table") {
      syncLiveTable(cell);
      expect(getLiveTableColumn("c_tbl", "x")).toEqual([0, 2]);
      expect(getLiveTableColumn("c_tbl", "y")).toEqual([1, 5]);

      // 2 points -> exact line y = 2x + 1
      const fit2 = fitTableCurveClient([0, 2], [1, 5], "auto", 21);
      expect(fit2.equation).toBe("y = 2x + 1");
      expect(fit2.y[10]).toBeCloseTo(3, 5);

      // 1 point -> constant y = 5
      const fit1 = fitTableCurveClient([2], [5], "auto", 11);
      expect(fit1.equation).toBe("y = 5");
      expect(fit1.y.every((v) => Math.abs(v - 5) < 1e-6)).toBe(true);

      // 3 points -> parabola y = x^2 + 1
      const fit3 = fitTableCurveClient([0, 1, 2], [1, 2, 5], "auto", 21);
      expect(fit3.equation).toBe("y = x² + 1");

      // 5 points -> natural cubic spline
      const fit5 = fitTableCurveClient([0, 1, 2, 3, 4], [0, 2, 1, 3, 2], "auto", 41);
      expect(fit5.equation.toLowerCase()).toContain("spline");

      // Interactive row add, edit, sort, delete
      const newIdx = addTableRow(cell);
      expect(newIdx).toBe(2);
      expect(cell.rows[2]![0]).toBe(4);
      editTableCellValue(cell, 2, 1, "17");
      expect(cell.rows[2]![1]).toBe(17);
      sortTableByColumn(cell, 0);
      expect(cell.rows[0]![0]).toBe(0);
      deleteTableRow(cell, 2);
      expect(cell.rows).toHaveLength(2);

      // Add column & CSV import
      const colIdx = addTableColumn(cell);
      expect(colIdx).toBe(2);
      expect(cell.columns).toEqual(["x", "y", "Col 3"]);
      expect(cell.rows[0]).toHaveLength(3);

      expect(loadCsvIntoTable(cell, 'Model;Latency;OK\n"Llama 3";14.2;true\nGemma;9.8;false\n')).toBe(true);
      expect(cell.columns).toEqual(["Model", "Latency", "OK"]);
      expect(cell.rows).toEqual([
        ["Llama 3", 14.2, true],
        ["Gemma", 9.8, false],
      ]);
    }
  });

  it("parses unified Gauge specs (radial & bar/LCD modes) and offline frames", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_gauge",
      rows: 1,
      cols: 2,
      cells: [
        {
          id: "g_rad",
          kind: "gauge",
          mode: "radial",
          min: 0,
          max: 100,
          needle: true,
          items: [{ label: "GPU", value: 78, color: "#f59e0b" }],
          thresholds: [
            { value: 0, color: "#22c55e" },
            { value: 70, color: "#f59e0b" },
            { value: 85, color: "#ef4444" },
          ],
          unit: "%",
        },
        {
          id: "g_bar",
          kind: "gauge",
          mode: "bar",
          bar_style: "lcd",
          orientation: "h",
          segments: 20,
          items: [
            { label: "CPU", value: 45, color: "#22c55e" },
            { label: "RAM", value: 88, color: "#ef4444" },
          ],
        },
      ],
    });
    const cRad = fig.cells[0]!;
    const cBar = fig.cells[1]!;
    expect(cRad.kind).toBe("gauge");
    expect(cBar.kind).toBe("gauge");
    if (cRad.kind === "gauge" && cBar.kind === "gauge") {
      expect(cRad.mode).toBe("radial");
      expect(cRad.needle).toBe(true);
      expect(cRad.items[0]!.value).toBe(78);
      expect(cBar.mode).toBe("bar");
      expect(cBar.bar_style).toBe("lcd");
      expect(cBar.segments).toBe(20);
      expect(cBar.items).toHaveLength(2);
    }
  });

  it("parses Section 9 StateTimeline, StatusHistory, and Candlestick specs with prediction zones", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_sec9",
      rows: 1,
      cols: 3,
      cells: [
        {
          id: "c_st",
          kind: "state_timeline",
          prediction_start: 10,
          lanes: [
            {
              id: "l0",
              label: "API",
              segments: [
                { start: 0, end: 10, state: "OK", color: "#22c55e", predicted: false },
                { start: 10, end: 14, state: "WARN", color: "#f59e0b", predicted: true },
              ],
            },
          ],
          state_legend: [
            { label: "OK", color: "#22c55e" },
            { label: "WARN", color: "#f59e0b" },
          ],
        },
        {
          id: "c_sh",
          kind: "status_history",
          columns: ["T1", "T2", "T+1"],
          prediction_start_col: 2,
          rows: [
            {
              id: "r0",
              label: "DB",
              cells: [
                { state: "OK", color: "#22c55e", predicted: false },
                { state: "ERR", color: "#ef4444", predicted: false },
                { state: "OK", color: "#22c55e", predicted: true },
              ],
            },
          ],
          state_legend: [
            { label: "OK", color: "#22c55e" },
            { label: "ERR", color: "#ef4444" },
          ],
        },
        {
          id: "c_cs",
          kind: "candlestick",
          prediction_start_idx: 1,
          show_volume: true,
          candles: [
            { x: "D1", o: 100, h: 106, l: 98, c: 104, v: 500, predicted: false },
            { x: "D2", o: 104, h: 112, l: 103, c: 110, v: 620, predicted: true },
          ],
          ma_lines: [{ label: "MA2", window: 2, color: "#38bdf8", values: [null, 107] }],
        },
      ],
    });
    expect(fig.cells[0]!.kind).toBe("state_timeline");
    expect(fig.cells[1]!.kind).toBe("status_history");
    expect(fig.cells[2]!.kind).toBe("candlestick");
    if (fig.cells[0]!.kind === "state_timeline") {
      expect(fig.cells[0]!.prediction_start).toBe(10);
      expect(fig.cells[0]!.lanes[0]!.segments[1]!.predicted).toBe(true);
    }
    if (fig.cells[1]!.kind === "status_history") {
      expect(fig.cells[1]!.prediction_start_col).toBe(2);
      expect(fig.cells[1]!.rows[0]!.cells[2]!.predicted).toBe(true);
    }
    if (fig.cells[2]!.kind === "candlestick") {
      expect(fig.cells[2]!.prediction_start_idx).toBe(1);
      expect(fig.cells[2]!.candles[1]!.predicted).toBe(true);
    }
  });

  it("parses NodeGraph algorithm walk specs (Dijkstra steps, distances, path)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_ng_walk",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_ng",
          kind: "node_graph",
          nodes: [
            { id: "A", label: "A", x: 0.1, y: 0.5 },
            { id: "B", label: "B", x: 0.9, y: 0.5 },
          ],
          edges: [{ uid: "e0", source: "A", target: "B", label: "3" }],
          walk: {
            algorithm: "dijkstra",
            speed: 1.5,
            path: ["A", "B"],
            steps: [
              {
                active_node: "A",
                from_node: null,
                to_node: null,
                visited: ["A"],
                frontier: ["B"],
                distances: { A: 0, B: 3 },
                path: [],
                caption: "Dijkstra · Settle A (d=0)",
              },
              {
                active_node: "B",
                from_node: "A",
                to_node: "B",
                visited: ["A", "B"],
                frontier: [],
                distances: { A: 0, B: 3 },
                path: ["A", "B"],
                caption: "Shortest path: A → B (cost=3)",
              },
            ],
          },
          walk_time: 0.5,
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("node_graph");
    if (cell.kind === "node_graph") {
      expect(cell.walk?.algorithm).toBe("dijkstra");
      expect(cell.walk?.speed).toBe(1.5);
      expect(cell.walk?.steps.length).toBe(2);
      expect(cell.walk?.steps[1]!.distances["B"]).toBe(3);
      expect(cell.walk?.path).toEqual(["A", "B"]);
      expect(cell.walk_time).toBe(0.5);
    }
  });

  it("parses Traces / Waterfall specs with hierarchy, description, clickable links, and critical path", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_traces",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_tr",
          kind: "traces",
          unit: "ms",
          critical_path: true,
          t_min: 0,
          t_max: 420,
          service_legend: [
            { label: "gateway", color: "#38bdf8" },
            { label: "inference", color: "#a855f7" },
          ],
          spans: [
            {
              id: "req",
              name: "POST /chat",
              parent: null,
              depth: 0,
              has_children: true,
              start: 0,
              duration: 420,
              self_time: 230,
              service: "gateway",
              description: "Root request",
              link: "https://grafana.example.com/trace/1",
              status: "ok",
              color: "#38bdf8",
              on_critical_path: true,
              tags: { env: "prod" },
            },
            {
              id: "llm",
              name: "llm.generate",
              parent: "req",
              depth: 1,
              has_children: false,
              start: 230,
              duration: 190,
              self_time: 190,
              service: "inference",
              description: "128 tokens decoded",
              link: null,
              status: "warn",
              color: "#a855f7",
              on_critical_path: true,
              tags: {},
            },
          ],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("traces");
    if (cell.kind === "traces") {
      expect(cell.spans).toHaveLength(2);
      expect(cell.spans[0]!.link).toBe("https://grafana.example.com/trace/1");
      expect(cell.spans[0]!.description).toBe("Root request");
      expect(cell.spans[1]!.status).toBe("warn");
      expect(cell.spans[1]!.on_critical_path).toBe(true);
    }
  });

  it("parses FlameGraph / Icicle specs with module palette, diff values, and vscode links", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_fg",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_fg",
          kind: "flame_graph",
          direction: "icicle",
          palette: "package",
          unit: "ms",
          total_value: 200,
          max_depth: 1,
          package_legend: [{ label: "torch", color: "#38bdf8" }],
          frames: [
            {
              id: "fg_0",
              parent_id: null,
              name: "torch.train",
              path: "torch.train",
              package: "torch",
              depth: 0,
              x0: 0,
              x1: 1,
              value: 200,
              self_value: 20,
              pct: 100,
              diff: null,
              link: "vscode://file/train.py:10",
              color: "#38bdf8",
            },
          ],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("flame_graph");
    if (cell.kind === "flame_graph") {
      expect(cell.direction).toBe("icicle");
      expect(cell.palette).toBe("package");
      expect(cell.frames[0]!.link).toBe("vscode://file/train.py:10");
    }
  });

  it("parses Model3D specs (wireframe/solid/rainbow, isometric, static/fix/rotate exposition)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_model",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_m",
          kind: "model",
          mode: "solid",
          exposition: "rotate",
          rotate_speed: 45,
          projection: "ortho",
          elev: 35.264,
          azim: 45,
          texture: "rainbow",
          vertices: [
            [-0.5, -0.5, -0.5],
            [0.5, -0.5, -0.5],
            [0.5, 0.5, -0.5],
          ],
          faces: [[0, 1, 2]],
          face_colors: ["#ff00aa"],
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("model");
    if (cell.kind === "model") {
      expect(cell.exposition).toBe("rotate");
      expect(cell.rotate_speed).toBe(45);
      expect(cell.projection).toBe("ortho");
      expect(cell.vertices).toHaveLength(3);
      expect(cell.face_colors[0]).toBe("#ff00aa");
    }
  });

  it("parses Pavage specs (Escher tile, lattice vectors, auto-checker, and editable handles)", () => {
    const fig = parseFigureSpec({
      version: "0.1",
      id: "fig_pav",
      rows: 1,
      cols: 1,
      cells: [
        {
          id: "c_pav",
          kind: "pavage",
          tile_name: "Escher Monkey",
          polygon: [[0, 0], [1, 0], [1, 1], [0, 1]],
          escher_left: [[-0.15, 0.4]],
          escher_bottom: [[0.5, -0.15]],
          v1: [1, 0],
          v2: [0, 1],
          repeat: [4, 3],
          editable: true,
          check: { valid: true, coverage: 1, overlap: 0, gap: 0, message: "Valid Tiling · 100% coverage" },
        },
      ],
    });
    const cell = fig.cells[0]!;
    expect(cell.kind).toBe("pavage");
    if (cell.kind === "pavage") {
      expect(cell.editable).toBe(true);
      expect(cell.check.valid).toBe(true);
      expect(cell.escher_left).toHaveLength(1);
    }
  });
});
