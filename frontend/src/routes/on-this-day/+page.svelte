<script lang="ts">
	import { getOsShellContext } from '#lib/os/context.ts';
	import { formatMonthDayLabel } from '#lib/timeline.ts';
	import OnThisDayView from '#lib/views/OnThisDayView.svelte';
	import type { PageData } from './$types';

	let { data }: { data: PageData } = $props();

	const osShell = getOsShellContext();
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
	<meta
		property="og:description"
		content={`Historical field logs and engineering notes published on ${humanDate} across the years.`}
	/>
	<meta property="og:url" content={data.canonicalUrl} />
	<link rel="canonical" href={data.canonicalUrl} />
</svelte:head>

{#if !osShell?.isOsActive}
	<OnThisDayView {data} />
{/if}
