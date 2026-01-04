from django.urls import path

from .views import (
    RefreshSessionView,
    SignInView,
    SignOutView,
    SignUpView,
    ResetPasswordView,
    UserView,
    VerifyOtpView,
    LoginPageView,
    SignupPageView,
)

urlpatterns = [
    # API endpoints
    path('auth/signup/', SignUpView.as_view(), name='auth-signup'),
    path('auth/signin/', SignInView.as_view(), name='auth-signin'),
    path('auth/signout/', SignOutView.as_view(), name='auth-signout'),
    path('auth/reset-password/', ResetPasswordView.as_view(), name='auth-reset-password'),
    path('auth/verify-otp/', VerifyOtpView.as_view(), name='auth-verify-otp'),
    path('auth/refresh/', RefreshSessionView.as_view(), name='auth-refresh'),
    path('auth/user/', UserView.as_view(), name='auth-user'),
    
    # Web pages (Phase 5)
    path('login/', LoginPageView.as_view(), name='login'),
    path('signup/', SignupPageView.as_view(), name='signup'),
]