"""Input adapter for official intents. Expected results stay outside the app."""


def evaluation_profile(intent: dict) -> dict:
    profile = intent["profile"].copy()
    profile.setdefault("budget", 500)
    return profile
