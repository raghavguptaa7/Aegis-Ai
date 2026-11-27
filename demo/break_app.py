import requests


def induce_failure():
    try:
        requests.get("http://localhost:5000/fail", timeout=2)
    except Exception as exc:  # noqa: BLE001
        print(f"Triggered failure: {exc}")


if __name__ == "__main__":
    induce_failure()
