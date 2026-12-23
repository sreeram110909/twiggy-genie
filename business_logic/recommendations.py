"""Rank already eligible dishes. Names are hints, never safety data."""


def sweet(name):
    return any(
        word in name.casefold()
        for word in ("chikki", "rasmalai", "brownie", "custard", "gulab jamun")
    )


def similar(original, candidates):
    """Keep the existing offer order inside each relevance band."""

    def base(name):
        return name.partition(" (")[0].casefold()

    source = base(original)

    # Prefer the same dish, then variants such as another dosa or biryani.
    def rank(item):
        name = base(item["name"])
        return (name != source, name.split()[-1] != source.split()[-1])

    return sorted((d for d in candidates if sweet(d["name"]) == sweet(original)), key=rank)
