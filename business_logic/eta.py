"""All distances in km. The catalogue supplies preparation in whole minutes."""

from math import asin, ceil, cos, radians, sin, sqrt


def travel_minutes(restaurant, destination) -> int:
    lat1, lat2 = radians(restaurant.latitude), radians(destination.latitude)
    delta = radians(float(restaurant.longitude) - float(destination.longitude))
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta / 2) ** 2
    distance = 2 * 6371 * asin(sqrt(min(1, a)))
    return ceil(distance * 60 / 20)
