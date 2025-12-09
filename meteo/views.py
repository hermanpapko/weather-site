from django.shortcuts import render
from django.http import JsonResponse, HttpResponse
from datetime import date, datetime
import base64, os, json
from .utils import (
    import_cities_from_csv,
    fetch_open_meteo,
    City,
    build_csv_export,
    generate_ics,
    generate_pdf,
    settings as app_settings,
    save_json,
    SETTINGS_FILE,
)


def index(request):
    return render(request, "index.html")


def upload_cities(request):
    file = request.FILES.get("file")
    cities = import_cities_from_csv(file)
    return JsonResponse({"cities": [c.__dict__ for c in cities]})


def forecast(request):
    city = City(
        id=request.POST["id"],
        name=request.POST["name"],
        lat=float(request.POST["lat"]),
        lon=float(request.POST["lon"])
    )

    day = date.fromisoformat(request.POST["date_str"])
    records, summary, meta = fetch_open_meteo(city, day)

    # Filtrowanie
    try:
        h_from = int(request.POST.get("hour_from", 0))
        h_to = int(request.POST.get("hour_to", 23))
    except ValueError:
        h_from, h_to = 0, 23

    precip_mode = request.POST.get("precip", "any")  # any | no | yes
    try:
        wind_max = float(request.POST.get("wind_max", 999.0))
    except ValueError:
        wind_max = 999.0

    filtered = []
    for r in records:
        h = r.dt.hour
        if not (h_from <= h <= h_to):
            continue
        if precip_mode == "no" and r.precip > 0:
            continue
        if precip_mode == "yes" and r.precip <= 0:
            continue
        if r.wind > wind_max:
            continue
        filtered.append(r)

    # Sortowanie
    sort_by = request.POST.get("sort_by", "hour_asc")
    if sort_by == "temp_asc":
        filtered.sort(key=lambda x: x.temp)
    elif sort_by == "temp_desc":
        filtered.sort(key=lambda x: x.temp, reverse=True)
    elif sort_by == "hour_desc":
        filtered.sort(key=lambda x: x.dt, reverse=True)
    else:
        filtered.sort(key=lambda x: x.dt)

    return JsonResponse({
        "records": [
            {
                "dt": r.dt.isoformat(),
                "temp": r.temp,
                "precip": r.precip,
                "wind": r.wind
            } for r in filtered
        ],
        "summary": summary,
        "meta": meta
    })


def export_csv(request):
    """Eksportuje plan_pogoda.csv dla tych samych parametrów co forecast."""
    city = City(
        id=request.GET["id"],
        name=request.GET["name"],
        lat=float(request.GET["lat"]),
        lon=float(request.GET["lon"])
    )
    day = date.fromisoformat(request.GET["date_str"])
    records, summary, _ = fetch_open_meteo(city, day)

    # zastosuj te same filtry
    h_from = int(request.GET.get("hour_from", 0))
    h_to = int(request.GET.get("hour_to", 23))
    precip_mode = request.GET.get("precip", "any")
    wind_max = float(request.GET.get("wind_max", 999.0))
    sort_by = request.GET.get("sort_by", "hour_asc")

    # filtracja/sort
    recs = []
    for r in records:
        h = r.dt.hour
        if not (h_from <= h <= h_to):
            continue
        if precip_mode == "no" and r.precip > 0:
            continue
        if precip_mode == "yes" and r.precip <= 0:
            continue
        if r.wind > wind_max:
            continue
        recs.append(r)

    if sort_by == "temp_asc":
        recs.sort(key=lambda x: x.temp)
    elif sort_by == "temp_desc":
        recs.sort(key=lambda x: x.temp, reverse=True)
    elif sort_by == "hour_desc":
        recs.sort(key=lambda x: x.dt, reverse=True)
    else:
        recs.sort(key=lambda x: x.dt)

    csv_bytes = build_csv_export(city, day, recs)
    resp = HttpResponse(csv_bytes, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f"attachment; filename=plan_pogoda_{city.name}_{day.isoformat()}.csv"
    return resp


def export_ics(request):
    """Generuje plik ICS dla godzin spełniających filtry (sprzyjająca pogoda)."""
    city = City(
        id=request.GET["id"],
        name=request.GET["name"],
        lat=float(request.GET["lat"]),
        lon=float(request.GET["lon"])
    )
    day = date.fromisoformat(request.GET["date_str"])
    records, summary, _ = fetch_open_meteo(city, day)

    h_from = int(request.GET.get("hour_from", 0))
    h_to = int(request.GET.get("hour_to", 23))
    precip_mode = request.GET.get("precip", "no")  # domyślnie brak opadu
    wind_max = float(request.GET.get("wind_max", 8.0))

    good = []
    for r in records:
        h = r.dt.hour
        if not (h_from <= h <= h_to):
            continue
        if precip_mode == "no" and r.precip > 0:
            continue
        if precip_mode == "yes" and r.precip <= 0:
            continue
        if r.wind > wind_max:
            continue
        good.append(r)

    ics_bytes = generate_ics(city, day, good)
    resp = HttpResponse(ics_bytes, content_type="text/calendar; charset=utf-8")
    resp["Content-Disposition"] = f"attachment; filename=plan_{city.name}_{day.isoformat()}.ics"
    return resp


def save_chart_png(request):
    """Przyjmuje dataURL (image/png) i zapisuje plik do static/charts; zwraca URL."""
    data_url = request.POST.get("data_url")
    if not data_url or not data_url.startswith("data:image/png;base64,"):
        return JsonResponse({"ok": False, "error": "Brak lub błędny dataURL"}, status=400)

    b64 = data_url.split(",", 1)[1]
    try:
        img_bytes = base64.b64decode(b64)
    except Exception:
        return JsonResponse({"ok": False, "error": "Nie udało się zdekodować"}, status=400)

    charts_dir = os.path.join(os.path.dirname(__file__), "static", "charts")
    os.makedirs(charts_dir, exist_ok=True)
    fname = f"chart_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    path = os.path.join(charts_dir, fname)
    with open(path, "wb") as f:
        f.write(img_bytes)

    return JsonResponse({"ok": True, "url": f"/static/charts/{fname}"})


def get_settings_view(request):
    """Zwraca settings.json."""
    return JsonResponse(app_settings)


def save_settings_view(request):
    """Zapisuje settings.json (JSON w body lub pola formularza)."""
    payload = {}
    try:
        if request.body:
            payload = json.loads(request.body.decode("utf-8"))
    except Exception:
        payload = {}
    if not payload:
        payload = {k: v for k, v in request.POST.items()}

    if not isinstance(payload, dict):
        return JsonResponse({"ok": False, "error": "Błędny format"}, status=400)

    # Prosta aktualizacja kluczy najwyższego poziomu
    for k, v in payload.items():
        app_settings[k] = v

    save_json(SETTINGS_FILE, app_settings)
    return JsonResponse({"ok": True, "settings": app_settings})


def export_pdf(request):
    """Generuje PDF (tabela + opcjonalny wykres przesłany jako dataURL)."""
    # Parametry jak w CSV/ICS
    city = City(
        id=request.POST.get("id"),
        name=request.POST.get("name"),
        lat=float(request.POST.get("lat")),
        lon=float(request.POST.get("lon"))
    )
    day = date.fromisoformat(request.POST.get("date_str"))
    records, _, _ = fetch_open_meteo(city, day)

    # Filtry
    h_from = int(request.POST.get("hour_from", 0))
    h_to = int(request.POST.get("hour_to", 23))
    precip_mode = request.POST.get("precip", "any")
    wind_max = float(request.POST.get("wind_max", 999.0))
    sort_by = request.POST.get("sort_by", "hour_asc")

    recs = []
    for r in records:
        h = r.dt.hour
        if not (h_from <= h <= h_to):
            continue
        if precip_mode == "no" and r.precip > 0:
            continue
        if precip_mode == "yes" and r.precip <= 0:
            continue
        if r.wind > wind_max:
            continue
        recs.append(r)

    if sort_by == "temp_asc":
        recs.sort(key=lambda x: x.temp)
    elif sort_by == "temp_desc":
        recs.sort(key=lambda x: x.temp, reverse=True)
    elif sort_by == "hour_desc":
        recs.sort(key=lambda x: x.dt, reverse=True)
    else:
        recs.sort(key=lambda x: x.dt)

    # Obsługa opcjonalnego obrazu wykresu
    chart_path = None
    data_url = request.POST.get("chart_data_url")
    if data_url and data_url.startswith("data:image/png;base64,"):
        try:
            b64 = data_url.split(",", 1)[1]
            img_bytes = base64.b64decode(b64)
            charts_dir = os.path.join(os.path.dirname(__file__), "static", "charts")
            os.makedirs(charts_dir, exist_ok=True)
            fname = f"chart_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            chart_path = os.path.join(charts_dir, fname)
            with open(chart_path, "wb") as f:
                f.write(img_bytes)
        except Exception:
            chart_path = None

    try:
        pdf_bytes = generate_pdf(city, day, recs, chart_path)
    except ImportError:
        return JsonResponse({"ok": False, "error": "Biblioteka reportlab nie jest zainstalowana."}, status=501)

    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f"attachment; filename=plan_dnia_{city.name}_{day.isoformat()}.pdf"
    return resp