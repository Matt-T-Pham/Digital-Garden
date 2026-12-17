<script lang="ts">
	import {
		OS_MENUBAR_HEIGHT,
		WALLPAPER_OPTIONS,
		type ExperienceMode,
		type WallpaperId
	} from './windowManager.svelte.ts';

	interface Props {
		activeTitle: string;
		theme: 'light' | 'dark';
		experienceMode: ExperienceMode;
		wallpaper: WallpaperId;
		onOpenTimeline: () => void;
		onOpenOnThisDay: () => void;
		onOpenSearch: () => void;
		onOpenAbout: () => void;
		onToggleTheme: () => void;
		onToggleExperienceMode: () => void;
		onCycleWallpaper: () => void;
	}

	let {
		activeTitle,
		theme,
		experienceMode,
		wallpaper,
		onOpenTimeline,
		onOpenOnThisDay,
		onOpenSearch,
		onOpenAbout,
		onToggleTheme,
		onToggleExperienceMode,
		onCycleWallpaper
	}: Props = $props();

	let menuOpen = $state(false);
	let clockLabel = $state('');

	const wallpaperLabel = $derived(
		WALLPAPER_OPTIONS.find((w) => w.id === wallpaper)?.label ?? 'Wallpaper'
	);

	$effect(() => {
		const updateClock = () => {
			clockLabel = new Intl.DateTimeFormat('en-US', {
				weekday: 'short',
				hour: '2-digit',
				minute: '2-digit'
			}).format(new Date());
		};
		updateClock();
		const timer = setInterval(updateClock, 30_000);
		return () => clearInterval(timer);
	});
</script>

<header class="os-menubar" style:height={`${OS_MENUBAR_HEIGHT}px`}>
	<div class="os-menubar__left">
		<div class="os-menubar__brand-wrap">
			<button
				type="button"
				class="os-menubar__brand"
				aria-expanded={menuOpen}
				aria-haspopup="menu"
				onclick={() => (menuOpen = !menuOpen)}
			>
				<span class="os-menubar__mark" aria-hidden="true">DG</span>
				<span>Digital Garden</span>
			</button>

			{#if menuOpen}
				<div class="os-menubar__dropdown" role="menu">
					<button
						type="button"
						role="menuitem"
						onclick={() => {
							menuOpen = false;
							onOpenTimeline();
						}}
					>
						Field Logs Explorer
					</button>
					<button
						type="button"
						role="menuitem"
						onclick={() => {
							menuOpen = false;
							onOpenOnThisDay();
						}}
					>
						On This Day Almanac
					</button>
					<button
						type="button"
						role="menuitem"
						onclick={() => {
							menuOpen = false;
							onOpenAbout();
						}}
					>
						About / README.md
					</button>
					<hr />
					<a href="/rss.xml" role="menuitem" onclick={() => (menuOpen = false)}>
						RSS 2.0 Feed (/rss.xml)
					</a>
					<button
						type="button"
						role="menuitem"
						onclick={() => {
							menuOpen = false;
							onToggleExperienceMode();
						}}
					>
						{experienceMode === 'os' ? 'Switch to Reader Mode' : 'Switch to Desktop OS'}
					</button>
				</div>
			{/if}
		</div>

		<span class="os-menubar__divider" aria-hidden="true">|</span>
		<span class="os-menubar__active">{activeTitle}</span>
	</div>

	<div class="os-menubar__right">
		<button
			type="button"
			class="os-menubar__pill"
			onclick={onOpenSearch}
			title="Search entries (Cmd/Ctrl + K)"
		>
			<span>Search</span>
			<kbd>⌘K</kbd>
		</button>

		<button
			type="button"
			class="os-menubar__pill"
			onclick={onCycleWallpaper}
			title="Cycle desktop wallpaper"
		>
			{wallpaperLabel}
		</button>

		<button
			type="button"
			class="os-menubar__pill"
			onclick={onToggleExperienceMode}
			title="Switch between Desktop OS and linear Reader Mode"
		>
			{experienceMode === 'os' ? 'Reader Mode' : 'OS Mode'}
		</button>

		<button
			type="button"
			class="os-menubar__pill os-menubar__pill--accent"
			onclick={onToggleTheme}
			aria-label={theme === 'dark'
				? 'Switch to Scandinavian Hygge light theme'
				: 'Switch to Gothic Curiosity dark theme'}
		>
			{theme === 'dark' ? 'Hygge' : 'Gothic'}
		</button>

		{#if clockLabel}
			<time class="os-menubar__clock">{clockLabel}</time>
		{/if}
	</div>
</header>

<style>
	.os-menubar {
		position: fixed;
		top: 0;
		left: 0;
		right: 0;
		z-index: 900;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.75rem;
		padding: 0 0.85rem;
		background-color: var(--color-surface);
		color: var(--color-text);
		border-bottom: var(--border-width, 2px) solid var(--color-border);
		font-family: var(--font-mono);
		font-size: 0.78rem;
	}

	.os-menubar__left,
	.os-menubar__right {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		min-width: 0;
	}

	.os-menubar__brand-wrap {
		position: relative;
	}

	.os-menubar__brand {
		display: inline-flex;
		align-items: center;
		gap: 0.45rem;
		padding: 0.2rem 0.45rem;
		font-family: var(--font-display);
		font-size: 0.92rem;
		font-weight: 800;
		color: var(--color-text);
		background: transparent;
		border: 1.5px solid transparent;
		border-radius: 6px;
		cursor: pointer;
	}

	.os-menubar__brand:hover {
		background-color: var(--color-surface-elevated);
		border-color: var(--color-border);
	}

	.os-menubar__mark {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 1.35rem;
		height: 1.35rem;
		font-family: var(--font-mono);
		font-size: 0.68rem;
		font-weight: 700;
		color: var(--color-surface);
		background-color: var(--color-accent);
		border: 1.5px solid var(--color-border);
		border-radius: 5px;
	}

	.os-menubar__dropdown {
		position: absolute;
		top: calc(100% + 6px);
		left: 0;
		min-width: 210px;
		padding: 0.35rem;
		display: flex;
		flex-direction: column;
		gap: 0.15rem;
		background-color: var(--color-surface);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: var(--radius-sm, 8px);
		box-shadow: 4px 4px 0 0 var(--color-shadow);
	}

	.os-menubar__dropdown button,
	.os-menubar__dropdown a {
		display: block;
		width: 100%;
		padding: 0.4rem 0.6rem;
		text-align: left;
		text-decoration: none;
		font-family: var(--font-mono);
		font-size: 0.78rem;
		color: var(--color-text);
		background: transparent;
		border: none;
		border-radius: 5px;
		cursor: pointer;
	}

	.os-menubar__dropdown button:hover,
	.os-menubar__dropdown a:hover {
		background-color: var(--color-accent);
		color: var(--color-surface);
	}

	.os-menubar__dropdown hr {
		border: 0;
		border-top: 1.5px dashed var(--color-border);
		margin: 0.25rem 0;
	}

	.os-menubar__divider {
		color: var(--color-text-muted);
		opacity: 0.6;
	}

	.os-menubar__active {
		font-weight: 700;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
		max-width: 34ch;
	}

	.os-menubar__pill {
		display: inline-flex;
		align-items: center;
		gap: 0.35rem;
		padding: 0.18rem 0.55rem;
		font-family: var(--font-mono);
		font-size: 0.74rem;
		font-weight: 600;
		color: var(--color-text);
		background-color: var(--color-surface-elevated);
		border: 1.5px solid var(--color-border);
		border-radius: 999px;
		cursor: pointer;
		white-space: nowrap;
	}

	.os-menubar__pill:hover {
		background-color: var(--color-accent-secondary);
		color: var(--color-surface);
	}

	.os-menubar__pill--accent {
		background-color: var(--color-accent);
		color: var(--color-surface);
	}

	.os-menubar__pill--accent:hover {
		background-color: var(--color-accent-hover);
	}

	.os-menubar__pill kbd {
		font-size: 0.68rem;
		opacity: 0.85;
	}

	.os-menubar__clock {
		font-weight: 600;
		color: var(--color-text-muted);
		white-space: nowrap;
		padding-left: 0.2rem;
	}
</style>
