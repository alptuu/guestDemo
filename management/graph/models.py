from django.conf import settings
from django.db import models


class Hospital(models.Model):
    hastane_id = models.CharField(max_length=10, unique=True)
    hastane_adi = models.CharField(max_length=120)
    kat_sayisi = models.PositiveSmallIntegerField()
    yatak_per_kat = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["hastane_id"]

    def __str__(self):
        return f"{self.hastane_id} - {self.hastane_adi}"


class Manager(models.Model):
    hospital = models.OneToOneField(Hospital, on_delete=models.CASCADE, related_name="manager")
    rol = models.CharField(max_length=80)
    ad_soyad = models.CharField(max_length=120)
    eposta = models.EmailField()
    telefon = models.CharField(max_length=30)

    def __str__(self):
        return self.ad_soyad


class Patient(models.Model):
    HASTA_TURU_CHOICES = [("Normal", "Normal"), ("VIP", "VIP")]

    hasta_id = models.CharField(max_length=10, unique=True)
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="patients")
    kat = models.PositiveSmallIntegerField()
    oda_no = models.CharField(max_length=10)
    ad_soyad = models.CharField(max_length=120)
    hasta_turu = models.CharField(max_length=10, choices=HASTA_TURU_CHOICES, default="Normal")
    yatis_tanilari = models.CharField(max_length=255, blank=True)
    diyabetik_hasta = models.BooleanField(default=False)
    yatis_zamani = models.DateTimeField()
    taburcu_zamani = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["hospital_id", "kat", "oda_no"]

    def __str__(self):
        return f"{self.hasta_id} ({self.hospital_id} kat {self.kat})"

    def aktif_mi(self, zaman):
        return self.yatis_zamani <= zaman and (self.taburcu_zamani is None or self.taburcu_zamani > zaman)


class Request(models.Model):
    TALEP_TURU_CHOICES = [
        ("KAFE", "Kafe"),
        ("TEMIZLIK-ODA", "Oda ve Temizlik"),
        ("TEKNIK HIZMETLER", "Teknik Hizmetler"),
    ]

    talep_id = models.CharField(max_length=20, unique=True)
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="requests")
    hospital = models.ForeignKey(Hospital, on_delete=models.CASCADE, related_name="requests")
    kat = models.PositiveSmallIntegerField()
    talep_turu = models.CharField(max_length=20, choices=TALEP_TURU_CHOICES)
    talep_detayi = models.CharField(max_length=120, blank=True)
    olusturma_zamani = models.DateTimeField()
    tamamlanma_zamani = models.DateTimeField(null=True, blank=True)  # planlanan/gerçek bitiş
    gecikme_esigi_dk = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["-olusturma_zamani"]
        indexes = [
            models.Index(fields=["talep_turu", "olusturma_zamani"]),
            models.Index(fields=["hospital", "kat"]),
        ]

    def __str__(self):
        return f"{self.talep_id} - {self.talep_turu}"


class GraphRun(models.Model):
    STATUS_SUCCESS = "success"
    STATUS_ERROR = "error"
    STATUS_CHOICES = [(STATUS_SUCCESS, "Başarılı"), (STATUS_ERROR, "Hata")]

    DECISION_CHOICES = [("notify", "Yönetici bilgilendirildi"), ("stop", "Takip durduruldu")]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="graph_runs",
    )
    service_type = models.CharField(max_length=20)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_SUCCESS)
    decision = models.CharField(max_length=10, blank=True, choices=DECISION_CHOICES)
    duration_ms = models.FloatField(default=0)
    breached_floors = models.PositiveIntegerField(default=0)
    notified_count = models.PositiveIntegerField(default=0)
    payload = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"#{self.pk} {self.service_label} ({self.created_at:%d.%m.%Y %H:%M})"

    @property
    def service_label(self):
        from .workflow import SERVICE_CONFIG

        return SERVICE_CONFIG.get(self.service_type, {}).get("label", self.service_type)


class DailyReportRun(models.Model):
    STATUS_SUCCESS = "success"
    STATUS_ERROR = "error"
    STATUS_CHOICES = [(STATUS_SUCCESS, "Başarılı"), (STATUS_ERROR, "Hata")]

    TRIGGER_SCHEDULED = "scheduled"
    TRIGGER_MANUAL = "manual"
    TRIGGER_CHOICES = [(TRIGGER_SCHEDULED, "Zamanlanmış (18:00)"), (TRIGGER_MANUAL, "Manuel")]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="daily_report_runs",
    )
    trigger = models.CharField(max_length=10, choices=TRIGGER_CHOICES, default=TRIGGER_MANUAL)
    report_date = models.DateField()
    cutoff_hour = models.PositiveSmallIntegerField(default=18)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_SUCCESS)
    duration_ms = models.FloatField(default=0)
    stats = models.JSONField(default=dict, blank=True)
    report_message = models.TextField(blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"#{self.pk} Günlük rapor {self.report_date} ({self.created_at:%d.%m.%Y %H:%M})"

