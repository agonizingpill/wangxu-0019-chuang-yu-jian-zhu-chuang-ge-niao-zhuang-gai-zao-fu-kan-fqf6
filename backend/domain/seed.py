"""Seed a campus facade and deterministic synthetic reference counts."""
from itertools import product
from random import Random

from domain.catalog import Glazing


def sample_surveys():
    noise = Random(2917)
    base = {Glazing.MIRROR: .5, Glazing.CLEAR: .1, Glazing.TINTED: .25}
    conditions = product(Glazing, (.11, .33, .54, .76, .91), (4, 30, 130), (60, 120, 360, 840, 1800, 3600))
    for index, (material, reflection, greenery, minutes) in enumerate(conditions, 1):
        intensity = base[material] + 1.2 * reflection + 1.2 / (1 + greenery / 12)
        count = max(0, round(intensity * minutes / 100 + noise.gauss(0, 0.8)))
        yield f"RD-{index:03d}", material.value, reflection, greenery, minutes, count


def seed(conn):
    conn.execute(
        "INSERT INTO buildings (code,name,timezone) VALUES ('LAN-EAST','兰渡图书馆东楼','Asia/Shanghai') "
        "ON CONFLICT DO NOTHING"
    )
    conn.execute(
        "INSERT INTO facade_panes (code,building_code,facade,glazing,area_m2,reflectance,greenery_distance_m) VALUES "
        "('LAN-E13','LAN-EAST','east','mirror',3.7,.76,4),"
        "('LAN-E14','LAN-EAST','east','mirror',3.9,.73,5),"
        "('LAN-N03','LAN-EAST','north','clear',2.2,.11,130) ON CONFLICT DO NOTHING"
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO reference_surveys (code,glazing,reflectance,greenery_distance_m,exposure_minutes,incidents) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            sample_surveys(),
        )
