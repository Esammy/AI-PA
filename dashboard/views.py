"""
Dashboard API views.
Provides endpoints for dashboard statistics and activity feeds.
"""
import logging
from datetime import timedelta
from django.utils import timezone
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status

from tenancy.mixins import TenantMemberRequiredMixin
from tenancy.models import CalendarEvent, Tenant, Conversation, ROLE_BOSS_ASSISTANT

logger = logging.getLogger(__name__)


class DashboardStatsView(TenantMemberRequiredMixin, APIView):
    """
    Get dashboard statistics.
    Calculates real-time stats from the database.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Return dashboard statistics."""
        # Get tenant from request (set by authentication middleware)
        tenant = getattr(request, 'tenant', None)
        
        if not tenant:
            # Try to get tenant from tenant_user
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user:
                tenant = tenant_user.tenant
        
        if not tenant:
            return Response(
                {'error': 'Tenant not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        now = timezone.now()
        week_start = now - timedelta(days=now.weekday())  # Start of this week (Monday)
        week_end = week_start + timedelta(days=7)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = today_start + timedelta(days=1)
        
        # Count meetings this week
        # Use for_tenant() for proper tenant scoping
        meetings_this_week = CalendarEvent.objects.for_tenant(tenant).filter(
            start_at__gte=week_start,
            start_at__lt=week_end,
            status__in=[CalendarEvent.STATUS_SCHEDULED, CalendarEvent.STATUS_COMPLETED]
        ).count()
        
        # Count upcoming meetings today
        upcoming_today = CalendarEvent.objects.for_tenant(tenant).filter(
            start_at__gte=now,
            start_at__lt=today_end,
            status=CalendarEvent.STATUS_SCHEDULED
        ).count()
        
        # Count pending meeting requests (scheduled but not completed)
        # This could be meetings without confirmed attendees or awaiting responses
        pending_requests = CalendarEvent.objects.for_tenant(tenant).filter(
            start_at__gte=now,
            status=CalendarEvent.STATUS_SCHEDULED
        ).count()
        
        stats = {
            'meetings_this_week': meetings_this_week,
            'upcoming_today': upcoming_today,
            'pending_requests': pending_requests,
        }
        
        logger.info(f"Dashboard stats for tenant {tenant.slug}: {stats}")
        return Response(stats)


class DashboardActivityView(TenantMemberRequiredMixin, APIView):
    """
    Get recent activity (bookings and chats).
    Fetches recent calendar events as activity.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Return recent activity."""
        # Get tenant from request
        tenant = getattr(request, 'tenant', None)
        
        if not tenant:
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user:
                tenant = tenant_user.tenant
        
        if not tenant:
            return Response(
                {'error': 'Tenant not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        now = timezone.now()
        
        # Get recent bookings (calendar events created in last 7 days)
        # Use for_tenant() for proper tenant scoping
        recent_events = CalendarEvent.objects.for_tenant(tenant).filter(
            created_at__gte=now - timedelta(days=7)
        ).order_by('-created_at')[:10]
        
        bookings = []
        for event in recent_events:
            # Extract contact info from attendees
            contact_name = "Unknown"
            contact_email = ""
            
            if event.attendees and isinstance(event.attendees, list) and len(event.attendees) > 0:
                first_attendee = event.attendees[0]
                if isinstance(first_attendee, dict):
                    contact_name = first_attendee.get('name', first_attendee.get('email', 'Unknown'))
                    contact_email = first_attendee.get('email', '')
                elif isinstance(first_attendee, str):
                    contact_email = first_attendee
                    contact_name = first_attendee.split('@')[0] if '@' in first_attendee else first_attendee
            
            bookings.append({
                'id': str(event.id),
                'contact_name': contact_name,
                'contact_email': contact_email,
                'meeting_time': event.start_at.isoformat(),
                'meeting_title': event.title,
            })
        
        # TODO: Implement chat history tracking
        # For now, return empty chats array
        # Future: Create ChatMessage model and track public chat conversations
        chats = []
        
        activity = {
            'bookings': bookings,
            'chats': chats,
        }
        
        logger.info(f"Dashboard activity for tenant {tenant.slug}: {len(bookings)} bookings")
        return Response(activity)


class ConversationHistoryView(TenantMemberRequiredMixin, APIView):
    """
    Get list of user's boss chat conversations.
    Returns most recent 50 conversations.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Return list of conversations."""
        # Get tenant from request
        tenant = getattr(request, 'tenant', None)
        
        if not tenant:
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user:
                tenant = tenant_user.tenant
        
        if not tenant:
            return Response(
                {'error': 'Tenant not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get boss assistant conversations (not public chat)
        # Sort by starred first, then by occurred_at
        # Use for_tenant() for proper tenant scoping
        conversations = Conversation.objects.for_tenant(tenant).filter(
            agent_role=ROLE_BOSS_ASSISTANT
        ).order_by('-is_starred', '-occurred_at')[:50]
        
        conversation_list = []
        for conv in conversations:
            # Calculate message count
            message_count = len(conv.messages) if conv.messages and isinstance(conv.messages, list) else 0
            
            # Get preview (first user message or last topic)
            preview = conv.last_topic or conv.subject or "New conversation"
            if message_count > 0 and conv.messages:
                # Try to get first user message as preview
                for msg in conv.messages:
                    if isinstance(msg, dict) and msg.get('role') == 'user':
                        preview = msg.get('content', '')[:100]  # First 100 chars
                        break
            
            conversation_list.append({
                'id': str(conv.id),
                'subject': conv.subject or 'Untitled Conversation',
                'preview': preview,
                'last_topic': conv.last_topic,
                'occurred_at': conv.occurred_at.isoformat(),
                'message_count': message_count,
                'sentiment': conv.sentiment,
                'is_starred': conv.is_starred,
            })
        
        logger.info(f"Returning {len(conversation_list)} conversations for tenant {tenant.slug}")
        return Response(conversation_list)


class ConversationDetailView(TenantMemberRequiredMixin, APIView):
    """
    Get full conversation with all messages.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, conversation_id):
        """Return full conversation details."""
        # Get tenant from request
        tenant = getattr(request, 'tenant', None)
        
        if not tenant:
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user:
                tenant = tenant_user.tenant
        
        if not tenant:
            return Response(
                {'error': 'Tenant not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get conversation using for_tenant() for proper tenant scoping
        conversation = get_object_or_404(
            Conversation.objects.for_tenant(tenant),
            id=conversation_id
        )
        
        logger.info(f"Loading conversation {conversation_id} for tenant {tenant.slug}")
        
        return Response({
            'id': str(conversation.id),
            'subject': conversation.subject,
            'messages': conversation.messages or [],
            'transcript': conversation.transcript,
            'last_topic': conversation.last_topic,
            'occurred_at': conversation.occurred_at.isoformat(),
            'sentiment': conversation.sentiment,
            'urgency_level': conversation.urgency_level,
        })
    
    def delete(self, request, conversation_id):
        """Delete a conversation."""
        # Get tenant from request
        tenant = getattr(request, 'tenant', None)
        
        if not tenant:
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user:
                tenant = tenant_user.tenant
        
        if not tenant:
            return Response(
                {'error': 'Tenant not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get conversation using for_tenant() for proper tenant scoping
        conversation = get_object_or_404(
            Conversation.objects.for_tenant(tenant),
            id=conversation_id
        )
        
        logger.info(f"Deleting conversation {conversation_id} for tenant {tenant.slug}")
        
        # Delete the conversation
        conversation.delete()
        
        return Response(
            {'success': True, 'message': 'Conversation deleted successfully'},
            status=status.HTTP_200_OK
        )
    
    def patch(self, request, conversation_id):
        """Update conversation (rename, star/unstar)."""
        # Get tenant from request
        tenant = getattr(request, 'tenant', None)
        
        if not tenant:
            tenant_user = getattr(request, 'tenant_user', None)
            if tenant_user:
                tenant = tenant_user.tenant
        
        if not tenant:
            return Response(
                {'error': 'Tenant not found'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Get conversation using for_tenant() for proper tenant scoping
        conversation = get_object_or_404(
            Conversation.objects.for_tenant(tenant),
            id=conversation_id
        )
        
        # Update fields
        if 'subject' in request.data:
            conversation.subject = str(request.data.get('subject') or '')[:255]  # Limit to 255 chars
        
        if 'is_starred' in request.data:
            conversation.is_starred = bool(request.data['is_starred'])
        
        conversation.save(update_fields=['subject', 'is_starred'])
        
        logger.info(f"Updated conversation {conversation_id} for tenant {tenant.slug}")
        
        return Response({
            'success': True,
            'id': str(conversation.id),
            'subject': conversation.subject,
            'is_starred': conversation.is_starred,
        }, status=status.HTTP_200_OK)