<script lang="ts">
	import { getOsShellContext } from '#lib/os/context.ts';
	import PostDetailView from '#lib/views/PostDetailView.svelte';
	import type { PageData } from './$types';

	let { data }: { data: PageData } = $props();

	const osShell = getOsShellContext();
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

{#if !osShell?.isOsActive}
	<PostDetailView {data} />
{/if}
