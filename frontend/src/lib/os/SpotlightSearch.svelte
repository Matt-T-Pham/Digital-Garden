<script lang="ts">
	import type { PostSummary, SearchResponse } from '#lib/api/client.ts';
	import { formatLocalDate } from '#lib/timeline.ts';

	interface Props {
		onOpenPost: (slug: string, title?: string) => void;
	}

	let { onOpenPost }: Props = $props();

	let query = $state('');
	let results = $state<PostSummary[]>([]);
	let loading = $state(false);
	let errorMessage = $state<string | null>(null);
	let hasSearched = $state(false);

	let debounceTimer: ReturnType<typeof setTimeout> | null = null;

	async function runSearch(term: string) {
		const trimmed = term.trim();
		if (!trimmed) {
			results = [];
			hasSearched = false;
			errorMessage = null;
			loading = false;
			return;
		}
		loading = true;
		errorMessage = null;
		try {
			const res = await fetch(`/api/search?q=${encodeURIComponent(trimmed)}&limit=15`, {
				headers: { Accept: 'application/json' }
			});
			if (!res.ok) {
				errorMessage = `Search returned HTTP ${res.status}.`;
				results = [];
			} else {
				const payload = (await res.json()) as SearchResponse;
				results = payload.items ?? [];
			}
			hasSearched = true;
		} catch {
			errorMessage = 'Unable to reach SQLite FTS5 search endpoint.';
			results = [];
		} finally {
			loading = false;
		}
	}

	function handleInput(value: string) {
		query = value;
		if (debounceTimer) clearTimeout(debounceTimer);
		debounceTimer = setTimeout(() => {
			void runSearch(value);
		}, 180);
	}

	function handleSubmit(event: SubmitEvent) {
		event.preventDefault();
		if (debounceTimer) clearTimeout(debounceTimer);
		void runSearch(query);
	}
</script>

<div class="spotlight">
	<form class="spotlight__form" onsubmit={handleSubmit} role="search">
		<label class="sr-only" for="spotlight-input">Search Digital Garden</label>
		<input
			id="spotlight-input"
			type="search"
			class="cozy-input"
			placeholder="Search SQLite FTS5 (e.g. kelp, car-camping-rav4, sqlite, kimura)…"
			value={query}
			oninput={(e) => handleInput((e.currentTarget as HTMLInputElement).value)}
			autocomplete="off"
		/>
		<button type="submit" class="cozy-btn cozy-btn--accent">Find</button>
	</form>

	{#if loading}
		<p class="spotlight__status">Querying Post_Search FTS5 index…</p>
	{:else if errorMessage}
		<p class="spotlight__status">{errorMessage}</p>
	{:else if hasSearched && results.length === 0}
		<p class="spotlight__status">No published entries matched “{query.trim()}”.</p>
	{:else if results.length > 0}
		<ul class="spotlight__results">
			{#each results as post (post.id)}
				<li>
					<a
						href={`/posts/${post.slug}`}
						class="spotlight__item"
						onclick={(e) => {
							if (!e.metaKey && !e.ctrlKey && !e.altKey && e.button === 0) {
								e.preventDefault();
								onOpenPost(post.slug, post.title);
							}
						}}
					>
						<div class="spotlight__item-top">
							<strong>{post.title}</strong>
							<span>{post.category.name} · {formatLocalDate(post.published_local_date)}</span>
						</div>
						<p>{post.excerpt}</p>
					</a>
				</li>
			{/each}
		</ul>
	{:else}
		<p class="spotlight__status">
			Type a keyword to search titles, excerpts, and Markdown bodies via Porter-stemmed SQLite
			FTS5. Selecting a result loads it directly into the main window.
		</p>
	{/if}
</div>

<style>
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0, 0, 0, 0);
		white-space: nowrap;
	}

	.spotlight__form {
		display: flex;
		gap: 0.55rem;
		margin-bottom: 1rem;
	}

	.spotlight__status {
		margin: 0.5rem 0;
		font-family: var(--font-mono);
		font-size: 0.82rem;
		color: var(--color-text-muted);
	}

	.spotlight__results {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 0.65rem;
	}

	.spotlight__item {
		display: block;
		padding: 0.75rem 0.9rem;
		text-decoration: none;
		color: var(--color-text);
		background-color: var(--color-surface);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: 10px;
		box-shadow: 3px 3px 0 0 var(--color-shadow);
		transition:
			transform 100ms ease,
			box-shadow 100ms ease;
	}

	.spotlight__item:hover {
		color: var(--color-text);
		transform: translate(1px, 1px);
		box-shadow: 2px 2px 0 0 var(--color-shadow);
	}

	.spotlight__item-top {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		gap: 0.4rem;
		margin-bottom: 0.3rem;
	}

	.spotlight__item-top span {
		font-family: var(--font-mono);
		font-size: 0.74rem;
		color: var(--color-accent);
	}

	.spotlight__item p {
		margin: 0;
		font-size: 0.86rem;
		color: var(--color-text-muted);
	}
</style>
