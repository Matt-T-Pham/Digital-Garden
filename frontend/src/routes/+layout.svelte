<script lang="ts">
	import '../app.css';
	import type { Snippet } from 'svelte';
	import { page } from '$app/state';

	interface Props {
		children: Snippet;
	}

	let { children }: Props = $props();

	let theme = $state<'light' | 'dark'>('light');

	$effect(() => {
		if (typeof document === 'undefined') {
			return;
		}
		const current = document.documentElement.dataset.theme;
		if (current === 'dark' || current === 'light') {
			theme = current;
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
			// Ignore storage errors in restricted browsing contexts.
		}
	}

	const currentPath = $derived(page.url.pathname);
</script>

<div class="site-shell">
	<header class="site-header">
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

	<main class="site-main">
		{@render children()}
	</main>

	<footer class="site-footer">
		<div class="site-footer__inner">
			<p>Curated proof of work — single-tenant, edge-cached, zero tracking.</p>
			<p class="site-footer__mono">
				<a href="/on-this-day">On This Day</a> · <a href="/rss.xml">RSS Feed</a>
			</p>
		</div>
	</footer>
</div>

<style>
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
</style>
