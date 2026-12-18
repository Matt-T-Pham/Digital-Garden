<script lang="ts">
	import type { PostSummary } from '#lib/api/client.ts';
	import CozyCard from '#lib/components/CozyCard.svelte';
	import CozyImage from '#lib/components/CozyImage.svelte';
	import { formatLocalDate, formatMonthDayLabel } from '#lib/timeline.ts';

	export interface OnThisDayViewData {
		monthDay: string;
		items: PostSummary[];
		errorMessage: string | null;
	}

	interface Props {
		data: OnThisDayViewData;
		onOpenPost?: (slug: string, title?: string) => void;
		onNavigateMonthDay?: (href: string) => void;
		onOpenTimeline?: () => void;
	}

	let { data, onOpenPost, onNavigateMonthDay, onOpenTimeline }: Props = $props();

	let monthDayInput = $state('');

	$effect(() => {
		monthDayInput = data.monthDay;
	});

	const humanDate = $derived(formatMonthDayLabel(data.monthDay));

	function isPlainClick(event: MouseEvent): boolean {
		return !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey && event.button === 0;
	}

	function handleSubmit(event: SubmitEvent) {
		if (!onNavigateMonthDay) return;
		event.preventDefault();
		const target = monthDayInput.trim();
		onNavigateMonthDay(target ? `/on-this-day?month_day=${encodeURIComponent(target)}` : '/on-this-day');
	}
</script>

<section class="otd-header">
	<div class="otd-header__top">
		<p class="otd-header__kicker">HISTORICAL DISCOVERY · INDEXED LOCAL MONTH-DAY</p>
		{#if onOpenTimeline}
			<a
				href="/"
				class="cozy-btn"
				onclick={(e) => {
					if (isPlainClick(e)) {
						e.preventDefault();
						onOpenTimeline();
					}
				}}
			>
				&larr; Field Logs
			</a>
		{/if}
	</div>
	<h1>On This Day: {humanDate}</h1>
	<p class="otd-header__subtitle">
		Entries logged on <code>{data.monthDay}</code> across previous years.
	</p>

	<form method="GET" action="/on-this-day" class="otd-picker" onsubmit={handleSubmit}>
		<label for="otd-month-day-input" class="otd-picker__label">Jump to MM-DD:</label>
		<input
			id="otd-month-day-input"
			name="month_day"
			type="text"
			pattern="^(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$"
			placeholder="02-29"
			bind:value={monthDayInput}
			class="cozy-input otd-picker__input"
			required
		/>
		<button type="submit" class="cozy-btn cozy-btn--accent">Explore</button>
		<a
			href="/on-this-day"
			class="cozy-btn"
			onclick={(e) => {
				if (onNavigateMonthDay && isPlainClick(e)) {
					e.preventDefault();
					onNavigateMonthDay('/on-this-day');
				}
			}}
		>
			Today
		</a>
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
			<CozyCard
				href={`/posts/${post.slug}`}
				class="otd-card"
				onclick={(e) => {
					if (onOpenPost && !e.metaKey && !e.ctrlKey && !e.altKey && e.button === 0) {
						e.preventDefault();
						onOpenPost(post.slug, post.title);
					}
				}}
			>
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
								sizes="(max-width: 768px) 100vw, 520px"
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
		margin-bottom: 1.65rem;
	}

	.otd-header__top {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem 0.75rem;
		margin-bottom: 0.45rem;
	}

	.otd-header__kicker {
		margin: 0;
		font-family: var(--font-mono);
		font-size: 0.74rem;
		font-weight: 700;
		letter-spacing: 0.08em;
		color: var(--color-accent-secondary);
	}

	.otd-header h1 {
		margin: 0 0 0.4rem;
		font-size: clamp(1.65rem, 3.2vw, 2.25rem);
	}

	.otd-header__subtitle {
		margin: 0 0 1rem;
		color: var(--color-text-muted);
	}

	.otd-picker {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.55rem;
	}

	.otd-picker__label {
		font-family: var(--font-mono);
		font-size: 0.8rem;
		font-weight: 600;
	}

	.otd-picker__input {
		width: 110px;
		font-family: var(--font-mono);
	}

	.otd-list {
		display: flex;
		flex-direction: column;
		gap: 1.15rem;
	}

	:global(.otd-card) {
		display: grid;
		grid-template-columns: auto 1fr;
		gap: 0.85rem 1.15rem;
		align-items: start;
	}

	.otd-card__year {
		padding: 0.28rem 0.6rem;
		font-family: var(--font-mono);
		font-size: 0.9rem;
		font-weight: 700;
		color: var(--color-surface);
		background-color: var(--color-accent);
		border: 2px solid var(--color-border);
		border-radius: var(--radius-sm);
	}

	.otd-card__meta {
		display: flex;
		gap: 0.75rem;
		margin-bottom: 0.3rem;
		font-family: var(--font-mono);
		font-size: 0.76rem;
		color: var(--color-text-muted);
	}

	.otd-card__category {
		font-weight: 700;
		color: var(--color-accent-secondary);
	}

	.otd-card__content h2 {
		margin: 0 0 0.35rem;
		font-size: 1.25rem;
	}

	.otd-card__content p {
		margin: 0;
		color: var(--color-text-muted);
	}

	.otd-card__image {
		margin-top: 0.8rem;
		max-width: 520px;
	}

	@media (max-width: 600px) {
		:global(.otd-card) {
			grid-template-columns: 1fr;
		}
	}
</style>
