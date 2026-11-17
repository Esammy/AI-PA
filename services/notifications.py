"""
Notification services for sending messages via various channels.

Supports: WhatsApp (Twilio), Slack, Telegram, SMS (Twilio)
"""
import logging
from typing import Dict, Any, Optional

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


class WhatsAppService:
    """
    WhatsApp notification service using Twilio API.
    
    Requires:
    - TWILIO_ACCOUNT_SID
    - TWILIO_AUTH_TOKEN
    - TWILIO_WHATSAPP_FROM (e.g., 'whatsapp:+14155238886')
    """
    
    def __init__(self):
        """Initialize WhatsApp service with Twilio credentials."""
        self.account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', None)
        self.auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', None)
        self.from_number = getattr(settings, 'TWILIO_WHATSAPP_FROM', None)
        
        if not all([self.account_sid, self.auth_token, self.from_number]):
            logger.warning("WhatsApp service not fully configured. Check Twilio settings.")
    
    def send_message(self, to_number: str, message: str) -> Dict[str, Any]:
        """
        Send WhatsApp message via Twilio.
        
        Args:
            to_number: Recipient WhatsApp number (format: 'whatsapp:+1234567890')
            message: Message text
        
        Returns:
            Result dictionary with success status
        """
        if not all([self.account_sid, self.auth_token, self.from_number]):
            return {
                "success": False,
                "error": "WhatsApp service not configured",
            }
        
        # Ensure number has whatsapp: prefix
        if not to_number.startswith('whatsapp:'):
            to_number = f'whatsapp:{to_number}'
        
        try:
            from twilio.rest import Client
            
            client = Client(self.account_sid, self.auth_token)
            create_kwargs = {
                "from_": self.from_number,
                "body": message,
                "to": to_number,
            }
            status_callback = getattr(settings, "TWILIO_STATUS_CALLBACK", None)
            if status_callback and isinstance(status_callback, str) and status_callback.strip().lower().startswith(("http://", "https://")):
                create_kwargs["status_callback"] = status_callback.strip()
            message_obj = client.messages.create(**create_kwargs)
            
            logger.info(f"WhatsApp message sent: SID={message_obj.sid}")
            
            return {
                "success": True,
                "message_sid": message_obj.sid,
                "status": message_obj.status,
            }
            
        except ImportError:
            logger.error("Twilio library not installed. Install with: pip install twilio")
            return {
                "success": False,
                "error": "Twilio library not installed",
            }
        except Exception as e:
            logger.error(f"Failed to send WhatsApp message: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }


class SlackService:
    """
    Slack notification service using Webhooks or API.
    
    Requires:
    - SLACK_WEBHOOK_URL (for webhook method) OR
    - SLACK_BOT_TOKEN (for API method)
    """
    
    def __init__(self):
        """Initialize Slack service."""
        self.webhook_url = getattr(settings, 'SLACK_WEBHOOK_URL', None)
        self.bot_token = getattr(settings, 'SLACK_BOT_TOKEN', None)
        
        if not (self.webhook_url or self.bot_token):
            logger.warning("Slack service not configured. Set SLACK_WEBHOOK_URL or SLACK_BOT_TOKEN.")
    
    def send_message(
        self,
        message: str,
        channel: Optional[str] = None,
        username: str = "AI Assistant",
        icon_emoji: str = ":robot_face:"
    ) -> Dict[str, Any]:
        """
        Send Slack message via webhook or API.
        
        Args:
            message: Message text
            channel: Slack channel (required for API method)
            username: Bot username
            icon_emoji: Bot icon emoji
        
        Returns:
            Result dictionary with success status
        """
        if self.webhook_url:
            return self._send_via_webhook(message, username, icon_emoji)
        elif self.bot_token and channel:
            return self._send_via_api(message, channel)
        else:
            return {
                "success": False,
                "error": "Slack not configured or channel not specified",
            }
    
    def _send_via_webhook(self, message: str, username: str, icon_emoji: str) -> Dict[str, Any]:
        """Send message via Slack webhook."""
        try:
            payload = {
                "text": message,
                "username": username,
                "icon_emoji": icon_emoji,
            }
            
            response = requests.post(
                self.webhook_url,
                json=payload,
                timeout=10
            )
            
            if response.status_code == 200:
                logger.info("Slack message sent via webhook")
                return {
                    "success": True,
                    "method": "webhook",
                }
            else:
                logger.error(f"Slack webhook failed: {response.status_code} - {response.text}")
                return {
                    "success": False,
                    "error": f"Webhook returned {response.status_code}",
                }
                
        except Exception as e:
            logger.error(f"Failed to send Slack webhook: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }
    
    def _send_via_api(self, message: str, channel: str) -> Dict[str, Any]:
        """Send message via Slack API."""
        try:
            from slack_sdk import WebClient
            from slack_sdk.errors import SlackApiError
            
            client = WebClient(token=self.bot_token)
            
            response = client.chat_postMessage(
                channel=channel,
                text=message
            )
            
            logger.info(f"Slack message sent via API: {response['ts']}")
            
            return {
                "success": True,
                "method": "api",
                "timestamp": response['ts'],
            }
            
        except ImportError:
            logger.error("Slack SDK not installed. Install with: pip install slack-sdk")
            return {
                "success": False,
                "error": "Slack SDK not installed",
            }
        except Exception as e:
            logger.error(f"Failed to send Slack API message: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }


class TelegramService:
    """
    Telegram notification service using Bot API.
    
    Requires:
    - TELEGRAM_BOT_TOKEN
    """
    
    def __init__(self):
        """Initialize Telegram service."""
        self.bot_token = getattr(settings, 'TELEGRAM_BOT_TOKEN', None)
        
        if not self.bot_token:
            logger.warning("Telegram service not configured. Set TELEGRAM_BOT_TOKEN.")
    
    def send_message(
        self,
        chat_id: str,
        message: str,
        parse_mode: str = "Markdown"
    ) -> Dict[str, Any]:
        """
        Send Telegram message via Bot API.
        
        Args:
            chat_id: Telegram chat ID
            message: Message text
            parse_mode: Parse mode (Markdown or HTML)
        
        Returns:
            Result dictionary with success status
        """
        if not self.bot_token:
            return {
                "success": False,
                "error": "Telegram bot token not configured",
            }
        
        try:
            url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            
            payload = {
                "chat_id": chat_id,
                "text": message,
                "parse_mode": parse_mode,
            }
            
            response = requests.post(url, json=payload, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                logger.info(f"Telegram message sent: message_id={data['result']['message_id']}")
                return {
                    "success": True,
                    "message_id": data['result']['message_id'],
                }
            else:
                logger.error(f"Telegram API failed: {response.status_code} - {response.text}")
                return {
                    "success": False,
                    "error": f"API returned {response.status_code}",
                }
                
        except Exception as e:
            logger.error(f"Failed to send Telegram message: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }
    
    def get_updates(self, offset: Optional[int] = None) -> Dict[str, Any]:
        """
        Get updates from Telegram (for getting chat_id).
        
        Args:
            offset: Update offset
        
        Returns:
            Updates data
        """
        if not self.bot_token:
            return {
                "success": False,
                "error": "Telegram bot token not configured",
            }
        
        try:
            url = f"https://api.telegram.org/bot{self.bot_token}/getUpdates"
            params = {}
            if offset:
                params['offset'] = offset
            
            response = requests.get(url, params=params, timeout=10)
            
            if response.status_code == 200:
                return response.json()
            else:
                return {
                    "success": False,
                    "error": f"API returned {response.status_code}",
                }
                
        except Exception as e:
            logger.error(f"Failed to get Telegram updates: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }


class SMSService:
    """
    SMS notification service using Twilio.
    
    Requires:
    - TWILIO_ACCOUNT_SID
    - TWILIO_AUTH_TOKEN
    - TWILIO_PHONE_FROM
    """
    
    def __init__(self):
        """Initialize SMS service with Twilio credentials."""
        self.account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', None)
        self.auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', None)
        self.from_number = getattr(settings, 'TWILIO_PHONE_FROM', None)
        
        if not all([self.account_sid, self.auth_token, self.from_number]):
            logger.warning("SMS service not fully configured. Check Twilio settings.")
    
    def send_message(self, to_number: str, message: str) -> Dict[str, Any]:
        """
        Send SMS via Twilio.
        
        Args:
            to_number: Recipient phone number (E.164 format: +1234567890)
            message: Message text (max 160 chars recommended)
        
        Returns:
            Result dictionary with success status
        """
        if not all([self.account_sid, self.auth_token, self.from_number]):
            return {
                "success": False,
                "error": "SMS service not configured",
            }
        
        try:
            from twilio.rest import Client
            
            client = Client(self.account_sid, self.auth_token)
            
            message_obj = client.messages.create(
                from_=self.from_number,
                body=message,
                to=to_number
            )
            
            logger.info(f"SMS sent: SID={message_obj.sid}")
            
            return {
                "success": True,
                "message_sid": message_obj.sid,
                "status": message_obj.status,
            }
            
        except ImportError:
            logger.error("Twilio library not installed. Install with: pip install twilio")
            return {
                "success": False,
                "error": "Twilio library not installed",
            }
        except Exception as e:
            logger.error(f"Failed to send SMS: {e}", exc_info=True)
            return {
                "success": False,
                "error": str(e),
            }

