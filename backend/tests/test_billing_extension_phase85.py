from app.main import app


def test_billing_extension_registration():
    paths = app.openapi()["paths"]
    prefix = "/api/v1/restaurants/{rid}/billing"
    expected = {
        "/settings": {"get", "put"},
        "/eligible-orders": {"get"},
        "/bills": {"get", "post"},
        "/bills/{bid}": {"get"},
        "/bills/{bid}/finalize": {"post"},
        "/bills/{bid}/cancel": {"post"},
        "/bills/{bid}/events": {"get"},
        "/quote": {"post"},
    }
    for suffix, methods in expected.items():
        assert set(paths[prefix + suffix]) == methods
