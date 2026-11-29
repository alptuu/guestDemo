from django.contrib import admin

from .models import DailyReportRun, GraphRun


@admin.register(GraphRun)
class GraphRunAdmin(admin.ModelAdmin):
    list_display = ("id", "service_type", "status", "decision", "breached_floors", "notified_count", "user", "created_at")
    list_filter = ("service_type", "status", "decision")
    readonly_fields = ("payload", "created_at")


@admin.register(DailyReportRun)
class DailyReportRunAdmin(admin.ModelAdmin):
    list_display = ("id", "report_date", "cutoff_hour", "status", "trigger", "user", "created_at")
    list_filter = ("status", "trigger")
    readonly_fields = ("stats", "created_at")
