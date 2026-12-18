<script lang="ts">
	import CozyCard from '#lib/components/CozyCard.svelte';
</script>

<div class="about-doc prose">
	<h2>README.md — Digital Garden</h2>
	<p>
		A single-tenant, read-heavy personal portfolio and digital garden built for long-term proof of
		work: engineering architecture notes, cold-water scuba dives, Jiu-Jitsu training logs, and
		field photography.
	</p>

	<CozyCard as="section" class="about-card">
		<h3>Workspace Controls</h3>
		<ul>
			<li><strong>Click any post card or category folder</strong> to update the permanent main window in-place—no cascading windows cluttering the desk.</li>
			<li><strong>Drag the title bar</strong> to reposition the window; double-click to maximize, or use <code>◧</code> / <code>▣</code> / <code>◨</code> to snap left, center (keeping side icons clickable), or right.</li>
			<li><strong>Press <code>⌘K</code> / <code>Ctrl+K</code></strong> to open SQLite FTS5 Spotlight search and jump straight to any entry.</li>
			<li><strong>Toggle Reader Mode</strong> anytime from the top menu bar for a linear single-column reading view (automatic on mobile).</li>
		</ul>
	</CozyCard>

	<h3>Architecture Under the Hood</h3>
	<ul>
		<li><strong>Backend:</strong> Django + Django Ninja (OpenAPI 3.1) with SQLite WAL, FTS5 Porter search, Litestream continuous R2 replication, and Cloudflare Access Zero Trust.</li>
		<li><strong>Frontend:</strong> SvelteKit 3 on Cloudflare Workers with <code>s-maxage</code> stale-while-revalidate caching, runtime <code>unified</code> Markdown AST + <code>:::gear-loadout</code> directives, and Zero-CLS BlurHash imagery.</li>
	</ul>
</div>

<style>
	.about-doc h2 {
		margin-top: 0;
	}

	:global(.about-card) {
		margin: 1.25rem 0;
	}

	:global(.about-card h3) {
		margin-top: 0;
	}
</style>
