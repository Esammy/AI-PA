"""
Management command to migrate existing Supabase users to Django Users.

This command:
1. Finds all TenantUser records with auth_user_id (Supabase users)
2. Creates Django User records for them
3. Links TenantUser.user to the new Django User
4. Keeps auth_user_id for backward compatibility

Usage:
    python manage.py migrate_supabase_users
    python manage.py migrate_supabase_users --dry-run  # Preview changes
    python manage.py migrate_supabase_users --force   # Skip password confirmation
"""
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from tenancy.models import TenantUser
import uuid

User = get_user_model()


class Command(BaseCommand):
    help = 'Migrate Supabase users to Django Users'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Preview changes without making them',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Skip password confirmation (users will need to reset password)',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        force = options['force']

        # Find all TenantUser records with auth_user_id but no Django User
        supabase_users = TenantUser.objects.filter(
            auth_user_id__isnull=False,
            user__isnull=True
        ).select_related('tenant')

        count = supabase_users.count()
        
        if count == 0:
            self.stdout.write(
                self.style.SUCCESS('No Supabase users found to migrate.')
            )
            return

        self.stdout.write(
            self.style.WARNING(f'Found {count} Supabase users to migrate.')
        )

        if dry_run:
            self.stdout.write(
                self.style.WARNING('DRY RUN MODE - No changes will be made.')
            )
            for tenant_user in supabase_users[:10]:  # Show first 10
                self.stdout.write(
                    f'  - {tenant_user.email} (tenant: {tenant_user.tenant.slug})'
                )
            if count > 10:
                self.stdout.write(f'  ... and {count - 10} more')
            return

        if not force:
            self.stdout.write(
                self.style.WARNING(
                    '\n⚠️  IMPORTANT: This will create Django User records for Supabase users.\n'
                    'Since we cannot migrate passwords, users will need to reset their passwords.\n'
                    'Press Ctrl+C to cancel, or press Enter to continue...'
                )
            )
            try:
                input()
            except KeyboardInterrupt:
                self.stdout.write(self.style.ERROR('\nMigration cancelled.'))
                return

        # Migrate users
        migrated = 0
        skipped = 0
        errors = 0

        for tenant_user in supabase_users:
            try:
                # Check if Django User already exists with this email
                existing_user = User.objects.filter(email=tenant_user.email).first()
                
                if existing_user:
                    # Link existing user
                    tenant_user.user = existing_user
                    tenant_user.save()
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'✓ Linked existing Django User: {tenant_user.email}'
                        )
                    )
                    migrated += 1
                    continue

                # Create new Django User
                # Use email as username (Django requirement)
                django_user = User.objects.create_user(
                    username=tenant_user.email,
                    email=tenant_user.email,
                    password=None,  # Users will need to reset password
                    first_name=tenant_user.full_name.split()[0] if tenant_user.full_name else '',
                    last_name=' '.join(tenant_user.full_name.split()[1:]) if len(tenant_user.full_name.split()) > 1 else '',
                    is_active=tenant_user.is_active,
                )

                # Link TenantUser to Django User
                tenant_user.user = django_user
                tenant_user.save()

                migrated += 1
                self.stdout.write(
                    self.style.SUCCESS(
                        f'✓ Migrated: {tenant_user.email} (tenant: {tenant_user.tenant.slug})'
                    )
                )

            except Exception as e:
                errors += 1
                self.stdout.write(
                    self.style.ERROR(
                        f'✗ Error migrating {tenant_user.email}: {e}'
                    )
                )

        # Summary
        self.stdout.write('\n' + '=' * 60)
        self.stdout.write(self.style.SUCCESS(f'Migration complete!'))
        self.stdout.write(f'  Migrated: {migrated}')
        self.stdout.write(f'  Skipped: {skipped}')
        self.stdout.write(f'  Errors: {errors}')
        self.stdout.write('=' * 60)
        
        if migrated > 0:
            self.stdout.write(
                self.style.WARNING(
                    '\n⚠️  IMPORTANT: Migrated users need to reset their passwords.\n'
                    'Consider sending password reset emails to all migrated users.'
                )
            )



