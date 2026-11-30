import os
from pathlib import Path
import pandas as pd 
from django.db.models import F
from django.shortcuts import render
from django.utils import timezone as dj_timezone
from langchain_ollama import ChatOllama
from pydantic import BaseModel
from typing import Literal
from langgraph.graph import StateGraph, START, END
import json
from datetime import date

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

REQUEST_COLUMNS = [
    "talep_turu", "talep_detayi", "hastane_id", "kat", "oda_no", "hasta_id", "diyabetik_hasta",
    "olusturma_zamani", "tamamlanma_zamani", "gecikme_esigi_dk",
]


def load_requests_df() -> pd.DataFrame:
    """Talepleri veritabanından (canlı üretici sürekli ekler) taze olarak okur.

    Not: Artık tek seferlik bir CSV/REQUESTS_DF önbelleği kullanılmıyor; her
    çağrıda güncel veri çekilir, çünkü `generate_live_requests` komutu
    arka planda sürekli yeni talep ekliyor.
    """
    from .models import Request  # Django app registry hazır olmadan import edilmesin diye gecikmeli import

    qs = Request.objects.values(
        "talep_turu", "talep_detayi", "kat", "olusturma_zamani", "tamamlanma_zamani", "gecikme_esigi_dk",
        hastane_id=F("hospital__hastane_id"),
        hasta_id=F("patient__hasta_id"),
        oda_no=F("patient__oda_no"),
        diyabetik_hasta=F("patient__diyabetik_hasta"),
    )
    rows = list(qs)
    if not rows:
        return pd.DataFrame(columns=REQUEST_COLUMNS)

    df = pd.DataFrame(rows)
    for col in ("olusturma_zamani", "tamamlanma_zamani"):
        # pd.notna: dolu/boş karışık kolonda pandas None'ları NaT'ye çevirir ve bool(NaT) True'dur,
        # bu yüzden `if v` yerine NaT'yi de boş sayan pd.notna kullanılıyor.
        df[col] = df[col].apply(lambda v: dj_timezone.localtime(v).replace(tzinfo=None) if pd.notna(v) else pd.NaT)
    return df


def _with_lateness(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """`cutoff` anına göre süre/durum/gecikme bilgisini dinamik olarak hesaplar.

    Talepler artık statik 'sure_dk'/'durum'/'gecikti_mi' kolonlarıyla değil, sadece
    oluşturma/planlanan tamamlanma zamanlarıyla saklanıyor; böylece aynı talep,
    farklı bir "şu an"a göre sorgulandığında (ör. canlı izleme vs. gün sonu raporu)
    doğru şekilde tamamlanmış/bekliyor/gecikmiş sayılabiliyor.
    """
    df = df.copy()
    created = pd.to_datetime(df["olusturma_zamani"])
    planned_done = pd.to_datetime(df["tamamlanma_zamani"])
    done = planned_done.notna() & (planned_done <= cutoff)
    duration_min = (planned_done - created).dt.total_seconds() / 60
    wait_min = duration_min.where(done, (cutoff - created).dt.total_seconds() / 60)
    df["sure_dk"] = wait_min.round(1)
    df["durum"] = done.map({True: "Tamamlandı", False: "Bekliyor"})
    df["gecikti_mi"] = wait_min > df["gecikme_esigi_dk"]
    return df


SERVICE_CONFIG = {
    "cafe":         {"label": "Kafe Talepleri",    "threshold": 0.20, "source": "cafe_requests", "talep_turu": "KAFE"},
    "housekeeping": {"label": "Oda ve Temizlik",   "threshold": 0.20, "source": "hk_requests",   "talep_turu": "TEMIZLIK-ODA"},
    "technical":    {"label": "Teknik Hizmet",     "threshold": 0.20, "source": "tech_requests", "talep_turu": "TEKNIK HIZMETLER"},
}

# The guest state that will be used throughout the graph 
class GuestState(BaseModel):
    service_type: Literal["cafe", "housekeeping", "technical"]
    grouped_requests: dict | None = None   # {hastane_id: {kat: DataFrame}}
    late_requests: dict | None = None      # {hastane_id: {kat: {"latency_percentage": float, "guests": [hasta_id, ...]}}}
    manager_notified: dict | None = None   # {hastane_id: {kat: {hasta_id: bool}}}
    tracking: dict | None = None           # {hastane_id: {kat: {hasta_id: bool}}}
    message: dict | None = None  

def route(state: GuestState) -> Literal["notify", "stop"]:
    th = SERVICE_CONFIG[state.service_type]["threshold"]
    for kat_data in (state.late_requests or {}).values():
        for info in kat_data.values():
            if info["latency_percentage"] / 100 >= th:
                return "notify"   # en az bir hastane+kat eşiği aştıysa tek karar: notify
    return "stop"

def fetch_requests(state: GuestState) -> dict:
    """service_type'a karşılık gelen talep_turu'na göre güncel talepleri DB'den çeker,
    "şu an"a göre gecikme/durum bilgisini hesaplar, ardından hastane_id, sonra kat'a göre gruplar.

    Dönüş: {"grouped_requests": {hastane_id: {kat: DataFrame}}}
    """
    talep_turu = SERVICE_CONFIG[state.service_type]["talep_turu"]
    df = load_requests_df()
    filtered_df = df[df["talep_turu"] == talep_turu]
    filtered_df = _with_lateness(filtered_df, pd.Timestamp.now())

    grouped = {}
    for hastane_id, hastane_df in filtered_df.groupby("hastane_id"):
        grouped[hastane_id] = {
            int(kat): kat_df
            for kat, kat_df in hastane_df.groupby("kat")
        }
    return {"grouped_requests": grouped}

def calc_delay_ratio(state: GuestState):

    late_results = {}
    for hastane_id, kat_data in state.grouped_requests.items():
        for kat, df in kat_data.items():
            late_guests = df[df["gecikti_mi"] == True]
            latency_percentage = round(( len(late_guests) / len(df)) * 100,2)

            late_results.setdefault(hastane_id, {})[int(kat)] = {
                    "latency_percentage": latency_percentage,
                    "guests": late_guests["hasta_id"].tolist(),
                    }
            
            print(f"Hastane: {hastane_id}, Kat: {kat}, Talep gecikme yüzdesi: {latency_percentage}")

    return {"late_requests":late_results}

def notify_manager(state: GuestState) -> dict:
    th = SERVICE_CONFIG[state.service_type]["threshold"]
    manager_notified = {}

    for hastane_id, kat_data in (state.late_requests or {}).items():
        for kat, info in kat_data.items():
            if info["latency_percentage"] / 100 < th:
                continue   # bu hastane+kat eşiği aşmadı, atla
            df = state.grouped_requests[hastane_id][kat]
            for hasta_id in info["guests"]:
                diyabetik = bool(df.loc[df["hasta_id"] == hasta_id, "diyabetik_hasta"].iloc[0])
                manager_notified.setdefault(hastane_id, {}).setdefault(kat, {})[hasta_id] = True
                print(f"Yönetici bilgilendirildi: {hastane_id} - Kat {kat} - Hasta {hasta_id} (Diyabetik: {diyabetik})")
                
    return {"manager_notified": manager_notified}

def stop_tracking(state: GuestState) -> dict:
    tracking = {}
    for hastane_id, kat_data in (state.late_requests or {}).items():
        for kat, info in kat_data.items():
            for hasta_id in info["guests"]:
                tracking.setdefault(hastane_id, {}).setdefault(kat, {})[hasta_id] = False
    return {"tracking": tracking}



# The graph structure
builder = StateGraph(GuestState)
builder.add_node("fetch", fetch_requests)
builder.add_node("calc", calc_delay_ratio)
builder.add_node("notify", notify_manager)
builder.add_node("stop", stop_tracking)

builder.add_edge(START, "fetch")
builder.add_edge("fetch", "calc")
builder.add_conditional_edges("calc", route)
builder.add_edge("notify", END)
builder.add_edge("stop", END)
graph = builder.compile()


# Günlük rapor graph'ı: saat 18:00'a kadar yapılan işleri LLM ile mesaja çevirir.
# Çalıştırma zamanını (18:00) dışarıdaki bir zamanlayıcı belirler: daily_graph.invoke(DailyReportState())
DAILY_REPORT_MODEL = os.environ.get("DAILY_REPORT_MODEL", "qwen2.5-cpu")

DAILY_REPORT_PROMPT = """Sen bir hastane misafir hizmetleri asistanısın.
Sana verilen JSON, belirtilen saate kadar o gün yapılan işlerin özetidir.
Bu veriyi yöneticilere gönderilecek kısa, kibar ve Türkçe bir gün sonu mesajına dönüştür.
Kurallar: Yalnızca JSON'daki rakamları kullan; rakam uydurma, tahmin etme.
Her servis (kafe, oda-temizlik, teknik) için tamamlanan, bekleyen ve geciken sayılarını belirt,
en çok geciken hastane/katı vurgula. En fazla 8 satır; madde işareti kullanabilirsin."""


class DailyReportState(BaseModel):
    report_date: str | None = None   # "YYYY-MM-DD"; None ise bugün
    cutoff_hour: int = 18
    stats: dict | None = None
    report_message: str | None = None


def _now() -> pd.Timestamp:
    """Şu anki yerel zaman (naive). Testlerde sabit bir "şu an" vermek için ayrı fonksiyon."""
    return pd.Timestamp.now()


def collect_daily_stats(state: DailyReportState) -> dict:
    day = pd.Timestamp(state.report_date or date.today().isoformat())
    # Değerlendirme anı: rapor günü cutoff_hour (18:00) ile şu andan hangisi erkense.
    # Böylece 18:00'den önce yapılan manuel çalıştırmalar, henüz gerçekleşmemiş
    # planlanan bitişleri "tamamlandı" saymaz ve bekleme sürelerini 18:00'e kadar şişirmez.
    cutoff = min(day + pd.Timedelta(hours=state.cutoff_hour), _now())

    df = load_requests_df()
    created = pd.to_datetime(df["olusturma_zamani"])
    df = df[(created >= day) & (created <= cutoff)]
    df = _with_lateness(df, cutoff)

    stats = {
        "tarih": str(day.date()),
        "saat": cutoff.strftime("%H:%M"),   # raporun gerçekten hangi saate göre hesaplandığı
        "toplam_talep": len(df),
        "servisler": {},
    }
    for cfg in SERVICE_CONFIG.values():
        sub = df[df["talep_turu"] == cfg["talep_turu"]]
        stats["servisler"][cfg["label"]] = {
            "toplam": len(sub),
            "tamamlanan": int((sub["durum"] == "Tamamlandı").sum()),
            "bekleyen": int((sub["durum"] == "Bekliyor").sum()),
            "geciken": int(sub["gecikti_mi"].sum()),
            "diyabetik_hasta_talebi": int(sub["diyabetik_hasta"].sum()),
        }

    worst = df[df["gecikti_mi"]].groupby(["hastane_id", "kat"]).size().sort_values(ascending=False).head(3)
    stats["en_cok_geciken"] = [{"hastane": h, "kat": int(k), "geciken": int(n)} for (h, k), n in worst.items()]
    return {"stats": stats}


def write_daily_report(state: DailyReportState) -> dict:
    llm = ChatOllama(model=DAILY_REPORT_MODEL, temperature=0.2)
    response = llm.invoke([
        ("system", DAILY_REPORT_PROMPT),
        ("human", json.dumps(state.stats, ensure_ascii=False)),
    ])
    return {"report_message": response.content}


daily_builder = StateGraph(DailyReportState)
daily_builder.add_node("collect_daily", collect_daily_stats)
daily_builder.add_node("daily_report", write_daily_report)
daily_builder.add_edge(START, "collect_daily")
daily_builder.add_edge("collect_daily", "daily_report")
daily_builder.add_edge("daily_report", END)
daily_graph = daily_builder.compile()