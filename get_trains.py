import os
import requests
import psycopg2
from psycopg2.extras import execute_values
from datetime import datetime

DATABASE_URL = os.environ["SECRET_NEONDB"]

BASE_URL = "https://brn-ybus-pubapi.sa.cz/restapi"
REISEDATUM = "2026-12-24"

ROUTES = [
    ("Vienna", "Prague"),
    ("Vienna", "Budapest")
]

session = requests.Session()
session.headers.update({
    "X-Lang": "en",
    "X-Currency": "EUR",
    "Accept": "application/json"
})

response = session.get(
    f"{BASE_URL}/consts/locations",
    timeout=30
)
response.raise_for_status()

cities = {
    city["name"]: city["id"]
    for country in response.json()
    for city in country.get("cities", [])
}

rows = []

print("connection_id;station_from_id;station_to_id;departure;arrival")

for from_city, to_city in ROUTES:

    params = {
        "fromLocationId": cities[from_city],
        "fromLocationType": "CITY",
        "toLocationId": cities[to_city],
        "toLocationType": "CITY",
        "departureDate": REISEDATUM,
        "tariffs": "REGULAR"
    }

    response = session.get(
        f"{BASE_URL}/routes/search",
        params=params,
        timeout=30
    )
    response.raise_for_status()

    routes = response.json().get("routes", [])

    for route in routes:

        # Ausschließlich Zugverbindungen
        if set(route.get("vehicleTypes", [])) != {"TRAIN"}:
            continue

        departure = datetime.fromisoformat(route["departureTime"])
        arrival = datetime.fromisoformat(route["arrivalTime"])

        # Ausschließlich gewünschtes Reisedatum
        if departure.strftime("%Y-%m-%d") != REISEDATUM:
            continue

        connection_id = None

        try:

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

            train_numbers = []

            for section in detail.json().get("sections", []):

                code = (section.get("line") or {}).get("code")

                if code:
                    train_numbers.append(code.replace(" ", ""))

            connection_id = ", ".join(
                dict.fromkeys(train_numbers)
            ) or None

        except (requests.RequestException, ValueError, KeyError) as error:

            print(f"Zugnummer nicht abrufbar: {error}")

        # Verbindungen ohne Zugnummer überspringen
        if not connection_id:
            continue

        row = (
            connection_id,
            route["departureStationId"],
            route["arrivalStationId"],
            departure.strftime("%H:%M:%S"),
            arrival.strftime("%H:%M:%S")
        )

        rows.append(row)

        print(";".join(map(str, row)))


# ==================================================
# PostgreSQL
# ==================================================

if rows:

    conn = psycopg2.connect(DATABASE_URL)

    try:

        with conn.cursor() as cur:

            execute_values(
                cur,
                """
                INSERT INTO stage.trains (
                    connection_id,
                    station_from_id,
                    station_to_id,
                    departure,
                    arrival
                )
                VALUES %s
                """,
                rows
            )

        conn.commit()

        print(f"\n{len(rows)} Datensätze in stage.trains gespeichert.")

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()

else:

    print("Keine Datensätze zum Speichern vorhanden.")


# Voraussetzungen:
# - SECRET_NEONDB als Codespaces bzw. Actions Secret.
# - Tabelle stage.trains mit den fünf genannten Spalten.
# - departure und arrival idealerweise vom Datentyp TIME.
#
# Bestehende Datensätze werden nicht gelöscht oder aktualisiert.
# Wiederholte Ausführungen können Duplikate erzeugen.
# Verbindungen ohne Zugnummer werden übersprungen.
# Datenbank-Insert wurde nicht live getestet.
