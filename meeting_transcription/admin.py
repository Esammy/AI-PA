from django.contrib import admin
from .models import Meeting, TranscriptSegment


@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):
    list_display = ('title', 'tenant', 'owner', 'started_at', 'ended_at')
    list_filter = ('tenant', 'started_at')
    search_fields = ('title', 'final_transcript')


@admin.register(TranscriptSegment)
class TranscriptSegmentAdmin(admin.ModelAdmin):
    list_display = ('short_text', 'meeting', 'type', 'sequence')
    list_filter = ('type',)
    search_fields = ('text',)

    def short_text(self, obj):
        return (obj.text or '')[:80]
    short_text.short_description = 'text'