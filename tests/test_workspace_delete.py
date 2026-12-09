"""
Tests for the DELETE /workspaces/{workspace_name} endpoint

These tests require the full FastAPI app and dependencies.
Run with: uv run pytest tests/test_workspace_delete.py
"""
import pytest
from pathlib import Path
import shutil
import sys

# Skip all tests if FastAPI is not available
fastapi_available = True
try:
    from fastapi.testclient import TestClient
except ImportError:
    fastapi_available = False
    pytestmark = pytest.mark.skip(reason="FastAPI not available")

if fastapi_available:
    # Import the FastAPI app
    sys.path.insert(0, str(Path(__file__).parent.parent / "apps" / "api"))
    
    from main import app
    from auth import UserInDB
    
    # Mock user for testing
    test_user = UserInDB(
        username="testuser",
        hashed_password="fake_hash",
        is_admin=False,
        created_at="2025-01-01T00:00:00"
    )
    
    
    # Override authentication dependency
    def override_get_current_user():
        """Override authentication to return test user without requiring a real token"""
        return test_user
    
    
    # Apply the override
    from routers.workspace_api import get_current_user
    app.dependency_overrides[get_current_user] = override_get_current_user
    
    
    # Create a test client
    client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_and_teardown():
    """Setup and teardown for each test - clean up test workspaces"""
    # Setup: Clear any existing test user workspace
    test_workspace_root = Path("data/testuser/workspace")
    if test_workspace_root.exists():
        shutil.rmtree(test_workspace_root, ignore_errors=True)
    
    yield
    
    # Teardown: Clean up test workspaces
    if test_workspace_root.exists():
        shutil.rmtree(test_workspace_root, ignore_errors=True)


def test_delete_workspace_success():
    """Test successful deletion of a workspace"""
    workspace_name = "test_delete_workspace"
    
    # Create a workspace first
    response = client.post(
        "/workspaces",
        json={"workspace_name": workspace_name}
    )
    assert response.status_code == 200
    
    # Verify workspace exists
    workspace_path = Path("data/testuser/workspace") / workspace_name
    assert workspace_path.exists()
    assert workspace_path.is_dir()
    
    # Delete the workspace
    response = client.delete(f"/workspaces/{workspace_name}")
    assert response.status_code == 200
    
    data = response.json()
    assert "message" in data
    assert workspace_name in data["message"]
    assert "deleted" in data["message"].lower()
    
    # Verify workspace no longer exists
    assert not workspace_path.exists()


def test_delete_workspace_not_found():
    """Test deletion of a non-existent workspace returns 404"""
    workspace_name = "nonexistent_workspace"
    
    # Try to delete a workspace that doesn't exist
    response = client.delete(f"/workspaces/{workspace_name}")
    assert response.status_code == 404
    
    data = response.json()
    assert "detail" in data
    assert workspace_name in data["detail"]
    assert "not found" in data["detail"].lower()


def test_delete_workspace_with_slash_rejected():
    """Test that workspace names with slashes are rejected"""
    workspace_name = "parent/child"
    
    response = client.delete(f"/workspaces/{workspace_name}")
    assert response.status_code == 400
    
    data = response.json()
    assert "detail" in data
    # Check that it mentions invalid characters or path separators
    assert "/" in data["detail"] or "invalid" in data["detail"].lower()


def test_delete_workspace_with_backslash_rejected():
    """Test that workspace names with backslashes are rejected"""
    workspace_name = "parent\\child"
    
    response = client.delete(f"/workspaces/{workspace_name}")
    assert response.status_code == 400
    
    data = response.json()
    assert "detail" in data
    assert "\\" in data["detail"] or "invalid" in data["detail"].lower()


def test_delete_workspace_with_dotdot_rejected():
    """Test that workspace names with '..' are rejected (path traversal attempt)"""
    workspace_name = "../etc/passwd"
    
    response = client.delete(f"/workspaces/{workspace_name}")
    assert response.status_code == 400
    
    data = response.json()
    assert "detail" in data
    assert ".." in data["detail"] or "invalid" in data["detail"].lower()


def test_delete_workspace_path_traversal_variations():
    """Test various path traversal attempts are all rejected"""
    traversal_attempts = [
        "../parent",
        "../../root",
        "dir/../../../etc",
        "..%2F..%2Fetc",  # URL-encoded
    ]
    
    for workspace_name in traversal_attempts:
        response = client.delete(f"/workspaces/{workspace_name}")
        assert response.status_code == 400, f"Failed to reject: {workspace_name}"
        
        data = response.json()
        assert "detail" in data
        # Should mention either '..' or 'invalid'
        assert ".." in data["detail"] or "invalid" in data["detail"].lower()


def test_delete_workspace_only_deletes_user_workspace():
    """Test that deleting a workspace only affects the authenticated user's workspace"""
    workspace_name = "shared_name"
    
    # Create a workspace for the test user
    response = client.post(
        "/workspaces",
        json={"workspace_name": workspace_name}
    )
    assert response.status_code == 200
    
    # Manually create a workspace with the same name for a different user
    other_user_workspace = Path("data/otheruser/workspace") / workspace_name
    other_user_workspace.mkdir(parents=True, exist_ok=True)
    (other_user_workspace / "test_file.txt").write_text("other user data")
    
    try:
        # Delete the workspace for testuser
        response = client.delete(f"/workspaces/{workspace_name}")
        assert response.status_code == 200
        
        # Verify testuser's workspace is deleted
        test_user_workspace = Path("data/testuser/workspace") / workspace_name
        assert not test_user_workspace.exists()
        
        # Verify otheruser's workspace still exists
        assert other_user_workspace.exists()
        assert (other_user_workspace / "test_file.txt").exists()
        
    finally:
        # Clean up other user's workspace
        if other_user_workspace.exists():
            shutil.rmtree(other_user_workspace.parent.parent, ignore_errors=True)


def test_delete_workspace_with_nested_content():
    """Test deletion of a workspace with nested directories and files"""
    workspace_name = "complex_workspace"
    
    # Create a workspace
    response = client.post(
        "/workspaces",
        json={"workspace_name": workspace_name}
    )
    assert response.status_code == 200
    
    workspace_path = Path("data/testuser/workspace") / workspace_name
    
    # Add some nested content
    nested_dir = workspace_path / "input" / "state1" / "subdir"
    nested_dir.mkdir(parents=True, exist_ok=True)
    (nested_dir / "file1.csv").write_text("test data")
    (workspace_path / "output" / "result.json").write_text('{"test": "data"}')
    
    # Verify the content exists
    assert (nested_dir / "file1.csv").exists()
    assert (workspace_path / "output" / "result.json").exists()
    
    # Delete the workspace
    response = client.delete(f"/workspaces/{workspace_name}")
    assert response.status_code == 200
    
    # Verify everything is deleted
    assert not workspace_path.exists()
    assert not nested_dir.exists()


def test_delete_workspace_multiple_times():
    """Test that deleting the same workspace twice returns 404 on second attempt"""
    workspace_name = "delete_twice"
    
    # Create a workspace
    response = client.post(
        "/workspaces",
        json={"workspace_name": workspace_name}
    )
    assert response.status_code == 200
    
    # Delete it once
    response = client.delete(f"/workspaces/{workspace_name}")
    assert response.status_code == 200
    
    # Try to delete it again
    response = client.delete(f"/workspaces/{workspace_name}")
    assert response.status_code == 404


def test_delete_workspace_special_chars_in_name():
    """Test deletion with sanitized workspace names (special chars removed during creation)"""
    # When creating a workspace with special chars, they get sanitized
    original_name = "test-workspace_123"
    
    # Create workspace
    response = client.post(
        "/workspaces",
        json={"workspace_name": original_name}
    )
    assert response.status_code == 200
    
    # The name should be sanitized to remove special chars
    # Based on the sanitization logic in get_workspace_path
    sanitized_name = "testworkspace_123"
    
    workspace_path = Path("data/testuser/workspace") / sanitized_name
    assert workspace_path.exists()
    
    # Delete using the sanitized name
    response = client.delete(f"/workspaces/{sanitized_name}")
    assert response.status_code == 200
    
    # Verify it's deleted
    assert not workspace_path.exists()
