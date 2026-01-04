# Test Suite for AI Executive Assistant Platform

## Overview

This directory contains comprehensive tests for the AI Executive Assistant Platform, including:
- **Unit Tests**: Test individual components in isolation
- **Integration Tests**: Test interactions between components
- **End-to-End Tests**: Test complete workflows

## Test Structure

```
tests/
├── __init__.py
├── README.md (this file)
├── test_orchestrator_policy.py      # Policy enforcement tests
├── test_timezone_utils.py           # Timezone utility tests
├── test_oauth_state.py              # OAuth state management tests
└── conftest.py                      # Shared fixtures (to be created)
```

## Running Tests

### Prerequisites

Install test dependencies:
```bash
pip install pytest pytest-django pytest-cov
```

### Run All Tests

```bash
# From ai_assistant directory
pytest

# Or with Django's test runner
python manage.py test
```

### Run Specific Test Files

```bash
# Run policy tests
pytest tests/test_orchestrator_policy.py

# Run timezone tests
pytest tests/test_timezone_utils.py

# Run OAuth tests
pytest tests/test_oauth_state.py
```

### Run Tests by Marker

```bash
# Run only unit tests
pytest -m unit

# Run only integration tests
pytest -m integration

# Run OAuth-related tests
pytest -m oauth
```

### Run with Coverage

```bash
# Generate coverage report
pytest --cov=agents --cov=core --cov=services --cov-report=html

# View coverage report
# Open htmlcov/index.html in browser
```

### Run Specific Test Methods

```bash
# Run a specific test class
pytest tests/test_orchestrator_policy.py::PolicyEnforcerTestCase

# Run a specific test method
pytest tests/test_orchestrator_policy.py::PolicyEnforcerTestCase::test_boss_assistant_has_full_access
```

## Test Categories

### Unit Tests

Test individual functions and classes in isolation.

**Files:**
- `test_orchestrator_policy.py` - Policy enforcement logic
- `test_timezone_utils.py` - Timezone conversion and formatting
- `test_oauth_state.py` - OAuth state creation and verification

**Markers:** `@pytest.mark.unit`

### Integration Tests

Test interactions between multiple components.

**Examples:**
- OAuth flow (state creation → callback → token exchange)
- Calendar booking (availability check → booking → email confirmation)
- Agent orchestration (planning → execution → reporting)

**Markers:** `@pytest.mark.integration`

### End-to-End Tests

Test complete user workflows from start to finish.

**Examples:**
- Complete meeting booking flow
- Google Calendar OAuth connection
- Multi-agent task execution

**Markers:** `@pytest.mark.e2e`

## Writing Tests

### Test Naming Convention

```python
class TestComponentName:
    """Test cases for ComponentName."""
    
    def test_feature_success(self):
        """Test successful feature execution."""
        pass
    
    def test_feature_failure(self):
        """Test feature failure handling."""
        pass
    
    def test_feature_edge_case(self):
        """Test edge case handling."""
        pass
```

### Using Fixtures

```python
import pytest
from django.test import TestCase

class MyTestCase(TestCase):
    def setUp(self):
        """Set up test data before each test."""
        self.test_data = {"key": "value"}
    
    def tearDown(self):
        """Clean up after each test."""
        pass
    
    def test_something(self):
        """Test something."""
        self.assertEqual(self.test_data["key"], "value")
```

### Mocking External Services

```python
from unittest.mock import patch, MagicMock

class TestWithMocks(TestCase):
    @patch('services.oauth.GoogleOAuthService')
    def test_oauth_flow(self, mock_oauth):
        """Test OAuth flow with mocked service."""
        mock_oauth.return_value.get_authorization_url.return_value = "https://..."
        
        # Test code here
        pass
```

## Test Data

### Test Tenants

Use consistent test tenant IDs:
- `test-tenant-policy` - For policy tests
- `test-tenant-oauth` - For OAuth tests
- `test-tenant-calendar` - For calendar tests

### Test Users

Create test users with known credentials:
```python
test_user = {
    "email": "test@example.com",
    "name": "Test User",
    "phone": "+1234567890",
}
```

## Coverage Goals

| Component | Target Coverage |
|-----------|----------------|
| Core utilities | 90%+ |
| Orchestrator | 85%+ |
| Agents | 80%+ |
| Services | 75%+ |
| Overall | 80%+ |

## Continuous Integration

Tests are automatically run on:
- Every commit (pre-commit hook)
- Every pull request
- Before deployment

### CI Configuration

```yaml
# .github/workflows/tests.yml (example)
name: Tests
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - name: Set up Python
        uses: actions/setup-python@v2
        with:
          python-version: 3.10
      - name: Install dependencies
        run: pip install -r requirements.txt
      - name: Run tests
        run: pytest
```

## Troubleshooting

### Database Issues

If tests fail with database errors:
```bash
# Reset test database
python manage.py flush --no-input

# Run migrations
python manage.py migrate
```

### Cache Issues

If tests fail with cache errors:
```bash
# Clear cache
python manage.py shell -c "from django.core.cache import cache; cache.clear()"

# Create cache table
python manage.py createcachetable
```

### Import Errors

If tests fail with import errors:
```bash
# Ensure you're in the correct directory
cd ai_assistant

# Set PYTHONPATH
export PYTHONPATH=$PYTHONPATH:$(pwd)
```

## Best Practices

1. **Test Isolation**: Each test should be independent
2. **Clear Names**: Test names should describe what they test
3. **Arrange-Act-Assert**: Structure tests clearly
4. **Mock External Services**: Don't make real API calls in tests
5. **Clean Up**: Always clean up test data in tearDown
6. **Fast Tests**: Keep unit tests fast (< 1 second each)
7. **Comprehensive**: Test success, failure, and edge cases

## Resources

- [pytest documentation](https://docs.pytest.org/)
- [pytest-django documentation](https://pytest-django.readthedocs.io/)
- [Django testing documentation](https://docs.djangoproject.com/en/stable/topics/testing/)

## Contributing

When adding new features:
1. Write tests first (TDD)
2. Ensure all tests pass
3. Maintain coverage above 80%
4. Update this README if needed

