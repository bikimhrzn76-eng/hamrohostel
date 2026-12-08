from datetime import timedelta

from django.db.models import Count, Prefetch, Q
from django.db.models.functions import Lower
from django.utils import timezone
from rest_framework.generics import ListAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Organization, User
from .permissions import IsSuperAdmin
from .serializers import AdminOrganizationSerializer

ORDERINGS = {"newest": "-created_at", "oldest": "created_at", "name": "name"}


class AdminPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50


class AdminOverviewView(APIView):
    permission_classes = [IsSuperAdmin]

    def get(self, request):
        now = timezone.now()
        orgs = Organization.objects.all()
        return Response({
            "hostels": orgs.count(),
            "hostels_7d": orgs.filter(created_at__gte=now - timedelta(days=7)).count(),
            "hostels_30d": orgs.filter(created_at__gte=now - timedelta(days=30)).count(),
            "cities": orgs.annotate(c=Lower("city")).values("c").distinct().count(),
            "users": User.objects.exclude(role=User.Role.SUPER_ADMIN).count(),
        })


class AdminOrganizationListView(ListAPIView):
    permission_classes = [IsSuperAdmin]
    serializer_class = AdminOrganizationSerializer
    pagination_class = AdminPagination

    def get_queryset(self):
        params = self.request.query_params
        qs = Organization.objects.all()
        q = params.get("q", "").strip()
        if q:
            member_orgs = User.objects.filter(
                Q(full_name__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q)
            ).values("organization_id")
            qs = qs.filter(Q(name__icontains=q) | Q(city__icontains=q) | Q(pk__in=member_orgs))
        owners = Prefetch("users", queryset=User.objects.filter(role=User.Role.OWNER), to_attr="owners")
        return (
            qs.annotate(member_count=Count("users"))
            .prefetch_related(owners)
            .order_by(ORDERINGS.get(params.get("ordering"), "-created_at"), "id")
        )
