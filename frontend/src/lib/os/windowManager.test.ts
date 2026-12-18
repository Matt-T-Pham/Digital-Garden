import { createRawSnippet } from 'svelte';
import { render } from 'svelte/server';
import { describe, expect, it, vi } from 'vitest';
import { GET as searchProxyGet } from '../../routes/api/search/+server.ts';
import AppWindow from './AppWindow.svelte';
import MenuBar from './MenuBar.svelte';
import Wallpaper from './Wallpaper.svelte';
import {
	clampWindowRect,
	computeCenteredRect,
	DesktopWindowManager,
	OS_DOCK_RESERVE,
	OS_MENUBAR_HEIGHT,
	OS_SIDE_ICON_GUTTER
} from './windowManager.svelte.ts';

describe('DesktopWindowManager permanent main window and utility reconciliation', () => {
	it('clamps windows below the menu bar and inside the viewport', () => {
		const clamped = clampWindowRect(
			{ x: -200, y: 0, width: 700, height: 500 },
			{ width: 1280, height: 820 }
		);
		expect(clamped.x).toBe(12);
		expect(clamped.y).toBe(OS_MENUBAR_HEIGHT + 10);
	});

	it('maintains one permanent centered main window across post clicks, categories, On This Day, and openWindow calls without ever cascading', async () => {
		const syncedRoutes: string[] = [];
		const loader = vi.fn(async (path: string) => ({
			post: { title: `Loaded ${path}` },
			posts: []
		}));

		const wm = new DesktopWindowManager({
			loader,
			onFocusRoute: (path) => syncedRoutes.push(path),
			initialViewport: { width: 1440, height: 900 }
		});

		// 1. Single centered permanent main window on `/`
		const mainWin = wm.hydrateInitialRoute('/', { posts: [] });
		const expectedCentered = computeCenteredRect('timeline', { width: 1440, height: 900 });
		expect(wm.windows).toHaveLength(1);
		expect(mainWin.isMain).toBe(true);
		expect(wm.mainWindow?.id).toBe(mainWin.id);
		expect(mainWin.appType).toBe('timeline');
		expect(mainWin.x).toBe(expectedCentered.x);
		expect(mainWin.y).toBe(expectedCentered.y);

		// 2. Clicking a post card updates the permanent main window in-place (zero new windows)
		const firstPost = await wm.navigateMainWindow('/posts/kelp-drift', {
			appType: 'post',
			title: 'Kelp Drift'
		});
		expect(wm.windows).toHaveLength(1);
		expect(firstPost.id).toBe(mainWin.id);
		expect(firstPost.appType).toBe('post');
		expect(firstPost.path).toBe('/posts/kelp-drift');
		expect(firstPost.x).toBe(expectedCentered.x);
		expect(firstPost.y).toBe(expectedCentered.y);
		expect(loader).toHaveBeenCalledWith('/posts/kelp-drift');
		expect(syncedRoutes.at(-1)).toBe('/posts/kelp-drift');

		// 3. Even calling openWindow() directly for another post or category reuses the permanent main window
		const secondPost = await wm.openWindow('/posts/rav4-camp', {
			appType: 'post',
			title: 'RAV4 Camp'
		});
		expect(wm.windows).toHaveLength(1);
		expect(secondPost.id).toBe(mainWin.id);
		expect(secondPost.path).toBe('/posts/rav4-camp');
		expect(secondPost.x).toBe(expectedCentered.x);
		expect(secondPost.y).toBe(expectedCentered.y);

		// 4. Switching to On This Day or a category folder updates the same permanent main window
		await wm.navigateMainWindow('/on-this-day', {
			appType: 'on-this-day',
			title: 'On This Day'
		});
		expect(wm.windows).toHaveLength(1);
		expect(mainWin.appType).toBe('on-this-day');
		expect(mainWin.path).toBe('/on-this-day');

		await wm.navigateMainWindow('/?category=scuba', {
			appType: 'timeline',
			data: { activeCategory: 'scuba', posts: [] }
		});
		expect(wm.windows).toHaveLength(1);
		expect(mainWin.path).toBe('/?category=scuba');
		expect(mainWin.appType).toBe('timeline');
		expect(mainWin.title).toBe('Field Logs — scuba');

		// 5. Spotlight opens as a single centered utility window, closes cleanly, and never duplicates
		const spotlight = await wm.openSpotlight();
		expect(wm.windows).toHaveLength(2);
		expect(spotlight.isMain).toBe(false);
		const spotlightAgain = await wm.openSpotlight();
		expect(wm.windows).toHaveLength(2);
		expect(spotlightAgain.id).toBe(spotlight.id);

		wm.closeWindow(spotlight.id);
		expect(wm.windows).toHaveLength(1);
		expect(wm.focusedWindow?.id).toBe(mainWin.id);
	});

	it('keeps the permanent main window open on close (returning to Field Logs from subviews) while supporting maximize, snap, wallpaper, and Reader Mode', async () => {
		const loader = vi.fn(async () => ({ posts: [] }));
		const wm = new DesktopWindowManager({
			loader,
			initialViewport: { width: 1280, height: 820 }
		});
		const win = wm.hydrateInitialRoute('/', { posts: [] });
		const originalX = win.x;

		wm.toggleMaximize(win.id);
		expect(win.maximized).toBe(true);
		wm.toggleMaximize(win.id);
		expect(win.maximized).toBe(false);
		expect(win.x).toBe(originalX);

		wm.snapWindow(win.id, 'left');
		expect(win.x).toBe(12);
		expect(win.snappedSide).toBe('left');

		// Snap Center keeps both 122px side icon rails clear and dynamically resizes with viewport
		wm.snapWindow(win.id, 'center');
		expect(win.snappedSide).toBe('center');
		expect(win.x).toBe(OS_SIDE_ICON_GUTTER);
		expect(win.width).toBe(1280 - OS_SIDE_ICON_GUTTER * 2);
		expect(win.y).toBe(OS_MENUBAR_HEIGHT + 12);
		expect(win.height).toBe(820 - (OS_MENUBAR_HEIGHT + 12) - OS_DOCK_RESERVE);

		// Shrinking browser viewport dynamically shrinks Snap Center window so side icons stay visible
		wm.setViewport(960, 720);
		expect(win.snappedSide).toBe('center');
		expect(win.x).toBe(OS_SIDE_ICON_GUTTER);
		expect(win.width).toBe(960 - OS_SIDE_ICON_GUTTER * 2);
		expect(win.x + win.width).toBe(960 - OS_SIDE_ICON_GUTTER);
		expect(win.height).toBe(720 - (OS_MENUBAR_HEIGHT + 12) - OS_DOCK_RESERVE);

		// Expanding browser viewport dynamically expands Snap Center window while keeping side gutters
		wm.setViewport(1680, 1000);
		expect(win.x).toBe(OS_SIDE_ICON_GUTTER);
		expect(win.width).toBe(1680 - OS_SIDE_ICON_GUTTER * 2);
		expect(win.x + win.width).toBe(1680 - OS_SIDE_ICON_GUTTER);

		// Manual drag/resize releases snappedSide so user placement is preserved
		wm.updateRect(win.id, { x: 200, width: 700 });
		expect(win.snappedSide).toBeNull();
		expect(win.width).toBe(700);

		wm.setViewport(1280, 820);
		wm.snapWindow(win.id, 'right');
		expect(win.snappedSide).toBe('right');
		expect(win.x).toBeGreaterThan(600);

		expect(wm.effectiveMode).toBe('os');
		wm.setViewport(720, 820);
		expect(wm.effectiveMode).toBe('reader');
		wm.setViewport(1280, 820);
		expect(wm.effectiveMode).toBe('os');

		wm.toggleExperienceMode();
		expect(wm.effectiveMode).toBe('reader');

		const initialWallpaper = wm.wallpaper;
		wm.cycleWallpaper();
		expect(wm.wallpaper).not.toBe(initialWallpaper);

		// Closing the permanent main window on `/` keeps it permanently mounted
		wm.closeWindow(win.id);
		expect(wm.windows).toHaveLength(1);
		expect(win.path).toBe('/');

		// Closing the permanent main window from a post returns it to `/` without removing it
		await wm.navigateMainWindow('/posts/kelp-drift', {
			appType: 'post',
			data: { post: { title: 'Kelp Drift' } }
		});
		expect(win.path).toBe('/posts/kelp-drift');
		wm.closeWindow(win.id);
		expect(wm.windows).toHaveLength(1);
		expect(win.path).toBe('/');
		expect(win.appType).toBe('timeline');
	});
});

describe('Cozy-Tech OS Chrome SSR and /api/search proxy', () => {
	it('SSR-renders AppWindow with Hygge/Gothic rounded macOS-style dots, permanent main window close semantics, Wallpaper SVG, and MenuBar', () => {
		const wm = new DesktopWindowManager({ initialViewport: { width: 1280, height: 820 } });
		const win = wm.hydrateInitialRoute('/', { posts: [] });
		const bodySnippet = createRawSnippet(() => ({
			render: () => '<p>Inside OS window</p>'
		}));

		const renderedWin = render(AppWindow, {
			props: {
				win,
				isFocused: true,
				onFocus: () => {},
				onClose: () => {},
				onMinimize: () => {},
				onToggleMaximize: () => {},
				onSnap: () => {},
				onUpdateRect: () => {},
				children: bodySnippet
			}
		});
		expect(renderedWin.body).toContain('os-dot--close');
		expect(renderedWin.body).toContain('Permanent main window');
		expect(renderedWin.body).toContain('os-dot--minimize');
		expect(renderedWin.body).toContain('os-dot--maximize');
		expect(renderedWin.body).toContain('Snap Field Logs Explorer center');
		expect(renderedWin.body).toContain('Field Logs Explorer');
		expect(renderedWin.body).toContain('Inside OS window');

		const renderedWallpaper = render(Wallpaper, { props: { wallpaper: 'diorama' } });
		expect(renderedWallpaper.body).toContain('<svg');
		expect(renderedWallpaper.body).toContain('os-wallpaper--diorama');

		const renderedMenu = render(MenuBar, {
			props: {
				activeTitle: 'Field Logs Explorer',
				theme: 'light',
				experienceMode: 'os',
				wallpaper: 'diorama',
				onOpenTimeline: () => {},
				onOpenOnThisDay: () => {},
				onOpenSearch: () => {},
				onOpenAbout: () => {},
				onToggleTheme: () => {},
				onToggleExperienceMode: () => {},
				onCycleWallpaper: () => {}
			}
		});
		expect(renderedMenu.body).toContain('Digital Garden');
		expect(renderedMenu.body).toContain('Reader Mode');
		expect(renderedMenu.body).toContain('Pine Diorama');
	});

	it('proxies FTS5 queries through /api/search with edge cache headers', async () => {
		const mockFetch = vi.fn<typeof fetch>().mockResolvedValue(
			new Response(JSON.stringify({ query: 'kelp', items: [] }), {
				status: 200,
				headers: { 'Content-Type': 'application/json' }
			})
		);

		const res = await searchProxyGet({
			fetch: mockFetch,
			platform: { env: { INTERNAL_API_URL: 'http://backend:8000/api' } },
			url: new URL('https://garden.example.com/api/search?q=kelp&limit=10')
		} as never);

		expect(res.status).toBe(200);
		expect(res.headers.get('cache-control')).toContain('s-maxage=60');
		expect(await res.json()).toEqual({ query: 'kelp', items: [] });
		expect(mockFetch.mock.calls[0][0]).toBe('http://backend:8000/api/search/?q=kelp&limit=10');
	});
});
