/**
 * Global Svelte 5 rune Window Manager for the Cozy-Tech Neo-Skeuomorphic Desktop OS.
 * Maintains a single permanent main content window whose contents switch in-place across
 * Field Logs, Post Detail, and On This Day views, alongside optional centered utility windows
 * (Spotlight Search and README.md), viewport clamping, wallpapers, and Reader Mode fallback.
 */

export type ExperienceMode = 'os' | 'reader';
export type WallpaperId = 'diorama' | 'blueprint' | 'kelp' | 'parchment';
export type WindowAppType = 'timeline' | 'post' | 'on-this-day' | 'search' | 'about';
export type WindowSnapSide = 'left' | 'center' | 'right';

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
	isMain: boolean;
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
	snappedSide: WindowSnapSide | null;
	restoreRect: WindowRect | null;
}

export interface OpenWindowOptions {
	title?: string;
	appType?: WindowAppType;
	data?: Record<string, unknown> | null;
	centered?: boolean;
}

export type RouteDataLoader = (path: string) => Promise<Record<string, unknown> | null>;

export const OS_MENUBAR_HEIGHT = 38;
export const OS_DOCK_RESERVE = 64;
export const OS_DESKTOP_BREAKPOINT = 900;
/** Left/right gutter (14px edge + 92px desktop icon rail + 16px breathing room) kept clear by Snap Center. */
export const OS_SIDE_ICON_GUTTER = 122;

export function isContentAppType(appType: WindowAppType): boolean {
	return appType === 'timeline' || appType === 'post' || appType === 'on-this-day';
}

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

export function computeSnappedRect(
	side: WindowSnapSide,
	viewport: ViewportSize,
	minWidth: number,
	minHeight: number
): WindowRect {
	const pad = 12;
	const top = OS_MENUBAR_HEIGHT + pad;
	const fullHeight = Math.max(minHeight, viewport.height - top - OS_DOCK_RESERVE);

	if (side === 'center') {
		const availableWidth = viewport.width - OS_SIDE_ICON_GUTTER * 2;
		const centerWidth = Math.max(minWidth, availableWidth);
		return clampWindowRect(
			{
				x: Math.round((viewport.width - centerWidth) / 2),
				y: top,
				width: centerWidth,
				height: fullHeight
			},
			viewport,
			minWidth,
			minHeight
		);
	}

	const halfWidth = Math.max(minWidth, Math.floor((viewport.width - pad * 3) / 2));
	return clampWindowRect(
		{
			x: side === 'left' ? pad : pad * 2 + halfWidth,
			y: top,
			width: halfWidth,
			height: fullHeight
		},
		viewport,
		minWidth,
		minHeight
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

	get mainWindow(): DesktopWindow | null {
		return this.windows.find((w) => w.isMain) ?? null;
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
		for (const win of this.windows) {
			if (win.maximized) {
				continue;
			}
			const nextRect = win.snappedSide
				? computeSnappedRect(win.snappedSide, this.viewport, win.minWidth, win.minHeight)
				: clampWindowRect(win, this.viewport, win.minWidth, win.minHeight);
			win.x = nextRect.x;
			win.y = nextRect.y;
			win.width = nextRect.width;
			win.height = nextRect.height;
		}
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
	 * Mount the initial SSR route into the single permanent centered main window so first paint
	 * always establishes one centered Field Logs / Post / Almanac workspace frame.
	 */
	hydrateInitialRoute(path: string, data: Record<string, unknown> | null): DesktopWindow {
		const normalizedPath = normalizeRoutePath(path);
		const appType = resolveAppTypeFromPath(normalizedPath);
		const title = deriveTitleFromPath(normalizedPath, appType, data);
		const mainDefaults = DEFAULT_WINDOW_DIMENSIONS.timeline;
		const rect = computeCenteredRect('timeline', this.viewport);

		const existingMain = this.mainWindow;
		if (existingMain) {
			existingMain.path = normalizedPath;
			existingMain.appType = appType;
			existingMain.data = data;
			existingMain.title = title;
			existingMain.loading = false;
			existingMain.error = null;
			existingMain.minimized = false;
			this.bringToFront(existingMain.id, false);
			this.hydrated = true;
			return existingMain;
		}

		const win: DesktopWindow = {
			id: `win-${this.idCounter++}`,
			isMain: true,
			path: normalizedPath,
			title,
			appType,
			data,
			loading: false,
			error: null,
			...rect,
			minWidth: mainDefaults.minWidth,
			minHeight: mainDefaults.minHeight,
			zIndex: ++this.nextZ,
			minimized: false,
			maximized: false,
			snappedSide: null,
			restoreRect: null
		};
		this.windows = [...this.windows, win];
		this.hydrated = true;
		return this.windows[this.windows.length - 1];
	}

	/**
	 * Navigate the single permanent main window in-place without ever spawning cascading windows.
	 * Preserves the main window's current position, dimensions, and maximize state.
	 */
	async navigateMainWindow(
		path: string,
		options: Omit<OpenWindowOptions, 'centered'> = {}
	): Promise<DesktopWindow> {
		const normalizedPath = normalizeRoutePath(path);
		const appType = options.appType ?? resolveAppTypeFromPath(normalizedPath);
		const mainDefaults = DEFAULT_WINDOW_DIMENSIONS.timeline;
		let target = this.mainWindow;

		if (!target) {
			const rect = computeCenteredRect('timeline', this.viewport);
			const needsRemoteData =
				options.data === undefined &&
				this.loader !== null &&
				!normalizedPath.startsWith('app://');

			const created: DesktopWindow = {
				id: `win-${this.idCounter++}`,
				isMain: true,
				path: normalizedPath,
				title: options.title ?? deriveTitleFromPath(normalizedPath, appType, options.data ?? null),
				appType,
				data: options.data ?? null,
				loading: needsRemoteData,
				error: null,
				...rect,
				minWidth: mainDefaults.minWidth,
				minHeight: mainDefaults.minHeight,
				zIndex: ++this.nextZ,
				minimized: false,
				maximized: false,
				snappedSide: null,
				restoreRect: null
			};
			this.windows = [created, ...this.windows];
			target = this.windows[0];
			this.syncFocusedRoute(target.path);

			if (needsRemoteData) {
				await this.populateWindowData(target, normalizedPath, options.title);
			}
			return target;
		}

		// If the permanent main window is already showing this exact route with loaded data, just focus it.
		if (
			target.path === normalizedPath &&
			target.appType === appType &&
			options.data === undefined &&
			target.data !== null &&
			!target.error
		) {
			this.bringToFront(target.id);
			return target;
		}

		target.path = normalizedPath;
		target.appType = appType;
		target.minWidth = mainDefaults.minWidth;
		target.minHeight = mainDefaults.minHeight;
		target.minimized = false;
		target.error = null;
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
		} else {
			target.loading = false;
			target.title = options.title ?? deriveTitleFromPath(normalizedPath, appType, target.data);
		}

		return target;
	}

	async openWindow(path: string, options: OpenWindowOptions = {}): Promise<DesktopWindow> {
		const normalizedPath = normalizeRoutePath(path);
		const appType = options.appType ?? resolveAppTypeFromPath(normalizedPath);

		// Content routes (timeline, post, on-this-day) ALWAYS render inside the permanent main window.
		if (isContentAppType(appType)) {
			return this.navigateMainWindow(normalizedPath, {
				appType,
				title: options.title,
				data: options.data
			});
		}

		// Utility windows (Spotlight Search, README.md): reconcile single centered instance, never cascade.
		const existing = this.windows.find((w) => w.path === normalizedPath && !w.isMain);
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

		const defaults = DEFAULT_WINDOW_DIMENSIONS[appType];
		const rect = computeCenteredRect(appType, this.viewport);

		const win: DesktopWindow = {
			id: `win-${this.idCounter++}`,
			isMain: false,
			path: normalizedPath,
			title: options.title ?? deriveTitleFromPath(normalizedPath, appType, options.data ?? null),
			appType,
			data: options.data ?? {},
			loading: false,
			error: null,
			...rect,
			minWidth: defaults.minWidth,
			minHeight: defaults.minHeight,
			zIndex: ++this.nextZ,
			minimized: false,
			maximized: false,
			snappedSide: null,
			restoreRect: null
		};

		this.windows = [...this.windows, win];
		const live = this.windows[this.windows.length - 1];
		this.syncFocusedRoute(live.path);
		return live;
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
			// Guard against stale async responses if the window navigated elsewhere.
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
			data: {},
			centered: true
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
			target.snappedSide = null;
			target.maximized = true;
		}
	}

	snapWindow(id: string, side: WindowSnapSide): void {
		const target = this.windows.find((w) => w.id === id);
		if (!target) {
			return;
		}
		this.bringToFront(id, false);
		target.maximized = false;
		target.restoreRect = null;
		target.snappedSide = side;

		const nextRect = computeSnappedRect(side, this.viewport, target.minWidth, target.minHeight);
		target.x = nextRect.x;
		target.y = nextRect.y;
		target.width = nextRect.width;
		target.height = nextRect.height;
	}

	closeWindow(id: string): void {
		const target = this.windows.find((w) => w.id === id);
		if (!target) {
			return;
		}
		// The permanent main window never closes; from a post or sub-view it returns to Field Logs.
		if (target.isMain) {
			if (target.path !== '/') {
				void this.navigateMainWindow('/', {
					appType: 'timeline',
					title: 'Field Logs Explorer'
				});
			}
			return;
		}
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
		target.snappedSide = null;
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
