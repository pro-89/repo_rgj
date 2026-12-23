# Voraussetzung: pip install psycopg2-binary requests
# DATABASE_URL als Umgebungsvariable bzw. GitHub Secret hinterlegen.
# Bestehende Stationen werden anhand der station_id aktualisiert.
# Länder-ISO-Code und Datenbankverbindung noch nicht live getestet.

import os
import requests
import psycopg2
from psycopg2.extras import execute_values

DATABASE_URL = os.environ["SECRET_NEONDB"]

url = "https://brn-ybus-pubapi.sa.cz/restapi/consts/locations"

response = requests.get(
    url,
    headers={"X-Lang": "en"},
    timeout=30
)
response.raise_for_status()

rows = []

for country in response.json():

    country_iso = country.get("code")

    for city in country.get("cities", []):

        if any(
            name in city["name"].lower()
            for name in [
                "vienna", "wien", "prague",
                "praha", "prag", "budapest"
            ]
        ):

            for station in city.get("stations", []):

                row = (
                    station["id"],
                    station["name"],
                    city["name"],
                    country_iso
                )

                rows.append(row)

                print(
                    f"{row[0]} | {row[1]} | "
                    f"{row[2]} | {row[3]}"
                )

# ==================================================
# PostgreSQL
# ==================================================

conn = psycopg2.connect(DATABASE_URL)

try:

    with conn.cursor() as cur:

        if rows:

            execute_values(
                cur,
                """
                INSERT INTO stage.stations (
                    station_id,
                    station_name,
                    station_city,
                    station_ctry_iso
                )
                VALUES %s
                ON CONFLICT (station_id)
                DO UPDATE SET
                    station_name = EXCLUDED.station_name,
                    station_city = EXCLUDED.station_city,
                    station_ctry_iso = EXCLUDED.station_ctry_iso
                """,
                rows
            )

    conn.commit()

    print(f"\n{len(rows)} Stationen gespeichert bzw. aktualisiert.")

except Exception:

    conn.rollback()
    raise

finally:

    conn.close()
