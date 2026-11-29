import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from graph.models import Hospital, Manager, Patient
from graph.simulation import (
    HASTANELER_SEED,
    MUDURLER_SEED,
    rastgele_ad_soyad,
    rastgele_tanilar,
)


class Command(BaseCommand):
    help = (
        "Hastane/sorumlu/hasta verisini veritabanına bir kerelik tohumlar. "
        "Talepler bundan sonra 'generate_live_requests' komutuyla sürekli üretilir."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Mevcut Hospital/Manager/Patient kayıtlarını silip yeniden tohumla.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if Hospital.objects.exists():
            if not options["force"]:
                self.stdout.write(self.style.WARNING(
                    "Hastane verisi zaten mevcut; tekrar tohumlamak için --force kullanın."
                ))
                return
            Patient.objects.all().delete()
            Manager.objects.all().delete()
            Hospital.objects.all().delete()

        now = timezone.now()
        manager_by_hospital = {m["hastane_id"]: m for m in MUDURLER_SEED}

        toplam_hasta = 0
        for cfg in HASTANELER_SEED:
            hospital = Hospital.objects.create(
                hastane_id=cfg["hastane_id"],
                hastane_adi=cfg["hastane_adi"],
                kat_sayisi=cfg["kat_sayisi"],
                yatak_per_kat=cfg["yatak_per_kat"],
            )
            m = manager_by_hospital[cfg["hastane_id"]]
            Manager.objects.create(
                hospital=hospital,
                rol=m["rol"],
                ad_soyad=m["ad_soyad"],
                eposta=m["eposta"],
                telefon=m["telefon"],
            )

            hasta_no = Patient.objects.count() + 1
            for kat in range(1, cfg["kat_sayisi"] + 1):
                for yatak in range(1, cfg["yatak_per_kat"] + 1):
                    if random.random() > cfg["doluluk"]:
                        continue
                    diyabetik = random.random() < 0.18
                    yatis = now - timedelta(days=random.randint(0, 9), hours=random.randint(0, 23))
                    Patient.objects.create(
                        hasta_id=f"P{hasta_no:04d}",
                        hospital=hospital,
                        kat=kat,
                        oda_no=f"{kat}{yatak:02d}",
                        ad_soyad=rastgele_ad_soyad(),
                        hasta_turu="VIP" if random.random() < 0.12 else "Normal",
                        yatis_tanilari=rastgele_tanilar(diyabetik),
                        diyabetik_hasta=diyabetik,
                        yatis_zamani=yatis,
                        taburcu_zamani=None,
                    )
                    hasta_no += 1
                    toplam_hasta += 1

        self.stdout.write(self.style.SUCCESS(
            f"{len(HASTANELER_SEED)} hastane, {toplam_hasta} aktif hasta tohumlandı."
        ))
