<script lang="ts">
	import { decode } from 'blurhash';
	import {
		buildCloudflareImageUrl,
		buildCloudflareSrcSet,
		formatCameraMetadata
	} from './media.ts';

	interface Props {
		src: string;
		alt: string;
		width: number;
		height: number;
		blurhash?: string | null;
		sizes?: string;
		priority?: boolean;
		caption?: string | null;
		cameraMetadata?: Record<string, unknown> | null;
		class?: string;
	}

	const BLURHASH_CANVAS_WIDTH = 32;
	const BLURHASH_CANVAS_HEIGHT = 32;

	let {
		src,
		alt,
		width,
		height,
		blurhash = null,
		sizes = '(max-width: 768px) 100vw, 800px',
		priority = false,
		caption = null,
		cameraMetadata = null,
		class: className = ''
	}: Props = $props();

	let loaded = $state(false);
	let canvasEl = $state<HTMLCanvasElement | null>(null);
	let imgEl = $state<HTMLImageElement | null>(null);

	const fallbackSrc = $derived(
		buildCloudflareImageUrl(src, {
			width: Math.min(width, 1200),
			fit: 'scale-down',
			format: 'auto',
			quality: 85
		})
	);

	const srcSet = $derived(buildCloudflareSrcSet(src, [480, 800, 1200, 1600], width));
	const exposureSummary = $derived(formatCameraMetadata(cameraMetadata));
	const safeAspectRatio = $derived(
		width > 0 && height > 0 ? `${width} / ${height}` : '16 / 9'
	);

	$effect(() => {
		if (!canvasEl || !blurhash || blurhash.trim().length < 6) {
			return;
		}
		try {
			const pixels = decode(blurhash.trim(), BLURHASH_CANVAS_WIDTH, BLURHASH_CANVAS_HEIGHT);
			const ctx = canvasEl.getContext('2d');
			if (!ctx) {
				return;
			}
			const imageData = ctx.createImageData(BLURHASH_CANVAS_WIDTH, BLURHASH_CANVAS_HEIGHT);
			imageData.data.set(pixels);
			ctx.putImageData(imageData, 0, 0);
		} catch {
			// Invalid BlurHash strings degrade cleanly to the warm surface background.
		}
	});

	$effect(() => {
		void fallbackSrc;
		loaded = Boolean(imgEl && imgEl.complete && imgEl.naturalWidth > 0);
	});
</script>

<figure class={['cozy-image', className]}>
	<div class="cozy-image__frame" style:aspect-ratio={safeAspectRatio}>
		{#if blurhash}
			<canvas
				bind:this={canvasEl}
				class="cozy-image__blurhash"
				class:is-hidden={loaded}
				width={BLURHASH_CANVAS_WIDTH}
				height={BLURHASH_CANVAS_HEIGHT}
				aria-hidden="true"
			></canvas>
		{/if}

		<img
			bind:this={imgEl}
			src={fallbackSrc}
			srcset={srcSet}
			{sizes}
			{alt}
			{width}
			{height}
			loading={priority ? 'eager' : 'lazy'}
			decoding={priority ? 'sync' : 'async'}
			fetchpriority={priority ? 'high' : undefined}
			class="cozy-image__img"
			class:is-loaded={loaded}
			onload={() => (loaded = true)}
			onerror={() => (loaded = true)}
		/>
	</div>

	{#if caption || exposureSummary}
		<figcaption class="cozy-image__caption">
			{#if caption}
				<span class="cozy-image__caption-text">{caption}</span>
			{/if}
			{#if exposureSummary}
				<span class="cozy-image__exif">{exposureSummary}</span>
			{/if}
		</figcaption>
	{/if}
</figure>

<style>
	.cozy-image {
		margin: 0;
	}

	.cozy-image__frame {
		position: relative;
		width: 100%;
		overflow: hidden;
		background-color: var(--color-surface-elevated);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: var(--radius-card, 12px);
		box-shadow: var(--shadow-offset-sm, 2px) var(--shadow-offset-sm, 2px) 0 0 var(--color-shadow);
	}

	.cozy-image__blurhash {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
		object-fit: cover;
		display: block;
		transition: opacity 280ms ease;
	}

	.cozy-image__blurhash.is-hidden {
		opacity: 0;
	}

	.cozy-image__img {
		position: relative;
		z-index: 1;
		display: block;
		width: 100%;
		height: 100%;
		object-fit: cover;
		opacity: 0;
		transition: opacity 260ms ease;
	}

	.cozy-image__img.is-loaded {
		opacity: 1;
	}

	.cozy-image__caption {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.4rem 0.85rem;
		margin-top: 0.55rem;
		font-size: 0.84rem;
		color: var(--color-text-muted);
	}

	.cozy-image__exif {
		font-family: var(--font-mono);
		font-size: 0.74rem;
		padding: 0.12rem 0.5rem;
		background-color: var(--color-surface-elevated);
		border: 1px solid var(--color-border);
		border-radius: var(--radius-pill, 999px);
	}
</style>
