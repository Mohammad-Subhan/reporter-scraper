"""Terminal response shared by the two Twitter search jobs."""


class TwitterDiscontinued(Exception):
    pass


def check_shutdown(response):
    if response.status_code != 410:
        return
    try:
        body = response.json()
    except ValueError:
        return
    if isinstance(body, dict) and body.get("code") == "service_discontinued":
        raise TwitterDiscontinued("TwitterAPI.io permanently shut down (410 service_discontinued)")
