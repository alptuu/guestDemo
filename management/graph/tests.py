from datetime import datetime, timedelta
from unittest import mock

import pandas as pd
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from user.models import Profile

from . import workflow
from .models import GraphRun, Hospital, Manager, Patient, Request

User = get_user_model()


class PanelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.personnel = User.objects.create_user("ayse", password="pw-12345-x")
        cls.other = User.objects.create_user("mehmet", password="pw-12345-x")
        cls.admin = User.objects.create_user("root", password="pw-12345-x")
        cls.admin.profile.role = Profile.ROLE_ADMIN
        cls.admin.profile.save()

        # Talepler artık canlı üreticiyle veritabanına yazılıyor (CSV mock verisi kalkmıştır);
        # H01/kat1'deki kafe taleplerinin tamamı gecikmiş olacak şekilde eşik aşımı kurgulanır.
        hospital = Hospital.objects.create(
            hastane_id="H01", hastane_adi="Merkez Hastanesi", kat_sayisi=2, yatak_per_kat=5
        )
        Manager.objects.create(
            hospital=hospital, rol="Destek Hizmetleri Müdürü", ad_soyad="Ayşe Demir",
            eposta="ayse.demir@ornek-hastane.test", telefon="+90 555 000 0101",
        )
        now = timezone.now()
        for i in range(5):
            patient = Patient.objects.create(
                hasta_id=f"P{i + 1:04d}", hospital=hospital, kat=1, oda_no=f"10{i}",
                ad_soyad="Test Hasta", hasta_turu="Normal", yatis_tanilari="",
                diyabetik_hasta=False, yatis_zamani=now - timedelta(days=1),
            )
            Request.objects.create(
                talep_id=f"T{i + 1:05d}", patient=patient, hospital=hospital, kat=1,
                talep_turu="KAFE", talep_detayi="Çay",
                olusturma_zamani=now - timedelta(hours=2), tamamlanma_zamani=None,
                gecikme_esigi_dk=45,
            )

    def test_login_required(self):
        response = self.client.get(reverse("graph:dashboard"))
        self.assertRedirects(response, f"{reverse('user:login')}?next={reverse('graph:dashboard')}")

    def test_pages_render(self):
        self.client.force_login(self.personnel)
        for name in ("graph:dashboard", "graph:runner", "graph:run_history", "user:profile"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_execute_runs_all_services_and_records_them(self):
        self.client.force_login(self.personnel)
        response = self.client.post(
            reverse("graph:execute"), {"service": ["cafe", "housekeeping", "technical"]}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 3)
        runs = GraphRun.objects.filter(user=self.personnel)
        self.assertEqual(runs.count(), 3)
        self.assertTrue(all(r.status == GraphRun.STATUS_SUCCESS for r in runs))
        cafe = runs.get(service_type="cafe")
        # Mock veride H01 kafe katları eşiği aşıyor.
        self.assertEqual(cafe.decision, "notify")
        self.assertGreater(cafe.notified_count, 0)
        self.assertEqual([s["node"] for s in cafe.payload["steps"]], ["fetch", "calc", "route", "notify"])

    def test_execute_rejects_unknown_service(self):
        self.client.force_login(self.personnel)
        response = self.client.post(reverse("graph:execute"), {"service": ["bogus"]})
        self.assertEqual(response.status_code, 400)

    def test_history_is_scoped_by_role(self):
        mine = GraphRun.objects.create(user=self.personnel, service_type="cafe")
        theirs = GraphRun.objects.create(user=self.other, service_type="cafe")

        self.client.force_login(self.personnel)
        self.assertEqual(self.client.get(reverse("graph:run_detail", args=[mine.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("graph:run_detail", args=[theirs.pk])).status_code, 404)
        history = self.client.get(reverse("graph:run_history"))
        self.assertEqual(history.context["page"].paginator.count, 1)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("graph:run_detail", args=[theirs.pk])).status_code, 200)
        history = self.client.get(reverse("graph:run_history"))
        self.assertEqual(history.context["page"].paginator.count, 2)


class DailyStatsCutoffTests(TestCase):
    """Gün sonu raporu, 18:00'den önce (manuel) çalıştırıldığında gelecekteki
    planlanan bitişlere göre değil, çalıştırıldığı ana göre değerlendirme yapmalı."""

    REPORT_DATE = "2026-11-25"

    @classmethod
    def setUpTestData(cls):
        hospital = Hospital.objects.create(
            hastane_id="H01", hastane_adi="Merkez Hastanesi", kat_sayisi=2, yatak_per_kat=5
        )

        def local(hour, minute=0):
            return timezone.make_aware(datetime(2026, 11, 25, hour, minute))

        talepler = [
            # (oluşturma, planlanan bitiş, eşik dk)
            (local(14, 30), local(16, 30), 45),   # 15:00'da 30 dk'dır bekliyor, 16:30'da bitecek
            (local(14, 50), None, 20),            # 15:00'da 10 dk'dır bekliyor
            (local(13, 0), local(13, 20), 30),    # 13:20'de 20 dk'da tamamlandı
        ]
        for i, (olusturma, tamamlanma, esik) in enumerate(talepler, start=1):
            patient = Patient.objects.create(
                hasta_id=f"P{i:04d}", hospital=hospital, kat=1, oda_no=f"10{i}",
                ad_soyad="Test Hasta", yatis_zamani=local(8),
            )
            Request.objects.create(
                talep_id=f"T{i:05d}", patient=patient, hospital=hospital, kat=1,
                talep_turu="KAFE", olusturma_zamani=olusturma, tamamlanma_zamani=tamamlanma,
                gecikme_esigi_dk=esik,
            )

    def _collect(self, now):
        state = workflow.DailyReportState(report_date=self.REPORT_DATE, cutoff_hour=18)
        with mock.patch.object(workflow, "_now", return_value=pd.Timestamp(now)):
            return workflow.collect_daily_stats(state)["stats"]

    def test_manual_run_before_cutoff_uses_current_time(self):
        stats = self._collect("2026-11-25 15:00")
        kafe = stats["servisler"]["Kafe Talepleri"]

        self.assertEqual(stats["saat"], "15:00")
        self.assertEqual(kafe["toplam"], 3)
        self.assertEqual(kafe["tamamlanan"], 1)   # sadece 13:20'de biten
        self.assertEqual(kafe["bekleyen"], 2)     # 16:30'da bitecek olan henüz bitmedi
        self.assertEqual(kafe["geciken"], 0)      # bekleme süreleri (30, 10 dk) eşiklerin altında

    def test_run_after_cutoff_hour_uses_cutoff_hour(self):
        stats = self._collect("2026-11-30 10:00")   # geçmiş bir günün raporu
        kafe = stats["servisler"]["Kafe Talepleri"]

        self.assertEqual(stats["saat"], "18:00")
        self.assertEqual(kafe["tamamlanan"], 2)   # 16:30'da biten de 18:00 itibarıyla tamamlandı
        self.assertEqual(kafe["bekleyen"], 1)
        self.assertEqual(kafe["geciken"], 2)      # 120 dk > 45 ve 190 dk > 20
