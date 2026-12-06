from django.urls import path

from . import views

app_name = "jobs"

urlpatterns = [
    path("", views.home, name="home"),
    path("buscar/", views.search, name="search"),
    path("pesquisa/<int:history_id>/status/", views.search_status, name="search_status"),
    path("status/<int:job_id>/<str:status>/", views.update_status, name="update_status"),
]
