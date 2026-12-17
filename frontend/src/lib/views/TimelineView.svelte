<script lang="ts">
	import type { PostSummary, Taxonomy } from '#lib/api/client.ts';
	import CozyCard from '#lib/components/CozyCard.svelte';
	import CozyImage from '#lib/components/CozyImage.svelte';
	import { formatLocalDate, groupPostsByYearMonth } from '#lib/timeline.ts';

	export interface TimelineViewData {
		taxonomy: Taxonomy;
		posts: PostSummary[];
		nextCursor: string | null;
		hasMore: boolean;
		activeCategory: string | null;
		activeTag: string | null;
		searchQuery: string;
		apiError: string | null;
	}

	interface Props {
		data: TimelineViewData;
		inWindow?: boolean;
		onOpenPost?: (slug: string, title?: string, newWindow?: boolean) => void;
		onNavigateFilter?: (href: string) => void;
		onOpenOnThisDay?: () => void;
	}

	let {
		data,
		inWindow = false,
		onOpenPost,
		onNavigateFilter,
		onOpenOnThisDay
	}: Props = $props();

	let searchDraft = $state('');

	$effect(() => {
		searchDraft = data.searchQuery;
	});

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

	function isPlainClick(event: MouseEvent): boolean {
		return !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey && event.button === 0;
	}

	function handleFilterClick(event: MouseEvent, href: string) {
		if (onNavigateFilter && isPlainClick(event)) {
			event.preventDefault();
			onNavigateFilter(href);
		}
	}

	function handleSearchSubmit(event: SubmitEvent) {
		if (!onNavigateFilter) {
			return;
		}
		event.preventDefault();
		onNavigateFilter(buildFilterHref({ q: searchDraft.trim() || null, cursor: null }));
	}
</script>

<div class={['explorer', inWindow && 'explorer--window']}>
	<aside class="explorer__sidebar" aria-label="Archive folders and tags">
		<div class="explorer__section">
			<span class="explorer__section-label">DIRECTORIES</span>
			<ul class="explorer__nav-list">
				<li>
					<a
						href={buildFilterHref({ category: null, cursor: null })}
						class={['explorer__nav-item', data.activeCategory === null && 'is-active']}
						onclick={(e) => handleFilterClick(e, buildFilterHref({ category: null, cursor: null }))}
					>
						<span>All Field Logs</span>
					</a>
				</li>
				{#each data.taxonomy.categories as category (category.id)}
					{@const href = buildFilterHref({
						category: data.activeCategory === category.slug ? null : category.slug,
						cursor: null
					})}
					<li>
						<a
							{href}
							class={['explorer__nav-item', data.activeCategory === category.slug && 'is-active']}
							onclick={(e) => handleFilterClick(e, href)}
						>
							<span>{category.name}/</span>
						</a>
					</li>
				{/each}
			</ul>
		</div>

		{#if data.taxonomy.tags.length > 0}
			<div class="explorer__section">
				<span class="explorer__section-label">TAGS</span>
				<div class="explorer__tag-cloud">
					{#each data.taxonomy.tags as tag (tag.id)}
						{@const href = buildFilterHref({
							tag: data.activeTag === tag.slug ? null : tag.slug,
							cursor: null
						})}
						<a
							{href}
							class="cozy-pill explorer__tag-pill"
							class:is-active={data.activeTag === tag.slug}
							onclick={(e) => handleFilterClick(e, href)}
						>
							#{tag.slug}
						</a>
					{/each}
				</div>
			</div>
		{/if}

		<div class="explorer__section explorer__section--meta">
			<span class="explorer__section-label">UTILITIES</span>
			<ul class="explorer__nav-list">
				<li>
					<a
						href="/on-this-day"
						class="explorer__nav-item"
						onclick={(e) => {
							if (onOpenOnThisDay && isPlainClick(e)) {
								e.preventDefault();
								onOpenOnThisDay();
							}
						}}
					>
						<span>On This Day</span>
					</a>
				</li>
				<li>
					<a href="/rss.xml" class="explorer__nav-item">
						<span>RSS 2.0 Feed</span>
					</a>
				</li>
			</ul>
		</div>
	</aside>

	<div class="explorer__main">
		<header class="explorer__hero">
			<p class="explorer__kicker">PROOF OF WORK · CHRONOLOGICAL ARCHIVE</p>
			<h1 class="explorer__title">Field logs, systems notes &amp; physical pursuits.</h1>
			<p class="explorer__subtitle">
				Manually curated entries stored in SQLite, rendered at the Cloudflare edge with zero layout
				shift.
			</p>
		</header>

		<form
			method="GET"
			action="/"
			class="explorer__search"
			role="search"
			onsubmit={handleSearchSubmit}
		>
			{#if data.activeCategory}
				<input type="hidden" name="category" value={data.activeCategory} />
			{/if}
			{#if data.activeTag}
				<input type="hidden" name="tag" value={data.activeTag} />
			{/if}
			<label class="sr-only" for="explorer-search-input">Search entries</label>
			<input
				id="explorer-search-input"
				type="search"
				name="q"
				class="cozy-input"
				placeholder="Filter via SQLite FTS5 (titles, excerpts, gear loadouts)…"
				bind:value={searchDraft}
			/>
			<button type="submit" class="cozy-btn cozy-btn--accent">Search</button>
			{#if data.searchQuery || data.activeCategory || data.activeTag}
				<a
					href="/"
					class="cozy-btn"
					onclick={(e) => handleFilterClick(e, '/')}
				>
					Reset
				</a>
			{/if}
		</form>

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
						Publish your first entry in Django Admin (or run <code>manage.py seed_demo_data</code>)
						to populate the garden.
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
										<CozyCard
											href={`/posts/${post.slug}`}
											class="post-card"
											onclick={(e) => {
												if (
													onOpenPost &&
													!e.metaKey &&
													!e.ctrlKey &&
													!e.altKey &&
													e.button === 0
												) {
													e.preventDefault();
													onOpenPost(post.slug, post.title, e.shiftKey);
												}
											}}
										>
											{#if post.cover_image_url}
												<div class="post-card__media">
													<CozyImage
														src={post.cover_image_url}
														alt={post.title}
														width={1600}
														height={900}
														blurhash={post.cover_blurhash}
														sizes="(max-width: 768px) 100vw, 420px"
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
				{@const nextHref = buildFilterHref({ cursor: data.nextCursor })}
				<div class="pagination">
					<a
						href={nextHref}
						class="cozy-btn"
						onclick={(e) => handleFilterClick(e, nextHref)}
					>
						Load older entries &rarr;
					</a>
				</div>
			{/if}
		{/if}
	</div>
</div>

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

	.explorer {
		display: grid;
		grid-template-columns: 205px minmax(0, 1fr);
		gap: 1.5rem;
		align-items: start;
	}

	.explorer__sidebar {
		position: sticky;
		top: 0;
		display: flex;
		flex-direction: column;
		gap: 1.15rem;
		padding: 0.95rem;
		background-color: var(--color-surface);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: var(--radius-card, 12px);
		box-shadow: 3px 3px 0 0 var(--color-shadow);
	}

	.explorer__section-label {
		display: block;
		margin-bottom: 0.45rem;
		font-family: var(--font-mono);
		font-size: 0.68rem;
		font-weight: 700;
		letter-spacing: 0.08em;
		color: var(--color-text-muted);
	}

	.explorer__nav-list {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 0.25rem;
	}

	.explorer__nav-item {
		display: block;
		padding: 0.34rem 0.55rem;
		font-family: var(--font-mono);
		font-size: 0.78rem;
		font-weight: 600;
		text-decoration: none;
		color: var(--color-text);
		border: 1.5px solid transparent;
		border-radius: 7px;
	}

	.explorer__nav-item:hover {
		color: var(--color-text);
		background-color: var(--color-surface-elevated);
		border-color: var(--color-border);
	}

	.explorer__nav-item.is-active {
		color: var(--color-surface);
		background-color: var(--color-accent);
		border-color: var(--color-border);
	}

	.explorer__tag-cloud {
		display: flex;
		flex-wrap: wrap;
		gap: 0.35rem;
	}

	.explorer__tag-pill {
		font-size: 0.7rem;
		padding: 0.14rem 0.48rem;
	}

	.explorer__hero {
		margin-bottom: 1.15rem;
	}

	.explorer__kicker {
		margin: 0 0 0.3rem;
		font-family: var(--font-mono);
		font-size: 0.74rem;
		font-weight: 700;
		letter-spacing: 0.08em;
		color: var(--color-accent-secondary);
	}

	.explorer__title {
		margin: 0 0 0.4rem;
		font-size: clamp(1.5rem, 2.8vw, 2.2rem);
	}

	.explorer__subtitle {
		margin: 0;
		font-size: 0.94rem;
		color: var(--color-text-muted);
	}

	.explorer__search {
		display: flex;
		flex-wrap: wrap;
		gap: 0.55rem;
		align-items: center;
		margin-bottom: 1.45rem;
	}

	.explorer__search :global(.cozy-input) {
		flex: 1 1 220px;
	}

	.search-summary {
		margin: 0 0 1rem;
		font-family: var(--font-mono);
		font-size: 0.82rem;
		color: var(--color-text-muted);
	}

	.timeline {
		display: flex;
		flex-direction: column;
		gap: 2rem;
	}

	.timeline-year__heading {
		margin: 0 0 0.95rem;
		padding-bottom: 0.35rem;
		font-size: 1.55rem;
		border-bottom: var(--border-width, 2px) solid var(--color-border);
	}

	.timeline-month + .timeline-month {
		margin-top: 1.45rem;
	}

	.timeline-month__heading {
		margin: 0 0 0.75rem;
		font-family: var(--font-mono);
		font-size: 0.84rem;
		font-weight: 700;
		text-transform: uppercase;
		letter-spacing: 0.08em;
		color: var(--color-accent-secondary);
	}

	.post-grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
		gap: 1.05rem;
	}

	.post-card__media {
		margin-bottom: 0.8rem;
	}

	.post-card__meta {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem;
		margin-bottom: 0.4rem;
		font-family: var(--font-mono);
		font-size: 0.72rem;
		color: var(--color-text-muted);
	}

	.post-card__category {
		font-weight: 700;
		color: var(--color-accent);
	}

	.post-card__title {
		margin: 0 0 0.4rem;
		font-size: 1.12rem;
	}

	.post-card__excerpt {
		margin: 0;
		font-size: 0.88rem;
		color: var(--color-text-muted);
	}

	.post-card__tags {
		display: flex;
		flex-wrap: wrap;
		gap: 0.35rem;
		margin-top: 0.75rem;
	}

	.post-card__tag {
		font-family: var(--font-mono);
		font-size: 0.7rem;
		color: var(--color-text-muted);
	}

	.pagination {
		display: flex;
		justify-content: center;
		margin-top: 1.75rem;
	}

	:global(.notice-card h2) {
		margin-top: 0;
	}

	:global(.notice-card p) {
		margin-bottom: 0;
		color: var(--color-text-muted);
	}

	@media (max-width: 780px) {
		.explorer {
			grid-template-columns: 1fr;
		}

		.explorer__sidebar {
			position: static;
		}
	}
</style>
