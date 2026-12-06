import httpx

from app.storage.supabase import SupabaseStorage


def test_signing_accepts_modern_secret_and_legacy_service_role_keys(monkeypatch):
    calls = []

    def signed(url, **options):
        calls.append((url, options))
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"signedURL": "/object/sign/converted/file.md?token=test"},
        )

    monkeypatch.setattr(httpx, "post", signed)
    prefix = "https://example.supabase.co"
    for key in ("sb_secret_fixture", "legacy-fixture"):
        storage = SupabaseStorage(prefix, key)
        assert storage.signed_url("converted", "file.md", 60) == (
            f"{prefix}/storage/v1/object/sign/converted/file.md?token=test"
        )

    assert calls[0][1]["headers"] == {"apikey": "sb_secret_fixture"}
    assert calls[1][1]["headers"] == {"apikey": "legacy-fixture", "Authorization": "Bearer legacy-fixture"}
