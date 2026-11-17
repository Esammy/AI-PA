# accounts/serializers.py
from dataclasses import dataclass

from rest_framework import serializers

from django.conf import settings

from tenancy.models import Tenant


class SignUpSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=6)
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    company_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    desired_slug = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=Tenant.MAX_SLUG_LENGTH,
    )
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=20)
    metadata = serializers.DictField(required=False)

    def validate_desired_slug(self, value: str) -> str:
        if not value:
            return ''

        sanitized = Tenant.sanitize_slug(value)
        if not sanitized:
            raise serializers.ValidationError(
                'Slug must contain lowercase letters, numbers, or single hyphens.'
            )

        reserved = set(getattr(settings, 'RESERVED_SUBDOMAINS', []))
        if sanitized in reserved:
            raise serializers.ValidationError('This slug is reserved. Please choose another.')

        return sanitized


class SignInSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class SignOutSerializer(serializers.Serializer):
    refresh_token = serializers.CharField(required=False, allow_blank=True)


class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()


class VerifyOtpSerializer(serializers.Serializer):
    email = serializers.EmailField()
    token = serializers.CharField()
    type = serializers.ChoiceField(choices=('recovery', 'signup'))


class RefreshSessionSerializer(serializers.Serializer):
    refresh_token = serializers.CharField()


class UpdateUserSerializer(serializers.Serializer):
    email = serializers.EmailField(required=False)
    password = serializers.CharField(required=False, min_length=6, write_only=True)
    metadata = serializers.DictField(required=False)
    phone = serializers.CharField(required=False)
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=20)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError('Provide at least one field to update.')
        return attrs


class DeleteUserSerializer(serializers.Serializer):
    hard_delete = serializers.BooleanField(default=False)