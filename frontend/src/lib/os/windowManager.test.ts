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

	it('hydrates a single centered Field Logs Explorer window and cascades newly opened Reader windows', async () => {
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
		const explorer = wm.hydrateInitialRoute('/', { posts: [] });
		const expectedCentered = computeCenteredRect('timeline', { width: 1440, height: 900 });
		expect(wm.windows).toHaveLength(1);
		expect(explorer.appType).toBe('timeline');
		expect(explorer.x).toBe(expectedCentered.x);
		expect(explorer.y).toBe(expectedCentered.y);

		// 2. Normal click on a post spawns a new cascading Reader window
		const reader1 = await wm.openWindow('/posts/kelp-drift', { title: 'Kelp Drift' });
		expect(wm.windows).toHaveLength(2);
		expect(reader1.appType).toBe('post');
		expect(reader1.x).toBe(explorer.x + CASCADE_STEP_PX);
		expect(reader1.y).toBe(explorer.y + CASCADE_STEP_PX);
		expect(reader1.zIndex).toBeGreaterThan(explorer.zIndex);
		expect(loader).toHaveBeenCalledWith('/posts/kelp-drift');
		expect(syncedRoutes.at(-1)).toBe('/posts/kelp-drift');

		// 3. Re-opening the same post path reconciles instead of spawning a duplicate
		wm.minimizeWindow(reader1.id);
		expect(wm.minimizedWindows).toHaveLength(1);

		const reconciled = await wm.openWindow('/posts/kelp-drift/');
		expect(wm.windows).toHaveLength(2);
		expect(reconciled.id).toBe(reader1.id);
		expect(reconciled.minimized).toBe(false);
		expect(wm.focusedWindow?.id).toBe(reader1.id);

		// 4. In-place category filter replaces Explorer content without opening a 3rd window
		await wm.openWindow('/?category=scuba', {
			appType: 'timeline',
			replaceWindowId: explorer.id,
			data: { activeCategory: 'scuba', posts: [] }
		});
		expect(wm.windows).toHaveLength(2);
		expect(explorer.path).toBe('/?category=scuba');
		expect(explorer.title).toBe('Field Logs — scuba');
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
