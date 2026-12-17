<script lang="ts">
	import type { Category } from '#lib/api/client.ts';

	interface Props {
		categories: Category[];
		onOpenPath: (path: string, title?: string) => void;
		onOpenSearch: () => void;
		onOpenAbout: () => void;
	}

	let { categories, onOpenPath, onOpenSearch, onOpenAbout }: Props = $props();

	function glyphForCategory(iconKey: string): string {
		switch (iconKey) {
			case 'cpu':
				return '⌘';
			case 'waves':
				return '≈';
			case 'shield':
				return '◈';
			case 'camera':
				return '◎';
			case 'tent':
				return '△';
			default:
				return '▤';
		}
	}
</script>

<aside class="desktop-icons desktop-icons--left" aria-label="Desktop applications">
	<button
		type="button"
		class="desktop-icon"
		onclick={() => onOpenPath('/', 'Field Logs Explorer')}
	>
		<span class="desktop-icon__tile" aria-hidden="true">▤</span>
		<span class="desktop-icon__label">Field Logs</span>
	</button>

	<button
		type="button"
		class="desktop-icon"
		onclick={() => onOpenPath('/on-this-day', 'On This Day')}
	>
		<span class="desktop-icon__tile desktop-icon__tile--accent" aria-hidden="true">◷</span>
		<span class="desktop-icon__label">On This Day</span>
	</button>

	<button type="button" class="desktop-icon" onclick={onOpenSearch}>
		<span class="desktop-icon__tile" aria-hidden="true">⌕</span>
		<span class="desktop-icon__label">Search.fts</span>
	</button>

	<button type="button" class="desktop-icon" onclick={onOpenAbout}>
		<span class="desktop-icon__tile" aria-hidden="true">§</span>
		<span class="desktop-icon__label">README.md</span>
	</button>

	<a href="/rss.xml" class="desktop-icon">
		<span class="desktop-icon__tile desktop-icon__tile--sage" aria-hidden="true">ツ</span>
		<span class="desktop-icon__label">rss.xml</span>
	</a>
</aside>

{#if categories.length > 0}
	<aside class="desktop-icons desktop-icons--right" aria-label="Category folders">
		{#each categories as category (category.id)}
			<button
				type="button"
				class="desktop-icon"
				onclick={() =>
					onOpenPath(
						`/?category=${encodeURIComponent(category.slug)}`,
						`Field Logs — ${category.name}`
					)}
			>
				<span class="desktop-icon__tile desktop-icon__tile--folder" aria-hidden="true">
					{glyphForCategory(category.icon_key)}
				</span>
				<span class="desktop-icon__label">{category.name}/</span>
			</button>
		{/each}
	</aside>
{/if}

<style>
	.desktop-icons {
		position: fixed;
		top: 56px;
		z-index: 2;
		display: flex;
		flex-direction: column;
		gap: 0.9rem;
		width: 92px;
	}

	.desktop-icons--left {
		left: 14px;
	}

	.desktop-icons--right {
		right: 14px;
	}

	.desktop-icon {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 0.32rem;
		padding: 0.35rem 0.25rem;
		text-decoration: none;
		color: var(--color-text);
		background: transparent;
		border: 1.5px solid transparent;
		border-radius: 10px;
		cursor: pointer;
		transition:
			background-color 120ms ease,
			border-color 120ms ease,
			transform 120ms ease;
	}

	.desktop-icon:hover {
		color: var(--color-text);
		background-color: color-mix(in srgb, var(--color-surface) 82%, transparent);
		border-color: var(--color-border);
		transform: translateY(-1px);
	}

	.desktop-icon__tile {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 44px;
		height: 44px;
		font-family: var(--font-mono);
		font-size: 1.2rem;
		font-weight: 700;
		color: var(--color-text);
		background-color: var(--color-surface);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: 10px;
		box-shadow: 3px 3px 0 0 var(--color-shadow);
	}

	.desktop-icon__tile--accent {
		background-color: var(--color-accent);
		color: var(--color-surface);
	}

	.desktop-icon__tile--sage {
		background-color: var(--color-accent-secondary);
		color: var(--color-surface);
	}

	.desktop-icon__tile--folder {
		background-color: var(--color-surface-elevated);
	}

	.desktop-icon__label {
		padding: 0.1rem 0.35rem;
		font-family: var(--font-mono);
		font-size: 0.68rem;
		font-weight: 600;
		line-height: 1.2;
		text-align: center;
		word-break: break-word;
		background-color: color-mix(in srgb, var(--color-surface) 88%, transparent);
		border-radius: 5px;
	}
</style>
