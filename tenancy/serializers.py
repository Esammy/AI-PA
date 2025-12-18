"""
Serializers for tenancy app.
"""
from rest_framework import serializers
from core.input_validation import (
    MAX_CUSTOM_INSTRUCTIONS_LENGTH,
    MAX_JSON_FIELD_SIZE,
    validate_json_field_size,
)

from .models import AgentConfig, CapabilityPolicy, ROLE_CHOICES, ROLE_BOSS_ASSISTANT


class AgentConfigSerializer(serializers.ModelSerializer):
    """Serializer for AgentConfig model."""

    tenant_id = serializers.UUIDField(source='tenant.id', read_only=True)
    tenant_name = serializers.CharField(source='tenant.name', read_only=True)
    agent_role = serializers.ChoiceField(choices=ROLE_CHOICES, default=ROLE_BOSS_ASSISTANT)

    class Meta:
        model = AgentConfig
        fields = [
            'id',
            'tenant_id',
            'tenant_name',
            'agent_role',
            'persona_name',
            'persona_description',
            'tone',
            'language_style',
            'greeting_message',
            'response_style',
            'custom_instructions',
            'chat_agent_config',
            'calendar_agent_config',
            'email_agent_config',
            'is_active',
            'metadata',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at', 'tenant_id', 'tenant_name']

    def validate_custom_instructions(self, value):
        """Validate custom instructions length."""
        if value and len(value) > MAX_CUSTOM_INSTRUCTIONS_LENGTH:
            raise serializers.ValidationError(
                f"Custom instructions too long (max {MAX_CUSTOM_INSTRUCTIONS_LENGTH} characters)"
            )
        return value
    
    def validate_persona_description(self, value):
        """Validate persona description length."""
        if value and len(value) > 5000:
            raise serializers.ValidationError("Persona description too long (max 5,000 characters)")
        return value
    
    def validate_response_style(self, value):
        """Validate response_style JSON size."""
        if value:
            validate_json_field_size(value, max_size=10000)  # 10KB
        return value
    
    def validate_chat_agent_config(self, value):
        """Validate chat_agent_config JSON size."""
        if value:
            validate_json_field_size(value, max_size=50000)  # 50KB
        return value
    
    def validate_calendar_agent_config(self, value):
        """Validate calendar_agent_config JSON size."""
        if value:
            validate_json_field_size(value, max_size=50000)  # 50KB
        return value
    
    def validate_email_agent_config(self, value):
        """Validate email_agent_config JSON size."""
        if value:
            validate_json_field_size(value, max_size=50000)  # 50KB
        return value
    
    def create(self, validated_data):
        """Create agent config for the tenant."""
        tenant = self.context['request'].tenant
        validated_data['tenant'] = tenant
        return super().create(validated_data)


class AgentConfigUpdateSerializer(serializers.ModelSerializer):
    """Serializer for partial updates to AgentConfig."""

    class Meta:
        model = AgentConfig
        fields = [
            'agent_role',
            'persona_name',
            'persona_description',
            'tone',
            'language_style',
            'greeting_message',
            'response_style',
            'custom_instructions',
            'chat_agent_config',
            'calendar_agent_config',
            'email_agent_config',
            'is_active',
            'metadata',
        ]


class CapabilityPolicySerializer(serializers.ModelSerializer):
    """Serializer for CapabilityPolicy per role."""

    tenant_id = serializers.UUIDField(source='tenant.id', read_only=True)
    tenant_name = serializers.CharField(source='tenant.name', read_only=True)

    class Meta:
        model = CapabilityPolicy
        fields = [
            'id',
            'tenant_id',
            'tenant_name',
            'agent_role',
            'allowed_tools',
            'redaction_rules',
            'context_max_tokens',
            'llm_temperature_override',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'tenant_id', 'tenant_name', 'created_at', 'updated_at']

    def validate_allowed_tools(self, value):
        """Validate allowed_tools list size."""
        if value and len(value) > 100:
            raise serializers.ValidationError("Too many allowed tools (max 100)")
        return value
    
    def validate_redaction_rules(self, value):
        """Validate redaction_rules JSON size."""
        if value:
            validate_json_field_size(value, max_size=10000)  # 10KB
        return value
    
    def create(self, validated_data):
        tenant = self.context['request'].tenant
        validated_data['tenant'] = tenant
        return super().create(validated_data)

