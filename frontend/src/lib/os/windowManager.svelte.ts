/**
 * Global Svelte 5 rune Window Manager for the Cozy-Tech Neo-Skeuomorphic Desktop OS.
 * Manages multi-window focus stacking, cascading Reader windows, smart route-to-window
 * reconciliation, viewport clamping, swappable wallpapers, and OS/Reader graceful degradation.
 */

export type ExperienceMode = 'os' | 'reader';
export type WallpaperId = 'diorama' | 'blueprint' | 'kelp' | 'parchment';
export type WindowAppType = 'timeline' | 'post' | 'on-this-day' | 'search' | 'about';

export interface WindowRect {
	x: number;
	y: number;
	width: number;
	height: number;
}

export interface ViewportSize {
	width: number;
	height: number;
}

export interface DesktopWindow {
	id: string;
	path: string;
	title: string;
	appType: WindowAppType;
	data: Record<string, unknown> | null;
	loading: boolean;
	error: string | null;
	x: number;
	y: number;
	width: number;
	height: number;
	minWidth: number;
	minHeight: number;
	zIndex: number;
	minimized: boolean;
	maximized: boolean;
	restoreRect: WindowRect | null;
}

export interface OpenWindowOptions {
	title?: string;
	appType?: WindowAppType;
	data?: Record<string, unknown> | null;
	replaceWindowId?: string;
	centered?: boolean;
}

export type RouteDataLoader = (path: string) => Promise<Record<string, unknown> | null>;

export const OS_MENUBAR_HEIGHT = 38;
export const OS_DOCK_RESERVE = 64;
export const OS_DESKTOP_BREAKPOINT = 900;
export const CASCADE_STEP_PX = 28;

export const WALLPAPER_OPTIONS: ReadonlyArray<{ id: WallpaperId; label: string }> = [
	{ id: 'diorama', label: 'Pine Diorama' },
	{ id: 'blueprint', label: 'Blueprint Grid' },
	{ id: 'kelp', label: 'Kelp Waves' },
	{ id: 'parchment', label: 'Calm Paper' }
];

const DEFAULT_WINDOW_DIMENSIONS: Record<
	WindowAppType,
	{ width: number; height: number; minWidth: number; minHeight: number }
> = {
	timeline: { width: 960, height: 680, minWidth: 520, minHeight: 380 },
	post: { width: 820, height: 660, minWidth: 440, minHeight: 360 },
	'on-this-day': { width: 760, height: 580, minWidth: 420, minHeight: 340 },
	search: { width: 640, height: 480, minWidth: 380, minHeight: 300 },
	about: { width: 620, height: 500, minWidth: 380, minHeight: 300 }
};

export function normalizeRoutePath(rawPath: string): string {
	const trimmed = rawPath.trim();
	if (!trimmed) {
		return '/';
	}
	if (trimmed.startsWith('app://')) {
		return trimmed;
	}
	try {
		const parsed = new URL(trimmed, 'http://garden.local');
		const pathname = parsed.pathname.length > 1 ? parsed.pathname.replace(/\/+$/, '') : '/';
		return parsed.search ? `${pathname}${parsed.search}` : pathname;
	} catch {
		return trimmed;
	}
}

export function resolveAppTypeFromPath(path: string): WindowAppType {
	const normalized = normalizeRoutePath(path);
	if (normalized === 'app://search') return 'search';
	if (normalized === 'app://about') return 'about';
	if (normalized.startsWith('/posts/')) return 'post';
	if (normalized.startsWith('/on-this-day')) return 'on-this-day';
	return 'timeline';
}

export function deriveTitleFromPath(
	path: string,
	appType: WindowAppType,
	data?: Record<string, unknown> | null
): string {
	if (appType === 'post') {
		const post = data?.post as { title?: string } | undefined;
		if (post?.title) return post.title;
		const slug = path.replace(/^\/posts\//, '').split('?')[0];
		return decodeURIComponent(slug || 'Field Log');
	}
	if (appType === 'on-this-day') {
		const monthDay = typeof data?.monthDay === 'string' ? data.monthDay : null;
		return monthDay ? `On This Day (${monthDay})` : 'On This Day';
	}
	if (appType === 'search') return 'Spotlight Search (FTS5)';
	if (appType === 'about') return 'README.md — Digital Garden';
	const activeCat = typeof data?.activeCategory === 'string' ? data.activeCategory : null;
	if (activeCat) return `Field Logs — ${activeCat}`;
	return 'Field Logs Explorer';
}

export function clampWindowRect(
	rect: WindowRect,
	viewport: ViewportSize,
	minWidth = 360,
	minHeight = 280
): WindowRect {
	const marginX = 12;
	const topBound = OS_MENUBAR_HEIGHT + 10;
	const usableWidth = Math.max(minWidth, viewport.width - marginX * 2);
	const usableHeight = Math.max(minHeight, viewport.height - topBound - OS_DOCK_RESERVE);

	const width = Math.min(Math.max(rect.width, minWidth), usableWidth);
	const height = Math.min(Math.max(rect.height, minHeight), usableHeight);

	const maxX = Math.max(marginX, viewport.width - width - marginX);
	const maxY = Math.max(topBound, viewport.height - height - OS_DOCK_RESERVE);

	return {
		x: Math.round(Math.min(Math.max(rect.x, marginX), maxX)),
		y: Math.round(Math.min(Math.max(rect.y, topBound), maxY)),
		width: Math.round(width),
		height: Math.round(height)
	};
}

export function computeCenteredRect(appType: WindowAppType, viewport: ViewportSize): WindowRect {
	const defaults = DEFAULT_WINDOW_DIMENSIONS[appType];
	const sideMargin = viewport.width >= 1240 ? 150 : 96;
	const targetWidth = Math.min(defaults.width, Math.max(defaults.minWidth, viewport.width - sideMargin * 2));
	const targetHeight = Math.min(
		defaults.height,
		Math.max(defaults.minHeight, viewport.height - OS_MENUBAR_HEIGHT - OS_DOCK_RESERVE - 36)
	);

	return clampWindowRect(
		{
			x: Math.round((viewport.width - targetWidth) / 2),
			y: Math.round(
				OS_MENUBAR_HEIGHT +
					Math.max(18, (viewport.height - OS_MENUBAR_HEIGHT - OS_DOCK_RESERVE - targetHeight) / 2)
			),
			width: targetWidth,
			height: targetHeight
		},
		viewport,
		defaults.minWidth,
		defaults.minHeight
	);
}

export function computeCascadeRect(
	appType: WindowAppType,
	existingWindows: ReadonlyArray<DesktopWindow>,
	viewport: ViewportSize
): WindowRect {
	const defaults = DEFAULT_WINDOW_DIMENSIONS[appType];
	const centered = computeCenteredRect(appType, viewport);
	const visible = existingWindows.filter((w) => !w.minimized);
	if (visible.length === 0) {
		return centered;
	}

	const topMost = [...visible].sort((a, b) => b.zIndex - a.zIndex)[0];
	const cascadeOffset = ((visible.length % 6) + 1) * CASCADE_STEP_PX;
	const baseX = topMost.maximized ? centered.x + cascadeOffset : topMost.x + CASCADE_STEP_PX;
	const baseY = topMost.maximized ? centered.y + cascadeOffset : topMost.y + CASCADE_STEP_PX;

	return clampWindowRect(
		{
			x: baseX,
			y: baseY,
			width: centered.width,
			height: centered.height
		},
		viewport,
		defaults.minWidth,
		defaults.minHeight
	);
}

export class DesktopWindowManager {
	windows = $state<DesktopWindow[]>([]);
	experienceMode = $state<ExperienceMode>('os');
	wallpaper = $state<WallpaperId>('diorama');
	viewport = $state<ViewportSize>({ width: 1280, height: 820 });
	hydrated = $state(false);

	private nextZ = 10;
	private idCounter = 1;
	private loader: RouteDataLoader | null;
	private onFocusRoute: ((path: string) => void) | null;

	constructor(options?: {
		loader?: RouteDataLoader | null;
		onFocusRoute?: ((path: string) => void) | null;
		initialViewport?: ViewportSize;
	}) {
		this.loader = options?.loader ?? null;
		this.onFocusRoute = options?.onFocusRoute ?? null;
		if (options?.initialViewport) {
			this.viewport = options.initialViewport;
		}
	}

	get isDesktopViewport(): boolean {
		return this.viewport.width >= OS_DESKTOP_BREAKPOINT;
	}

	get effectiveMode(): ExperienceMode {
		return this.isDesktopViewport ? this.experienceMode : 'reader';
	}

	get visibleWindows(): DesktopWindow[] {
		return this.windows.filter((w) => !w.minimized);
	}

	get minimizedWindows(): DesktopWindow[] {
		return this.windows.filter((w) => w.minimized);
	}

	get focusedWindow(): DesktopWindow | null {
		const visible = this.visibleWindows;
		if (visible.length === 0) {
			return null;
		}
		return visible.reduce((best, current) => (current.zIndex > best.zIndex ? current : best));
	}

	setCallbacks(callbacks: {
		loader?: RouteDataLoader | null;
		onFocusRoute?: ((path: string) => void) | null;
	}): void {
		if (callbacks.loader !== undefined) {
			this.loader = callbacks.loader;
		}
		if (callbacks.onFocusRoute !== undefined) {
			this.onFocusRoute = callbacks.onFocusRoute;
		}
	}

	setViewport(width: number, height: number): void {
		this.viewport = { width, height };
		this.windows = this.windows.map((win) => {
			if (win.maximized) {
				return win;
			}
			const clamped = clampWindowRect(win, this.viewport, win.minWidth, win.minHeight);
			return { ...win, ...clamped };
		});
	}

	setExperienceMode(mode: ExperienceMode): void {
		this.experienceMode = mode;
	}

	toggleExperienceMode(): void {
		this.experienceMode = this.experienceMode === 'os' ? 'reader' : 'os';
	}

	setWallpaper(wallpaper: WallpaperId): void {
		this.wallpaper = wallpaper;
	}

	cycleWallpaper(): void {
		const idx = WALLPAPER_OPTIONS.findIndex((item) => item.id === this.wallpaper);
		const next = WALLPAPER_OPTIONS[(idx + 1) % WALLPAPER_OPTIONS.length];
		this.wallpaper = next.id;
	}

	/**
	 * Mount the initial SSR route as a single centered window so first paint on `/` opens
	 * one centered Field Logs Explorer window (or the directly visited post/almanac route).
	 */
	hydrateInitialRoute(path: string, data: Record<string, unknown> | null): DesktopWindow {
		const normalizedPath = normalizeRoutePath(path);
		const appType = resolveAppTypeFromPath(normalizedPath);
		const title = deriveTitleFromPath(normalizedPath, appType, data);
		const defaults = DEFAULT_WINDOW_DIMENSIONS[appType];
		const rect = computeCenteredRect(appType, this.viewport);

		const existing = this.windows.find((w) => w.path === normalizedPath);
		if (existing) {
			existing.data = data;
			existing.title = title;
			existing.loading = false;
			existing.error = null;
			this.bringToFront(existing.id, false);
			this.hydrated = true;
			return existing;
		}

		const win: DesktopWindow = {
			id: `win-${this.idCounter++}`,
			path: normalizedPath,
			title,
			appType,
			data,
			loading: false,
			error: null,
			...rect,
			minWidth: defaults.minWidth,
			minHeight: defaults.minHeight,
			zIndex: ++this.nextZ,
			minimized: false,
			maximized: false,
			restoreRect: null
		};
		this.windows = [...this.windows, win];
		this.hydrated = true;
		return win;
	}

	async openWindow(path: string, options: OpenWindowOptions = {}): Promise<DesktopWindow> {
		const normalizedPath = normalizeRoutePath(path);
		const appType = options.appType ?? resolveAppTypeFromPath(normalizedPath);
		const defaults = DEFAULT_WINDOW_DIMENSIONS[appType];

		// 1. Smart Route-to-Window Reconciliation: focus existing window instead of duplicating
		const existing = this.windows.find(
			(w) => w.path === normalizedPath && w.id !== options.replaceWindowId
		);
		if (existing) {
			existing.minimized = false;
			if (options.data !== undefined) {
				existing.data = options.data;
				existing.loading = false;
				existing.title = options.title ?? deriveTitleFromPath(normalizedPath, appType, options.data);
			}
			this.bringToFront(existing.id);
			return existing;
		}

		// 2. In-place replacement inside the focused window (default for post navigation & filters)
		if (options.replaceWindowId) {
			const target = this.windows.find((w) => w.id === options.replaceWindowId);
			if (target) {
				target.path = normalizedPath;
				target.appType = appType;
				target.minWidth = defaults.minWidth;
				target.minHeight = defaults.minHeight;
				target.minimized = false;
				target.error = null;
				if (options.centered && !target.maximized) {
					const centeredRect = computeCenteredRect(appType, this.viewport);
					target.x = centeredRect.x;
					target.y = centeredRect.y;
					target.width = centeredRect.width;
					target.height = centeredRect.height;
				}
				this.bringToFront(target.id);
				if (options.data !== undefined) {
					target.data = options.data;
					target.loading = false;
					target.title = options.title ?? deriveTitleFromPath(normalizedPath, appType, options.data);
				} else if (this.loader && !normalizedPath.startsWith('app://')) {
					target.data = null;
					target.title = options.title ?? deriveTitleFromPath(normalizedPath, appType, null);
					target.loading = true;
					await this.populateWindowData(target, normalizedPath, options.title);
				}
				return target;
			}
		}

		// 3. Spawn a new cascading window (or centered when requested / first window)
		const rect =
			options.centered || this.visibleWindows.length === 0
				? computeCenteredRect(appType, this.viewport)
				: computeCascadeRect(appType, this.windows, this.viewport);

		const needsRemoteData =
			options.data === undefined &&
			this.loader !== null &&
			!normalizedPath.startsWith('app://');

		const win: DesktopWindow = {
			id: `win-${this.idCounter++}`,
			path: normalizedPath,
			title: options.title ?? deriveTitleFromPath(normalizedPath, appType, options.data ?? null),
			appType,
			data: options.data ?? null,
			loading: needsRemoteData,
			error: null,
			...rect,
			minWidth: defaults.minWidth,
			minHeight: defaults.minHeight,
			zIndex: ++this.nextZ,
			minimized: false,
			maximized: false,
			restoreRect: null
		};

		this.windows = [...this.windows, win];
		this.syncFocusedRoute(win.path);

		if (needsRemoteData) {
			await this.populateWindowData(win, normalizedPath, options.title);
		}
		return win;
	}

	private async populateWindowData(
		win: DesktopWindow,
		path: string,
		explicitTitle?: string
	): Promise<void> {
		if (!this.loader) {
			win.loading = false;
			return;
		}
		try {
			const loaded = await this.loader(path);
			// Guard against stale async responses if the window was closed or navigated elsewhere.
			const live = this.windows.find((w) => w.id === win.id);
			if (!live || live.path !== path) {
				return;
			}
			live.data = loaded;
			live.loading = false;
			live.error = loaded ? null : 'Could not load content for this window.';
			live.title = explicitTitle ?? deriveTitleFromPath(path, live.appType, loaded);
		} catch {
			const live = this.windows.find((w) => w.id === win.id);
			if (live && live.path === path) {
				live.loading = false;
				live.error = 'Unable to reach the Digital Garden edge server.';
			}
		}
	}

	openSpotlight(): Promise<DesktopWindow> {
		return this.openWindow('app://search', {
			appType: 'search',
			title: 'Spotlight Search (FTS5)',
			data: {},
			centered: true
		});
	}

	openAbout(): Promise<DesktopWindow> {
		return this.openWindow('app://about', {
			appType: 'about',
			title: 'README.md — Digital Garden',
			data: {}
		});
	}

	bringToFront(id: string, syncUrl = true): void {
		const target = this.windows.find((w) => w.id === id);
		if (!target) {
			return;
		}
		target.minimized = false;
		target.zIndex = ++this.nextZ;
		if (syncUrl) {
			this.syncFocusedRoute(target.path);
		}
	}

	minimizeWindow(id: string): void {
		const target = this.windows.find((w) => w.id === id);
		if (!target) {
			return;
		}
		target.minimized = true;
		const nextFocus = this.focusedWindow;
		if (nextFocus) {
			this.syncFocusedRoute(nextFocus.path);
		}
	}

	toggleMaximize(id: string): void {
		const target = this.windows.find((w) => w.id === id);
		if (!target) {
			return;
		}
		this.bringToFront(id, false);
		if (target.maximized) {
			if (target.restoreRect) {
				const restored = clampWindowRect(
					target.restoreRect,
					this.viewport,
					target.minWidth,
					target.minHeight
				);
				target.x = restored.x;
				target.y = restored.y;
				target.width = restored.width;
				target.height = restored.height;
			}
			target.maximized = false;
			target.restoreRect = null;
		} else {
			target.restoreRect = {
				x: target.x,
				y: target.y,
				width: target.width,
				height: target.height
			};
			target.maximized = true;
		}
	}

	snapWindow(id: string, side: 'left' | 'right'): void {
		const target = this.windows.find((w) => w.id === id);
		if (!target) {
			return;
		}
		this.bringToFront(id, false);
		const pad = 12;
		const top = OS_MENUBAR_HEIGHT + pad;
		const halfWidth = Math.max(target.minWidth, Math.floor((this.viewport.width - pad * 3) / 2));
		const fullHeight = Math.max(
			target.minHeight,
			this.viewport.height - top - OS_DOCK_RESERVE
		);
		target.maximized = false;
		target.restoreRect = null;
		target.x = side === 'left' ? pad : pad * 2 + halfWidth;
		target.y = top;
		target.width = halfWidth;
		target.height = fullHeight;
	}

	closeWindow(id: string): void {
		this.windows = this.windows.filter((w) => w.id !== id);
		const nextFocus = this.focusedWindow;
		if (nextFocus) {
			this.syncFocusedRoute(nextFocus.path);
		}
	}

	updateRect(id: string, partial: Partial<WindowRect>): void {
		const target = this.windows.find((w) => w.id === id);
		if (!target || target.maximized) {
			return;
		}
		const merged: WindowRect = {
			x: partial.x ?? target.x,
			y: partial.y ?? target.y,
			width: partial.width ?? target.width,
			height: partial.height ?? target.height
		};
		const clamped = clampWindowRect(merged, this.viewport, target.minWidth, target.minHeight);
		target.x = clamped.x;
		target.y = clamped.y;
		target.width = clamped.width;
		target.height = clamped.height;
	}

	private syncFocusedRoute(path: string): void {
		if (!this.onFocusRoute || path.startsWith('app://')) {
			return;
		}
		this.onFocusRoute(path);
	}
}
