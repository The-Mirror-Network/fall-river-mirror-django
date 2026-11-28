from django.contrib import admin
from django.urls import include, path

from api.router import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/_allauth/", include("allauth.headless.urls")),
    path("api/", api.urls),
]
