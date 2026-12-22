"""Fixtures partagées : base MCP isolée dans un répertoire temporaire."""
import os
import tempfile

os.environ.setdefault("MCP_DATA_DIR", tempfile.mkdtemp(prefix="maintidoc_test_mcp_"))
