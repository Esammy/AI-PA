"""
Serializers for tenancy app.
"""
from rest_framework import serializers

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

    def create(self, validated_data):
        tenant = self.context['request'].tenant
        validated_data['tenant'] = tenant
        return super().create(validated_data)

