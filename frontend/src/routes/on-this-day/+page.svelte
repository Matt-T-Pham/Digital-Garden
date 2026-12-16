<script lang="ts">
	import CozyCard from '#lib/components/CozyCard.svelte';
	import CozyImage from '#lib/components/CozyImage.svelte';
	import { formatLocalDate, formatMonthDayLabel } from '#lib/timeline.ts';
	import type { PageData } from './$types';

	let { data }: { data: PageData } = $props();

	const humanDate = $derived(formatMonthDayLabel(data.monthDay));
</script>

<svelte:head>
	<title>On This Day ({humanDate}) — Digital Garden</title>
	<meta
		name="description"
		content={`Historical field logs and engineering notes published on ${humanDate} across the years.`}
	/>
	<meta property="og:type" content="website" />
	<meta property="og:title" content={`On This Day (${humanDate}) — Digital Garden`} />
	<meta property="og:url" content={data.canonicalUrl} />
</svelte:head>

<section class="otd-header">
	<p class="otd-header__kicker">HISTORICAL DISCOVERY · INDEXED LOCAL MONTH-DAY</p>
	<h1>On This Day: {humanDate}</h1>
	<p class="otd-header__subtitle">
		Entries logged on <code>{data.monthDay}</code> across previous years.
	</p>

	<form method="GET" action="/on-this-day" class="otd-picker">
		<label for="month-day-input" class="otd-picker__label">Jump to MM-DD:</label>
		<input
			id="month-day-input"
			name="month_day"
			type="text"
			pattern="^(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$"
			placeholder="02-29"
			value={data.monthDay}
			class="cozy-input otd-picker__input"
			required
		/>
		<button type="submit" class="cozy-btn cozy-btn--accent">Explore</button>
		<a href="/on-this-day" class="cozy-btn">Today</a>
	</form>
</section>

{#if data.errorMessage}
	<CozyCard as="section">
		<h2>Invalid date or origin error</h2>
		<p>{data.errorMessage}</p>
	</CozyCard>
{:else if data.items.length === 0}
	<CozyCard as="section">
		<h2>Quiet calendar day</h2>
		<p>No published entries were recorded on {humanDate} yet.</p>
	</CozyCard>
{:else}
	<div class="otd-list">
		{#each data.items as post (post.id)}
			<CozyCard href={`/posts/${post.slug}`} class="otd-card">
				<div class="otd-card__year">{post.published_local_date.slice(0, 4)}</div>
				<div class="otd-card__content">
					<div class="otd-card__meta">
						<span class="otd-card__category">{post.category.name}</span>
						<time datetime={post.published_local_date}>
							{formatLocalDate(post.published_local_date)}
						</time>
					</div>
					<h2>{post.title}</h2>
					<p>{post.excerpt}</p>
					{#if post.cover_image_url}
						<div class="otd-card__image">
							<CozyImage
								src={post.cover_image_url}
								alt={post.title}
								width={1600}
								height={900}
								blurhash={post.cover_blurhash}
								sizes="(max-width: 768px) 100vw, 600px"
							/>
						</div>
					{/if}
				</div>
			</CozyCard>
		{/each}
	</div>
{/if}

<style>
	.otd-header {
		margin-bottom: 2rem;
	}

	.otd-header__kicker {
		margin: 0 0 0.4rem;
		font-family: var(--font-mono);
		font-size: 0.78rem;
		font-weight: 700;
		letter-spacing: 0.08em;
		color: var(--color-accent-secondary);
	}

	.otd-header h1 {
		margin: 0 0 0.45rem;
		font-size: clamp(1.85rem, 3.6vw, 2.55rem);
	}

	.otd-header__subtitle {
		margin: 0 0 1.25rem;
		color: var(--color-text-muted);
	}

	.otd-picker {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.65rem;
	}

	.otd-picker__label {
		font-family: var(--font-mono);
		font-size: 0.82rem;
		font-weight: 600;
	}

	.otd-picker__input {
		width: 115px;
		font-family: var(--font-mono);
	}

	.otd-list {
		display: flex;
		flex-direction: column;
		gap: 1.25rem;
	}

	:global(.otd-card) {
		display: grid;
		grid-template-columns: auto 1fr;
		gap: 0.85rem 1.25rem;
		align-items: start;
	}

	.otd-card__year {
		padding: 0.3rem 0.65rem;
		font-family: var(--font-mono);
		font-size: 0.95rem;
		font-weight: 700;
		color: var(--color-surface);
		background-color: var(--color-accent);
		border: 2px solid var(--color-border);
		border-radius: var(--radius-sm);
	}

	.otd-card__meta {
		display: flex;
		gap: 0.75rem;
		margin-bottom: 0.35rem;
		font-family: var(--font-mono);
		font-size: 0.78rem;
		color: var(--color-text-muted);
	}

	.otd-card__category {
		font-weight: 700;
		color: var(--color-accent-secondary);
	}

	.otd-card__content h2 {
		margin: 0 0 0.4rem;
		font-size: 1.35rem;
	}

	.otd-card__content p {
		margin: 0;
		color: var(--color-text-muted);
	}

	.otd-card__image {
		margin-top: 0.9rem;
		max-width: 560px;
	}

	@media (max-width: 600px) {
		:global(.otd-card) {
			grid-template-columns: 1fr;
		}
	}
</style>
