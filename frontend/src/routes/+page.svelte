<script lang="ts">
	import { getOsShellContext } from '#lib/os/context.ts';
	import TimelineView from '#lib/views/TimelineView.svelte';
	import type { PageData } from './$types';

	let { data }: { data: PageData } = $props();

	const osShell = getOsShellContext();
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
	<link rel="canonical" href={data.canonicalUrl} />
	<link rel="alternate" type="application/rss+xml" title="Digital Garden RSS" href="/rss.xml" />
</svelte:head>

{#if !osShell?.isOsActive}
	<TimelineView {data} />
{/if}
