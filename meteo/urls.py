from django.urls import path
from . import views

urlpatterns = [
    path("", views.index),
    path("upload_cities/", views.upload_cities),
    path("forecast/", views.forecast),
    path("export_csv/", views.export_csv),
    path("export_ics/", views.export_ics),
    path("export_pdf/", views.export_pdf),
    path("save_chart/", views.save_chart_png),
    path("settings/get/", views.get_settings_view),
    path("settings/save/", views.save_settings_view),
]