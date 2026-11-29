from django.core.management.base import BaseCommand

from graph import services
from graph.models import GraphRun
from graph.workflow import SERVICE_CONFIG


class Command(BaseCommand):
    help = (
        "GuestState izleme graph'ını (builder/graph) her servis türü (cafe, housekeeping, "
        "technical) için bir kez çalıştırır ve GraphRun olarak kaydeder. "
        "10 dakikada bir otomatik çalışması için cron ile çağrılması önerilir: "
        "*/10 * * * * ... manage.py run_guest_graph_all"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--service",
            dest="services",
            action="append",
            choices=list(SERVICE_CONFIG.keys()),
            help="Yalnızca belirtilen servis(ler)i çalıştır (tekrarlanabilir). Verilmezse hepsi çalışır.",
        )

    def handle(self, *args, **options):
        selected = options["services"] or list(SERVICE_CONFIG.keys())
        for service_type in selected:
            run = services.run_and_record(service_type, user=None)
            status = "OK" if run.status == GraphRun.STATUS_SUCCESS else "HATA"
            self.stdout.write(
                f"[{status}] {SERVICE_CONFIG[service_type]['label']} -> karar: {run.decision or '-'}, "
                f"bildirilen: {run.notified_count}, eşik aşan kat: {run.breached_floors}"
            )