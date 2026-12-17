import { createRawSnippet } from 'svelte';
import { render } from 'svelte/server';
import { describe, expect, it, vi } from 'vitest';
import { GET as searchProxyGet } from '../../routes/api/search/+server.ts';
import AppWindow from './AppWindow.svelte';
import MenuBar from './MenuBar.svelte';
import Wallpaper from './Wallpaper.svelte';
import {
	CASCADE_STEP_PX,
	clampWindowRect,
	computeCenteredRect,
	DesktopWindowManager,
	OS_MENUBAR_HEIGHT
} from './windowManager.svelte.ts';

describe('DesktopWindowManager geometry and window reconciliation', () => {
	it('clamps windows below the menu bar and inside the viewport', () => {
		const clamped = clampWindowRect(
			{ x: -200, y: 0, width: 700, height: 500 },
			{ width: 1280, height: 820 }
		);
		expect(clamped.x).toBe(12);
		expect(clamped.y).toBe(OS_MENUBAR_HEIGHT + 10);
	});

	it('replaces the centered focused window in-place on post click, supports Shift+Click cascade, and reconciles open paths', async () => {
		const syncedRoutes: string[] = [];
		const loader = vi.fn(async (path: string) => ({
			post: { title: `Loaded ${path}` }
		}));

		const wm = new DesktopWindowManager({
			loader,
			onFocusRoute: (path) => syncedRoutes.push(path),
			initialViewport: { width: 1440, height: 900 }
		});

		// 1. Single centered Explorer window on `/`
		const mainWin = wm.hydrateInitialRoute('/', { posts: [] });
		const expectedCentered = computeCenteredRect('timeline', { width: 1440, height: 900 });
		expect(wm.windows).toHaveLength(1);
		expect(mainWin.appType).toBe('timeline');
		expect(mainWin.x).toBe(expectedCentered.x);
		expect(mainWin.y).toBe(expectedCentered.y);

		// 2. Normal post click replaces the focused window in-place in the center
		const replaced = await wm.openWindow('/posts/kelp-drift', {
			appType: 'post',
			title: 'Kelp Drift',
			replaceWindowId: mainWin.id
		});
		expect(wm.windows).toHaveLength(1);
		expect(replaced.id).toBe(mainWin.id);
		expect(replaced.appType).toBe('post');
		expect(replaced.path).toBe('/posts/kelp-drift');
		expect(replaced.x).toBe(expectedCentered.x);
		expect(replaced.y).toBe(expectedCentered.y);
		expect(loader).toHaveBeenCalledWith('/posts/kelp-drift');
		expect(syncedRoutes.at(-1)).toBe('/posts/kelp-drift');

		// 3. Shift+Click (no replaceWindowId) spawns a new cascading Reader window
		const cascaded = await wm.openWindow('/posts/rav4-camp', {
			appType: 'post',
			title: 'RAV4 Camp'
		});
		expect(wm.windows).toHaveLength(2);
		expect(cascaded.x).toBe(mainWin.x + CASCADE_STEP_PX);
		expect(cascaded.y).toBe(mainWin.y + CASCADE_STEP_PX);
		expect(cascaded.zIndex).toBeGreaterThan(mainWin.zIndex);

		// 4. Re-opening an already open post path reconciles instead of duplicating
		wm.minimizeWindow(cascaded.id);
		expect(wm.minimizedWindows).toHaveLength(1);

		const reconciled = await wm.openWindow('/posts/rav4-camp/', {
			replaceWindowId: mainWin.id
		});
		expect(wm.windows).toHaveLength(2);
		expect(reconciled.id).toBe(cascaded.id);
		expect(reconciled.minimized).toBe(false);
		expect(wm.focusedWindow?.id).toBe(cascaded.id);

		// 5. Navigating back to Field Logs replaces in-place without opening a 3rd window
		await wm.openWindow('/?category=scuba', {
			appType: 'timeline',
			replaceWindowId: mainWin.id,
			data: { activeCategory: 'scuba', posts: [] }
		});
		expect(wm.windows).toHaveLength(2);
		expect(mainWin.path).toBe('/?category=scuba');
		expect(mainWin.appType).toBe('timeline');
		expect(mainWin.title).toBe('Field Logs — scuba');
	});

	it('supports maximize/restore, left/right snapping, close, wallpaper cycling, and responsive Reader Mode fallback', async () => {
		const wm = new DesktopWindowManager({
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
		wm.snapWindow(win.id, 'right');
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

		wm.closeWindow(win.id);
		expect(wm.windows).toHaveLength(0);
	});
});

describe('Cozy-Tech OS Chrome SSR and /api/search proxy', () => {
	it('SSR-renders AppWindow with Hygge/Gothic rounded macOS-style dots, Wallpaper SVG, and MenuBar', () => {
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
		expect(renderedWin.body).toContain('os-dot--minimize');
		expect(renderedWin.body).toContain('os-dot--maximize');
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
