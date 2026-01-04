# Generated migration to encrypt OAuth tokens

from django.db import migrations
import logging

logger = logging.getLogger(__name__)


def encrypt_existing_tokens(apps, schema_editor):
    """
    Encrypt existing plaintext OAuth tokens.
    
    Note: EncryptedTextField automatically handles encryption/decryption.
    This migration ensures existing plaintext tokens are encrypted on next save.
    Since we're changing the field type, existing tokens will be automatically
    encrypted when accessed through the new EncryptedTextField.
    
    We trigger a save to encrypt existing tokens.
    """
    ServiceConnection = apps.get_model('tenancy', 'ServiceConnection')
    
    # Get all service connections with tokens
    connections = ServiceConnection.objects.filter(
        access_token__isnull=False
    ).exclude(access_token='')
    
    count = 0
    for connection in connections:
        try:
            # Read current values (they're still plaintext in DB)
            # When we save, EncryptedTextField will encrypt them
            access_token = connection.access_token
            refresh_token = connection.refresh_token
            
            # Re-assign and save - EncryptedTextField will encrypt on save
            connection.access_token = access_token
            connection.refresh_token = refresh_token
            connection.save(update_fields=['access_token', 'refresh_token'])
            count += 1
        except Exception as e:
            logger.error(f"Error encrypting tokens for connection {connection.id}: {e}")
            # Continue with other connections
    
    if count > 0:
        logger.info(f"Encrypted {count} OAuth token pairs")
    else:
        logger.info("No existing tokens to encrypt")


def decrypt_tokens_for_rollback(apps, schema_editor):
    """
    Reverse migration - note that decryption requires the encryption key.
    
    Warning: This cannot decrypt tokens without the original encryption key.
    This is a placeholder for rollback compatibility.
    """
    logger.warning(
        "Rollback of token encryption not fully supported. "
        "Tokens encrypted with EncryptedTextField cannot be decrypted without the encryption key."
    )


class Migration(migrations.Migration):

    dependencies = [
        ('tenancy', '0003_serviceconnection'),
    ]

    operations = [
        # Note: EncryptedTextField uses TextField at database level
        # The encryption is handled at the Django model level
        # We don't need to alter the database schema, just encrypt existing data
        migrations.RunPython(
            encrypt_existing_tokens,
            reverse_code=decrypt_tokens_for_rollback,
        ),
    ]

