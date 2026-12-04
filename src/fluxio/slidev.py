"""Slidev presentation integration: native Vue 3 `<Fluxio>` component + dynamic Dark/Light themes."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .html_export import get_viewer_bundle_js
from .theme import resolve_theme

SLIDEV_DARK_THEME: dict[str, Any] = {
    "name": "dark",
    "background": "#121212",
    "transparent": True,
    "no_bg": True,
    "accent": "#38bdf8",
    "padding": 12,
    "gap": 14,
    "radius": 12,
}

SLIDEV_LIGHT_THEME: dict[str, Any] = {
    "name": "light",
    "background": "#ffffff",
    "transparent": True,
    "no_bg": True,
    "accent": "#2563eb",
    "padding": 12,
    "gap": 14,
    "radius": 12,
}

_FLUXIO_VUE_TEMPLATE = """<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import Fluxio from "./fluxio-viewer.js";
import { fluxioSlidevThemes, type SlidevFluxioThemeConfig } from "./fluxio-themes";

const bundledSpecs = import.meta.glob(
  ["../charts/**/*.json", "/charts/**/*.json"],
  { eager: true, import: "default" },
) as Record<string, unknown>;

const props = withDefaults(
  defineProps<{
    /** Chart filename stem inside `charts/` (e.g. `name="bench"` -> `charts/bench.json`). */
    name?: string;
    /** Inline Fluxio FigureSpec JSON object (alternative to `name`). */
    spec?: Record<string, unknown> | null;
    /** Optional URL to fetch a JSON spec dynamically at runtime. */
    src?: string;
    /** CSS width of the chart container. */
    width?: string;
    /** CSS height of the chart container. */
    height?: string;
    /** Theme mode: `'auto'` follows Slidev dark/light live, `'spec'` keeps exact Python theme. */
    theme?: "auto" | "dark" | "light" | "spec";
    /** Per-component overrides merged onto the default Dark theme. */
    darkTheme?: SlidevFluxioThemeConfig | null;
    /** Per-component overrides merged onto the default Light theme. */
    lightTheme?: SlidevFluxioThemeConfig | null;
    /** Highest-priority style overrides applied in both Dark and Light modes. */
    styleOverride?: SlidevFluxioThemeConfig | null;
    /** Shorthand style props for quick inline Markdown customization. */
    accent?: string;
    variant?: "classic" | "reverse" | "text";
    transparent?: boolean;
    /** Strip outer canvas background, card fill veil, and opaque chart boxes (enabled by default in Slidev). */
    noBg?: boolean;
    /** Strip the outer card border, crescent, and padding so the raw visual floats directly on the slide. */
    frameless?: boolean;
    background?: string;
    fontScale?: number;
    padding?: number;
    radius?: number;
    /** Keep explicit `fig.style(background=...)` from Python instead of transparent slide background. */
    preserveSpecBackground?: boolean;
    /** Toolbar visibility (`'hover'` keeps slides clean until hovered). */
    toolbar?: "hover" | "always" | "none";
    /** Automatically play animations when the slide enters view. */
    autoplay?: boolean;
    /** Rewind and replay animations (`switch()`, `f(t)`) each time the slide/v-click becomes visible. */
    restartOnEnter?: boolean;
  }>(),
  {
    width: "100%",
    height: "380px",
    theme: "auto",
    toolbar: "hover",
    noBg: true,
    frameless: false,
    preserveSpecBackground: false,
    autoplay: true,
    restartOnEnter: true,
  },
);

const hostRef = ref<HTMLDivElement | null>(null);
const fetchedSpec = ref<Record<string, unknown> | null>(null);
const errorMsg = ref<string>("");
const isDark = ref<boolean>(true);

let viewer: ReturnType<typeof Fluxio.mount> | null = null;
let domObserver: MutationObserver | null = null;
let visObserver: IntersectionObserver | null = null;
let mediaQuery: MediaQueryList | null = null;
let wasVisible = false;

function resolveBundledSpec(rawName: string | undefined): Record<string, unknown> | null {
  if (!rawName) return null;
  const clean = rawName.trim().replace(/^\\/+/, "").replace(/\\.json$/i, "");
  const candidates = [
    `../charts/${clean}.json`,
    `/charts/${clean}.json`,
    `../${clean}.json`,
    `/${clean}.json`,
  ];
  for (const key of candidates) {
    if (key in bundledSpecs && bundledSpecs[key]) {
      return bundledSpecs[key] as Record<string, unknown>;
    }
  }
  for (const [k, val] of Object.entries(bundledSpecs)) {
    if (k.endsWith(`/${clean}.json`) && val) {
      return val as Record<string, unknown>;
    }
  }
  return null;
}

const activeRawSpec = computed<Record<string, unknown> | null>(() => {
  if (props.spec) return props.spec;
  if (props.name) return resolveBundledSpec(props.name);
  return fetchedSpec.value;
});

function detectSlidevDark(): boolean {
  if (props.theme === "dark") return true;
  if (props.theme === "light") return false;
  if (typeof document === "undefined") return true;

  const el = hostRef.value;
  const slideScoped = el?.closest(".dark, .light, [data-theme]");
  if (slideScoped) {
    if (slideScoped.classList.contains("dark")) return true;
    if (slideScoped.classList.contains("light")) return false;
    const dt = slideScoped.getAttribute("data-theme");
    if (dt === "dark") return true;
    if (dt === "light") return false;
  }

  const root = document.documentElement;
  if (root.classList.contains("dark") || document.body?.classList.contains("dark")) {
    return true;
  }
  if (root.classList.contains("light") || document.body?.classList.contains("light")) {
    return false;
  }
  const rootScheme = root.style?.colorScheme || root.getAttribute("data-theme");
  if (rootScheme === "dark") return true;
  if (rootScheme === "light") return false;

  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  }
  return true;
}

function buildInlineOverride(): SlidevFluxioThemeConfig {
  const out: SlidevFluxioThemeConfig = { ...(props.styleOverride ?? {}) };
  if (props.accent !== undefined) out.accent = props.accent;
  if (props.variant !== undefined) out.variant = props.variant;
  if (props.frameless) {
    out.frameless = true;
    out.no_bg = true;
    out.transparent = true;
  } else if (props.noBg !== undefined && !props.preserveSpecBackground) {
    out.no_bg = props.noBg;
    if (props.noBg) out.transparent = true;
  }
  if (props.transparent !== undefined) out.transparent = props.transparent;
  if (props.background !== undefined) {
    out.background = props.background;
    if (props.transparent === undefined) {
      out.transparent = props.background === "transparent";
      if (props.background !== "transparent") {
        out.no_bg = false;
      }
    }
  }
  if (props.fontScale !== undefined) out.font_scale = props.fontScale;
  if (props.padding !== undefined) out.padding = props.padding;
  if (props.radius !== undefined) out.radius = props.radius;
  return out;
}

function computeThemeOverride(
  rawSpec: Record<string, unknown> | null,
): Record<string, unknown> | null {
  const inlineOvr = buildInlineOverride();
  if (props.theme === "spec") {
    if (Object.keys(inlineOvr).length === 0) return null;
    const baseSpecTheme =
      rawSpec && typeof rawSpec.theme === "object" && rawSpec.theme
        ? (rawSpec.theme as Record<string, unknown>)
        : {};
    return { ...baseSpecTheme, ...inlineOvr };
  }

  const darkFlag = isDark.value;
  const deckBase = darkFlag ? fluxioSlidevThemes.dark : fluxioSlidevThemes.light;
  const propModeTheme = darkFlag ? props.darkTheme : props.lightTheme;
  const specOverrides =
    rawSpec && typeof rawSpec.style_overrides === "object" && rawSpec.style_overrides
      ? (rawSpec.style_overrides as Record<string, unknown>)
      : null;

  return Fluxio.resolveSlidevTheme({
    isDark: darkFlag,
    darkTheme: { ...deckBase, ...(propModeTheme ?? {}) },
    lightTheme: { ...deckBase, ...(propModeTheme ?? {}) },
    specStyleOverrides: specOverrides,
    styleOverride: { ...(propModeTheme ?? {}), ...inlineOvr },
    preserveSpecBackground: props.preserveSpecBackground,
  }) as unknown as Record<string, unknown>;
}

function isElementEffectivelyVisible(el: HTMLElement | null): boolean {
  if (!el || typeof window === "undefined") return false;
  if (el.closest(".slidev-vclick-hidden")) return false;
  const rect = el.getBoundingClientRect();
  if (rect.width <= 1 || rect.height <= 1) return false;
  const st = window.getComputedStyle(el);
  if (st.display === "none" || st.visibility === "hidden" || Number(st.opacity) < 0.02) {
    return false;
  }
  return true;
}

function syncVisibilityState(intersecting?: boolean): void {
  if (!viewer) return;
  const domVisible = isElementEffectivelyVisible(hostRef.value);
  const nowVisible = (intersecting ?? true) && domVisible;
  if (nowVisible && !wasVisible) {
    wasVisible = true;
    if (props.restartOnEnter) {
      viewer.restartAnimation(props.autoplay);
    } else {
      viewer.refreshLayout();
      if (props.autoplay) viewer.setPaused(false);
    }
  } else if (!nowVisible && wasVisible) {
    wasVisible = false;
    viewer.setPaused(true);
  }
}

function syncDarkState(): void {
  const next = detectSlidevDark();
  if (next !== isDark.value) {
    isDark.value = next;
  }
  if (viewer) {
    viewer.setThemeOverride(computeThemeOverride(activeRawSpec.value));
  }
}

function mountOrUpdateViewer(): void {
  const el = hostRef.value;
  const spec = activeRawSpec.value;
  if (!el) return;
  if (!spec) {
    if (props.name) {
      errorMsg.value = `Fluxio chart not found: charts/${props.name.replace(/\\.json$/i, "")}.json`;
    }
    return;
  }
  errorMsg.value = "";
  isDark.value = detectSlidevDark();
  const themeOverride = computeThemeOverride(spec) ?? undefined;

  if (!viewer) {
    // Deep-clone spec so offline animation frame mutations stay isolated per slide instance
    const cloned = JSON.parse(JSON.stringify(spec));
    viewer = Fluxio.mount(el, cloned, {
      embed: true,
      toolbar: props.toolbar,
      stopPointerPropagation: true,
      stopWheelPropagation: true,
      themeOverride,
      autoplay: props.autoplay,
    });
    wasVisible = isElementEffectivelyVisible(el);
  } else {
    const cloned = JSON.parse(JSON.stringify(spec));
    viewer.setSpec(cloned);
    viewer.setThemeOverride(themeOverride ?? null);
  }
}

async function loadRemoteSrc(): Promise<void> {
  if (!props.src) {
    fetchedSpec.value = null;
    return;
  }
  try {
    const res = await fetch(props.src);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    fetchedSpec.value = (await res.json()) as Record<string, unknown>;
  } catch (err) {
    errorMsg.value = `Failed to load ${props.src}: ${String(err)}`;
  }
}

onMounted(() => {
  if (props.src) {
    void loadRemoteSrc();
  }
  mountOrUpdateViewer();

  if (typeof MutationObserver !== "undefined" && typeof document !== "undefined") {
    domObserver = new MutationObserver(() => {
      syncDarkState();
      syncVisibilityState();
    });
    domObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "data-theme", "style"],
    });
    if (document.body) {
      domObserver.observe(document.body, {
        attributes: true,
        attributeFilter: ["class", "data-theme"],
      });
    }
    const slideRoot = hostRef.value?.closest(".slidev-page, .slidev-layout");
    if (slideRoot) {
      domObserver.observe(slideRoot, {
        attributes: true,
        subtree: true,
        attributeFilter: ["class", "data-theme", "style"],
      });
    }
  }

  if (typeof IntersectionObserver !== "undefined" && hostRef.value) {
    visObserver = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry) {
          syncVisibilityState(entry.isIntersecting && entry.intersectionRatio > 0.05);
        }
      },
      { threshold: [0, 0.1, 0.5] },
    );
    visObserver.observe(hostRef.value);
  }

  if (typeof window !== "undefined" && window.matchMedia) {
    mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    mediaQuery.addEventListener?.("change", syncDarkState);
  }
});

watch(() => props.src, () => {
  void loadRemoteSrc();
});

watch(activeRawSpec, () => {
  mountOrUpdateViewer();
});

watch(
  () => [
    props.theme,
    props.darkTheme,
    props.lightTheme,
    props.styleOverride,
    props.accent,
    props.variant,
    props.transparent,
    props.noBg,
    props.frameless,
    props.background,
    props.fontScale,
    props.padding,
    props.radius,
    props.preserveSpecBackground,
  ],
  () => {
    syncDarkState();
  },
  { deep: true },
);

onBeforeUnmount(() => {
  domObserver?.disconnect();
  visObserver?.disconnect();
  mediaQuery?.removeEventListener?.("change", syncDarkState);
  viewer?.destroy();
  viewer = null;
});
</script>

<template>
  <div
    class="fluxio-slidev-wrap"
    :style="{ width: props.width, height: props.height, position: 'relative' }"
  >
    <div
      ref="hostRef"
      class="fluxio-slidev-host"
      style="width: 100%; height: 100%;"
    />
    <div v-if="errorMsg" class="fluxio-slidev-error">
      {{ errorMsg }}
    </div>
  </div>
</template>

<style scoped>
.fluxio-slidev-wrap,
.fluxio-slidev-host {
  display: block;
  box-sizing: border-box;
  background: transparent !important;
}
.fluxio-slidev-error {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
  border-radius: 10px;
  border: 1px dashed rgba(248, 113, 113, 0.6);
  color: #ef4444;
  font-family: ui-monospace, monospace;
  font-size: 13px;
}
</style>
"""


_FLUXIO_VIEWER_DTS = """export interface FluxioViewerInstance {
  setThemeOverride(override: Record<string, unknown> | null): void;
  setSpec(rawSpec: unknown): void;
  getSpec(): Record<string, unknown>;
  restartAnimation(autoPlay?: boolean): void;
  setPaused(paused: boolean): void;
  refreshLayout(): void;
  draw(elapsed?: number): void;
  destroy(): void;
}

export interface FluxioMountOptions {
  wsUrl?: string;
  embed?: boolean;
  noBg?: boolean;
  frameless?: boolean;
  toolbar?: "always" | "hover" | "none";
  stopWheelPropagation?: boolean;
  stopPointerPropagation?: boolean;
  themeOverride?: Record<string, unknown>;
  autoplay?: boolean;
}

export interface ResolveSlidevThemeOptions {
  isDark: boolean;
  darkTheme?: Record<string, unknown> | null;
  lightTheme?: Record<string, unknown> | null;
  specStyleOverrides?: Record<string, unknown> | null;
  styleOverride?: Record<string, unknown> | null;
  preserveSpecBackground?: boolean;
}

export declare const Fluxio: {
  mount(
    target: HTMLElement | string,
    spec: unknown,
    options?: FluxioMountOptions,
  ): FluxioViewerInstance;
  resolveSlidevTheme(options: ResolveSlidevThemeOptions): Record<string, unknown>;
  SLIDEV_DARK_THEME: Record<string, unknown>;
  SLIDEV_LIGHT_THEME: Record<string, unknown>;
};

export default Fluxio;
"""


def _render_themes_ts(
    dark_cfg: Mapping[str, Any],
    light_cfg: Mapping[str, Any],
) -> str:
    dark_json = json.dumps(dict(dark_cfg), indent=2, ensure_ascii=False)
    light_json = json.dumps(dict(light_cfg), indent=2, ensure_ascii=False)
    indented_dark = "\n  ".join(dark_json.splitlines())
    indented_light = "\n  ".join(light_json.splitlines())
    return f"""// Default Dark & Light themes for <Fluxio /> inside Slidev.
// Edit freely to match your presentation palette — preserved across fx.setup_slidev() updates!

export interface SlidevFluxioThemeConfig {{
  name?: "dark" | "light" | "presentation";
  variant?: "classic" | "reverse" | "text";
  background?: string;
  transparent?: boolean;
  no_bg?: boolean;
  frameless?: boolean;
  accent?: string;
  accent_side?: "left" | "right" | "top" | "bottom" | "none";
  accent_width?: number;
  surface?: string;
  surface_opacity?: number;
  border?: string;
  border_opacity?: number;
  border_width?: number;
  hover_border_width?: number;
  text?: string;
  text_opacity?: number;
  muted?: string;
  unit_color?: string;
  title_color?: string;
  subtitle_color?: string;
  font?: string;
  font_scale?: number;
  padding?: number;
  gap?: number;
  radius?: number;
  hover_ms?: number;
}}

export const fluxioSlidevThemes: {{
  dark: SlidevFluxioThemeConfig;
  light: SlidevFluxioThemeConfig;
}} = {{
  dark: {indented_dark},
  light: {indented_light},
}};
"""


def setup_slidev(
    project_dir: str | Path,
    *,
    dark_theme: Mapping[str, Any] | None = None,
    light_theme: Mapping[str, Any] | None = None,
    overwrite_themes: bool = False,
) -> dict[str, Path]:
    """Install or update the self-contained `<Fluxio />` Vue component and dual themes in a Slidev project.

    Creates:
    - `<project_dir>/components/Fluxio.vue` (auto-registered by Slidev, bundles `charts/*.json` for NAS & single-file HTML)
    - `<project_dir>/components/fluxio-viewer.js` (zero-dependency Fluxio `<canvas>` runtime included once)
    - `<project_dir>/components/fluxio-themes.ts` (editable Dark & Light default themes; preserved unless `overwrite_themes=True` or theme dicts are passed)
    - `<project_dir>/charts/` (folder where `fig.save("<project_dir>/charts/<name>.json")` writes specs)
    """
    root = Path(project_dir)
    comp_dir = root / "components"
    charts_dir = root / "charts"
    comp_dir.mkdir(parents=True, exist_ok=True)
    charts_dir.mkdir(parents=True, exist_ok=True)

    merged_dark = {**SLIDEV_DARK_THEME, **(dict(dark_theme) if dark_theme else {})}
    merged_light = {**SLIDEV_LIGHT_THEME, **(dict(light_theme) if light_theme else {})}

    # Validate both theme configurations eagerly so typos fail fast in Python
    resolve_theme(str(merged_dark.get("name", "dark")), merged_dark)
    resolve_theme(str(merged_light.get("name", "light")), merged_light)

    bundle_js = get_viewer_bundle_js()
    viewer_path = comp_dir / "fluxio-viewer.js"
    viewer_path.write_text(
        "/* Auto-generated by fluxio.setup_slidev() — do not edit manually */\n"
        f"{bundle_js}\n"
        "export { Fluxio };\n"
        "export default Fluxio;\n",
        encoding="utf-8",
    )
    viewer_dts_path = comp_dir / "fluxio-viewer.d.ts"
    viewer_dts_path.write_text(_FLUXIO_VIEWER_DTS, encoding="utf-8")

    themes_path = comp_dir / "fluxio-themes.ts"
    should_write_themes = (
        not themes_path.exists()
        or overwrite_themes
        or dark_theme is not None
        or light_theme is not None
    )
    if should_write_themes:
        themes_path.write_text(
            _render_themes_ts(merged_dark, merged_light),
            encoding="utf-8",
        )

    component_path = comp_dir / "Fluxio.vue"
    component_path.write_text(_FLUXIO_VUE_TEMPLATE, encoding="utf-8")

    return {
        "component": component_path,
        "viewer": viewer_path,
        "themes": themes_path,
        "charts_dir": charts_dir,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m fluxio.slidev",
        description="Install or update the Fluxio interactive component & dual Dark/Light themes in a Slidev project.",
    )
    parser.add_argument(
        "project_dir",
        help="Path to the target Slidev project root directory.",
    )
    parser.add_argument(
        "--dark-accent",
        default=None,
        help="Optional accent hex color for Slidev Dark mode (e.g. '#38bdf8').",
    )
    parser.add_argument(
        "--light-accent",
        default=None,
        help="Optional accent hex color for Slidev Light mode (e.g. '#2563eb').",
    )
    parser.add_argument(
        "--overwrite-themes",
        action="store_true",
        help="Reset components/fluxio-themes.ts to defaults even if it already exists.",
    )
    args = parser.parse_args(argv)

    dark_ovr = {"accent": args.dark_accent} if args.dark_accent else None
    light_ovr = {"accent": args.light_accent} if args.light_accent else None

    paths = setup_slidev(
        args.project_dir,
        dark_theme=dark_ovr,
        light_theme=light_ovr,
        overwrite_themes=args.overwrite_themes,
    )
    print(f"Installed Fluxio Slidev component -> {paths['component']}")
    print(f"Dual Dark/Light themes config     -> {paths['themes']}")
    print(f"Charts JSON folder                -> {paths['charts_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
