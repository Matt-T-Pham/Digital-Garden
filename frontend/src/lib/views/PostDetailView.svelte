<script lang="ts">
	import type { PostDetail, PostMedia } from '#lib/api/client.ts';
	import CozyCard from '#lib/components/CozyCard.svelte';
	import CozyImage from '#lib/components/CozyImage.svelte';
	import GearLoadout from '#lib/markdown/GearLoadout.svelte';
	import type { MarkdownBlock } from '#lib/markdown/parser.ts';
	import { formatLocalDate } from '#lib/timeline.ts';

	export interface PostDetailViewData {
		post: PostDetail;
		blocks: MarkdownBlock[];
		coverMedia: PostMedia | null;
		galleryMedia: PostMedia[];
	}

	interface Props {
		data: PostDetailViewData;
		inWindow?: boolean;
		onOpenPath?: (path: string, title?: string) => void;
	}

	let { data, inWindow = false, onOpenPath }: Props = $props();

	function handleLink(event: MouseEvent, path: string, title?: string) {
		if (
			onOpenPath &&
			!event.metaKey &&
			!event.ctrlKey &&
			!event.shiftKey &&
			!event.altKey &&
			event.button === 0
		) {
			event.preventDefault();
			onOpenPath(path, title);
		}
	}
</script>

<article class={['post-article', inWindow && 'post-article--window']}>
	<nav class="post-breadcrumb" aria-label="Breadcrumb">
		<a
			href="/"
			class="cozy-btn"
			onclick={(e) => handleLink(e, '/', 'Field Logs Explorer')}
		>
			&larr; Field Logs
		</a>
		<a
			href={`/on-this-day?month_day=${encodeURIComponent(data.post.published_month_day)}`}
			class="cozy-pill"
			onclick={(e) =>
				handleLink(
					e,
					`/on-this-day?month_day=${encodeURIComponent(data.post.published_month_day)}`,
					`On This Day (${data.post.published_month_day})`
				)}
		>
			On This Day ({data.post.published_month_day})
		</a>
	</nav>

	<header class="post-header">
		<div class="post-header__meta">
			<a
				href={`/?category=${encodeURIComponent(data.post.category.slug)}`}
				class="cozy-pill"
				onclick={(e) =>
					handleLink(
						e,
						`/?category=${encodeURIComponent(data.post.category.slug)}`,
						`Field Logs — ${data.post.category.name}`
					)}
			>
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
					<a
						href={`/?tag=${encodeURIComponent(tag.slug)}`}
						class="cozy-pill"
						onclick={(e) =>
							handleLink(
								e,
								`/?tag=${encodeURIComponent(tag.slug)}`,
								`Field Logs — #${tag.slug}`
							)}
					>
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
				sizes="(max-width: 768px) 100vw, 820px"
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
		<section class="post-gallery" aria-labelledby={`field-photos-${data.post.id}`}>
			<h2 id={`field-photos-${data.post.id}`}>Field Media</h2>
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
						sizes="(max-width: 768px) 100vw, 440px"
					/>
				{/each}
			</div>
		</section>
	{/if}
</article>

<style>
	.post-article {
		max-width: 780px;
		margin: 0 auto;
	}

	.post-breadcrumb {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.75rem;
		margin-bottom: 1.35rem;
	}

	.post-header {
		margin-bottom: 1.5rem;
	}

	.post-header__meta {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.75rem;
		margin-bottom: 0.65rem;
		font-family: var(--font-mono);
		font-size: 0.82rem;
		color: var(--color-text-muted);
	}

	.post-header__title {
		margin: 0 0 0.55rem;
		font-size: clamp(1.75rem, 3.4vw, 2.45rem);
	}

	.post-header__excerpt {
		margin: 0;
		font-size: 1.02rem;
		color: var(--color-text-muted);
	}

	.post-header__tags {
		display: flex;
		flex-wrap: wrap;
		gap: 0.45rem;
		margin-top: 0.9rem;
	}

	.post-cover {
		margin-bottom: 1.65rem;
	}

	:global(.post-body) {
		padding: 1.5rem clamp(1rem, 2.5vw, 2rem);
	}

	.post-gallery {
		margin-top: 2rem;
	}

	.post-gallery__grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
		gap: 1.1rem;
	}
</style>
