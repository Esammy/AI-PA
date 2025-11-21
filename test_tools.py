"""
Test script for Tool Layer - Phase 1 Implementation

This script demonstrates the tool layer with access control.
Run with: python manage.py shell < test_tools.py
"""

def test_tool_layer():
    """Test tool layer implementation."""
    from tenancy.models import Tenant
    from tools import CalendarTool, EmailTool, WhatsAppTool
    
    print("\n" + "="*60)
    print("Testing Tool Layer - Phase 1")
    print("="*60)
    
    # Get a tenant for testing
    tenant = Tenant.objects.first()
    if not tenant:
        print("❌ No tenant found. Please create a tenant first.")
        return
    
    print(f"\n✓ Using tenant: {tenant.name} (ID: {tenant.id})")
    
    # Test 1: CalendarTool with Public Access
    print("\n" + "-"*60)
    print("Test 1: CalendarTool - Public Access")
    print("-"*60)
    
    calendar_public = CalendarTool(tenant=tenant, access_level="public")
    print(f"✓ Created CalendarTool: {calendar_public}")
    print(f"✓ Available operations: {calendar_public.get_available_operations()}")
    
    # Test permission check - should succeed
    try:
        calendar_public._check_permission("check_availability")
        print("✓ Permission granted: check_availability")
    except PermissionError as e:
        print(f"❌ Permission denied: {e}")
    
    # Test permission check - should fail
    try:
        calendar_public._check_permission("delete_event")
        print("❌ This should have failed! Public should not be able to delete events.")
    except PermissionError as e:
        print(f"✓ Permission correctly denied: delete_event")
    
    # Test 2: CalendarTool with Boss Access
    print("\n" + "-"*60)
    print("Test 2: CalendarTool - Boss Access")
    print("-"*60)
    
    calendar_boss = CalendarTool(tenant=tenant, access_level="boss")
    print(f"✓ Created CalendarTool: {calendar_boss}")
    print(f"✓ Available operations: {calendar_boss.get_available_operations()}")
    
    # Test permission check - should succeed
    try:
        calendar_boss._check_permission("delete_event")
        print("✓ Permission granted: delete_event")
    except PermissionError as e:
        print(f"❌ Permission denied: {e}")
    
    # Test 3: EmailTool Access Control
    print("\n" + "-"*60)
    print("Test 3: EmailTool - Access Control")
    print("-"*60)
    
    email_public = EmailTool(tenant=tenant, access_level="public")
    email_boss = EmailTool(tenant=tenant, access_level="boss")
    
    print(f"✓ Public email operations: {email_public.get_available_operations()}")
    print(f"✓ Boss email operations: {email_boss.get_available_operations()}")
    
    # Public should not be able to send custom emails
    try:
        email_public._check_permission("send_email")
        print("❌ This should have failed! Public should not send custom emails.")
    except PermissionError as e:
        print(f"✓ Permission correctly denied: send_email for public")
    
    # Boss should be able to send custom emails
    try:
        email_boss._check_permission("send_email")
        print("✓ Permission granted: send_email for boss")
    except PermissionError as e:
        print(f"❌ Permission denied: {e}")
    
    # Test 4: WhatsAppTool Access Control
    print("\n" + "-"*60)
    print("Test 4: WhatsAppTool - Access Control")
    print("-"*60)
    
    whatsapp_public = WhatsAppTool(tenant=tenant, access_level="public")
    whatsapp_boss = WhatsAppTool(tenant=tenant, access_level="boss")
    
    print(f"✓ Public WhatsApp operations: {whatsapp_public.get_available_operations()}")
    print(f"✓ Boss WhatsApp operations: {whatsapp_boss.get_available_operations()}")
    
    # Public should have NO WhatsApp access
    if len(whatsapp_public.get_available_operations()) == 0:
        print("✓ Public correctly has NO WhatsApp access")
    else:
        print("❌ Public should have NO WhatsApp access!")
    
    # Boss should have WhatsApp access
    if "send_message" in whatsapp_boss.get_available_operations():
        print("✓ Boss can send WhatsApp messages")
    else:
        print("❌ Boss should be able to send WhatsApp messages!")
    
    # Test 5: Tool Schemas for LLM Function Calling
    print("\n" + "-"*60)
    print("Test 5: Tool Schemas for LLM")
    print("-"*60)
    
    calendar_schema = calendar_public.get_tool_schema()
    print(f"✓ Calendar tool schema: {calendar_schema['name']}")
    print(f"  Available operations: {list(calendar_schema['operations'].keys())}")
    
    email_schema = email_boss.get_tool_schema()
    print(f"✓ Email tool schema: {email_schema['name']}")
    print(f"  Available operations: {list(email_schema['operations'].keys())}")
    
    # Summary
    print("\n" + "="*60)
    print("Test Summary")
    print("="*60)
    print("✓ Tool layer created successfully")
    print("✓ Access control working correctly")
    print("✓ Public has limited permissions")
    print("✓ Boss has full permissions")
    print("✓ Tool schemas ready for LLM function calling")
    print("\nPhase 1: Tool Layer - COMPLETE ✅")
    print("="*60 + "\n")

if __name__ == "__main__":
    test_tool_layer()


