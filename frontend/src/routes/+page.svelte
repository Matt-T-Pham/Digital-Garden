<script lang="ts">
	import CozyCard from '#lib/components/CozyCard.svelte';
	import CozyImage from '#lib/components/CozyImage.svelte';
	import { formatLocalDate, groupPostsByYearMonth } from '#lib/timeline.ts';
	import type { PageData } from './$types';

	let { data }: { data: PageData } = $props();

	const yearGroups = $derived(groupPostsByYearMonth(data.posts));

	function buildFilterHref(overrides: {
		category?: string | null;
		tag?: string | null;
		q?: string | null;
		cursor?: string | null;
	}): string {
		const params = new URLSearchParams();
		const nextCategory =
			overrides.category !== undefined ? overrides.category : data.activeCategory;
		const nextTag = overrides.tag !== undefined ? overrides.tag : data.activeTag;
		const nextQuery = overrides.q !== undefined ? overrides.q : data.searchQuery;
		const nextCursor = overrides.cursor !== undefined ? overrides.cursor : null;

		if (nextCategory) params.set('category', nextCategory);
		if (nextTag) params.set('tag', nextTag);
		if (nextQuery) params.set('q', nextQuery);
		if (nextCursor) params.set('cursor', nextCursor);

		const qs = params.toString();
		return qs ? `/?${qs}` : '/';
	}
</script>

<svelte:head>
	<title>Digital Garden — Field Logs &amp; Engineering Notes</title>
	<meta
		name="description"
		content="A single-tenant personal portfolio and digital garden documenting software architecture, scuba dives, training logs, and photography."
	/>
	<meta property="og:type" content="website" />
	<meta property="og:title" content="Digital Garden — Field Logs &amp; Engineering Notes" />
	<meta
		property="og:description"
		content="A single-tenant personal portfolio and digital garden documenting software architecture, scuba dives, training logs, and photography."
	/>
	<meta property="og:url" content={data.canonicalUrl} />
	<link rel="alternate" type="application/rss+xml" title="Digital Garden RSS" href="/rss.xml" />
</svelte:head>

<section class="hero">
	<p class="hero__kicker">PROOF OF WORK · CHRONOLOGICAL ARCHIVE</p>
	<h1 class="hero__title">Field logs, systems notes &amp; physical pursuits.</h1>
	<p class="hero__subtitle">
		Manually curated entries stored in SQLite, rendered at the Cloudflare edge with zero layout
		shift.
	</p>
</section>

<CozyCard as="section" class="controls-card">
	<form method="GET" action="/" class="search-form" role="search">
		{#if data.activeCategory}
			<input type="hidden" name="category" value={data.activeCategory} />
		{/if}
		{#if data.activeTag}
			<input type="hidden" name="tag" value={data.activeTag} />
		{/if}
		<label class="sr-only" for="garden-search">Search entries</label>
		<input
			id="garden-search"
			type="search"
			name="q"
			class="cozy-input"
			placeholder="Search titles, excerpts, gear loadouts (SQLite FTS5)…"
			value={data.searchQuery}
		/>
		<button type="submit" class="cozy-btn cozy-btn--accent">Search</button>
		{#if data.searchQuery || data.activeCategory || data.activeTag}
			<a href="/" class="cozy-btn">Reset</a>
		{/if}
	</form>

	{#if data.taxonomy.categories.length > 0}
		<div class="filter-row" aria-label="Filter by category">
			<span class="filter-row__label">Categories</span>
			<div class="filter-row__pills">
				<a
					href={buildFilterHref({ category: null, cursor: null })}
					class="cozy-pill"
					class:is-active={data.activeCategory === null}
				>
					All
				</a>
				{#each data.taxonomy.categories as category (category.id)}
					<a
						href={buildFilterHref({
							category: data.activeCategory === category.slug ? null : category.slug,
							cursor: null
						})}
						class="cozy-pill"
						class:is-active={data.activeCategory === category.slug}
					>
						{category.name}
					</a>
				{/each}
			</div>
		</div>
	{/if}

	{#if data.taxonomy.tags.length > 0}
		<div class="filter-row" aria-label="Filter by tag">
			<span class="filter-row__label">Tags</span>
			<div class="filter-row__pills">
				{#each data.taxonomy.tags as tag (tag.id)}
					<a
						href={buildFilterHref({
							tag: data.activeTag === tag.slug ? null : tag.slug,
							cursor: null
						})}
						class="cozy-pill"
						class:is-active={data.activeTag === tag.slug}
					>
						#{tag.slug}
					</a>
				{/each}
			</div>
		</div>
	{/if}
</CozyCard>

{#if data.apiError}
	<CozyCard as="section" class="notice-card">
		<h2>Origin temporarily unavailable</h2>
		<p>{data.apiError}</p>
	</CozyCard>
{:else if data.posts.length === 0}
	<CozyCard as="section" class="notice-card">
		<h2>No published entries matched</h2>
		<p>
			{#if data.searchQuery}
				No entries matched <code>{data.searchQuery}</code>. Try another keyword or reset your
				filters.
			{:else}
				Publish your first entry in Django Admin to populate the timeline.
			{/if}
		</p>
	</CozyCard>
{:else}
	{#if data.searchQuery}
		<p class="search-summary">
			Showing {data.posts.length} BM25-ranked result{data.posts.length === 1 ? '' : 's'} for
			<strong>“{data.searchQuery}”</strong>.
		</p>
	{/if}

	<div class="timeline">
		{#each yearGroups as yearGroup (yearGroup.year)}
			<section class="timeline-year" aria-labelledby={`year-${yearGroup.year}`}>
				<h2 id={`year-${yearGroup.year}`} class="timeline-year__heading">{yearGroup.year}</h2>

				{#each yearGroup.months as monthGroup (monthGroup.key)}
					<div class="timeline-month">
						<h3 class="timeline-month__heading">{monthGroup.monthLabel}</h3>

						<div class="post-grid">
							{#each monthGroup.posts as post (post.id)}
								<CozyCard href={`/posts/${post.slug}`} class="post-card">
									{#if post.cover_image_url}
										<div class="post-card__media">
											<CozyImage
												src={post.cover_image_url}
												alt={post.title}
												width={1600}
												height={900}
												blurhash={post.cover_blurhash}
												sizes="(max-width: 768px) 100vw, 480px"
											/>
										</div>
									{/if}

									<div class="post-card__meta">
										<span class="post-card__category">{post.category.name}</span>
										<time datetime={post.published_local_date}>
											{formatLocalDate(post.published_local_date)}
										</time>
									</div>

									<h4 class="post-card__title">{post.title}</h4>
									<p class="post-card__excerpt">{post.excerpt}</p>

									{#if post.tags.length > 0}
										<div class="post-card__tags">
											{#each post.tags as tag (tag.id)}
												<span class="post-card__tag">#{tag.slug}</span>
											{/each}
										</div>
									{/if}
								</CozyCard>
							{/each}
						</div>
					</div>
				{/each}
			</section>
		{/each}
	</div>

	{#if data.hasMore && data.nextCursor}
		<div class="pagination">
			<a href={buildFilterHref({ cursor: data.nextCursor })} class="cozy-btn">
				Load older entries &rarr;
			</a>
		</div>
	{/if}
{/if}

<style>
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		padding: 0;
		margin: -1px;
		overflow: hidden;
		clip: rect(0, 0, 0, 0);
		white-space: nowrap;
		border: 0;
	}

	.hero {
		margin-bottom: 1.75rem;
	}

	.hero__kicker {
		margin: 0 0 0.4rem;
		font-family: var(--font-mono);
		font-size: 0.78rem;
		font-weight: 700;
		letter-spacing: 0.08em;
		color: var(--color-accent-secondary);
	}

	.hero__title {
		margin: 0 0 0.55rem;
		font-size: clamp(1.9rem, 3.8vw, 2.75rem);
	}

	.hero__subtitle {
		margin: 0;
		max-width: 60ch;
		color: var(--color-text-muted);
	}

	:global(.controls-card) {
		margin-bottom: 2rem;
	}

	.search-form {
		display: flex;
		flex-wrap: wrap;
		gap: 0.65rem;
		align-items: center;
	}

	.search-form :global(.cozy-input) {
		flex: 1 1 260px;
	}

	.filter-row {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.5rem 0.85rem;
		margin-top: 1rem;
		padding-top: 0.9rem;
		border-top: 1.5px dashed var(--color-border);
	}

	.filter-row__label {
		font-family: var(--font-mono);
		font-size: 0.74rem;
		font-weight: 700;
		text-transform: uppercase;
		letter-spacing: 0.06em;
		color: var(--color-text-muted);
	}

	.filter-row__pills {
		display: flex;
		flex-wrap: wrap;
		gap: 0.45rem;
	}

	.search-summary {
		margin: 0 0 1.25rem;
		font-family: var(--font-mono);
		font-size: 0.85rem;
		color: var(--color-text-muted);
	}

	.timeline {
		display: flex;
		flex-direction: column;
		gap: 2.5rem;
	}

	.timeline-year__heading {
		margin: 0 0 1.15rem;
		padding-bottom: 0.4rem;
		font-size: 1.85rem;
		border-bottom: var(--border-width) solid var(--color-border);
	}

	.timeline-month + .timeline-month {
		margin-top: 1.75rem;
	}

	.timeline-month__heading {
		margin: 0 0 0.9rem;
		font-family: var(--font-mono);
		font-size: 0.9rem;
		font-weight: 700;
		text-transform: uppercase;
		letter-spacing: 0.08em;
		color: var(--color-accent-secondary);
	}

	.post-grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
		gap: 1.25rem;
	}

	.post-card__media {
		margin-bottom: 0.95rem;
	}

	.post-card__meta {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem;
		margin-bottom: 0.45rem;
		font-family: var(--font-mono);
		font-size: 0.76rem;
		color: var(--color-text-muted);
	}

	.post-card__category {
		font-weight: 700;
		color: var(--color-accent);
	}

	.post-card__title {
		margin: 0 0 0.5rem;
		font-size: 1.25rem;
	}

	.post-card__excerpt {
		margin: 0;
		font-size: 0.94rem;
		color: var(--color-text-muted);
	}

	.post-card__tags {
		display: flex;
		flex-wrap: wrap;
		gap: 0.4rem;
		margin-top: 0.85rem;
	}

	.post-card__tag {
		font-family: var(--font-mono);
		font-size: 0.72rem;
		color: var(--color-text-muted);
	}

	.pagination {
		display: flex;
		justify-content: center;
		margin-top: 2.25rem;
	}

	:global(.notice-card h2) {
		margin-top: 0;
	}

	:global(.notice-card p) {
		margin-bottom: 0;
		color: var(--color-text-muted);
	}
</style>
