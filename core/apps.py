import logging

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    
    def ready(self):
        """
        Perform startup validation when Django app is ready.
        
        This runs after all apps are loaded and settings are finalized.
        """
        # Only validate in production or if explicitly enabled
        # Skip during migrations and management commands that don't need validation
        import sys
        
        # Skip validation for certain management commands
        skip_commands = [
            'makemigrations',
            'migrate',
            'shell',
            'collectstatic',
            'createsuperuser',
        ]
        
        # Check if we're running a management command that should skip validation
        if len(sys.argv) > 1 and sys.argv[1] in skip_commands:
            logger.info(f"Skipping configuration validation for command: {sys.argv[1]}")
            return
        
        # Validate configuration
        try:
            from .validation import ConfigurationValidator
            
            # Run validation
            ConfigurationValidator.validate_and_exit_on_error()
            
            # Print summary if DEBUG is True
            from django.conf import settings
            if settings.DEBUG:
                ConfigurationValidator.print_configuration_summary()
                
        except ImportError as e:
            # Validation module not available (shouldn't happen)
            logger.warning(f"Configuration validation module not available: {e}")
        except Exception as e:
            # Unexpected error during validation
            logger.error(f"Unexpected error during configuration validation: {e}", exc_info=True)
            raise
