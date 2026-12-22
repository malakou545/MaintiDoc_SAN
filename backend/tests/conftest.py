"""Fixtures partagées : base MCP isolée + auth/RBAC de test."""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="maintidoc_test_")
os.makedirs(os.path.join(_tmp, "mcp"), exist_ok=True)
os.environ.setdefault("MCP_DATA_DIR", os.path.join(_tmp, "mcp"))
os.environ.setdefault("SECURITY_LOG", os.path.join(_tmp, "security.log"))
os.environ.setdefault("AUTH_USERS", (
    '{"tok-admin":{"user":"alice","role":"admin"},'
    '"tok-tech":{"user":"tech1","role":"tech"},'
    '"tok-viewer":{"user":"vic","role":"viewer"}}'))
# 'doc.pdf' est un document restreint (admin+tech) utilisé par les tests ;
# tout le reste est accessible à tous les rôles via '*'.
os.environ.setdefault("DOC_ACL", (
    '{"doc.pdf": ["admin","tech"], "*": ["admin","tech","viewer"]}'))
