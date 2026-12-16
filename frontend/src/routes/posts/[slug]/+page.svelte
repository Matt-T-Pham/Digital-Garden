<script lang="ts">
	import CozyCard from '#lib/components/CozyCard.svelte';
	import CozyImage from '#lib/components/CozyImage.svelte';
	import GearLoadout from '#lib/markdown/GearLoadout.svelte';
	import { formatLocalDate } from '#lib/timeline.ts';
	import type { PageData } from './$types';

	let { data }: { data: PageData } = $props();
</script>

<svelte:head>
	<title>{data.post.title} — Digital Garden</title>
	<meta name="description" content={data.post.excerpt} />
	<link rel="canonical" href={data.canonicalUrl} />

	<meta property="og:type" content="article" />
	<meta property="og:title" content={data.post.title} />
	<meta property="og:description" content={data.post.excerpt} />
	<meta property="og:url" content={data.canonicalUrl} />
	<meta property="article:published_time" content={data.post.published_at} />
	<meta property="article:modified_time" content={data.post.updated_at} />
	{#if data.ogImageUrl}
		<meta property="og:image" content={data.ogImageUrl} />
		<meta property="og:image:width" content="1200" />
		<meta property="og:image:height" content="630" />
	{/if}

	<meta
		name="twitter:card"
		content={data.ogImageUrl ? 'summary_large_image' : 'summary'}
	/>
	<meta name="twitter:title" content={data.post.title} />
	<meta name="twitter:description" content={data.post.excerpt} />
	{#if data.ogImageUrl}
		<meta name="twitter:image" content={data.ogImageUrl} />
	{/if}
</svelte:head>

<article class="post-article">
	<nav class="post-breadcrumb" aria-label="Breadcrumb">
		<a href="/" class="cozy-btn">&larr; Back to Timeline</a>
		<a
			href={`/on-this-day?month_day=${encodeURIComponent(data.post.published_month_day)}`}
			class="cozy-pill"
		>
			On This Day ({data.post.published_month_day})
		</a>
	</nav>

	<header class="post-header">
		<div class="post-header__meta">
			<a href={`/?category=${encodeURIComponent(data.post.category.slug)}`} class="cozy-pill">
				{data.post.category.name}
			</a>
			<time datetime={data.post.published_local_date}>
				{formatLocalDate(data.post.published_local_date)}
			</time>
		</div>

		<h1 class="post-header__title">{data.post.title}</h1>
		<p class="post-header__excerpt">{data.post.excerpt}</p>

		{#if data.post.tags.length > 0}
			<div class="post-header__tags">
				{#each data.post.tags as tag (tag.id)}
					<a href={`/?tag=${encodeURIComponent(tag.slug)}`} class="cozy-pill">
						#{tag.slug}
					</a>
				{/each}
			</div>
		{/if}
	</header>

	{#if data.post.cover_image_url}
		<div class="post-cover">
			<CozyImage
				src={data.post.cover_image_url}
				alt={data.coverMedia?.alt_text ?? data.post.title}
				width={data.coverMedia?.width ?? 1600}
				height={data.coverMedia?.height ?? 900}
				blurhash={data.coverMedia?.blurhash ?? data.post.cover_blurhash}
				cameraMetadata={data.coverMedia?.camera_metadata_json ?? null}
				priority={true}
				sizes="(max-width: 768px) 100vw, 960px"
			/>
		</div>
	{/if}

	<CozyCard as="div" class="post-body">
		<div class="prose">
			{#each data.blocks as block, idx (idx)}
				{#if block.type === 'html'}
					{@html block.html}
				{:else if block.type === 'gear-loadout'}
					<GearLoadout loadout={block.loadout} />
				{/if}
			{/each}
		</div>
	</CozyCard>

	{#if data.galleryMedia.length > 0}
		<section class="post-gallery" aria-labelledby="field-photos-heading">
			<h2 id="field-photos-heading">Field Media</h2>
			<div class="post-gallery__grid">
				{#each data.galleryMedia as media (media.id)}
					<CozyImage
						src={media.public_url}
						alt={media.alt_text ?? data.post.title}
						width={media.width}
						height={media.height}
						blurhash={media.blurhash}
						caption={media.alt_text ?? null}
						cameraMetadata={media.camera_metadata_json ?? null}
						sizes="(max-width: 768px) 100vw, 480px"
					/>
				{/each}
			</div>
		</section>
	{/if}
</article>

<style>
	.post-article {
		max-width: 820px;
		margin: 0 auto;
	}

	.post-breadcrumb {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.75rem;
		margin-bottom: 1.5rem;
	}

	.post-header {
		margin-bottom: 1.75rem;
	}

	.post-header__meta {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.75rem;
		margin-bottom: 0.75rem;
		font-family: var(--font-mono);
		font-size: 0.84rem;
		color: var(--color-text-muted);
	}

	.post-header__title {
		margin: 0 0 0.65rem;
		font-size: clamp(2rem, 4vw, 2.8rem);
	}

	.post-header__excerpt {
		margin: 0;
		font-size: 1.08rem;
		color: var(--color-text-muted);
	}

	.post-header__tags {
		display: flex;
		flex-wrap: wrap;
		gap: 0.45rem;
		margin-top: 1rem;
	}

	.post-cover {
		margin-bottom: 2rem;
	}

	:global(.post-body) {
		padding: 1.75rem clamp(1.15rem, 3vw, 2.25rem);
	}

	.post-gallery {
		margin-top: 2.5rem;
	}

	.post-gallery__grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
		gap: 1.25rem;
	}
</style>
