import requests

url = "https://brn-ybus-pubapi.sa.cz/restapi/consts/locations"

response = requests.get(
    url,
    headers={"X-Lang": "en"},
    timeout=30
)
response.raise_for_status()

print("ID;Stadt;Name;Land")

for country in response.json():
    country_name = country.get("name") or country.get("code") or ""

    for city in country.get("cities", []):
        if any(
            name in city["name"].lower()
            for name in ["vienna", "wien", "prague", "praha", "prag", "budapest"]
        ):
            for station in city.get("stations", []):
                print(
                    f"{station['id']};"
                    f"{station['name']};"                    
                    f"{city['name']};"
                    f"{country_name}"
                )
