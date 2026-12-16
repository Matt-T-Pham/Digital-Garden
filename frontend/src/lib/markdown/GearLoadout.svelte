<script lang="ts">
	import {
		formatWeight,
		type GearLoadoutData,
		type WeightUnitSystem
	} from './parser.ts';

	interface Props {
		loadout: GearLoadoutData;
		initialUnits?: WeightUnitSystem;
	}

	let { loadout, initialUnits = 'metric' }: Props = $props();

	let unitSystem = $state<WeightUnitSystem>('metric');
	let selectedCategory = $state<string | null>(null);
	let excludedItemIds = $state<Record<string, boolean>>({});

	$effect(() => {
		unitSystem = initialUnits;
	});

	const availableCategories = $derived.by(() => {
		const seen = new Set<string>();
		for (const item of loadout.items) {
			if (item.categoryBadge) {
				seen.add(item.categoryBadge);
			}
		}
		return Array.from(seen).sort((a, b) => a.localeCompare(b));
	});

	const visibleItems = $derived(
		selectedCategory === null
			? loadout.items
			: loadout.items.filter((item) => item.categoryBadge === selectedCategory)
	);

	const activeWeightGrams = $derived(
		loadout.items.reduce((sum, item) => {
			if (excludedItemIds[item.id]) {
				return sum;
			}
			return sum + (item.weightGrams ?? 0);
		}, 0)
	);

	const activeCount = $derived(
		loadout.items.filter((item) => !excludedItemIds[item.id]).length
	);

	const hasAnyWeights = $derived(loadout.items.some((item) => item.weightGrams !== null));

	function toggleItem(itemId: string) {
		excludedItemIds = {
			...excludedItemIds,
			[itemId]: !excludedItemIds[itemId]
		};
	}

	function toggleUnits() {
		unitSystem = unitSystem === 'metric' ? 'imperial' : 'metric';
	}
</script>

<section class="gear-card" aria-labelledby={`gear-heading-${loadout.id}`}>
	<header class="gear-card__header">
		<div class="gear-card__title-group">
			<div class="gear-card__eyebrow">
				<span class="gear-card__kicker">GEAR LOADOUT</span>
				{#if loadout.category}
					<span class="gear-card__category-pill">{loadout.category}</span>
				{/if}
			</div>
			<h3 id={`gear-heading-${loadout.id}`} class="gear-card__title">{loadout.title}</h3>
		</div>

		<div class="gear-card__summary">
			<span class="gear-card__count">{activeCount}/{loadout.items.length} packed</span>
			{#if hasAnyWeights}
				<button
					type="button"
					class="gear-card__unit-toggle"
					onclick={toggleUnits}
					aria-label="Toggle weight units between metric and imperial"
				>
					<span class="gear-card__total-weight">{formatWeight(activeWeightGrams, unitSystem)}</span>
					<span class="gear-card__unit-hint">{unitSystem === 'metric' ? 'kg/g' : 'lb/oz'}</span>
				</button>
			{/if}
		</div>
	</header>

	{#if loadout.notes.length > 0}
		<div class="gear-card__notes">
			{#each loadout.notes as note, idx (idx)}
				<p>{note}</p>
			{/each}
		</div>
	{/if}

	{#if availableCategories.length > 1}
		<div class="gear-card__filters" role="group" aria-label="Filter gear by category">
			<button
				type="button"
				class="gear-card__chip"
				class:is-active={selectedCategory === null}
				aria-pressed={selectedCategory === null}
				onclick={() => (selectedCategory = null)}
			>
				All
			</button>
			{#each availableCategories as category (category)}
				<button
					type="button"
					class="gear-card__chip"
					class:is-active={selectedCategory === category}
					aria-pressed={selectedCategory === category}
					onclick={() =>
						(selectedCategory = selectedCategory === category ? null : category)}
				>
					{category}
				</button>
			{/each}
		</div>
	{/if}

	{#if visibleItems.length > 0}
		<ul class="gear-card__list">
			{#each visibleItems as item (item.id)}
				{@const isExcluded = Boolean(excludedItemIds[item.id])}
				<li class="gear-card__item" class:is-excluded={isExcluded}>
					<label class="gear-card__item-label">
						<input
							type="checkbox"
							class="gear-card__checkbox"
							checked={!isExcluded}
							onchange={() => toggleItem(item.id)}
						/>
						<span class="gear-card__item-copy">
							<strong class="gear-card__item-name">{item.name}</strong>
							{#if item.detail}
								<span class="gear-card__item-detail">{item.detail}</span>
							{/if}
						</span>
					</label>

					<div class="gear-card__item-meta">
						{#if item.categoryBadge}
							<span class="gear-card__badge">{item.categoryBadge}</span>
						{/if}
						{#if item.weightGrams !== null}
							<span class="gear-card__weight">
								{formatWeight(item.weightGrams, unitSystem)}
							</span>
						{/if}
					</div>
				</li>
			{/each}
		</ul>
	{:else}
		<p class="gear-card__empty">No gear items listed in this loadout.</p>
	{/if}
</section>

<style>
	.gear-card {
		--_surface: var(--color-surface, #f7f3ea);
		--_surface-alt: var(--color-surface-elevated, #efe8da);
		--_border: var(--color-border, #2b2926);
		--_text: var(--color-text, #23201d);
		--_text-muted: var(--color-text-muted, #5c564e);
		--_accent: var(--color-accent, #b55d3c);
		--_sage: var(--color-accent-secondary, #5a725c);
		--_shadow: var(--color-shadow, #2b2926);
		--_font-mono: var(--font-mono, 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace);

		margin: 1.75rem 0;
		padding: 1.25rem;
		background: var(--_surface);
		color: var(--_text);
		border: 2px solid var(--_border);
		border-radius: 12px;
		box-shadow: 4px 4px 0 0 var(--_shadow);
		transition:
			transform 140ms ease,
			box-shadow 140ms ease;
	}

	.gear-card__header {
		display: flex;
		flex-wrap: wrap;
		align-items: flex-start;
		justify-content: space-between;
		gap: 0.75rem 1rem;
		padding-bottom: 0.9rem;
		border-bottom: 2px solid var(--_border);
	}

	.gear-card__eyebrow {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		margin-bottom: 0.35rem;
	}

	.gear-card__kicker {
		font-family: var(--_font-mono);
		font-size: 0.72rem;
		font-weight: 700;
		letter-spacing: 0.08em;
		color: var(--_text-muted);
	}

	.gear-card__category-pill {
		display: inline-block;
		padding: 0.12rem 0.55rem;
		font-family: var(--_font-mono);
		font-size: 0.72rem;
		font-weight: 600;
		color: var(--_surface);
		background: var(--_sage);
		border: 1.5px solid var(--_border);
		border-radius: 999px;
	}

	.gear-card__title {
		margin: 0;
		font-size: 1.15rem;
		line-height: 1.3;
	}

	.gear-card__summary {
		display: flex;
		align-items: center;
		gap: 0.65rem;
	}

	.gear-card__count {
		font-family: var(--_font-mono);
		font-size: 0.8rem;
		color: var(--_text-muted);
	}

	.gear-card__unit-toggle {
		display: inline-flex;
		align-items: center;
		gap: 0.45rem;
		padding: 0.35rem 0.7rem;
		font-family: var(--_font-mono);
		font-size: 0.85rem;
		font-weight: 700;
		color: var(--_text);
		background: var(--_surface-alt);
		border: 2px solid var(--_border);
		border-radius: 8px;
		box-shadow: 2px 2px 0 0 var(--_shadow);
		cursor: pointer;
		transition:
			transform 100ms ease,
			box-shadow 100ms ease;
	}

	.gear-card__unit-toggle:hover {
		transform: translate(1px, 1px);
		box-shadow: 1px 1px 0 0 var(--_shadow);
	}

	.gear-card__unit-toggle:active {
		transform: translate(2px, 2px);
		box-shadow: 0 0 0 0 var(--_shadow);
	}

	.gear-card__unit-hint {
		font-size: 0.7rem;
		font-weight: 500;
		color: var(--_accent);
	}

	.gear-card__notes {
		margin: 0.75rem 0 0;
		font-size: 0.92rem;
		color: var(--_text-muted);
	}

	.gear-card__notes p {
		margin: 0.25rem 0;
	}

	.gear-card__filters {
		display: flex;
		flex-wrap: wrap;
		gap: 0.45rem;
		margin-top: 0.85rem;
	}

	.gear-card__chip {
		padding: 0.2rem 0.6rem;
		font-family: var(--_font-mono);
		font-size: 0.75rem;
		color: var(--_text);
		background: transparent;
		border: 1.5px solid var(--_border);
		border-radius: 999px;
		cursor: pointer;
	}

	.gear-card__chip.is-active {
		color: var(--_surface);
		background: var(--_accent);
	}

	.gear-card__list {
		list-style: none;
		margin: 0.9rem 0 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 0.5rem;
	}

	.gear-card__item {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem 1rem;
		padding: 0.55rem 0.75rem;
		background: var(--_surface-alt);
		border: 1.5px solid var(--_border);
		border-radius: 8px;
		transition: opacity 120ms ease;
	}

	.gear-card__item.is-excluded {
		opacity: 0.5;
	}

	.gear-card__item.is-excluded .gear-card__item-name {
		text-decoration: line-through;
	}

	.gear-card__item-label {
		display: flex;
		align-items: baseline;
		gap: 0.6rem;
		cursor: pointer;
	}

	.gear-card__checkbox {
		accent-color: var(--_accent);
		cursor: pointer;
	}

	.gear-card__item-copy {
		display: inline-flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: 0.4rem;
	}

	.gear-card__item-name {
		font-weight: 600;
	}

	.gear-card__item-detail {
		font-size: 0.9rem;
		color: var(--_text-muted);
	}

	.gear-card__item-meta {
		display: inline-flex;
		align-items: center;
		gap: 0.5rem;
	}

	.gear-card__badge {
		padding: 0.1rem 0.45rem;
		font-family: var(--_font-mono);
		font-size: 0.72rem;
		border: 1.5px solid var(--_border);
		border-radius: 6px;
		background: var(--_surface);
	}

	.gear-card__weight {
		font-family: var(--_font-mono);
		font-size: 0.82rem;
		font-weight: 600;
		white-space: nowrap;
	}

	.gear-card__empty {
		margin: 0.85rem 0 0;
		font-size: 0.9rem;
		color: var(--_text-muted);
	}
</style>
