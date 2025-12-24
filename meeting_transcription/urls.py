from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import WSTokenView, MeetingViewSet

router = DefaultRouter()
router.register(r'meetings', MeetingViewSet, basename='meeting')

urlpatterns = [
    path('ws-token/', WSTokenView.as_view(), name='ws-token'),
    path('', include(router.urls)),
]
