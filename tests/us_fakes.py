"""Made-up local ads and US listings for the tests."""

from typing import Any

from car_market.clean import CleanAd, Reason

COROLLA = (49, 717, "Toyota", "Corolla")


def local(
    ad_id: int = 1,
    car: tuple[int, int, str, str] = COROLLA,
    title: str = "Toyota Corolla LE",
    year: int = 2023,
    price: int = 24_000,
    mileage: int = 30_000,
    description: str | None = None,
    condition: str = "Usado",
    dealer_id: int = 7,
    reasons: tuple[Reason, ...] = (),
) -> CleanAd:
    make_id, model_id, make, model = car
    return CleanAd(
        ad_id=ad_id,
        title=title,
        make_id=make_id,
        make=make,
        model_id=model_id,
        model=model,
        year=year,
        price=price,
        mileage=mileage,
        condition=condition,
        vehicle_type_id=1,
        town=None,
        dealer_id=dealer_id,
        phones="[]",
        description=description,
        last_seen="2026-12-29T00:00:00Z",
        reasons=reasons,
        trim=None,
    )


def listing(
    vin: str = "VIN1",
    make: str = "Toyota",
    model: str = "Corolla",
    trim: str = "LE",
    year: int = 2023,
    price: int = 20_000,
    miles: int = 30_000,
    series: str = "LE 4dr Sedan (2.0L 4cyl CVT)",
    drivetrain: str = "FWD",
) -> dict[str, Any]:
    return {
        "vin": vin,
        "vehicle": {
            "make": make,
            "model": model,
            "trim": trim,
            "series": series,
            "year": year,
            "drivetrain": drivetrain,
        },
        "retailListing": {"price": price, "miles": miles, "used": True},
    }
