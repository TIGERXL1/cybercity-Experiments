#!/usr/bin/env python3
from substation_lib import IEC104Client, TYPES


def main():
    with IEC104Client() as c:
        print(f"STARTDT confirmed. General interrogation (CA={c.ca})...\n")
        objects = c.general_interrogation()
        if not objects:
            print("No objects returned. The common address may differ "
                  "(edit CA in substation_lib.py and retry).")
            return
        print(f"{len(objects)} information objects:\n")
        for o in sorted(objects, key=lambda x: (x["type"], x["ioa"] if x["ioa"] is not None else -1)):
            tname = TYPES.get(o["type"], f"type {o['type']}")
            print(f"  IOA {str(o['ioa']):>6}  {tname:<26}  {o['value']}")


if __name__ == "__main__":
    main()
