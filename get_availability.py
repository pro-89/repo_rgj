import os
import sys
import uuid
import requests
import psycopg2
from datetime import datetime
from zoneinfo import ZoneInfo

DATABASE_URL = os.environ["SECRET_NEONDB"]
BASE_URL = "https://brn-ybus-pubapi.sa.cz/restapi"
TIMEZONE = ZoneInfo("Europe/Vienna")

# Zugnummer als Parameter, z. B.:
# python get_availability.py RJ1032

if len(sys.argv) != 2:
    sys.exit("Bitte Zugnummer als Parameter übergeben.")

TRAIN_NR = sys.argv[1].replace(" ", "").upper()

request_id = str(uuid.uuid4())
request_ts = datetime.now(TIMEZONE)
departure_date = request_ts.strftime("%Y-%m-%d")

session = requests.Session()
session.headers.update({
    "X-Lang": "en",
    "X-Currency": "EUR",
    "Accept": "application/json"
})

conn = psycopg2.connect(DATABASE_URL)

try:

    with conn.cursor() as cur:

        # Verbindung aus Steuerungstabelle abrufen
        cur.execute(
            """
            SELECT
                connection_id,
                station_from_id,
                station_to_id,
                departure,
                arrival
            FROM vault.trains
            WHERE connection_id = %s
            """,
            (TRAIN_NR,)
        )

        trains = cur.fetchall()

        if not trains:
            sys.exit(f"Zug {TRAIN_NR} nicht gefunden.")

        for train in trains:

            connection_id, station_from, station_to, departure, arrival = train

            params = {
                "fromLocationId": station_from,
                "fromLocationType": "STATION",
                "toLocationId": station_to,
                "toLocationType": "STATION",
                "departureDate": departure_date,
                "tariffs": "REGULAR"
            }

            response = session.get(
                f"{BASE_URL}/routes/search",
                params=params,
                timeout=30
            )
            response.raise_for_status()

            routes = response.json().get("routes", [])
            found = False

            for route in routes:

                if set(route.get("vehicleTypes", [])) != {"TRAIN"}:
                    continue

                departure_ts = datetime.fromisoformat(
                    route["departureTime"]
                )

                if departure_ts.strftime("%Y-%m-%d") != departure_date:
                    continue

                # Abfahrtszeit abgleichen
                if departure_ts.strftime("%H:%M:%S") != str(departure):
                    continue

                # Zugnummer verifizieren
                detail = session.get(
                    f"{BASE_URL}/routes/{route['id']}/simple",
                    params={
                        "fromStationId": route["departureStationId"],
                        "toStationId": route["arrivalStationId"],
                        "departureDate": route["departureTime"]
                    },
                    timeout=30
                )
                detail.raise_for_status()

                train_numbers = [
                    section["line"]["code"].replace(" ", "")
                    for section in detail.json().get("sections", [])
                    if (section.get("line") or {}).get("code")
                ]

                if TRAIN_NR not in train_numbers:
                    continue

                seats_free = route.get("freeSeatsCount")

                if seats_free is None:
                    print("Keine Sitzplatzinformation verfügbar.")
                    continue

                cur.execute(
                    """
                    INSERT INTO stage.availability (
                        request_id,
                        request_ts,
                        connection_id,
                        seats_free
                    )
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        request_id,
                        request_ts,
                        connection_id,
                        seats_free
                    )
                )

                found = True

                print(
                    f"{request_ts} | "
                    f"{connection_id} | "
                    f"Freie Plätze: {seats_free}"
                )

                break

            if not found:
                print(f"Keine Verfügbarkeit für {TRAIN_NR} gefunden.")

    conn.commit()

except Exception:
    conn.rollback()
    raise

finally:
    conn.close()

# Annahmen:
# - Reisedatum ist immer der aktuelle Tag in Europe/Vienna.
# - vault.trains enthält den gültigen Fahrplan.
# - stage.availability enthält die vier INSERT-Spalten.
# - Nicht buchbare Verbindungen werden nicht als 0 Plätze gespeichert.
# - Skript wurde nicht live getestet.
