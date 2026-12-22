from types import SimpleNamespace as Row

import pytest

from business_logic.eligibility import basket_issue, effective, limits_for, restriction
from business_logic.eta import travel_minutes


@pytest.mark.parametrize(
    "diet,permitted",
    [("veg", [0, 1]), ("jain", [0]), ("eggetarian", [0, 1, 2]), ("nonveg", [0, 1, 2, 3])],
)
def test_diet_matrix(diet, permitted):
    for i, kind in enumerate(["veg", "veg", "egg", "nonveg"]):
        dish = Row(veg_type=kind, jain_friendly=i == 0, allergens=["egg"] if i >= 2 else ["gluten"])
        assert (restriction(dish, diet, set()) is None) == (i in permitted)
        assert restriction(dish, diet, set(dish.allergens)) == "allergen_conflict"
        for bad in (None, ["unknown"], "egg"):
            dish.allergens = bad
            assert restriction(dish, diet, set()) == "unknown_safety_data"


def test_spending_boundaries_and_omission():
    user = Row(diet="veg", allergens=["peanut"], budget_paise=50000, profile_version=1)
    saved = limits_for(
        user,
        {},
        dict(
            diet="jain",
            exclude_allergens=["soy"],
            max_total_paise=30000,
            strict_total=True,
            max_eta_minutes=30,
        ),
    )
    assert limits_for(user, saved, {}) == saved
    weaker = dict(diet="nonveg", exclude_allergens=[], max_total_paise=60000, max_eta_minutes=50)
    assert limits_for(user, saved, weaker) == saved
    policy, limit = effective(user, saved)
    assert not basket_issue(29999, 30, policy, limit)
    assert basket_issue(30000, 30, policy, limit)["minimum_reduction"] == "0.01"
    assert basket_issue(29999, 31, policy, limit)["status"] == "eta_exceeded"
    revised = limits_for(user, saved, weaker, True)
    policy, limit = effective(user, revised)
    assert limit == 60000 and policy["diet"] == "veg" and policy["exclude_allergens"] == ["peanut"]
    assert basket_issue(60000, 50, policy, limit)["minimum_reduction"] == "0.01"
    inclusive = limits_for(user, revised, dict(max_total_paise=60000, strict_total=False), True)
    assert not basket_issue(60000, 50, *effective(user, inclusive))
    user.profile_version += 1
    assert effective(user, revised)[1] == 50000


def test_distance_rounds_up():
    origin = Row(latitude=0, longitude=0)
    assert travel_minutes(origin, origin) == 0
    assert travel_minutes(origin, Row(latitude=0, longitude=0.01)) == 4
