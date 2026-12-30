<script lang="ts">
	import type { DesktopWindow } from './windowManager.svelte.ts';

	interface Props {
		windows: DesktopWindow[];
		focusedId: string | null;
		onSelectWindow: (id: string) => void;
		onOpenTimeline: () => void;
		onOpenSearch: () => void;
	}

	let { windows, focusedId, onSelectWindow, onOpenTimeline, onOpenSearch }: Props = $props();
</script>

<nav class="os-dock" aria-label="Open desktop windows">
	{#if windows.length === 0}
		<button type="button" class="os-dock__item" onclick={onOpenTimeline}>
			<span>Open Field Logs</span>
		</button>
		<button type="button" class="os-dock__item" onclick={onOpenSearch}>
			<span>Search ⌘K</span>
		</button>
	{:else}
		{#each windows as win (win.id)}
			<button
				type="button"
				class={[
					'os-dock__item',
					win.id === focusedId && !win.minimized && 'is-focused',
					win.minimized && 'is-minimized'
				]}
				onclick={() => onSelectWindow(win.id)}
				title={win.minimized ? `Restore ${win.title}` : `Focus ${win.title}`}
			>
				<span class="os-dock__indicator" aria-hidden="true"></span>
				<span class="os-dock__label">{win.title}</span>
			</button>
		{/each}
	{/if}
</nav>

<style>
	.os-dock {
		position: fixed;
		left: 50%;
		bottom: 10px;
		z-index: 880;
		transform: translateX(-50%);
		display: flex;
		align-items: center;
		gap: 0.45rem;
		max-width: calc(100vw - 32px);
		overflow-x: auto;
		padding: 0.35rem 0.5rem;
		background-color: var(--color-surface);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: 14px;
		box-shadow: 4px 4px 0 0 var(--color-shadow);
	}

	.os-dock__item {
		display: inline-flex;
		align-items: center;
		gap: 0.4rem;
		padding: 0.32rem 0.65rem;
		font-family: var(--font-mono);
		font-size: 0.74rem;
		font-weight: 600;
		color: var(--color-text);
		background-color: var(--color-surface-elevated);
		border: 1.5px solid var(--color-border);
		border-radius: 8px;
		cursor: pointer;
		white-space: nowrap;
		max-width: 210px;
		transition:
			transform 100ms ease,
			background-color 100ms ease;
	}

	.os-dock__item:hover {
		transform: translateY(-2px);
	}

	.os-dock__item.is-focused {
		background-color: var(--color-accent);
		color: var(--color-surface);
	}

	.os-dock__item.is-minimized {
		opacity: 0.72;
		border-style: dashed;
	}

	.os-dock__indicator {
		width: 7px;
		height: 7px;
		border-radius: 50%;
		flex-shrink: 0;
		background-color: var(--color-accent-secondary);
		border: 1px solid var(--color-border);
	}

	.os-dock__item.is-focused .os-dock__indicator {
		background-color: var(--color-surface);
	}

	.os-dock__label {
		overflow: hidden;
		text-overflow: ellipsis;
	}
</style>
