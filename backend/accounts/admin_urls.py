from django.urls import path

from . import admin_views

urlpatterns = [
    path("overview/", admin_views.AdminOverviewView.as_view()),
    path("organizations/", admin_views.AdminOrganizationListView.as_view()),
]
