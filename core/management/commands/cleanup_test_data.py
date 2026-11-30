"""
Management command to clean up test data from the database.

This command helps you start fresh by removing test users and tenants.
Use with caution - this will delete data!

Usage:
    python manage.py cleanup_test_data                    # Preview what will be deleted
    python manage.py cleanup_test_data --confirm          # Actually delete
    python manage.py cleanup_test_data --email=test@example.com  # Delete specific user
"""
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from tenancy.models import Tenant, TenantUser
from django.db import transaction

User = get_user_model()


class Command(BaseCommand):
    help = 'Clean up test data (users and tenants) from the database'

    def add_arguments(self, parser):
        parser.add_argument(
            '--confirm',
            action='store_true',
            help='Actually delete the data (default is preview only)',
        )
        parser.add_argument(
            '--email',
            type=str,
            help='Delete specific user by email',
        )
        parser.add_argument(
            '--all-users',
            action='store_true',
            help='Delete all users (use with extreme caution!)',
        )

    def handle(self, *args, **options):
        confirm = options['confirm']
        email = options.get('email')
        all_users = options['all_users']

        if not confirm:
            self.stdout.write(
                self.style.WARNING(
                    '\n⚠️  PREVIEW MODE - No data will be deleted\n'
                    'Add --confirm to actually delete data\n'
                )
            )

        # Show current state
        total_users = User.objects.count()
        total_tenants = Tenant.objects.count()
        total_tenant_users = TenantUser.objects.count()

        self.stdout.write('=' * 60)
        self.stdout.write('CURRENT DATABASE STATE')
        self.stdout.write('=' * 60)
        self.stdout.write(f'Total Django Users: {total_users}')
        self.stdout.write(f'Total Tenants: {total_tenants}')
        self.stdout.write(f'Total TenantUsers: {total_tenant_users}')
        self.stdout.write('=' * 60)

        if email:
            # Delete specific user
            self._delete_user_by_email(email, confirm)
        elif all_users:
            # Delete all users (dangerous!)
            if not confirm:
                self.stdout.write(
                    self.style.ERROR(
                        '\n⚠️  WARNING: --all-users will delete ALL users!\n'
                        'This is dangerous. Add --confirm to proceed.\n'
                    )
                )
                return
            
            self._delete_all_users(confirm)
        else:
            # Show what would be deleted
            self._show_preview()

    def _delete_user_by_email(self, email, confirm):
        """Delete a specific user by email."""
        try:
            # Find user
            users = list(User.objects.filter(email=email)[:2])
            if not users:
                raise User.DoesNotExist
            if len(users) > 1:
                self.stdout.write(self.style.ERROR(
                    f'Multiple users have email {email}; refusing to guess which to delete'
                ))
                return
            user = users[0]
            tenant_users = TenantUser.objects.filter(user=user)
            # Only delete tenants this user is the sole member of: deleting a
            # tenant cascades to all of its data, including other members'.
            tenants = Tenant.objects.filter(
                id__in=tenant_users.values_list('tenant_id', flat=True)
            ).exclude(
                id__in=TenantUser.objects.exclude(user=user).values_list('tenant_id', flat=True)
            )

            self.stdout.write(f'\nFound user: {email}')
            self.stdout.write(f'  Django User ID: {user.id}')
            self.stdout.write(f'  TenantUsers: {tenant_users.count()}')
            self.stdout.write(f'  Tenants to delete (sole member): {tenants.count()}')

            if confirm:
                with transaction.atomic():
                    # Delete tenant_users first (they reference user and tenant)
                    tenant_users.delete()
                    # Delete tenants
                    tenants.delete()
                    # Delete user
                    user.delete()
                
                self.stdout.write(
                    self.style.SUCCESS(f'\n✓ Deleted user {email} and associated data')
                )
            else:
                self.stdout.write(
                    self.style.WARNING('\nAdd --confirm to actually delete')
                )

        except User.DoesNotExist:
            # Check TenantUser
            tenant_user = TenantUser.objects.filter(email=email).first()
            if tenant_user:
                self.stdout.write(f'\nFound TenantUser: {email}')
                self.stdout.write(f'  Tenant: {tenant_user.tenant.slug}')
                self.stdout.write(f'  Auth User ID: {tenant_user.auth_user_id}')
                
                if confirm:
                    with transaction.atomic():
                        tenant = tenant_user.tenant
                        tenant_user.delete()
                        # Only delete tenant if no other users
                        if not TenantUser.objects.filter(tenant=tenant).exists():
                            tenant.delete()
                    
                    self.stdout.write(
                        self.style.SUCCESS(f'\n✓ Deleted TenantUser {email} and tenant')
                    )
                else:
                    self.stdout.write(
                        self.style.WARNING('\nAdd --confirm to actually delete')
                    )
            else:
                self.stdout.write(
                    self.style.ERROR(f'\n✗ User with email {email} not found')
                )

    def _delete_all_users(self, confirm):
        """Delete all users (dangerous!)."""
        users = User.objects.all()
        tenant_users = TenantUser.objects.all()
        tenants = Tenant.objects.all()

        self.stdout.write(f'\nWill delete:')
        self.stdout.write(f'  Django Users: {users.count()}')
        self.stdout.write(f'  TenantUsers: {tenant_users.count()}')
        self.stdout.write(f'  Tenants: {tenants.count()}')

        if confirm:
            with transaction.atomic():
                tenant_users.delete()
                tenants.delete()
                users.delete()
            
            self.stdout.write(
                self.style.SUCCESS('\n✓ Deleted all users and tenants')
            )

    def _show_preview(self):
        """Show preview of what would be deleted."""
        users = User.objects.all()[:10]
        tenant_users = TenantUser.objects.all()[:10]
        tenants = Tenant.objects.all()[:10]

        self.stdout.write('\n' + '=' * 60)
        self.stdout.write('PREVIEW - Users that would be deleted:')
        self.stdout.write('=' * 60)
        
        if users:
            for user in users:
                tenant_user_count = TenantUser.objects.filter(user=user).count()
                self.stdout.write(f'  - {user.email} (ID: {user.id}, Tenants: {tenant_user_count})')
            if User.objects.count() > 10:
                self.stdout.write(f'  ... and {User.objects.count() - 10} more users')
        else:
            self.stdout.write('  No Django Users found')

        self.stdout.write('\nTenantUsers:')
        if tenant_users:
            for tu in tenant_users:
                auth_method = f"User: {tu.user.email}" if tu.user else f"Supabase: {tu.auth_user_id}"
                self.stdout.write(f'  - {tu.email} ({auth_method}, Tenant: {tu.tenant.slug})')
            if TenantUser.objects.count() > 10:
                self.stdout.write(f'  ... and {TenantUser.objects.count() - 10} more')
        else:
            self.stdout.write('  No TenantUsers found')

        self.stdout.write('\nTenants:')
        if tenants:
            for tenant in tenants:
                user_count = TenantUser.objects.filter(tenant=tenant).count()
                self.stdout.write(f'  - {tenant.slug} ({tenant.name}, Users: {user_count})')
            if Tenant.objects.count() > 10:
                self.stdout.write(f'  ... and {Tenant.objects.count() - 10} more')
        else:
            self.stdout.write('  No Tenants found')

        self.stdout.write('\n' + '=' * 60)
        self.stdout.write('To delete specific user:')
        self.stdout.write('  python manage.py cleanup_test_data --email=user@example.com --confirm')
        self.stdout.write('\nTo delete ALL users (dangerous!):')
        self.stdout.write('  python manage.py cleanup_test_data --all-users --confirm')
        self.stdout.write('=' * 60)



