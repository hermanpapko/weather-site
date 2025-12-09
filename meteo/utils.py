import json, os, csv, requests
from datetime import datetime, date, timedelta
from dataclasses import dataclass
from typing import List, Dict, Any, Optional

SETTINGS_FILE = os.path.join(os.path.dirname(__file__), "settings.json")
CACHE_FILE = os.path.join(os.path.dirname(__file__), "cache.json")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


@dataclass
class City:
    id: str
    name: str
    lat: float
    lon: float


@dataclass
class HourRecord:
    dt: datetime
    temp: float
    precip: float
    wind: float


# ---- JSON helpers ----

def load_json(path, default):
    if os.path.exists(path):
        try:
            return json.load(open(path, encoding="utf-8"))
        except:
            return default
    return default


def save_json(path, data):
    json.dump(data, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)


settings = load_json(SETTINGS_FILE, {
    "default_city_id": None,
    "alert_thresholds": {
        "max_wind": 8.0,
        "max_precip": 0.0,
        "min_temp": 5.0,
        "max_temp": 28.0
    },
    "language": "pl",
    "theme": "light",
    # Ścieżka do czcionki TTF z obsługą polskich znaków (opcjonalnie).
    # Jeśli pusta, spróbujemy wykryć popularne czcionki systemowe.
    "pdf_font_path": None
})

cache = load_json(CACHE_FILE, {})


def build_cache_key(city: City, day: date):
    return f"{city.lat},{city.lon},{day.isoformat()}"


# ---- CSV import ----

def import_cities_from_csv(file) -> List[City]:
    """Importuje miasta z pliku CSV (id;name;lat;lon) z walidacją współrzędnych.
    Dozwolone zakresy: lat ∈ [-90,90], lon ∈ [-180,180]. Błędne wiersze są pomijane.
    """
    if not file:
        return []

    # Obsługa polskiego separatora i średników
    content = file.read()
    if isinstance(content, bytes):
        content = content.decode(errors="ignore")
    reader = csv.DictReader(content.splitlines(), delimiter=";")

    result: List[City] = []
    for row in reader:
        try:
            lat = float(str(row.get("lat", "")).replace(",", "."))
            lon = float(str(row.get("lon", "")).replace(",", "."))
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                continue
            cid = str(row.get("id", "")).strip()
            name = str(row.get("name", "")).strip()
            if not cid or not name:
                continue
            result.append(City(id=cid, name=name, lat=lat, lon=lon))
        except Exception:
            # Wiersz błędny — ignorujemy.
            continue
    return result


# ---- Open-Meteo ----

def fetch_open_meteo(city: City, day: date):
    """Pobiera dane z Open‑Meteo z obsługą cache i błędów (timeout, rate‑limit).
    Zwraca: (records, summary, meta)
    meta: {offline: bool, message: str}
    """
    key = build_cache_key(city, day)
    params = {
        "latitude": city.lat,
        "longitude": city.lon,
        "hourly": "temperature_2m,precipitation,windspeed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,windspeed_10m_max",
        "timezone": "auto",
        "start_date": day.isoformat(),
        "end_date": day.isoformat()
    }

    meta = {"offline": False, "message": ""}

    try:
        resp = requests.get(OPEN_METEO_URL, params=params, timeout=8)
        if resp.status_code == 429:
            # Limit zapytań — spróbujemy użyć cache
            meta["message"] = "Przekroczono limit zapytań API (429). Użyto danych z cache, jeśli dostępne."
            raise RuntimeError("rate_limit")
        resp.raise_for_status()
        data = resp.json()
        cache[key] = {"timestamp": datetime.now().isoformat(), "data": data}
        save_json(CACHE_FILE, cache)
    except Exception:
        # Offline lub błąd API — fallback do cache
        if key not in cache:
            raise RuntimeError("Brak internetu / błąd API i brak cache.")
        data = cache[key]["data"]
        meta["offline"] = True
        if not meta["message"]:
            meta["message"] = "Tryb offline — użyto danych z cache."

    hourly = data["hourly"]
    records: List[HourRecord] = []

    for t, temp, prec, wind in zip(
            hourly["time"],
            hourly["temperature_2m"],
            hourly["precipitation"],
            hourly["windspeed_10m"]
    ):
        dt = datetime.fromisoformat(t)
        records.append(
            HourRecord(
                dt=dt,
                temp=float(temp),
                precip=float(prec),
                wind=float(wind)
            )
        )

    summary = {
        "t_max": data["daily"]["temperature_2m_max"][0],
        "t_min": data["daily"]["temperature_2m_min"][0],
        "prec_sum": data["daily"]["precipitation_sum"][0],
        "wind_max": data["daily"]["windspeed_10m_max"][0],
    }

    return records, summary, meta


# ---- Eksporty / generatorzy ----

def build_csv_export(city: City, day: date, records: List[HourRecord]) -> bytes:
    """Buduje CSV (godzina;temp;opad;wiatr) dla wybranego dnia i miasta."""
    lines = ["godzina;temp;opad;wiatr"]
    for r in records:
        hhmm = r.dt.strftime("%H:%M")
        lines.append(f"{hhmm};{r.temp:.1f};{r.precip:.2f};{r.wind:.1f}")
    text = "\n".join(lines) + "\n"
    return text.encode("utf-8")


def generate_ics(city: City, day: date, records: List[HourRecord]) -> bytes:
    """Generuje prosty plik ICS (VEVENT na każdą godzinę) dla rekordów spełniających warunki."""
    def dtstamp_str(dt: datetime):
        return dt.strftime("%Y%m%dT%H%M%S")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Meteo Planner//weather-site//PL"
    ]
    for r in records:
        dtstart = r.dt
        dtend = r.dt + timedelta(hours=1)
        summary = f"Plan dnia: {city.name} {r.temp:.0f}°C wiatr {r.wind:.1f}m/s opad {r.precip:.1f}mm"
        uid = f"{city.id}-{dtstamp_str(dtstart)}@weather-site"
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART:{dtstamp_str(dtstart)}",
            f"DTEND:{dtstamp_str(dtend)}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:Pogoda sprzyjająca — {city.name}",
            "END:VEVENT"
        ]

    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def generate_pdf(city: City, day: date, records: List[HourRecord], chart_path: Optional[str] = None) -> bytes:
    """Generuje prosty PDF z tabelą godzin i opcjonalnym wykresem PNG.
    Wymaga biblioteki reportlab. Jeśli nie jest dostępna, rzuca ImportError.
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas as rl_canvas
        from reportlab.lib.units import cm
        from reportlab.lib import colors
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except Exception as e:
        raise ImportError("reportlab not installed")

    width, height = A4
    from io import BytesIO
    buf = BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)

    # --- Rejestracja czcionki z obsługą polskich znaków ---
    def find_unicode_font_path() -> Optional[str]:
        # 1) Ustawienie z settings.json
        p = settings.get("pdf_font_path")
        if p and os.path.exists(p):
            return p
        # 2) Próba znalezienia popularnych czcionek systemowych
        candidate_names = [
            "DejaVuSans.ttf",
            "DejaVuSansCondensed.ttf",
            "NotoSans-Regular.ttf",
            "LiberationSans-Regular.ttf",
            "FreeSans.ttf",
            "ArialUnicodeMS.ttf",
            "Arial Unicode.ttf",
            "Arial.ttf",
        ]
        dirs = [
            os.path.join(os.path.dirname(__file__), "static", "fonts"),
            "/usr/share/fonts",
            "/usr/local/share/fonts",
            "/Library/Fonts",
            "/System/Library/Fonts",
            os.path.expanduser("~/Library/Fonts"),
            os.path.expanduser("~/.fonts"),
        ]
        for d in dirs:
            try:
                for name in candidate_names:
                    path = os.path.join(d, name)
                    if os.path.exists(path):
                        return path
            except Exception:
                continue
        return None

    def transliterate_pl(s: str) -> str:
        repl = {
            "ą": "a", "ć": "c", "ę": "e", "ł": "l", "ń": "n",
            "ó": "o", "ś": "s", "ź": "z", "ż": "z",
            "Ą": "A", "Ć": "C", "Ę": "E", "Ł": "L", "Ń": "N",
            "Ó": "O", "Ś": "S", "Ź": "Z", "Ż": "Z",
            "—": "-"  # em dash -> minus
        }
        return "".join(repl.get(ch, ch) for ch in s)

    font_name = "WS_DejaVu"
    unicode_font_ok = False
    font_path = find_unicode_font_path()
    if font_path:
        try:
            pdfmetrics.registerFont(TTFont(font_name, font_path))
            unicode_font_ok = True
        except Exception:
            unicode_font_ok = False

    def use_font(size: int, bold: bool = False):
        # Bold nie zawsze dostępny — na potrzeby prostego raportu używamy tej samej rodziny
        if unicode_font_ok:
            c.setFont(font_name, size)
        else:
            # Fallback do wbudowanej Helvetica (może nie mieć PL znaków)
            c.setFont("Helvetica-Bold" if bold else "Helvetica", size)

    # Nagłówek
    use_font(16, bold=True)
    header_text = f"Plan dnia — {city.name} — {day.isoformat()}"
    if not unicode_font_ok:
        header_text = transliterate_pl(header_text)
    c.drawString(2*cm, height - 2*cm, header_text)

    y = height - 3*cm

    # Opcjonalny wykres
    if chart_path and os.path.exists(chart_path):
        try:
            c.drawImage(chart_path, 2*cm, y - 8*cm, width=16*cm, height=6*cm, preserveAspectRatio=True, mask='auto')
            y -= 8.5*cm
        except Exception:
            pass

    # Tabela nagłówki
    use_font(10, bold=True)
    h1, h2, h3, h4 = "Godzina", "Temp [°C]", "Opad [mm]", "Wiatr [m/s]"
    if not unicode_font_ok:
        h1, h2, h3, h4 = map(transliterate_pl, [h1, h2, h3, h4])
    c.drawString(2*cm, y, h1)
    c.drawString(6*cm, y, h2)
    c.drawString(10*cm, y, h3)
    c.drawString(14*cm, y, h4)
    y -= 0.5*cm
    c.setLineWidth(0.5)
    c.line(2*cm, y, 19*cm, y)
    y -= 0.3*cm

    use_font(10)
    for r in records:
        if y < 2*cm:
            c.showPage()
            y = height - 3*cm
            use_font(10, bold=True)
            h1, h2, h3, h4 = "Godzina", "Temp [°C]", "Opad [mm]", "Wiatr [m/s]"
            if not unicode_font_ok:
                h1, h2, h3, h4 = map(transliterate_pl, [h1, h2, h3, h4])
            c.drawString(2*cm, y, h1)
            c.drawString(6*cm, y, h2)
            c.drawString(10*cm, y, h3)
            c.drawString(14*cm, y, h4)
            y -= 0.8*cm
            use_font(10)
        c.drawString(2*cm, y, r.dt.strftime("%H:%M"))
        c.drawRightString(8*cm, y, f"{r.temp:.1f}")
        c.drawRightString(12*cm, y, f"{r.precip:.2f}")
        c.drawRightString(18*cm, y, f"{r.wind:.1f}")
        y -= 0.5*cm

    c.showPage()
    c.save()
    return buf.getvalue()