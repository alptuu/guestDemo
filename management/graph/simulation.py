"""
Misafir Yönetimi - Canlı Veri Simülasyon Yardımcıları
------------------------------------------------------
`misafir_yonetimi_data/generate_data.py` içindeki tek seferlik/statik üretim
mantığının, sürekli çalışan canlı üreticide (bkz. `graph/management/commands/
generate_live_requests.py`) ve ilk tohumlamada (`seed_live_data.py`) ortak
kullanılan parçası. Burada zaman her zaman çağrı anındaki gerçek saate göre
hesaplanır; sabit bir güne/seed'e bağlı değildir.
"""
import random

TALEP_TURLERI = ["KAFE", "TEMIZLIK-ODA", "TEKNIK HIZMETLER"]
TUR_KISA = {"KAFE": "kafe", "TEMIZLIK-ODA": "temizlik_oda", "TEKNIK HIZMETLER": "teknik"}

GECIKME_ESIGI_DK = {"KAFE": 45, "TEMIZLIK-ODA": 60, "TEKNIK HIZMETLER": 60}
KPI_ALARM_ESIGI = 0.20

# hasta/saat taban oranı; gerçek dakikalık olasılığa çevrilirken /60 yapılır
TABAN_ORAN = {"KAFE": 0.11, "TEMIZLIK-ODA": 0.035, "TEKNIK HIZMETLER": 0.022}
# Normal şartlarda hizmet süresi (dk): (ortalama, std)
HIZMET_SURESI = {"KAFE": (22, 9), "TEMIZLIK-ODA": (32, 12), "TEKNIK HIZMETLER": (38, 15)}

# Gece saatlerinde (23:00-07:00) hastane trafiği belirgin şekilde azalır
GECE_CARPANI = 0.3


def yogunluk(tur, saat):
    """Saatlik talep yoğunluğu çarpanı (0 <= saat < 24, ondalıklı olabilir)."""
    if 23 <= saat or saat < 7:
        gece = GECE_CARPANI
    else:
        gece = 1.0

    if tur == "KAFE":
        if 8 <= saat < 10:
            taban = 1.4
        elif 11.5 <= saat < 14:
            taban = 2.2
        elif 15 <= saat < 17:
            taban = 1.3
        elif 18 <= saat < 20:
            taban = 1.8
        else:
            taban = 0.6
    elif tur == "TEMIZLIK-ODA":
        if 8 <= saat < 12:
            taban = 1.6
        elif 12 <= saat < 18:
            taban = 1.0
        else:
            taban = 0.5
    else:  # TEKNIK HIZMETLER
        taban = 1.0 if 9 <= saat < 18 else 0.5

    return taban * gece


DIYABETIK_TANILAR = (
    "Z83.3 Z13.1 Y42.3 T38.3 P70.2 P70.1 P70.0 O24.9 O24.4 O24.3 O24.2 O24.1 O24.0 "
    "O24 N25.1 N08.3 M14.2 H36.0 H28.0 G63.2 G59.0 E23.2 E15 E14.9 E14.8 E14.7 E14.6 "
    "E14.5 E14.4 E14.3 E14.2 E14.1 E14.0 E14 E13.9 E13.8 E13.7 E13.6 E13.5 E13.4 E13.3 "
    "E13.2 E13.1 E13.0 E12.9 E12.8 E12.7 E12.6 E12.5 E12.4 E12.3 E12.2 E12.1 E12.0 E12 "
    "E11.9 E11.8 E11.7 E11.6 E11.5 E11.4 E11.3 E11.2 E11.1 E11.0 E11 E10.9 E10.8 E10.7 "
    "E10.6 E10.5 E10.4 E10.3 E10.2 E10.1 E10.0 E10"
).split()
SIK_DIYABETIK = ["E11.9", "E11.6", "E10.9", "E11.4", "E14.9", "O24.4", "E11.2"]
DIGER_TANILAR = [
    "I10", "J18.9", "K35.8", "N39.0", "I21.9", "M17.1", "K80.2", "J44.1", "S72.0",
    "I50.0", "C50.9", "K29.7", "R10.4", "A09.9", "I63.9", "N20.0", "J45.9", "Z96.6",
]

ADLAR = ["Ahmet", "Mehmet", "Mustafa", "Ali", "Hüseyin", "Hasan", "İbrahim", "Murat", "Emre",
         "Can", "Fatma", "Ayşe", "Emine", "Hatice", "Zeynep", "Elif", "Merve", "Selin", "Deniz",
         "Gül", "Kemal", "Osman", "Burak", "Ceren", "Esra", "Yusuf", "Ömer", "Sevgi", "Leyla", "Arda"]
SOYADLAR = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Yıldız", "Yıldırım", "Öztürk", "Aydın",
            "Özdemir", "Arslan", "Doğan", "Kılıç", "Aslan", "Çetin", "Kara", "Koç", "Kurt", "Özkan", "Şimşek"]

DETAYLAR = {
    "KAFE": ["Çay", "Türk kahvesi", "Filtre kahve", "Su (0,5 L)", "Meyve suyu", "Tost",
             "Simit", "Ayran", "Bitki çayı", "Kurabiye", "Sandviç", "Çorba"],
    "KAFE_DIYABETIK": ["Şekersiz bitki çayı", "Diyabetik kurabiye", "Şekersiz filtre kahve",
                       "Su (0,5 L)", "Ayran", "Tam buğday sandviç"],
    "TEMIZLIK-ODA": ["Oda temizliği", "Banyo temizliği", "Çarşaf değişimi", "Havlu talebi",
                     "Çöp boşaltma", "Ekstra battaniye", "Yastık talebi", "Refakatçi koltuğu hazırlığı"],
    "TEKNIK HIZMETLER": ["TV çalışmıyor", "Klima arızası", "Aydınlatma arızası", "Musluk damlatıyor",
                         "Hasta yatağı ayar arızası", "Priz çalışmıyor", "Wi-Fi bağlantı sorunu",
                         "Hemşire çağrı butonu arızası", "Kapı kilidi sorunu"],
}

# Hastane bazlı yoğunlaşma senaryoları: (talep_turu, başlangıç_saat, bitiş_saat, çarpan)
HASTANE_SENARYOLARI = {
    "H01": [("KAFE", 11.5, 14.0, 2.6), ("KAFE", 18.0, 19.5, 2.0)],
    "H02": [("TEKNIK HIZMETLER", 13.0, 17.0, 2.4)],
    "H03": [("TEMIZLIK-ODA", 9.0, 11.0, 2.2)],
}

HASTANELER_SEED = [
    {"hastane_id": "H01", "hastane_adi": "Merkez Hastanesi", "kat_sayisi": 5, "yatak_per_kat": 24, "doluluk": 0.85},
    {"hastane_id": "H02", "hastane_adi": "Kuzey Hastanesi", "kat_sayisi": 4, "yatak_per_kat": 20, "doluluk": 0.80},
    {"hastane_id": "H03", "hastane_adi": "Sahil Hastanesi", "kat_sayisi": 3, "yatak_per_kat": 18, "doluluk": 0.75},
]

MUDURLER_SEED = [
    {"hastane_id": "H01", "rol": "Destek Hizmetleri Müdürü", "ad_soyad": "Ayşe Demir",
     "eposta": "ayse.demir@ornek-hastane.test", "telefon": "+90 555 000 0101"},
    {"hastane_id": "H02", "rol": "Destek Hizmetleri Müdürü", "ad_soyad": "Mehmet Kaya",
     "eposta": "mehmet.kaya@ornek-hastane.test", "telefon": "+90 555 000 0202"},
    {"hastane_id": "H03", "rol": "Destek Hizmetleri Müdürü", "ad_soyad": "Zeynep Arslan",
     "eposta": "zeynep.arslan@ornek-hastane.test", "telefon": "+90 555 000 0303"},
]


def saat_ondalik(dt):
    return dt.hour + dt.minute / 60 + dt.second / 3600


def rastgele_tanilar(diyabetik):
    tanilar = random.sample(DIGER_TANILAR, k=random.randint(1, 2))
    if diyabetik:
        tanilar.insert(0, random.choice(SIK_DIYABETIK) if random.random() < 0.8 else random.choice(DIYABETIK_TANILAR))
    return ";".join(tanilar)


def rastgele_ad_soyad():
    return f"{random.choice(ADLAR)} {random.choice(SOYADLAR)}"


def hizmet_suresi(hastane_id, tur, olusturma, hasta_turu):
    """Talebin ne kadar süreceğini (dk) hesaplar; hastaneye özgü yoğunlaşma
    senaryolarını ve VIP önceliğini (daha hızlı hizmet) hesaba katar."""
    ort, std = HIZMET_SURESI[tur]
    carpan = 1.0
    s = saat_ondalik(olusturma)
    for (y_tur, bas, bit, kat) in HASTANE_SENARYOLARI.get(hastane_id, []):
        if y_tur == tur and bas <= s < bit:
            carpan = kat
    if hasta_turu == "VIP":
        carpan *= 0.75
    sure = max(4, random.gauss(ort * carpan, std * carpan))
    if random.random() < 0.005:  # küçük olasılıkla "unutulmuş" talep
        sure += random.uniform(40, 120)
    return sure


def talep_detayi_sec(tur, diyabetik):
    if tur == "KAFE" and diyabetik:
        return random.choice(DETAYLAR["KAFE_DIYABETIK"])
    return random.choice(DETAYLAR[tur])
