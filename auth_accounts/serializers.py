# accounts/serializers.py
from dataclasses import dataclass

from rest_framework import serializers


class SignUpSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=6)
    metadata = serializers.DictField(required=False)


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

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError('Provide at least one field to update.')
        return attrs


class DeleteUserSerializer(serializers.Serializer):
    hard_delete = serializers.BooleanField(default=False)