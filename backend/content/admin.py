"""Django Admin configuration with custom direct-to-R2 Markdown authoring widget."""

from __future__ import annotations

from typing import Any

from django import forms
from django.conf import settings
from django.contrib import admin
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.safestring import SafeString

from content.models import Category, Post, PostMedia, PostTag, Tag


class MarkdownR2EditorWidget(forms.Textarea):
    """Markdown textarea enhanced with an EXIF-scrubbing Cloudflare R2 drag-and-drop uploader."""

    class Media:
        js = ("content/js/r2_uploader.js",)

    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        *,
        post_id: int | None = None,
        presign_url: str = "/api/media/presign/",
        register_url: str = "/api/media/",
    ) -> None:
        merged_attrs: dict[str, Any] = {
            "rows": 24,
            "cols": 100,
            "style": "font-family: ui-monospace, SFMono-Regular, Menlo, monospace;",
            "data-r2-editor": "true",
        }
        if attrs:
            merged_attrs.update(attrs)
        super().__init__(attrs=merged_attrs)
        self.post_id = post_id
        self.presign_url = presign_url
        self.register_url = register_url

    def render(
        self,
        name: str,
        value: Any,
        attrs: dict[str, Any] | None = None,
        renderer: Any = None,
    ) -> SafeString:
        final_attrs = self.build_attrs(self.attrs, attrs)
        textarea_id = final_attrs.get("id") or f"id_{name}"
        final_attrs["id"] = textarea_id
        textarea_html = super().render(name, value, attrs=final_attrs, renderer=renderer)

        post_id_attr = str(self.post_id) if self.post_id else ""
        return format_html(
            '<div class="r2-uploader-wrapper">'
            "{textarea}"
            '<div class="r2-uploader-dropzone" data-r2-dropzone="true" '
            'data-textarea-id="{textarea_id}" '
            'data-presign-url="{presign_url}" '
            'data-register-url="{register_url}" '
            'data-post-id="{post_id}" '
            'data-max-upload-bytes="{max_bytes}">'
            '<div class="r2-uploader-controls">'
            '<button type="button" class="r2-uploader-btn" data-r2-pick-btn="true">'
            "Upload Image to R2"
            "</button>"
            '<span class="r2-uploader-hint">'
            "Drag &amp; drop or paste JPEG/PNG/WebP/AVIF. GPS &amp; serial EXIF are stripped "
            "client-side before direct 60s pre-signed R2 upload."
            "</span>"
            '<input type="file" accept="image/jpeg,image/png,image/webp,image/avif" '
            'multiple hidden data-r2-file-input="true" />'
            "</div>"
            '<div class="r2-uploader-status" role="status" aria-live="polite" '
            'data-r2-status="true"></div>'
            '<div class="r2-uploader-uploads" data-r2-uploads="true"></div>'
            "</div>"
            "</div>",
            textarea=textarea_html,
            textarea_id=textarea_id,
            presign_url=self.presign_url,
            register_url=self.register_url,
            post_id=post_id_attr,
            max_bytes=int(settings.R2_MAX_UPLOAD_BYTES),
        )


class PostAdminForm(forms.ModelForm):
    """ModelForm wiring MarkdownR2EditorWidget with the current Post primary key."""

    class Meta:
        model = Post
        fields = "__all__"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        post_id = self.instance.pk if self.instance and self.instance.pk else None
        self.fields["content_markdown"].widget = MarkdownR2EditorWidget(post_id=post_id)


class PostTagInline(admin.TabularInline):
    """Inline tag assignment through the explicit Post_Tag join table."""

    model = PostTag
    extra = 1
    autocomplete_fields = ("tag",)


class PostMediaInline(admin.TabularInline):
    """Read-only summary of Cloudflare R2 media records linked to a Post."""

    model = PostMedia
    extra = 0
    fields = (
        "r2_object_key",
        "public_url",
        "width",
        "height",
        "blurhash",
        "alt_text",
        "created_at",
    )
    readonly_fields = (
        "r2_object_key",
        "public_url",
        "width",
        "height",
        "blurhash",
        "created_at",
    )


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "icon_key")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    form = PostAdminForm
    inlines = (PostTagInline, PostMediaInline)
    list_display = (
        "title",
        "category",
        "is_draft",
        "published_local_date",
        "published_at",
        "updated_at",
    )
    list_filter = ("is_draft", "category")
    search_fields = ("title", "slug", "excerpt", "content_markdown")
    prepopulated_fields = {"slug": ("title",)}
    readonly_fields = ("published_month_day", "updated_at")
    fieldsets = (
        (
            "Core Content",
            {
                "fields": (
                    "title",
                    "slug",
                    "category",
                    "excerpt",
                    "content_markdown",
                )
            },
        ),
        (
            "Cover Media (Zero-CLS)",
            {
                "fields": ("cover_image_url", "cover_blurhash"),
            },
        ),
        (
            "Publishing & On-This-Day",
            {
                "fields": (
                    "is_draft",
                    "published_at",
                    "published_local_date",
                    "published_month_day",
                    "updated_at",
                )
            },
        ),
    )

    def save_model(
        self,
        request: HttpRequest,
        obj: Post,
        form: forms.ModelForm,
        change: bool,
    ) -> None:
        super().save_model(request, obj, form, change)
        unlinked_ids = [
            media.id
            for media in PostMedia.objects.filter(post__isnull=True).only("id", "public_url")
            if media.public_url
            and (
                media.public_url == obj.cover_image_url
                or media.public_url in (obj.content_markdown or "")
            )
        ]
        if unlinked_ids:
            PostMedia.objects.filter(id__in=unlinked_ids, post__isnull=True).update(post=obj)


@admin.register(PostMedia)
class PostMediaAdmin(admin.ModelAdmin):
    list_display = ("r2_object_key", "post", "width", "height", "blurhash", "created_at")
    list_filter = ("created_at",)
    search_fields = ("r2_object_key", "alt_text", "public_url")
    readonly_fields = ("created_at",)
