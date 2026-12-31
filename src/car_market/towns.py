"""The 78 towns of Puerto Rico, in the owner's 6 regions. The table is from issue #48."""

REGIONS = {
    "Metro": "San Juan,Bayamón,Caguas,Carolina,Cataño,Guaynabo,Toa Baja,Trujillo Alto",
    "Norte": "Arecibo,Barceloneta,Camuy,Dorado,Florida,Hatillo,Manatí,Toa Alta,Vega Alta,Vega Baja",
    "Oeste": "Aguada,Aguadilla,Añasco,Cabo Rojo,Hormigueros,Isabela,Lajas,Las Marías,Maricao,"
    "Mayagüez,Moca,Quebradillas,Rincón,Sabana Grande,San Germán,San Sebastián",
    "Sur": "Arroyo,Coamo,Guánica,Guayama,Guayanilla,Juana Díaz,Patillas,Peñuelas,Ponce,Salinas,"
    "Santa Isabel,Villalba,Yauco",
    "Este": "Canóvanas,Ceiba,Culebra,Fajardo,Gurabo,Humacao,Juncos,Las Piedras,Loíza,Luquillo,"
    "Maunabo,Naguabo,Río Grande,San Lorenzo,Vieques,Yabucoa",
    "Centro": "Adjuntas,Aguas Buenas,Aibonito,Barranquitas,Cayey,Ciales,Cidra,Comerío,Corozal,"
    "Jayuya,Lares,Morovis,Naranjito,Orocovis,Utuado",
}
REGION_OF = {town: region for region, towns in REGIONS.items() for town in towns.split(",")}


def town_of(text: str | None) -> str | None:
    """The town of an ad, or None for no town or one outside of Puerto Rico. The site adds the
    part of some towns, like "San Juan - Santurce"."""
    town = (text or "").partition(" - ")[0].strip()
    return town if town in REGION_OF else None
