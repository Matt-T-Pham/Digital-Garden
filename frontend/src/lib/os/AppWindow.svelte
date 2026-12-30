<script lang="ts">
	import type { Snippet } from 'svelte';
	import {
		OS_MENUBAR_HEIGHT,
		type DesktopWindow,
		type WindowRect,
		type WindowSnapSide
	} from './windowManager.svelte.ts';

	interface Props {
		win: DesktopWindow;
		isFocused: boolean;
		onFocus: () => void;
		onClose: () => void;
		onMinimize: () => void;
		onToggleMaximize: () => void;
		onSnap: (side: WindowSnapSide) => void;
		onUpdateRect: (partial: Partial<WindowRect>) => void;
		children: Snippet;
	}

	let {
		win,
		isFocused,
		onFocus,
		onClose,
		onMinimize,
		onToggleMaximize,
		onSnap,
		onUpdateRect,
		children
	}: Props = $props();

	let dragging = $state(false);
	let resizing = $state(false);
	let bodyEl = $state<HTMLDivElement | null>(null);

	$effect(() => {
		void win.path;
		if (bodyEl) {
			bodyEl.scrollTop = 0;
		}
	});

	let startPointerX = 0;
	let startPointerY = 0;
	let originRect: WindowRect = { x: 0, y: 0, width: 0, height: 0 };
	let resizeEdge: 'se' | 'e' | 's' = 'se';

	function startDrag(event: PointerEvent) {
		if (event.button !== 0 || win.maximized) {
			return;
		}
		const target = event.target as HTMLElement | null;
		if (target?.closest('button, a, input')) {
			return;
		}
		onFocus();
		dragging = true;
		startPointerX = event.clientX;
		startPointerY = event.clientY;
		originRect = { x: win.x, y: win.y, width: win.width, height: win.height };
		(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
	}

	function onDragMove(event: PointerEvent) {
		if (!dragging) return;
		const dx = event.clientX - startPointerX;
		const dy = event.clientY - startPointerY;
		onUpdateRect({
			x: originRect.x + dx,
			y: originRect.y + dy
		});
	}

	function endDrag(event: PointerEvent) {
		if (!dragging) return;
		dragging = false;
		try {
			(event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId);
		} catch {
			// Ignore if pointer capture already released.
		}
	}

	function startResize(edge: 'se' | 'e' | 's', event: PointerEvent) {
		if (event.button !== 0 || win.maximized) {
			return;
		}
		event.stopPropagation();
		onFocus();
		resizing = true;
		resizeEdge = edge;
		startPointerX = event.clientX;
		startPointerY = event.clientY;
		originRect = { x: win.x, y: win.y, width: win.width, height: win.height };
		(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
	}

	function onResizeMove(event: PointerEvent) {
		if (!resizing) return;
		const dx = event.clientX - startPointerX;
		const dy = event.clientY - startPointerY;
		const next: Partial<WindowRect> = {};
		if (resizeEdge === 'se' || resizeEdge === 'e') {
			next.width = originRect.width + dx;
		}
		if (resizeEdge === 'se' || resizeEdge === 's') {
			next.height = originRect.height + dy;
		}
		onUpdateRect(next);
	}

	function endResize(event: PointerEvent) {
		if (!resizing) return;
		resizing = false;
		try {
			(event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId);
		} catch {
			// Ignore if pointer capture already released.
		}
	}

	const displayPath = $derived(win.path.startsWith('app://') ? win.path : win.path || '/');
</script>

<section
	class={[
		'os-window',
		isFocused && 'is-focused',
		win.maximized && 'is-maximized',
		(dragging || resizing) && 'is-interacting'
	]}
	style:z-index={win.zIndex}
	style:transform={win.maximized ? undefined : `translate3d(${win.x}px, ${win.y}px, 0)`}
	style:width={win.maximized ? undefined : `${win.width}px`}
	style:height={win.maximized ? undefined : `${win.height}px`}
	style:--os-top-offset={`${OS_MENUBAR_HEIGHT}px`}
	aria-label={win.title}
	onpointerdown={() => onFocus()}
>
	<header
		class="os-window__titlebar"
		role="toolbar"
		tabindex="-1"
		aria-label={`${win.title} window controls`}
		onpointerdown={startDrag}
		onpointermove={onDragMove}
		onpointerup={endDrag}
		onpointercancel={endDrag}
		ondblclick={onToggleMaximize}
	>
		<!-- Rounded macOS-style dots tinted in Cozy-Tech Hygge/Gothic palette -->
		<div class="os-window__dots">
			<button
				type="button"
				class={['os-dot', 'os-dot--close', win.isMain && win.path === '/' && 'is-disabled']}
				onclick={onClose}
				disabled={win.isMain && win.path === '/'}
				aria-label={win.isMain
					? win.path === '/'
						? 'Permanent main window'
						: 'Return to Field Logs'
					: `Close ${win.title}`}
				title={win.isMain
					? win.path === '/'
						? 'Permanent main window'
						: 'Return to Field Logs'
					: 'Close'}
			>
				<span aria-hidden="true">{win.isMain && win.path !== '/' ? '←' : '×'}</span>
			</button>
			<button
				type="button"
				class="os-dot os-dot--minimize"
				onclick={onMinimize}
				aria-label={`Minimize ${win.title}`}
				title="Minimize"
			>
				<span aria-hidden="true">&minus;</span>
			</button>
			<button
				type="button"
				class="os-dot os-dot--maximize"
				onclick={onToggleMaximize}
				aria-label={win.maximized ? `Restore ${win.title}` : `Maximize ${win.title}`}
				title={win.maximized ? 'Restore' : 'Maximize'}
			>
				<span aria-hidden="true">{win.maximized ? '↙' : '+'}</span>
			</button>
		</div>

		<div class="os-window__heading">
			<span class="os-window__title">{win.title}</span>
			<span class="os-window__path">{displayPath}</span>
		</div>

		<div class="os-window__snap">
			<button
				type="button"
				class={['os-snap-btn', win.snappedSide === 'left' && 'is-active']}
				aria-pressed={win.snappedSide === 'left'}
				onclick={() => onSnap('left')}
				aria-label={`Snap ${win.title} left`}
				title="Snap left half"
			>
				◧
			</button>
			<button
				type="button"
				class={['os-snap-btn', win.snappedSide === 'center' && 'is-active']}
				aria-pressed={win.snappedSide === 'center'}
				onclick={() => onSnap('center')}
				aria-label={`Snap ${win.title} center`}
				title="Snap center (dynamically keeps side icons visible)"
			>
				▣
			</button>
			<button
				type="button"
				class={['os-snap-btn', win.snappedSide === 'right' && 'is-active']}
				aria-pressed={win.snappedSide === 'right'}
				onclick={() => onSnap('right')}
				aria-label={`Snap ${win.title} right`}
				title="Snap right half"
			>
				◨
			</button>
		</div>
	</header>

	<div class="os-window__body" bind:this={bodyEl}>
		{#if win.loading}
			<div class="os-window__state" role="status" aria-live="polite">
				<span class="os-window__spinner" aria-hidden="true"></span>
				<p>Loading <code>{displayPath}</code> from Cloudflare edge…</p>
			</div>
		{:else if win.error}
			<div class="os-window__state">
				<p>{win.error}</p>
			</div>
		{:else}
			{@render children()}
		{/if}
	</div>

	{#if !win.maximized}
		<div
			class="os-window__resize os-window__resize--e"
			role="presentation"
			onpointerdown={(e) => startResize('e', e)}
			onpointermove={onResizeMove}
			onpointerup={endResize}
			onpointercancel={endResize}
		></div>
		<div
			class="os-window__resize os-window__resize--s"
			role="presentation"
			onpointerdown={(e) => startResize('s', e)}
			onpointermove={onResizeMove}
			onpointerup={endResize}
			onpointercancel={endResize}
		></div>
		<div
			class="os-window__resize os-window__resize--se"
			role="presentation"
			title="Resize window"
			onpointerdown={(e) => startResize('se', e)}
			onpointermove={onResizeMove}
			onpointerup={endResize}
			onpointercancel={endResize}
		></div>
	{/if}
</section>

<style>
	.os-window {
		position: fixed;
		top: 0;
		left: 0;
		display: flex;
		flex-direction: column;
		background-color: var(--color-surface);
		color: var(--color-text);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: var(--radius-card, 12px);
		box-shadow: 5px 5px 0 0 var(--color-shadow);
		overflow: hidden;
		will-change: transform;
	}

	.os-window:not(.is-focused) {
		opacity: 0.96;
		box-shadow: 3px 3px 0 0 var(--color-shadow);
	}

	.os-window.is-focused {
		box-shadow: 6px 6px 0 0 var(--color-shadow);
	}

	.os-window.is-interacting {
		user-select: none;
	}

	.os-window.is-maximized {
		top: calc(var(--os-top-offset, 38px) + 8px);
		left: 8px;
		right: 8px;
		bottom: 62px;
		width: auto;
		height: auto;
		transform: none;
	}

	.os-window__titlebar {
		display: grid;
		grid-template-columns: auto 1fr auto;
		align-items: center;
		gap: 0.75rem;
		padding: 0.45rem 0.75rem;
		background-color: var(--color-surface-elevated);
		border-bottom: var(--border-width, 2px) solid var(--color-border);
		cursor: grab;
		touch-action: none;
		user-select: none;
	}

	.os-window__titlebar:active {
		cursor: grabbing;
	}

	.os-window.is-focused .os-window__titlebar {
		background-color: var(--color-bg-subtle);
	}

	.os-window__dots {
		display: inline-flex;
		align-items: center;
		gap: 0.42rem;
	}

	.os-dot {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 14px;
		height: 14px;
		padding: 0;
		border-radius: 50%;
		border: 1.5px solid var(--color-border);
		font-size: 10px;
		font-weight: 800;
		line-height: 1;
		color: transparent;
		cursor: pointer;
		transition:
			transform 100ms ease,
			color 100ms ease,
			filter 100ms ease;
	}

	.os-window__dots:hover .os-dot,
	.os-dot:focus-visible {
		color: var(--color-border);
	}

	.os-dot:hover:not(:disabled) {
		transform: scale(1.1);
	}

	.os-dot.is-disabled {
		opacity: 0.45;
		cursor: default;
	}

	.os-window__dots:hover .os-dot.is-disabled {
		color: transparent;
	}

	.os-dot--close {
		background-color: var(--color-dot-close, var(--color-accent));
	}

	.os-dot--minimize {
		background-color: var(--color-dot-minimize, #c89446);
	}

	.os-dot--maximize {
		background-color: var(--color-dot-maximize, var(--color-accent-secondary));
	}

	.os-window__heading {
		display: flex;
		align-items: baseline;
		justify-content: center;
		gap: 0.55rem;
		min-width: 0;
		overflow: hidden;
	}

	.os-window__title {
		font-family: var(--font-mono);
		font-size: 0.8rem;
		font-weight: 700;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}

	.os-window__path {
		font-family: var(--font-mono);
		font-size: 0.7rem;
		color: var(--color-text-muted);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
		max-width: 22ch;
	}

	.os-window__snap {
		display: inline-flex;
		align-items: center;
		gap: 0.25rem;
	}

	.os-snap-btn {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 22px;
		height: 22px;
		padding: 0;
		font-size: 0.78rem;
		color: var(--color-text-muted);
		background: transparent;
		border: 1px solid transparent;
		border-radius: 5px;
		cursor: pointer;
	}

	.os-snap-btn:hover {
		color: var(--color-text);
		border-color: var(--color-border);
		background-color: var(--color-surface);
	}

	.os-snap-btn.is-active {
		color: var(--color-surface);
		border-color: var(--color-border);
		background-color: var(--color-accent-secondary);
	}

	.os-window__body {
		flex: 1;
		min-height: 0;
		overflow-y: auto;
		overflow-x: hidden;
		padding: 1.25rem 1.35rem 1.75rem;
		background-color: var(--color-bg);
	}

	.os-window__state {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 0.75rem;
		min-height: 220px;
		font-family: var(--font-mono);
		font-size: 0.85rem;
		color: var(--color-text-muted);
	}

	.os-window__spinner {
		width: 24px;
		height: 24px;
		border: 2.5px solid var(--color-border);
		border-top-color: var(--color-accent);
		border-radius: 50%;
		animation: os-spin 650ms linear infinite;
	}

	@keyframes os-spin {
		to {
			transform: rotate(360deg);
		}
	}

	.os-window__resize {
		position: absolute;
		touch-action: none;
	}

	.os-window__resize--e {
		top: 38px;
		right: 0;
		bottom: 14px;
		width: 6px;
		cursor: ew-resize;
	}

	.os-window__resize--s {
		left: 12px;
		right: 14px;
		bottom: 0;
		height: 6px;
		cursor: ns-resize;
	}

	.os-window__resize--se {
		right: 0;
		bottom: 0;
		width: 16px;
		height: 16px;
		cursor: nwse-resize;
		background: linear-gradient(
			135deg,
			transparent 45%,
			var(--color-border) 45%,
			var(--color-border) 55%,
			transparent 55%,
			transparent 70%,
			var(--color-border) 70%,
			var(--color-border) 80%,
			transparent 80%
		);
		opacity: 0.55;
	}
</style>
