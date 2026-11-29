import random
import uuid
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from graph.models import Hospital, Patient, Request
from graph.simulation import (
    GECIKME_ESIGI_DK,
    HASTANELER_SEED,
    TABAN_ORAN,
    TALEP_TURLERI,
    hizmet_suresi,
    rastgele_ad_soyad,
    rastgele_tanilar,
    saat_ondalik,
    talep_detayi_sec,
    yogunluk,
)

# Ortalama yatış süresi (gün) -> taburcu/yeni yatış olasılıklarını kalibre eder.
ORTALAMA_YATIS_GUN = 5
DAKIKADA_TABURCU_OLASILIGI = 1 / (ORTALAMA_YATIS_GUN * 24 * 60)
BOS_YATAK_DOLUM_OLASILIGI = 0.01  # her boş yatağın bu çalıştırmada dolma ihtimali


class Command(BaseCommand):
    help = (
        "Düzensiz aralıklarla yeni talep üretir ve hasta yatış/taburcu akışını simüle eder. "
        "'seed_live_data' ile bir kere tohumlandıktan sonra, sunucuda cron ile her dakika "
        "çağrılması önerilir: * * * * * ... manage.py generate_live_requests"
    )

    def handle(self, *args, **options):
        # Yoğunluk/hizmet-süresi hesapları saat-bazlı olduğundan (ör. öğle kafe yoğunluğu),
        # UTC değil yerel saat (Europe/Istanbul) kullanılır; Django kaydederken bunu
        # otomatik olarak doğru UTC değerine çevirir.
        now = timezone.localtime(timezone.now())
        if not Hospital.objects.exists():
            self.stdout.write(self.style.ERROR(
                "Önce 'python manage.py seed_live_data' ile hastane/hasta verisini oluşturun."
            ))
            return

        with transaction.atomic():
            discharged = self._discharge_patients(now)
            admitted = self._admit_patients(now)
            created = self._generate_requests(now)

        self.stdout.write(
            f"{now:%H:%M:%S} -> {created} yeni talep, {admitted} yeni yatış, {discharged} taburcu."
        )

    def _discharge_patients(self, now):
        count = 0
        for patient in Patient.objects.filter(taburcu_zamani__isnull=True):
            if random.random() < DAKIKADA_TABURCU_OLASILIGI:
                patient.taburcu_zamani = now
                patient.save(update_fields=["taburcu_zamani"])
                count += 1
        return count

    def _admit_patients(self, now):
        count = 0
        cfg_by_id = {c["hastane_id"]: c for c in HASTANELER_SEED}
        for hospital in Hospital.objects.all():
            cfg = cfg_by_id.get(hospital.hastane_id)
            if not cfg:
                continue
            dolu_odalar = set(
                Patient.objects.filter(hospital=hospital, taburcu_zamani__isnull=True)
                .values_list("oda_no", flat=True)
            )
            for kat in range(1, cfg["kat_sayisi"] + 1):
                for yatak in range(1, cfg["yatak_per_kat"] + 1):
                    oda_no = f"{kat}{yatak:02d}"
                    if oda_no in dolu_odalar or random.random() >= BOS_YATAK_DOLUM_OLASILIGI:
                        continue
                    diyabetik = random.random() < 0.18
                    Patient.objects.create(
                        hasta_id=f"P{uuid.uuid4().hex[:10]}",
                        hospital=hospital,
                        kat=kat,
                        oda_no=oda_no,
                        ad_soyad=rastgele_ad_soyad(),
                        hasta_turu="VIP" if random.random() < 0.12 else "Normal",
                        yatis_tanilari=rastgele_tanilar(diyabetik),
                        diyabetik_hasta=diyabetik,
                        yatis_zamani=now,
                        taburcu_zamani=None,
                    )
                    count += 1
        return count

    def _generate_requests(self, now):
        saat = saat_ondalik(now)
        created = 0
        patients = Patient.objects.filter(taburcu_zamani__isnull=True).select_related("hospital")
        for patient in patients:
            for tur in TALEP_TURLERI:
                olasilik = TABAN_ORAN[tur] * yogunluk(tur, saat) / 60
                if random.random() >= olasilik:
                    continue
                # Aynı dakika içinde düzensiz (saniye bazlı) bir oluşturma anı seç.
                olusturma = now - timedelta(seconds=random.randint(0, 59))
                sure = hizmet_suresi(patient.hospital.hastane_id, tur, olusturma, patient.hasta_turu)
                Request.objects.create(
                    talep_id=f"T{uuid.uuid4().hex[:12]}",
                    patient=patient,
                    hospital=patient.hospital,
                    kat=patient.kat,
                    talep_turu=tur,
                    talep_detayi=talep_detayi_sec(tur, patient.diyabetik_hasta),
                    olusturma_zamani=olusturma,
                    tamamlanma_zamani=olusturma + timedelta(minutes=sure),
                    gecikme_esigi_dk=GECIKME_ESIGI_DK[tur],
                )
                created += 1
        return created
