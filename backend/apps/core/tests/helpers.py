from rest_framework.test import APIClient

from apps.core.tests.factories import TEST_PASSWORD


def web_client() -> APIClient:
    """A client that enforces CSRF like a browser would and carries the header."""
    client = APIClient(enforce_csrf_checks=True)
    client.get("/api/v1/auth/csrf/")
    client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
    return client


def login(client: APIClient, user, password: str = TEST_PASSWORD):
    response = client.post(
        "/api/v1/auth/login/", {"identifier": user.employee_id, "password": password}, format="json"
    )
    if "csrftoken" in client.cookies:  # the token rotates on login
        client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
    return response


def logged_in_client(user) -> APIClient:
    client = web_client()
    assert login(client, user).status_code == 200
    return client
