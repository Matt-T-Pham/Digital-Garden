<script lang="ts">
	import { onMount } from 'svelte';
	import type {
		Category,
		PostMedia,
		StudioPost,
		StudioPostSummary,
		Tag
	} from '#lib/api/client.ts';
	import CozyCard from '#lib/components/CozyCard.svelte';
	import CozyImage from '#lib/components/CozyImage.svelte';
	import GearLoadout from '#lib/markdown/GearLoadout.svelte';
	import { parseMarkdownDocument, type MarkdownBlock } from '#lib/markdown/parser.ts';
	import { uploadScrubbedImageToStudio } from '#lib/studio/exifUpload.ts';
	import {
		GEAR_LOADOUT_TEMPLATE,
		PROJECT_LOG_TEMPLATE,
		STUDIO_ICON_OPTIONS,
		TRAVEL_LOG_TEMPLATE,
		getLocalIsoDate,
		insertSnippetAtCursor
	} from '#lib/studio/templates.ts';
	import { formatLocalDate } from '#lib/timeline.ts';
	import type { PageData } from './$types';

	let { data }: { data: PageData } = $props();

	type StatusFilter = 'all' | 'published' | 'draft' | 'scheduled';
	type EditorViewMode = 'write' | 'split' | 'preview';

	let theme = $state<'light' | 'dark'>('light');
	let posts = $state<StudioPostSummary[]>([]);
	let categories = $state<Category[]>([]);
	let tags = $state<Tag[]>([]);
	let statusFilter = $state<StatusFilter>('all');
	let viewMode = $state<EditorViewMode>('split');
	let sidebarOpen = $state(false);

	// Active editor fields
	let activePostId = $state<number | null>(null);
	let title = $state('');
	let slug = $state('');
	let categoryId = $state<number | null>(null);
	let selectedTagIds = $state<number[]>([]);
	let contentMarkdown = $state('');
	let excerpt = $state('');
	let coverImageUrl = $state('');
	let coverBlurhash = $state('');
	let isDraft = $state(true);
	let publishedLocalDate = $state(getLocalIsoDate());
	let uploadedMedia = $state<PostMedia[]>([]);

	// Inline quick-create taxonomy state
	let showCategoryForm = $state(false);
	let newCategoryName = $state('');
	let newCategoryIcon = $state('tent');
	let showTagForm = $state(false);
	let newTagName = $state('');

	// Async UI feedback
	let loadingPost = $state(false);
	let saving = $state(false);
	let uploading = $state(false);
	let confirmDelete = $state(false);
	let notice = $state<{ kind: 'ok' | 'error'; text: string; liveSlug?: string } | null>(null);

	// Live preview blocks (same unified + GearLoadout pipeline as public posts)
	let previewBlocks = $state<MarkdownBlock[]>([]);
	let editorEl = $state<HTMLTextAreaElement | null>(null);
	let fileInputEl = $state<HTMLInputElement | null>(null);

	let initializedFromData = false;
	$effect(() => {
		if (!initializedFromData) {
			posts = [...data.posts];
			categories = [...data.taxonomy.categories];
			tags = [...data.taxonomy.tags];
			if (categoryId === null && data.taxonomy.categories.length > 0) {
				categoryId = data.taxonomy.categories[0].id;
			}
			initializedFromData = true;
		}
	});

	let previewSeq = 0;
	$effect(() => {
		const raw = contentMarkdown;
		const seq = ++previewSeq;
		const timer = setTimeout(() => {
			void parseMarkdownDocument(raw).then((parsed) => {
				if (seq === previewSeq) {
					previewBlocks = parsed.blocks;
				}
			});
		}, 120);
		return () => clearTimeout(timer);
	});

	onMount(() => {
		const currentTheme = document.documentElement.dataset.theme;
		if (currentTheme === 'dark' || currentTheme === 'light') {
			theme = currentTheme;
		}
		if (window.innerWidth < 1080) {
			viewMode = 'write';
		}
	});

	function toggleTheme() {
		const nextTheme = theme === 'dark' ? 'light' : 'dark';
		theme = nextTheme;
		if (typeof document !== 'undefined') {
			document.documentElement.dataset.theme = nextTheme;
		}
		try {
			localStorage.setItem('dg-theme', nextTheme);
		} catch {
			// Ignore storage restrictions.
		}
	}

	function postStatusBadge(post: StudioPostSummary): 'DRAFT' | 'SCHEDULED' | 'LIVE' {
		if (post.is_draft) return 'DRAFT';
		if (post.published_at && new Date(post.published_at).getTime() > Date.now()) {
			return 'SCHEDULED';
		}
		return 'LIVE';
	}

	const filteredPosts = $derived.by(() => {
		return posts.filter((post) => {
			const badge = postStatusBadge(post);
			if (statusFilter === 'draft') return badge === 'DRAFT';
			if (statusFilter === 'published') return badge === 'LIVE';
			if (statusFilter === 'scheduled') return badge === 'SCHEDULED';
			return true;
		});
	});

	function startNewEntry() {
		activePostId = null;
		title = '';
		slug = '';
		categoryId = categories[0]?.id ?? null;
		selectedTagIds = [];
		contentMarkdown = '';
		excerpt = '';
		coverImageUrl = '';
		coverBlurhash = '';
		isDraft = true;
		publishedLocalDate = getLocalIsoDate();
		uploadedMedia = [];
		confirmDelete = false;
		notice = null;
		sidebarOpen = false;
	}

	async function loadPostIntoEditor(postId: number) {
		loadingPost = true;
		confirmDelete = false;
		notice = null;
		try {
			const res = await fetch(`/api/studio/posts/${postId}`, {
				headers: { Accept: 'application/json' }
			});
			if (!res.ok) {
				const err = (await res.json().catch(() => ({}))) as { detail?: string };
				throw new Error(err.detail ?? `Could not load entry (HTTP ${res.status}).`);
			}
			const post = (await res.json()) as StudioPost;
			activePostId = post.id;
			title = post.title;
			slug = post.slug;
			categoryId = post.category.id;
			selectedTagIds = post.tags.map((t) => t.id);
			contentMarkdown = post.content_markdown;
			excerpt = post.excerpt;
			coverImageUrl = post.cover_image_url ?? '';
			coverBlurhash = post.cover_blurhash ?? '';
			isDraft = post.is_draft;
			publishedLocalDate = post.published_local_date ?? getLocalIsoDate();
			uploadedMedia = post.media_items ?? [];
			sidebarOpen = false;
		} catch (err) {
			notice = {
				kind: 'error',
				text: err instanceof Error ? err.message : 'Failed to load entry.'
			};
		} finally {
			loadingPost = false;
		}
	}

	function toggleTag(tagId: number) {
		if (selectedTagIds.includes(tagId)) {
			selectedTagIds = selectedTagIds.filter((id) => id !== tagId);
		} else {
			selectedTagIds = [...selectedTagIds, tagId];
		}
	}

	function applySnippet(snippet: string) {
		const result = insertSnippetAtCursor(
			contentMarkdown,
			snippet,
			editorEl?.selectionStart,
			editorEl?.selectionEnd
		);
		contentMarkdown = result.value;
		if (editorEl) {
			requestAnimationFrame(() => {
				editorEl?.focus();
				editorEl?.setSelectionRange(result.cursor, result.cursor);
			});
		}
	}

	function upsertPostSummary(saved: StudioPost) {
		const summary: StudioPostSummary = {
			id: saved.id,
			title: saved.title,
			slug: saved.slug,
			excerpt: saved.excerpt,
			cover_image_url: saved.cover_image_url,
			cover_blurhash: saved.cover_blurhash,
			category: saved.category,
			tags: saved.tags,
			is_draft: saved.is_draft,
			published_at: saved.published_at,
			published_local_date: saved.published_local_date,
			published_month_day: saved.published_month_day,
			updated_at: saved.updated_at
		};
		posts = [summary, ...posts.filter((item) => item.id !== summary.id)];
	}

	async function saveEntry(publishMode: boolean) {
		if (!title.trim()) {
			notice = { kind: 'error', text: 'Add a title before saving.' };
			return;
		}
		if (!categoryId) {
			notice = { kind: 'error', text: 'Select or create a category first.' };
			return;
		}
		if (!contentMarkdown.trim()) {
			notice = { kind: 'error', text: 'Write some Markdown content (or insert a template) first.' };
			return;
		}

		saving = true;
		confirmDelete = false;
		notice = null;

		const nextIsDraft = !publishMode;
		const payload = {
			title: title.trim(),
			slug: slug.trim() || null,
			category_id: categoryId,
			tag_ids: selectedTagIds,
			content_markdown: contentMarkdown,
			excerpt: excerpt.trim() || null,
			cover_image_url: coverImageUrl.trim() || null,
			cover_blurhash: coverBlurhash.trim() || null,
			is_draft: nextIsDraft,
			published_local_date: publishedLocalDate || getLocalIsoDate()
		};

		try {
			const url = activePostId ? `/api/studio/posts/${activePostId}` : '/api/studio/posts';
			const method = activePostId ? 'PATCH' : 'POST';
			const res = await fetch(url, {
				method,
				headers: {
					'Content-Type': 'application/json',
					Accept: 'application/json',
					'X-Digital-Garden-Studio': '1'
				},
				body: JSON.stringify(payload)
			});

			if (!res.ok) {
				const err = (await res.json().catch(() => ({}))) as { detail?: string };
				throw new Error(err.detail ?? `Save failed (HTTP ${res.status}).`);
			}

			const saved = (await res.json()) as StudioPost;
			activePostId = saved.id;
			slug = saved.slug;
			excerpt = saved.excerpt;
			isDraft = saved.is_draft;
			publishedLocalDate = saved.published_local_date ?? publishedLocalDate;
			uploadedMedia = saved.media_items ?? uploadedMedia;
			upsertPostSummary(saved);

			notice = {
				kind: 'ok',
				text: saved.is_draft ? `Draft saved (“${saved.title}”).` : `Published live (“${saved.title}”).`,
				liveSlug: saved.is_draft ? undefined : saved.slug
			};
		} catch (err) {
			notice = {
				kind: 'error',
				text: err instanceof Error ? err.message : 'Unable to save entry.'
			};
		} finally {
			saving = false;
		}
	}

	async function deleteActiveEntry() {
		if (!activePostId) return;
		if (!confirmDelete) {
			confirmDelete = true;
			return;
		}
		saving = true;
		notice = null;
		try {
			const res = await fetch(`/api/studio/posts/${activePostId}`, {
				method: 'DELETE',
				headers: { 'X-Digital-Garden-Studio': '1' }
			});
			if (!res.ok && res.status !== 204) {
				const err = (await res.json().catch(() => ({}))) as { detail?: string };
				throw new Error(err.detail ?? `Delete failed (HTTP ${res.status}).`);
			}
			posts = posts.filter((item) => item.id !== activePostId);
			startNewEntry();
			notice = { kind: 'ok', text: 'Entry deleted.' };
		} catch (err) {
			notice = {
				kind: 'error',
				text: err instanceof Error ? err.message : 'Unable to delete entry.'
			};
		} finally {
			saving = false;
			confirmDelete = false;
		}
	}

	async function handleCreateCategory(event: SubmitEvent) {
		event.preventDefault();
		const cleaned = newCategoryName.trim();
		if (!cleaned) return;
		notice = null;
		try {
			const res = await fetch('/api/studio/categories', {
				method: 'POST',
				headers: {
					'Content-Type': 'application/json',
					Accept: 'application/json',
					'X-Digital-Garden-Studio': '1'
				},
				body: JSON.stringify({ name: cleaned, icon_key: newCategoryIcon })
			});
			if (!res.ok) {
				const err = (await res.json().catch(() => ({}))) as { detail?: string };
				throw new Error(err.detail ?? `Could not create category (HTTP ${res.status}).`);
			}
			const created = (await res.json()) as Category;
			categories = [...categories, created].sort((a, b) => a.name.localeCompare(b.name));
			categoryId = created.id;
			newCategoryName = '';
			showCategoryForm = false;
			notice = { kind: 'ok', text: `Created category “${created.name}”.` };
		} catch (err) {
			notice = {
				kind: 'error',
				text: err instanceof Error ? err.message : 'Unable to create category.'
			};
		}
	}

	async function handleCreateTag(event: SubmitEvent) {
		event.preventDefault();
		const cleaned = newTagName.trim();
		if (!cleaned) return;
		notice = null;
		try {
			const res = await fetch('/api/studio/tags', {
				method: 'POST',
				headers: {
					'Content-Type': 'application/json',
					Accept: 'application/json',
					'X-Digital-Garden-Studio': '1'
				},
				body: JSON.stringify({ name: cleaned })
			});
			if (!res.ok) {
				const err = (await res.json().catch(() => ({}))) as { detail?: string };
				throw new Error(err.detail ?? `Could not create tag (HTTP ${res.status}).`);
			}
			const created = (await res.json()) as Tag;
			tags = [...tags, created].sort((a, b) => a.name.localeCompare(b.name));
			selectedTagIds = [...selectedTagIds, created.id];
			newTagName = '';
			showTagForm = false;
			notice = { kind: 'ok', text: `Added tag #${created.slug}.` };
		} catch (err) {
			notice = {
				kind: 'error',
				text: err instanceof Error ? err.message : 'Unable to create tag.'
			};
		}
	}

	async function handleImageFiles(fileList: FileList | null) {
		if (!fileList || fileList.length === 0) return;
		uploading = true;
		notice = null;
		try {
			for (const file of Array.from(fileList)) {
				const result = await uploadScrubbedImageToStudio(file, { postId: activePostId });
				uploadedMedia = [result.media, ...uploadedMedia];
				applySnippet(result.markdown);
				if (!coverImageUrl.trim()) {
					coverImageUrl = result.media.public_url;
					coverBlurhash = result.media.blurhash;
				}
			}
			notice = {
				kind: 'ok',
				text: 'EXIF scrubbed in browser, BlurHash computed, and photo uploaded to R2.'
			};
		} catch (err) {
			notice = {
				kind: 'error',
				text: err instanceof Error ? err.message : 'Photo upload failed.'
			};
		} finally {
			uploading = false;
			if (fileInputEl) {
				fileInputEl.value = '';
			}
		}
	}

	function setAsCover(media: PostMedia) {
		coverImageUrl = media.public_url;
		coverBlurhash = media.blurhash;
		notice = { kind: 'ok', text: 'Updated cover image and BlurHash.' };
	}
</script>

<svelte:head>
	<title>Studio — Digital Garden</title>
	<meta name="robots" content="noindex, nofollow" />
</svelte:head>

<div class="studio-shell">
	<header class="studio-topbar">
		<div class="studio-topbar__left">
			<button
				type="button"
				class="cozy-btn studio-mobile-toggle"
				onclick={() => (sidebarOpen = !sidebarOpen)}
				aria-expanded={sidebarOpen}
			>
				{sidebarOpen ? 'Close List' : `Entries (${posts.length})`}
			</button>

			<div class="studio-brand">
				<span class="studio-brand__mark" aria-hidden="true">DG</span>
				<span class="studio-brand__title">Field Studio</span>
			</div>

			{#if data.authorEmail}
				<span class="studio-author-pill" title="Verified via Cloudflare Zero Trust">
					{data.authorEmail}
				</span>
			{/if}
		</div>

		<div class="studio-topbar__right">
			{#if !data.accessDenied}
				<button type="button" class="cozy-btn cozy-btn--accent" onclick={startNewEntry}>
					+ New Entry
				</button>
			{/if}
			<button type="button" class="cozy-btn" onclick={toggleTheme}>
				{theme === 'dark' ? 'Hygge' : 'Gothic'}
			</button>
			<a href="/" class="cozy-btn" data-sveltekit-reload>&larr; View Garden</a>
		</div>
	</header>

	{#if data.accessDenied}
		<main class="studio-locked">
			<CozyCard as="section" class="studio-locked__card">
				<p class="studio-kicker">CLOUDFLARE ZERO TRUST · OWNER ONLY</p>
				<h1>Studio Access Locked</h1>
				<p>
					{data.accessMessage ??
						'This authoring workspace is restricted to the site owner via Cloudflare Access.'}
				</p>
				<p class="studio-locked__hint">
					Sign in through your Cloudflare Access policy (email OTP / Passkey) or enable
					<code>CF_ACCESS_BYPASS_LOCAL=true</code> in local Docker development.
				</p>
				<a href="/" class="cozy-btn cozy-btn--accent" data-sveltekit-reload>&larr; Return to Digital Garden</a>
			</CozyCard>
		</main>
	{:else if data.apiError}
		<main class="studio-locked">
			<CozyCard as="section" class="studio-locked__card">
				<p class="studio-kicker">ORIGIN CONNECTION ERROR</p>
				<h1>Studio API Unavailable</h1>
				<p>{data.apiError}</p>
				<a href="/" class="cozy-btn" data-sveltekit-reload>&larr; Return to Digital Garden</a>
			</CozyCard>
		</main>
	{:else}
		<div class="studio-workspace">
			<aside class={['studio-sidebar', sidebarOpen && 'is-open']} aria-label="All entries">
				<div class="studio-filters" role="tablist" aria-label="Filter by status">
					{#each ['all', 'published', 'draft', 'scheduled'] as statusOption (statusOption)}
						<button
							type="button"
							role="tab"
							aria-selected={statusFilter === statusOption}
							class={['studio-filter-btn', statusFilter === statusOption && 'is-active']}
							onclick={() => (statusFilter = statusOption as StatusFilter)}
						>
							{statusOption}
						</button>
					{/each}
				</div>

				<div class="studio-list">
					{#if filteredPosts.length === 0}
						<p class="studio-empty">No entries in this filter yet.</p>
					{:else}
						{#each filteredPosts as post (post.id)}
							{@const badge = postStatusBadge(post)}
							<button
								type="button"
								class={['studio-list-item', activePostId === post.id && 'is-selected']}
								onclick={() => void loadPostIntoEditor(post.id)}
							>
								<div class="studio-list-item__meta">
									<span class={['studio-badge', `studio-badge--${badge.toLowerCase()}`]}>
										{badge}
									</span>
									<span>{post.category.name}</span>
								</div>
								<strong class="studio-list-item__title">{post.title}</strong>
								<span class="studio-list-item__date">
									{post.published_local_date
										? formatLocalDate(post.published_local_date)
										: 'Unscheduled draft'}
								</span>
							</button>
						{/each}
					{/if}
				</div>
			</aside>

			<main class="studio-editor">
				{#if notice}
					<div
						class={['studio-notice', notice.kind === 'error' ? 'studio-notice--error' : 'studio-notice--ok']}
						role="status"
						aria-live="polite"
					>
						<span>{notice.text}</span>
						{#if notice.liveSlug}
							<a href={`/posts/${encodeURIComponent(notice.liveSlug)}`} class="cozy-btn">
								Open Live Post &rarr;
							</a>
						{/if}
					</div>
				{/if}

				{#if loadingPost}
					<p class="studio-loading">Loading entry from SQLite…</p>
				{:else}
					<CozyCard as="section" class="studio-meta-card">
						<div class="studio-meta-grid">
							<label class="studio-field studio-field--wide">
								<span class="studio-label">Title</span>
								<input
									type="text"
									class="cozy-input"
									placeholder="e.g. Kilimanjaro Lemosho Route — Day 1 Rainforest"
									bind:value={title}
								/>
							</label>

							<label class="studio-field">
								<span class="studio-label">Local Date (On This Day)</span>
								<input type="date" class="cozy-input" bind:value={publishedLocalDate} />
							</label>

							<div class="studio-field">
								<div class="studio-label-row">
									<label class="studio-label" for="studio-category-select">Category</label>
									<button
										type="button"
										class="studio-inline-link"
										onclick={() => (showCategoryForm = !showCategoryForm)}
									>
										{showCategoryForm ? 'Cancel' : '+ New'}
									</button>
								</div>
								<select
									id="studio-category-select"
									class="cozy-input"
									bind:value={categoryId}
								>
									{#if categories.length === 0}
										<option value={null}>Create a category first</option>
									{:else}
										{#each categories as cat (cat.id)}
											<option value={cat.id}>{cat.name}</option>
										{/each}
									{/if}
								</select>

								{#if showCategoryForm}
									<form class="studio-inline-form" onsubmit={handleCreateCategory}>
										<input
											type="text"
											class="cozy-input"
											placeholder="e.g. Travel or Projects"
											bind:value={newCategoryName}
											required
										/>
										<select class="cozy-input" bind:value={newCategoryIcon}>
											{#each STUDIO_ICON_OPTIONS as opt (opt.value)}
												<option value={opt.value}>{opt.label}</option>
											{/each}
										</select>
										<button type="submit" class="cozy-btn cozy-btn--accent">Add</button>
									</form>
								{/if}
							</div>

							<label class="studio-field">
								<span class="studio-label">Slug (optional auto-generated)</span>
								<input
									type="text"
									class="cozy-input"
									placeholder="auto-generated-from-title"
									bind:value={slug}
								/>
							</label>
						</div>

						<div class="studio-tags-block">
							<div class="studio-label-row">
								<span class="studio-label">Tags</span>
								<button
									type="button"
									class="studio-inline-link"
									onclick={() => (showTagForm = !showTagForm)}
								>
									{showTagForm ? 'Cancel' : '+ New Tag'}
								</button>
							</div>

							<div class="studio-tag-pills">
								{#each tags as tag (tag.id)}
									<button
										type="button"
										class={['cozy-pill', selectedTagIds.includes(tag.id) && 'is-active']}
										onclick={() => toggleTag(tag.id)}
									>
										#{tag.slug}
									</button>
								{/each}
							</div>

							{#if showTagForm}
								<form class="studio-inline-form studio-inline-form--tag" onsubmit={handleCreateTag}>
									<input
										type="text"
										class="cozy-input"
										placeholder="e.g. kilimanjaro, diy, japan"
										bind:value={newTagName}
										required
									/>
									<button type="submit" class="cozy-btn cozy-btn--accent">Add Tag</button>
								</form>
							{/if}
						</div>

						<details class="studio-advanced">
							<summary>Cover Image, BlurHash &amp; Excerpt Overrides</summary>
							<div class="studio-meta-grid studio-advanced__grid">
								<label class="studio-field studio-field--wide">
									<span class="studio-label">Cover Image URL (auto-set when uploading a photo)</span>
									<input
										type="url"
										class="cozy-input"
										placeholder="https://media.yourdomain.com/..."
										bind:value={coverImageUrl}
									/>
								</label>
								<label class="studio-field">
									<span class="studio-label">Cover BlurHash</span>
									<input
										type="text"
										class="cozy-input"
										placeholder="4x3 BlurHash"
										bind:value={coverBlurhash}
									/>
								</label>
								<label class="studio-field studio-field--wide">
									<span class="studio-label">Custom Excerpt (leave blank to auto-generate)</span>
									<input
										type="text"
										class="cozy-input"
										placeholder="Auto-derived from your Markdown body"
										bind:value={excerpt}
									/>
								</label>
							</div>
						</details>
					</CozyCard>

					<div class="studio-toolbar">
						<div class="studio-toolbar__snippets">
							<button
								type="button"
								class="cozy-btn"
								onclick={() => applySnippet(TRAVEL_LOG_TEMPLATE)}
							>
								+ Travel Day
							</button>
							<button
								type="button"
								class="cozy-btn"
								onclick={() => applySnippet(PROJECT_LOG_TEMPLATE)}
							>
								+ Project Log
							</button>
							<button
								type="button"
								class="cozy-btn"
								onclick={() => applySnippet(GEAR_LOADOUT_TEMPLATE)}
							>
								+ Gear Loadout
							</button>
							<button
								type="button"
								class="cozy-btn"
								disabled={uploading}
								onclick={() => fileInputEl?.click()}
							>
								{uploading ? 'Scrubbing EXIF…' : 'Upload Photo (R2)'}
							</button>
							<input
								bind:this={fileInputEl}
								type="file"
								accept="image/jpeg,image/png,image/webp,image/avif"
								multiple
								hidden
								onchange={(e) => void handleImageFiles((e.currentTarget as HTMLInputElement).files)}
							/>
						</div>

						<div class="studio-toolbar__modes" role="tablist" aria-label="Editor layout mode">
							{#each ['write', 'split', 'preview'] as modeOption (modeOption)}
								<button
									type="button"
									role="tab"
									aria-selected={viewMode === modeOption}
									class={['studio-filter-btn', viewMode === modeOption && 'is-active']}
									onclick={() => (viewMode = modeOption as EditorViewMode)}
								>
									{modeOption}
								</button>
							{/each}
						</div>
					</div>

					<div class={['studio-panes', `studio-panes--${viewMode}`]}>
						{#if viewMode === 'write' || viewMode === 'split'}
							<div class="studio-pane studio-pane--write">
								<label class="sr-only" for="studio-markdown-textarea">Markdown Content</label>
								<textarea
									id="studio-markdown-textarea"
									bind:this={editorEl}
									class="studio-textarea"
									placeholder="Write Markdown notes here… Supports :::gear-loadout directives and EXIF-scrubbed photos."
									bind:value={contentMarkdown}
								></textarea>
							</div>
						{/if}

						{#if viewMode === 'preview' || viewMode === 'split'}
							<CozyCard as="section" class="studio-pane studio-pane--preview">
								<p class="studio-preview-kicker">LIVE PREVIEW · UNIFIED AST + GEAR LOADOUT</p>
								{#if title.trim()}
									<h2 class="studio-preview-title">{title}</h2>
								{/if}
								{#if coverImageUrl.trim()}
									<div class="studio-preview-cover">
										<CozyImage
											src={coverImageUrl}
											alt={title || 'Cover preview'}
											width={1600}
											height={900}
											blurhash={coverBlurhash || null}
										/>
									</div>
								{/if}
								<div class="prose">
									{#if previewBlocks.length === 0}
										<p class="studio-empty">Start typing Markdown to preview your post live.</p>
									{:else}
										{#each previewBlocks as block, idx (idx)}
											{#if block.type === 'html'}
												{@html block.html}
											{:else if block.type === 'gear-loadout'}
												<GearLoadout loadout={block.loadout} />
											{/if}
										{/each}
									{/if}
								</div>
							</CozyCard>
						{/if}
					</div>

					{#if uploadedMedia.length > 0}
						<CozyCard as="section" class="studio-media-tray">
							<span class="studio-label">Uploaded Photos (EXIF Scrubbed)</span>
							<div class="studio-media-grid">
								{#each uploadedMedia as item (item.id)}
									<div class="studio-media-item">
										<span class="studio-media-item__name">
											{item.alt_text || item.r2_object_key.split('/').pop()}
										</span>
										<div class="studio-media-item__actions">
											<button
												type="button"
												class="cozy-btn"
												onclick={() =>
													applySnippet(`![${item.alt_text ?? 'Field photo'}](${item.public_url})`)}
											>
												Insert
											</button>
											<button
												type="button"
												class="cozy-btn"
												onclick={() => setAsCover(item)}
											>
												Set Cover
											</button>
										</div>
									</div>
								{/each}
							</div>
						</CozyCard>
					{/if}

					<footer class="studio-actions">
						<div class="studio-actions__primary">
							<button
								type="button"
								class="cozy-btn"
								disabled={saving}
								onclick={() => void saveEntry(false)}
							>
								{saving ? 'Saving…' : 'Save Draft'}
							</button>
							<button
								type="button"
								class="cozy-btn cozy-btn--accent"
								disabled={saving}
								onclick={() => void saveEntry(true)}
							>
								{saving ? 'Publishing…' : activePostId && !isDraft ? 'Update Live Post' : 'Publish Live'}
							</button>
							{#if activePostId && !isDraft && slug}
								<a href={`/posts/${encodeURIComponent(slug)}`} class="cozy-btn">
									View Live &rarr;
								</a>
							{/if}
						</div>

						{#if activePostId}
							<button
								type="button"
								class={['cozy-btn', confirmDelete && 'studio-btn--danger']}
								disabled={saving}
								onclick={() => void deleteActiveEntry()}
							>
								{confirmDelete ? 'Confirm Delete' : 'Delete Entry'}
							</button>
						{/if}
					</footer>
				{/if}
			</main>
		</div>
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

	.studio-shell {
		display: flex;
		flex-direction: column;
		min-height: 100dvh;
		background-color: var(--color-bg);
		color: var(--color-text);
	}

	.studio-topbar {
		position: sticky;
		top: 0;
		z-index: 40;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.65rem 1rem;
		padding: 0.65rem 1rem;
		background-color: var(--color-surface);
		border-bottom: var(--border-width, 2px) solid var(--color-border);
	}

	.studio-topbar__left,
	.studio-topbar__right {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.55rem;
	}

	.studio-mobile-toggle {
		display: none;
	}

	.studio-brand {
		display: inline-flex;
		align-items: center;
		gap: 0.5rem;
	}

	.studio-brand__mark {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 1.85rem;
		height: 1.85rem;
		font-family: var(--font-mono);
		font-size: 0.78rem;
		font-weight: 700;
		color: var(--color-surface);
		background-color: var(--color-accent);
		border: 2px solid var(--color-border);
		border-radius: 7px;
	}

	.studio-brand__title {
		font-family: var(--font-display);
		font-size: 1.15rem;
		font-weight: 800;
	}

	.studio-author-pill {
		padding: 0.18rem 0.55rem;
		font-family: var(--font-mono);
		font-size: 0.72rem;
		color: var(--color-text-muted);
		background-color: var(--color-surface-elevated);
		border: 1.5px solid var(--color-border);
		border-radius: 999px;
	}

	.studio-locked {
		flex: 1;
		display: flex;
		align-items: center;
		justify-content: center;
		padding: 2rem 1rem;
	}

	:global(.studio-locked__card) {
		max-width: 540px;
		width: 100%;
	}

	.studio-kicker,
	.studio-preview-kicker {
		margin: 0 0 0.45rem;
		font-family: var(--font-mono);
		font-size: 0.72rem;
		font-weight: 700;
		letter-spacing: 0.08em;
		color: var(--color-accent-secondary);
	}

	.studio-locked__hint {
		color: var(--color-text-muted);
		font-size: 0.9rem;
		margin-bottom: 1.25rem;
	}

	.studio-workspace {
		flex: 1;
		display: grid;
		grid-template-columns: 280px minmax(0, 1fr);
		min-height: 0;
	}

	.studio-sidebar {
		display: flex;
		flex-direction: column;
		gap: 0.75rem;
		padding: 0.9rem;
		background-color: var(--color-bg-subtle);
		border-right: var(--border-width, 2px) solid var(--color-border);
		max-height: calc(100dvh - 60px);
		overflow-y: auto;
	}

	.studio-filters {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 0.25rem;
	}

	.studio-filter-btn {
		padding: 0.28rem 0.35rem;
		font-family: var(--font-mono);
		font-size: 0.68rem;
		font-weight: 600;
		text-transform: capitalize;
		color: var(--color-text);
		background-color: var(--color-surface);
		border: 1.5px solid var(--color-border);
		border-radius: 6px;
		cursor: pointer;
	}

	.studio-filter-btn.is-active {
		background-color: var(--color-accent);
		color: var(--color-surface);
	}

	.studio-list {
		display: flex;
		flex-direction: column;
		gap: 0.55rem;
	}

	.studio-list-item {
		display: flex;
		flex-direction: column;
		gap: 0.22rem;
		width: 100%;
		padding: 0.65rem 0.75rem;
		text-align: left;
		color: var(--color-text);
		background-color: var(--color-surface);
		border: 2px solid var(--color-border);
		border-radius: 10px;
		box-shadow: 2px 2px 0 0 var(--color-shadow);
		cursor: pointer;
	}

	.studio-list-item.is-selected {
		background-color: var(--color-surface-elevated);
		border-color: var(--color-accent);
	}

	.studio-list-item__meta {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.35rem;
		font-family: var(--font-mono);
		font-size: 0.68rem;
		color: var(--color-text-muted);
	}

	.studio-badge {
		padding: 0.08rem 0.35rem;
		border-radius: 4px;
		font-weight: 700;
		border: 1px solid var(--color-border);
	}

	.studio-badge--live {
		background-color: var(--color-accent-secondary);
		color: var(--color-surface);
	}

	.studio-badge--draft {
		background-color: var(--color-surface-elevated);
		color: var(--color-text);
	}

	.studio-badge--scheduled {
		background-color: var(--color-accent);
		color: var(--color-surface);
	}

	.studio-list-item__title {
		font-size: 0.88rem;
		line-height: 1.25;
	}

	.studio-list-item__date {
		font-family: var(--font-mono);
		font-size: 0.7rem;
		color: var(--color-text-muted);
	}

	.studio-editor {
		display: flex;
		flex-direction: column;
		gap: 1rem;
		padding: 1rem 1.25rem 2rem;
		min-width: 0;
	}

	.studio-notice {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.65rem;
		padding: 0.7rem 0.95rem;
		font-family: var(--font-mono);
		font-size: 0.8rem;
		border: 2px solid var(--color-border);
		border-radius: 10px;
		box-shadow: 3px 3px 0 0 var(--color-shadow);
	}

	.studio-notice--ok {
		background-color: var(--color-surface-elevated);
	}

	.studio-notice--error {
		background-color: var(--color-surface);
		border-color: var(--color-accent);
	}

	.studio-meta-grid {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 0.85rem;
	}

	.studio-field {
		display: flex;
		flex-direction: column;
		gap: 0.35rem;
		min-width: 0;
	}

	.studio-field--wide {
		grid-column: span 2;
	}

	.studio-label-row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem;
	}

	.studio-label {
		font-family: var(--font-mono);
		font-size: 0.72rem;
		font-weight: 700;
		text-transform: uppercase;
		letter-spacing: 0.05em;
		color: var(--color-text-muted);
	}

	.studio-inline-link {
		padding: 0;
		font-family: var(--font-mono);
		font-size: 0.72rem;
		font-weight: 700;
		color: var(--color-accent);
		background: transparent;
		border: none;
		cursor: pointer;
	}

	.studio-inline-form {
		display: flex;
		flex-wrap: wrap;
		gap: 0.4rem;
		margin-top: 0.35rem;
	}

	.studio-inline-form :global(.cozy-input) {
		flex: 1 1 130px;
	}

	.studio-tags-block {
		margin-top: 0.9rem;
		display: flex;
		flex-direction: column;
		gap: 0.45rem;
	}

	.studio-tag-pills {
		display: flex;
		flex-wrap: wrap;
		gap: 0.4rem;
	}

	.studio-tag-pills button {
		cursor: pointer;
	}

	.studio-advanced {
		margin-top: 0.9rem;
		padding-top: 0.7rem;
		border-top: 1.5px dashed var(--color-border);
	}

	.studio-advanced summary {
		font-family: var(--font-mono);
		font-size: 0.76rem;
		font-weight: 600;
		color: var(--color-text-muted);
		cursor: pointer;
	}

	.studio-advanced__grid {
		margin-top: 0.75rem;
	}

	.studio-toolbar {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.6rem;
	}

	.studio-toolbar__snippets,
	.studio-toolbar__modes {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.45rem;
	}

	.studio-panes {
		display: grid;
		gap: 1rem;
		min-height: 420px;
	}

	.studio-panes--split {
		grid-template-columns: repeat(2, minmax(0, 1fr));
	}

	.studio-panes--write,
	.studio-panes--preview {
		grid-template-columns: 1fr;
	}

	.studio-textarea {
		width: 100%;
		min-height: 440px;
		height: 100%;
		padding: 1rem;
		font-family: var(--font-mono);
		font-size: 0.9rem;
		line-height: 1.6;
		color: var(--color-text);
		background-color: var(--color-surface);
		border: var(--border-width, 2px) solid var(--color-border);
		border-radius: var(--radius-card, 12px);
		box-shadow: 4px 4px 0 0 var(--color-shadow);
		resize: vertical;
	}

	:global(.studio-pane--preview) {
		min-height: 440px;
		overflow-x: auto;
	}

	.studio-preview-title {
		margin: 0 0 0.85rem;
		font-size: 1.7rem;
	}

	.studio-preview-cover {
		margin-bottom: 1rem;
	}

	.studio-media-grid {
		display: flex;
		flex-direction: column;
		gap: 0.5rem;
		margin-top: 0.5rem;
	}

	.studio-media-item {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem;
		padding: 0.45rem 0.65rem;
		background-color: var(--color-bg-subtle);
		border: 1.5px solid var(--color-border);
		border-radius: 8px;
	}

	.studio-media-item__name {
		font-family: var(--font-mono);
		font-size: 0.78rem;
	}

	.studio-media-item__actions {
		display: flex;
		gap: 0.4rem;
	}

	.studio-actions {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.75rem;
		padding-top: 0.35rem;
	}

	.studio-actions__primary {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.6rem;
	}

	.studio-btn--danger {
		background-color: var(--color-accent);
		color: var(--color-surface);
	}

	.studio-empty,
	.studio-loading {
		margin: 0;
		font-family: var(--font-mono);
		font-size: 0.82rem;
		color: var(--color-text-muted);
	}

	@media (max-width: 960px) {
		.studio-mobile-toggle {
			display: inline-flex;
		}

		.studio-workspace {
			grid-template-columns: 1fr;
		}

		.studio-sidebar {
			display: none;
			max-height: none;
			border-right: none;
			border-bottom: var(--border-width, 2px) solid var(--color-border);
		}

		.studio-sidebar.is-open {
			display: flex;
		}

		.studio-meta-grid {
			grid-template-columns: 1fr;
		}

		.studio-field--wide {
			grid-column: span 1;
		}

		.studio-panes--split {
			grid-template-columns: 1fr;
		}
	}
</style>
