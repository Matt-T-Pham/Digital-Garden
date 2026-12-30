<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		href?: string;
		interactive?: boolean;
		padded?: boolean;
		as?: 'article' | 'div' | 'section';
		class?: string;
		onclick?: (event: MouseEvent) => void;
		children: Snippet;
	}

	let {
		href,
		interactive = false,
		padded = true,
		as = 'article',
		class: className = '',
		onclick,
		children
	}: Props = $props();

	const isInteractive = $derived(Boolean(href) || interactive);
</script>

{#if href}
	<a
		{href}
		{onclick}
		class={['cozy-card', 'cozy-card--link', padded && 'cozy-card--padded', className]}
	>
		{@render children()}
	</a>
{:else if as === 'section'}
	<section
		class={[
			'cozy-card',
			isInteractive && 'cozy-card--interactive',
			padded && 'cozy-card--padded',
			className
		]}
	>
		{@render children()}
	</section>
{:else if as === 'div'}
	<div
		class={[
			'cozy-card',
			isInteractive && 'cozy-card--interactive',
			padded && 'cozy-card--padded',
			className
		]}
	>
		{@render children()}
	</div>
{:else}
	<article
		class={[
			'cozy-card',
			isInteractive && 'cozy-card--interactive',
			padded && 'cozy-card--padded',
			className
		]}
	>
		{@render children()}
	</article>
{/if}

<style>
	.cozy-card {
		display: block;
		background-color: var(--color-surface);
		color: var(--color-text);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: var(--radius-card, 12px);
		box-shadow: var(--shadow-offset, 4px) var(--shadow-offset, 4px) 0 0 var(--color-shadow);
		transition:
			transform var(--motion-fast, 120ms) var(--motion-ease, ease),
			box-shadow var(--motion-fast, 120ms) var(--motion-ease, ease),
			border-color var(--motion-fast, 120ms) ease;
	}

	.cozy-card--padded {
		padding: 1.25rem 1.35rem;
	}

	.cozy-card--link {
		text-decoration: none;
		color: inherit;
	}

	.cozy-card--link:hover,
	.cozy-card--interactive:hover {
		color: inherit;
		transform: translate(2px, 2px);
		box-shadow: 2px 2px 0 0 var(--color-shadow);
	}

	.cozy-card--link:active,
	.cozy-card--interactive:active {
		transform: translate(var(--shadow-offset, 4px), var(--shadow-offset, 4px));
		box-shadow: 0 0 0 0 var(--color-shadow);
	}
</style>
