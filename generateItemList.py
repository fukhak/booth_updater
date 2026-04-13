import os
import json
import csv

def main():
    items = []

    item_dirs = [j for j in os.listdir("Booth") if os.path.isdir(f"Booth/{j}")]
    item_dirs.sort(key=lambda name: int(name) if name.isdigit() else float("inf"))

    for i in item_dirs:
        if i == "image":
            continue
        with open(f"Booth/{i}/_BoothPage.json") as f:
            jsonstr = f.read()
        item = json.loads(jsonstr)

        items.append({
            "id": i,
            "name": item["name"],
            "url": "https://booth.pm/en/items/" + i
        })
    pass

    keys = items[0].keys()

    with open('Booth/booth.csv', 'w', newline='') as output_file:
        dict_writer = csv.DictWriter(output_file, keys)
        dict_writer.writeheader()
        dict_writer.writerows(items)


main()
