from django.urls import path

from .views import (
    RefreshSessionView,
    SignInView,
    SignOutView,
    SignUpView,
    ResetPasswordView,
    UserView,
    VerifyOtpView,
)

urlpatterns = [
    path('auth/signup/', SignUpView.as_view(), name='auth-signup'),
    path('auth/signin/', SignInView.as_view(), name='auth-signin'),
    path('auth/signout/', SignOutView.as_view(), name='auth-signout'),
    path('auth/reset-password/', ResetPasswordView.as_view(), name='auth-reset-password'),
    path('auth/verify-otp/', VerifyOtpView.as_view(), name='auth-verify-otp'),
    path('auth/refresh/', RefreshSessionView.as_view(), name='auth-refresh'),
    path('auth/user/', UserView.as_view(), name='auth-user'),
]