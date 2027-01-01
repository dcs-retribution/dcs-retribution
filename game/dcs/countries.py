from dcs.countries import country_dict
from dcs.country import Country

CJTF_PREFIX = "Combined Joint Task Forces "


def country_with_name(name: str) -> Country:
    for country in country_dict.values():
        if country.name == name:  # type: ignore
            return country()
    raise KeyError(f"No country found named {name}")
