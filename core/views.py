from django.shortcuts import render

from rest_framework.response import Response
from rest_framework.views import APIView


class AuthStatusView(APIView):
    def get(self, request):
        return Response(
            {
                'auth': True,
                'tenant_id': getattr(request, 'tenant_id', None),
                'claims': getattr(request.user, 'claims', request.auth),
            }
        )