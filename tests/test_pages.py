import pytest


@pytest.mark.parametrize("path", ["/", "/reports/", "/analysis/"])
def test_dashboard_and_reports_are_mobile_ready(client, path):
    response = client.get(path)

    assert response.status_code == 200

    html = response.get_data(as_text=True)
    assert '<meta name="viewport"' in html