<script lang="ts">
	import '../app.css';
	import { goto, preloadData, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { onMount, type Snippet } from 'svelte';
	import AboutView from '#lib/os/AboutView.svelte';
	import AppWindow from '#lib/os/AppWindow.svelte';
	import { setOsShellContext } from '#lib/os/context.ts';
	import DesktopIcons from '#lib/os/DesktopIcons.svelte';
	import Dock from '#lib/os/Dock.svelte';
	import MenuBar from '#lib/os/MenuBar.svelte';
	import SpotlightSearch from '#lib/os/SpotlightSearch.svelte';
	import Wallpaper from '#lib/os/Wallpaper.svelte';
	import {
		DesktopWindowManager,
		OS_MENUBAR_HEIGHT,
		WALLPAPER_OPTIONS,
		deriveTitleFromPath,
		resolveAppTypeFromPath,
		type WallpaperId
	} from '#lib/os/windowManager.svelte.ts';
	import OnThisDayView, { type OnThisDayViewData } from '#lib/views/OnThisDayView.svelte';
	import PostDetailView, { type PostDetailViewData } from '#lib/views/PostDetailView.svelte';
	import TimelineView, { type TimelineViewData } from '#lib/views/TimelineView.svelte';
	import type { LayoutData } from './$types';

	interface Props {
		data: LayoutData;
		children: Snippet;
	}

	let { data, children }: Props = $props();

	let theme = $state<'light' | 'dark'>('light');
	const wm = new DesktopWindowManager();

	const isOsActive = $derived(wm.hydrated && wm.effectiveMode === 'os');

	setOsShellContext({
		get isOsActive() {
			return isOsActive;
		}
	});

	function toggleTheme() {
		const nextTheme = theme === 'dark' ? 'light' : 'dark';
		theme = nextTheme;
		if (typeof document !== 'undefined') {
			document.documentElement.dataset.theme = nextTheme;
		}
		try {
			localStorage.setItem('dg-theme', nextTheme);
		} catch {
			// Ignore storage restrictions.
		}
	}

	function handleCycleWallpaper() {
		wm.cycleWallpaper();
		try {
			localStorage.setItem('dg-wallpaper', wm.wallpaper);
		} catch {
			// Ignore storage restrictions.
		}
	}

	async function handleToggleExperienceMode() {
		const focused = wm.focusedWindow;
		const activePath =
			focused && !focused.path.startsWith('app://') ? focused.path : wm.mainWindow?.path;
		wm.toggleExperienceMode();
		try {
			localStorage.setItem('dg-experience', wm.experienceMode);
		} catch {
			// Ignore storage restrictions.
		}
		if (wm.experienceMode === 'reader' && activePath && !activePath.startsWith('app://')) {
			const current = `${page.url.pathname}${page.url.search}`;
			if (current !== activePath) {
				await goto(activePath);
			}
		} else if (wm.experienceMode === 'os' && wm.windows.length === 0) {
			wm.hydrateInitialRoute(
				`${page.url.pathname}${page.url.search}`,
				page.data as Record<string, unknown>
			);
		}
	}

	onMount(() => {
		const currentTheme = document.documentElement.dataset.theme;
		if (currentTheme === 'dark' || currentTheme === 'light') {
			theme = currentTheme;
		}

		try {
			const savedMode = localStorage.getItem('dg-experience');
			if (savedMode === 'os' || savedMode === 'reader') {
				wm.setExperienceMode(savedMode);
			}
			const savedWallpaper = localStorage.getItem('dg-wallpaper') as WallpaperId | null;
			if (savedWallpaper && WALLPAPER_OPTIONS.some((w) => w.id === savedWallpaper)) {
				wm.setWallpaper(savedWallpaper);
			}
		} catch {
			// Ignore storage restrictions.
		}

		wm.setViewport(window.innerWidth, window.innerHeight);
		wm.setCallbacks({
			loader: async (targetPath: string) => {
				const result = await preloadData(targetPath);
				if (result.type === 'loaded' && result.status === 200) {
					return result.data as Record<string, unknown>;
				}
				return null;
			},
			onFocusRoute: (targetPath: string) => {
				try {
					const current = `${window.location.pathname}${window.location.search}`;
					if (current !== targetPath) {
						replaceState(targetPath, {});
					}
				} catch {
					// Ignore history sync errors in restricted contexts.
				}
			}
		});

		if (!page.url.pathname.startsWith('/studio')) {
			wm.hydrateInitialRoute(
				`${page.url.pathname}${page.url.search}`,
				page.data as Record<string, unknown>
			);
		}

		const onResize = () => {
			wm.setViewport(window.innerWidth, window.innerHeight);
		};

		const onKeyDown = (event: KeyboardEvent) => {
			if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
				if (wm.effectiveMode === 'os') {
					event.preventDefault();
					void wm.openSpotlight();
				}
			}
		};

		window.addEventListener('resize', onResize);
		window.addEventListener('keydown', onKeyDown);

		return () => {
			window.removeEventListener('resize', onResize);
			window.removeEventListener('keydown', onKeyDown);
		};
	});

	const currentPath = $derived(page.url.pathname);
	const isStudioRoute = $derived(currentPath === '/studio' || currentPath.startsWith('/studio/'));
	const ssrRoutePath = $derived(`${page.url.pathname}${page.url.search}`);
	const ssrRouteTitle = $derived(
		deriveTitleFromPath(
			ssrRoutePath,
			resolveAppTypeFromPath(ssrRoutePath),
			page.data as Record<string, unknown>
		)
	);
	const activeTitle = $derived(wm.focusedWindow?.title ?? ssrRouteTitle);
</script>

{#if isStudioRoute}
	{@render children()}
{:else if isOsActive}
	<!-- Keep active route's <svelte:head> mounted without duplicating body markup -->
	{@render children()}

	<div class="os-desktop">
		<Wallpaper wallpaper={wm.wallpaper} />

		<MenuBar
			{activeTitle}
			{theme}
			experienceMode={wm.experienceMode}
			wallpaper={wm.wallpaper}
			onOpenTimeline={() =>
				void wm.navigateMainWindow('/', { appType: 'timeline', title: 'Field Logs Explorer' })}
			onOpenOnThisDay={() =>
				void wm.navigateMainWindow('/on-this-day', { appType: 'on-this-day', title: 'On This Day' })}
			onOpenSearch={() => void wm.openSpotlight()}
			onOpenAbout={() => void wm.openAbout()}
			onToggleTheme={toggleTheme}
			onToggleExperienceMode={() => void handleToggleExperienceMode()}
			onCycleWallpaper={handleCycleWallpaper}
		/>

		<DesktopIcons
			categories={data.taxonomy.categories}
			onOpenPath={(path, title) => void wm.navigateMainWindow(path, { title })}
			onOpenSearch={() => void wm.openSpotlight()}
			onOpenAbout={() => void wm.openAbout()}
		/>

		<div class="os-stage">
			{#each wm.visibleWindows as win (win.id)}
				<AppWindow
					{win}
					isFocused={wm.focusedWindow?.id === win.id}
					onFocus={() => wm.bringToFront(win.id)}
					onClose={() => wm.closeWindow(win.id)}
					onMinimize={() => wm.minimizeWindow(win.id)}
					onToggleMaximize={() => wm.toggleMaximize(win.id)}
					onSnap={(side) => wm.snapWindow(win.id, side)}
					onUpdateRect={(partial) => wm.updateRect(win.id, partial)}
				>
					{#if win.appType === 'timeline' && win.data}
						<TimelineView
							data={win.data as unknown as TimelineViewData}
							inWindow={true}
							onOpenPost={(slug, title) =>
								void wm.navigateMainWindow(`/posts/${encodeURIComponent(slug)}`, {
									appType: 'post',
									title
								})}
							onNavigateFilter={(href) =>
								void wm.navigateMainWindow(href, {
									appType: 'timeline'
								})}
							onOpenOnThisDay={() =>
								void wm.navigateMainWindow('/on-this-day', {
									appType: 'on-this-day',
									title: 'On This Day'
								})}
						/>
					{:else if win.appType === 'post' && win.data}
						<PostDetailView
							data={win.data as unknown as PostDetailViewData}
							inWindow={true}
							onOpenPath={(path, title) =>
								void wm.navigateMainWindow(path, {
									title
								})}
						/>
					{:else if win.appType === 'on-this-day' && win.data}
						<OnThisDayView
							data={win.data as unknown as OnThisDayViewData}
							onOpenPost={(slug, title) =>
								void wm.navigateMainWindow(`/posts/${encodeURIComponent(slug)}`, {
									appType: 'post',
									title
								})}
							onNavigateMonthDay={(href) =>
								void wm.navigateMainWindow(href, {
									appType: 'on-this-day'
								})}
							onOpenTimeline={() =>
								void wm.navigateMainWindow('/', {
									appType: 'timeline',
									title: 'Field Logs Explorer'
								})}
						/>
					{:else if win.appType === 'search'}
						<SpotlightSearch
							onOpenPost={(slug, title) => {
								wm.closeWindow(win.id);
								void wm.navigateMainWindow(`/posts/${encodeURIComponent(slug)}`, {
									appType: 'post',
									title
								});
							}}
						/>
					{:else if win.appType === 'about'}
						<AboutView />
					{/if}
				</AppWindow>
			{/each}
		</div>

		<Dock
			windows={wm.windows}
			focusedId={wm.focusedWindow?.id ?? null}
			onSelectWindow={(id) => wm.bringToFront(id)}
			onOpenTimeline={() =>
				void wm.navigateMainWindow('/', { appType: 'timeline', title: 'Field Logs Explorer' })}
			onOpenSearch={() => void wm.openSpotlight()}
		/>
	</div>
{:else}
	<!-- SSR First Paint (Zero-CLS) + Mobile (<900px) + Manual Reader Mode -->
	<div class={['site-shell', !wm.hydrated && 'site-shell--ssr-desktop-frame']}>
		{#if !wm.hydrated}
			<div class="ssr-desktop-only">
				<Wallpaper wallpaper={wm.wallpaper} />
				<MenuBar
					activeTitle={ssrRouteTitle}
					{theme}
					experienceMode="os"
					wallpaper={wm.wallpaper}
					onOpenTimeline={() => {}}
					onOpenOnThisDay={() => {}}
					onOpenSearch={() => {}}
					onOpenAbout={() => {}}
					onToggleTheme={toggleTheme}
					onToggleExperienceMode={() => {}}
					onCycleWallpaper={handleCycleWallpaper}
				/>
				<DesktopIcons
					categories={data.taxonomy.categories}
					onOpenPath={() => {}}
					onOpenSearch={() => {}}
					onOpenAbout={() => {}}
				/>
			</div>
		{/if}

		<header class={['site-header', !wm.hydrated && 'ssr-mobile-only']}>
			<div class="site-header__inner">
				<a href="/" class="site-brand" aria-label="Digital Garden Home">
					<span class="site-brand__mark" aria-hidden="true">DG</span>
					<span class="site-brand__text">Digital Garden</span>
				</a>

				<nav class="site-nav" aria-label="Primary">
					<a href="/" class="site-nav__link" class:is-active={currentPath === '/'}>
						Timeline
					</a>
					<a
						href="/on-this-day"
						class="site-nav__link"
						class:is-active={currentPath.startsWith('/on-this-day')}
					>
						On This Day
					</a>
					<a href="/rss.xml" class="site-nav__link" rel="alternate" type="application/rss+xml">
						RSS
					</a>
					{#if wm.hydrated && wm.isDesktopViewport}
						<button
							type="button"
							class="cozy-btn site-theme-btn"
							onclick={() => void handleToggleExperienceMode()}
						>
							Desktop OS
						</button>
					{/if}
					<button
						type="button"
						class="cozy-btn site-theme-btn"
						onclick={toggleTheme}
						aria-label={theme === 'dark'
							? 'Switch to Scandinavian Hygge light theme'
							: 'Switch to Gothic Curiosity dark theme'}
					>
						{theme === 'dark' ? 'Hygge' : 'Gothic'}
					</button>
				</nav>
			</div>
		</header>

		<main
			class={['site-main', !wm.hydrated && 'site-main--ssr-window']}
			style:--ssr-menubar={`${OS_MENUBAR_HEIGHT}px`}
		>
			{#if !wm.hydrated}
				<div class="ssr-window-bar ssr-desktop-only" aria-hidden="true">
					<div class="ssr-window-dots">
						<span class="ssr-dot ssr-dot--close"></span>
						<span class="ssr-dot ssr-dot--minimize"></span>
						<span class="ssr-dot ssr-dot--maximize"></span>
					</div>
					<span class="ssr-window-title">{ssrRouteTitle}</span>
					<span></span>
				</div>
			{/if}
			<div class={!wm.hydrated ? 'ssr-window-content' : undefined}>
				{@render children()}
			</div>
		</main>

		<footer class={['site-footer', !wm.hydrated && 'ssr-mobile-only']}>
			<div class="site-footer__inner">
				<p>Curated proof of work — single-tenant, edge-cached, zero tracking.</p>
				<p class="site-footer__mono">
					<a href="/on-this-day">On This Day</a> · <a href="/rss.xml">RSS Feed</a>
				</p>
			</div>
		</footer>
	</div>
{/if}

<style>
	.os-desktop {
		position: relative;
		width: 100vw;
		height: 100dvh;
		overflow: hidden;
	}

	.os-stage {
		position: relative;
		z-index: 10;
	}

	.site-shell {
		display: flex;
		flex-direction: column;
		min-height: 100dvh;
	}

	.site-header {
		position: sticky;
		top: 0;
		z-index: 20;
		background-color: var(--color-bg);
		border-bottom: var(--border-width, 2px) solid var(--color-border);
	}

	.site-header__inner {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.75rem 1rem;
		max-width: var(--container-max, 1040px);
		margin: 0 auto;
		padding: 0.85rem 1.25rem;
	}

	.site-brand {
		display: inline-flex;
		align-items: center;
		gap: 0.65rem;
		text-decoration: none;
		color: var(--color-text);
	}

	.site-brand:hover {
		color: var(--color-accent);
	}

	.site-brand__mark {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 2rem;
		height: 2rem;
		font-family: var(--font-mono);
		font-size: 0.82rem;
		font-weight: 700;
		color: var(--color-surface);
		background-color: var(--color-accent);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: var(--radius-sm, 8px);
		box-shadow: 2px 2px 0 0 var(--color-shadow);
	}

	.site-brand__text {
		font-family: var(--font-display);
		font-size: 1.2rem;
		font-weight: 800;
	}

	.site-nav {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.5rem 0.9rem;
	}

	.site-nav__link {
		font-family: var(--font-mono);
		font-size: 0.86rem;
		font-weight: 600;
		text-decoration: none;
		color: var(--color-text);
		padding: 0.25rem 0.4rem;
		border-bottom: 2px solid transparent;
		transition: border-color var(--motion-fast, 120ms) ease;
	}

	.site-nav__link:hover,
	.site-nav__link.is-active {
		color: var(--color-accent);
		border-bottom-color: var(--color-accent);
	}

	.site-theme-btn {
		padding: 0.35rem 0.7rem;
		font-size: 0.78rem;
	}

	.site-main {
		flex: 1;
		width: 100%;
		max-width: var(--container-max, 1040px);
		margin: 0 auto;
		padding: 2rem 1.25rem 3.5rem;
	}

	.site-footer {
		border-top: var(--border-width, 2px) solid var(--color-border);
		background-color: var(--color-bg-subtle);
	}

	.site-footer__inner {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem 1rem;
		max-width: var(--container-max, 1040px);
		margin: 0 auto;
		padding: 1.15rem 1.25rem;
		font-size: 0.85rem;
		color: var(--color-text-muted);
	}

	.site-footer__inner p {
		margin: 0;
	}

	.site-footer__mono {
		font-family: var(--font-mono);
		font-size: 0.8rem;
	}

	/* Zero-CLS SSR desktop window frame prior to hydration */
	.ssr-desktop-only {
		display: none;
	}

	@media (min-width: 900px) {
		.site-shell--ssr-desktop-frame .ssr-desktop-only {
			display: block;
		}

		.site-shell--ssr-desktop-frame .ssr-mobile-only {
			display: none;
		}

		.site-main--ssr-window {
			position: relative;
			z-index: 10;
			max-width: 960px;
			margin: calc(var(--ssr-menubar, 38px) + 22px) auto 64px;
			padding: 0;
			background-color: var(--color-bg);
			border: var(--border-width, 2px) solid var(--color-border);
			border-radius: var(--radius-card, 12px);
			box-shadow: 6px 6px 0 0 var(--color-shadow);
			overflow: hidden;
		}

		.ssr-window-bar {
			display: grid;
			grid-template-columns: auto 1fr auto;
			align-items: center;
			padding: 0.45rem 0.75rem;
			background-color: var(--color-bg-subtle);
			border-bottom: var(--border-width, 2px) solid var(--color-border);
		}

		.ssr-window-dots {
			display: inline-flex;
			gap: 0.42rem;
		}

		.ssr-dot {
			width: 14px;
			height: 14px;
			border-radius: 50%;
			border: 1.5px solid var(--color-border);
		}

		.ssr-dot--close {
			background-color: var(--color-dot-close, var(--color-accent));
		}

		.ssr-dot--minimize {
			background-color: var(--color-dot-minimize, #c89446);
		}

		.ssr-dot--maximize {
			background-color: var(--color-dot-maximize, var(--color-accent-secondary));
		}

		.ssr-window-title {
			text-align: center;
			font-family: var(--font-mono);
			font-size: 0.8rem;
			font-weight: 700;
		}

		.ssr-window-content {
			padding: 1.25rem 1.35rem 1.75rem;
		}
	}
</style>
