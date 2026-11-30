"""
Twilio WhatsApp webhook handler for incoming messages.
"""
import logging
import requests
import tempfile
import os
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.utils import timezone
from twilio.request_validator import RequestValidator
from django.conf import settings

from tenancy.models import Conversation, Tenant, WebhookLog, ROLE_BOSS_ASSISTANT
from agents.langgraph.graph import create_boss_chat_graph
from agents.langgraph.state import initialize_state
from services.notifications import WhatsAppService

logger = logging.getLogger(__name__)


def verify_twilio_signature(request):
    """
    Verify request is from Twilio.
    
    Returns:
        bool: True if signature is valid
    """
    auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', '') or ''
    if not auth_token:
        # Fail closed: an empty token cannot authenticate anything.
        logger.error("TWILIO_AUTH_TOKEN is not configured; rejecting webhook")
        return False
    try:
        validator = RequestValidator(auth_token)
        
        signature = request.META.get('HTTP_X_TWILIO_SIGNATURE', '')
        url = request.build_absolute_uri()
        post_params = {key: value for key, value in request.POST.items()}
        
        return validator.validate(url, post_params, signature)
    except Exception as e:
        logger.error(f"Signature verification error: {e}")
        return False


@csrf_exempt
@require_POST
def whatsapp_webhook(request):
    """
    Handle incoming WhatsApp messages from Twilio.
    
    Twilio sends POST with:
    - From: whatsapp:+1234567890 (sender)
    - To: whatsapp:+14155238886 (your number)
    - Body: message text
    - MessageSid: unique message ID
    - NumMedia: number of media files (0 for text)
    """
    
    try:
        # Verify request is from Twilio. Only an explicit opt-out (for local
        # testing) skips this - never DEBUG alone, which is often left on.
        if getattr(settings, 'TWILIO_VALIDATE_SIGNATURE', True):
            if not verify_twilio_signature(request):
                logger.warning("Invalid Twilio signature")
                return HttpResponse("Invalid signature", status=403)
        
        # Extract message data
        from_number = request.POST.get('From', '').replace('whatsapp:', '').strip()
        to_number = request.POST.get('To', '').replace('whatsapp:', '').strip()
        message_body = request.POST.get('Body', '')
        message_sid = request.POST.get('MessageSid', '')
        num_media = int(request.POST.get('NumMedia', 0))
        profile_name = request.POST.get('ProfileName', 'User')
        our_number = (getattr(settings, 'TWILIO_WHATSAPP_FROM', '') or '').replace('whatsapp:', '').strip()
        if from_number == our_number:
            return HttpResponse("OK", status=200)
        if not from_number:
            return HttpResponse("OK", status=200)
        # Twilio retries a webhook it timed out on (~15s) with the same
        # MessageSid. Processing runs the LLM graph synchronously, so without
        # this the user gets duplicate replies and duplicate actions.
        if message_sid:
            from django.core.cache import cache
            if not cache.add(f"twilio:msg:{message_sid}", 1, timeout=3600):
                logger.info(f"Duplicate Twilio delivery {message_sid}; skipping")
                return HttpResponse("OK", status=200)
        logger.info(f"WhatsApp message from {from_number} ({profile_name}): {message_body}")
        tenant = get_tenant_for_whatsapp(to_number, from_number)

        # If no tenant found, check for registration command or send instructions
        if not tenant:
            if message_body.strip().lower().startswith('register '):
                return handle_registration(request, from_number, message_body, profile_name)
            if message_body.strip().lower().startswith('verify '):
                return handle_registration_verification(from_number, message_body)
            whatsapp_service = WhatsAppService()
            whatsapp_service.send_message(
                to_number=from_number,
                message=(
                    "Welcome to AI-PA!\n\n"
                    "To get started, please register your WhatsApp number:\n\n"
                    "Send: register [your-email]\n"
                    "Example: register john@example.com\n\n"
                    "Or sign up with your phone number on the app."
                )
            )
            return HttpResponse("OK", status=200)

        # Log webhook with tenant
        webhook_log = WebhookLog.objects.create(
            tenant=tenant,
            source='whatsapp_twilio',
            event_type='message_received',
            payload=dict(request.POST),
            status=WebhookLog.STATUS_RECEIVED
        )
        
        # Handle voice messages
        if num_media > 0:
            media_url = request.POST.get('MediaUrl0', '')
            media_type = request.POST.get('MediaContentType0', '')
            
            logger.info(f"Media received: {media_type} from {media_url}")
            
            if 'audio' in media_type:
                # Transcribe voice message
                transcribed_text = transcribe_voice_message(media_url)
                if transcribed_text:
                    message_body = transcribed_text
                    logger.info(f"Transcribed voice: {message_body}")
                else:
                    message_body = "[Voice message - transcription failed]"
            else:
                message_body = f"[{media_type} file received - not yet supported]"
        
        # Find or create conversation
        conversation, created = Conversation.objects.get_or_create(
            tenant=tenant,
            channel=Conversation.CHANNEL_WHATSAPP,
            whatsapp_phone_number=from_number,
            defaults={
                'agent_role': ROLE_BOSS_ASSISTANT,
                'messages': [],
                'subject': f"WhatsApp chat with {profile_name}",
            }
        )
        
        if created:
            logger.info(f"Created new WhatsApp conversation for {from_number}")
        
        # Add user message to conversation
        conversation.messages.append({
            'role': 'user',
            'content': message_body,
            'timestamp': timezone.now().isoformat(),
            'message_sid': message_sid,
            'profile_name': profile_name,
        })
        conversation.occurred_at = timezone.now()
        conversation.save()
        
        # Process with LangGraph
        response_text = process_with_langgraph(
            tenant=tenant,
            conversation=conversation,
            user_message=message_body
        )
        
        # Send response via WhatsApp
        whatsapp_service = WhatsAppService()
        result = whatsapp_service.send_message(
            to_number=from_number,
            message=response_text
        )
        
        # Add assistant response to conversation
        conversation.messages.append({
            'role': 'assistant',
            'content': response_text,
            'timestamp': timezone.now().isoformat(),
            'message_sid': result.get('message_id'),
        })
        conversation.save()
        
        # Update webhook log
        webhook_log.status = WebhookLog.STATUS_PROCESSED
        webhook_log.response_status = 200
        webhook_log.save()
        
        logger.info(f"WhatsApp response sent to {from_number}")
        
        # Twilio expects empty 200 response
        return HttpResponse("OK", status=200)
    
    except Exception as e:
        logger.error(f"Error handling WhatsApp webhook: {e}", exc_info=True)
        if 'webhook_log' in locals():
            webhook_log.status = WebhookLog.STATUS_FAILED
            webhook_log.error = str(e)
            webhook_log.save()
        return HttpResponse("Error", status=500)


def get_tenant_for_whatsapp(whatsapp_number: str, from_number: str = None):
    """
    Get tenant for WhatsApp number by looking up phone in TenantUser.

    Lookup strategy:
    1. Try exact phone match
    2. Try last 10 digits match (handles different formats)
    3. Return None if not found
    """
    if not from_number:
        return None

    from tenancy.models import TenantUser

    # Clean phone number
    clean_number = from_number.replace('whatsapp:', '').replace('+', '').replace(' ', '').strip()
    phone_with_plus = from_number.replace('whatsapp:', '').strip()

    # Exact matches only (with and without the leading +). A suffix match on
    # the last 10 digits could route messages to a different person in
    # another country; .get() raised MultipleObjectsReturned (500 on every
    # message) when one number existed in several tenants.
    candidates = {phone_with_plus, clean_number, '+' + clean_number}
    matches = list(
        TenantUser.objects.filter(phone_number__in=candidates, is_active=True)
        .exclude(phone_number='')
        .select_related('tenant')[:2]
    )
    if len(matches) > 1:
        logger.warning(f"Phone {from_number} is registered to multiple tenant users; refusing to guess")
        return None
    if matches:
        logger.info(f"Found tenant for {from_number}: {matches[0].tenant.name}")
        return matches[0].tenant

    logger.warning(f"No tenant found for phone {from_number}")
    return None


def handle_registration(request, from_number: str, message_body: str, profile_name: str):
    """
    Handle WhatsApp registration command.

    User sends: "register john@example.com"
    System links phone to tenant and confirms.
    """
    from tenancy.models import TenantUser

    # Extract email from message (remove "register " prefix)
    email = message_body[9:].strip().lower()

    if not email or '@' not in email:
        whatsapp_service = WhatsAppService()
        whatsapp_service.send_message(
            to_number=from_number,
            message="Invalid format. Please use: register your-email@example.com"
        )
        return HttpResponse("OK", status=200)

    # Never link on the email claim alone: anyone could otherwise attach their
    # phone to someone else's account and act as them. Email a one-time code
    # to the account address and only link after "verify <code>" from this
    # same phone number.
    import secrets
    from django.core.cache import cache
    from django.core.mail import send_mail

    whatsapp_service = WhatsAppService()
    tenant_user = TenantUser.objects.filter(email=email, is_active=True).first()
    if tenant_user:
        code = f"{secrets.randbelow(1_000_000):06d}"
        cache.set(
            _registration_cache_key(from_number),
            {"tenant_user_id": str(tenant_user.pk), "code": code, "attempts": 0},
            timeout=600,
        )
        try:
            send_mail(
                subject="Your WhatsApp verification code",
                message=(
                    f"Your AI-PA WhatsApp verification code is {code}.\n\n"
                    "It expires in 10 minutes. If you did not request this, ignore this email."
                ),
                from_email=None,
                recipient_list=[tenant_user.email],
            )
        except Exception as e:
            logger.error(f"Failed to send WhatsApp verification email: {e}", exc_info=True)

    # Same reply whether or not the email exists (no account enumeration).
    whatsapp_service.send_message(
        to_number=from_number,
        message=(
            "If that email belongs to an account, we've sent it a 6-digit code.\n\n"
            "Reply here with: verify [code]"
        ),
    )
    return HttpResponse("OK", status=200)


def _registration_cache_key(from_number: str) -> str:
    return "wa_register:" + from_number.replace('whatsapp:', '').strip()


def handle_registration_verification(from_number: str, message_body: str):
    """Complete WhatsApp registration with the code emailed by handle_registration."""
    from django.core.cache import cache
    from tenancy.models import TenantUser

    whatsapp_service = WhatsAppService()
    key = _registration_cache_key(from_number)
    pending = cache.get(key)
    code = message_body.strip()[7:].strip()

    if not pending:
        whatsapp_service.send_message(
            to_number=from_number,
            message="No pending registration. Send: register your-email@example.com",
        )
        return HttpResponse("OK", status=200)

    if code != pending["code"]:
        pending["attempts"] += 1
        if pending["attempts"] >= 5:
            cache.delete(key)
        else:
            cache.set(key, pending, timeout=600)
        whatsapp_service.send_message(to_number=from_number, message="Invalid code. Please try again.")
        return HttpResponse("OK", status=200)

    cache.delete(key)
    tenant_user = TenantUser.objects.filter(pk=pending["tenant_user_id"], is_active=True).select_related('tenant').first()
    if not tenant_user:
        whatsapp_service.send_message(to_number=from_number, message="Registration failed. Please try again.")
        return HttpResponse("OK", status=200)

    tenant_user.phone_number = from_number.replace('whatsapp:', '').strip()
    tenant_user.save(update_fields=['phone_number'])
    logger.info(f"Registered phone {from_number} to tenant {tenant_user.tenant.name}")
    whatsapp_service.send_message(
        to_number=from_number,
        message=(
            f"Registration successful!\n\n"
            f"You're now connected to: {tenant_user.tenant.name}\n\n"
            f"How can I help you today?"
        ),
    )
    return HttpResponse("OK", status=200)


def process_with_langgraph(tenant, conversation, user_message: str) -> str:
    """
    Process message with LangGraph multi-agent system.
    
    This connects WhatsApp messages to your existing boss chat agent,
    giving users full access to calendar, meetings, transcripts, etc.
    
    Args:
        tenant: Tenant object
        conversation: Conversation object
        user_message: User's message text
    
    Returns:
        AI assistant's response text
    """
    try:
        # Create LangGraph workflow
        graph = create_boss_chat_graph(tenant)
        
        # Prepare state using same pattern as web app (required: agent_outputs, metadata)
        initial_state = initialize_state(
            user_message=user_message,
            conversation_id=str(conversation.id),
            tenant=tenant,
        )
        initial_state["metadata"]["channel"] = "whatsapp"
        initial_state["metadata"]["phone_number"] = conversation.whatsapp_phone_number or ""
        
        # Execute workflow
        logger.info(f"Processing WhatsApp message with LangGraph for tenant {tenant.name}")
        final_state = graph.run(initial_state)
        
        # Extract response
        response = final_state.get('final_response', 
                                   'I apologize, but I encountered an error processing your request.')
        
        logger.info(f"LangGraph response: {response[:100]}...")
        return response
    
    except Exception as e:
        logger.error(f"LangGraph processing error: {e}", exc_info=True)
        return "I apologize, but I'm having trouble processing your request right now. Please try again in a moment."


def transcribe_voice_message(media_url: str) -> str:
    """
    Download and transcribe voice message from Twilio.
    
    Args:
        media_url: Twilio media URL
    
    Returns:
        Transcribed text or None if failed
    """
    try:
        logger.info(f"Transcribing voice message from {media_url}")
        
        # Download audio from Twilio
        auth = (settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        response = requests.get(media_url, auth=auth, timeout=30)
        response.raise_for_status()
        
        # Save temporarily
        with tempfile.NamedTemporaryFile(suffix='.ogg', delete=False) as f:
            f.write(response.content)
            audio_path = f.name
        
        # Transcribe with AssemblyAI
        import assemblyai as aai
        aai.settings.api_key = settings.ASSEMBLYAI_API_KEY
        
        transcriber = aai.Transcriber()
        transcript = transcriber.transcribe(audio_path)
        
        # Clean up temp file
        os.unlink(audio_path)
        
        if transcript.text:
            logger.info(f"Transcription successful: {transcript.text}")
            return transcript.text
        else:
            logger.warning("Transcription returned empty text")
            return None
    
    except Exception as e:
        logger.error(f"Voice transcription error: {e}", exc_info=True)
        return None
