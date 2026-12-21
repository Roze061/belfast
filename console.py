#!/usr/bin/env python3

import argparse
import http.cookiejar
import json
import os
import re
import shlex
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

DROP_TYPES = {
    1: "Resource",
    2: "Item",
    3: "Equipment",
    4: "Ship",
    5: "Furniture",
    7: "Skin",
    8: "Virtual Item",
    9: "Equipment Skin",
    12: "World Item",
    13: "World Collection",
    14: "Icon Frame",
    15: "Chat Frame",
    17: "Emoji",
    19: "Love Letter",
    21: "Special Weapon",
    22: "Meta Sync Points",
    23: "Timed Skin",
    24: "Buff",
    25: "Meowfficer",
    26: "Dorm3D Furniture",
    27: "Dorm3D Gift",
    28: "Dorm3D Skin",
    29: "Living Area Cover",
    31: "Combat UI",
    33: "Activity Medal",
    35: "Gallery",
    41: "Island Item",
    42: "Island Overflow",
    43: "Island Ability",
    44: "Island Invitation",
    45: "Island Furniture",
    46: "Island Dress",
    47: "Island Skin",
    49: "Island Collection",
    50: "Island Ticket",
    51: "Island Action",
    52: "Island Card DIY",
    99: "Timestamp",
    1000: "Activity Drop",
    1001: "Ryza Material",
    9000: "Island Season Points",
}

COSMETIC_TYPES = {14, 15, 21}

# ------------------------------------------------------
# COMMAND CONSOLE
# ------------------------------------------------------

def to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def safe_min(*values):
    valid = [value for value in values if value is not None]

    if not valid:
        raise ValueError("All values are None")

    return min(valid)


def safe_max(*values):
    valid = [value for value in values if value is not None]

    if not valid:
        raise ValueError("All values are None")

    return max(valid)


class CommandConsole:
    CHEATSHEET = [
        ("help [command]", "Show command documentation."),
        ("players", "List commanders with ID and level."),
        ("online", "List commanders currently playing."),
        ("use <commander id>", "Select commander for subsequent commands."),

        (
            "bag [max] [--ship N] [--equip N] [--commander N]",
            "View or update commander bag capacities. Use max to set all three to their profile limits.",
        ),

        ("gems <amount>", "Give gems."),
        ("coins <amount>", "Give coins."),
        ("oil <amount>", "Give oil."),
        (
            "give <type> <id> [count]",
            "Give a drop using its DROP_TYPE_* ID. Use help for drop types.",
        ),
        ("ship <template id>", "Add a ship to the dock."),

        ("grantall <type> [count]", "Give all drops of a type."),
        (
            "grant-all <type|frames> [count|max]",
            "Grant drops from the catalog. Use max for maximum.",
        ),
        (
            "upgrade-all <type>",
            "Upgrade all to maximum. Run without arguments to see supported types.",
        ),
        ("maxdock", "Enhance every ship in the dock."),

        ("cruise unlock", "Unlock cruise bonus track."),
        ("cruise pt <amount>", "Set cruise points."),

        ("mail <title> | <message>", "Mail the selected commander."),
        ("broadcast <title> | <message>", "Mail every commander."),
        ("kick", "Disconnect selected commander."),

        ("clear <type>", "Clear items of the specified type. Run without arguments to see supported types."),
        ("api <METHOD> <path> [json]", "Call admin API directly."),
    ]

    RESOURCE_IDS = {
        "gems": 4,
        "coins": 1,
        "gold": 1,
        "oil": 2,
    }

    HTTP_METHODS = {
        "GET",
        "POST",
        "PUT",
        "DELETE",
    }

    # --------------------------------------------------
    # INITIALIZATION
    # --------------------------------------------------

    def __init__(self, admin_address="127.0.0.1:8081", password=None, timeout=60):
        address = admin_address.strip()

        if "://" not in address:
            address = "http://" + address

        parsed = urlsplit(address)

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Invalid admin address")

        self.base = f"{parsed.scheme}://{parsed.netloc}/api"

        self.password = (
            password
            if password is not None
            else os.environ.get("BELFAST_ADMIN_PASSWORD", "")
        )

        self.timeout = timeout
        self.commander = 0

        self.cookies = http.cookiejar.CookieJar()

        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies)
        )

        self.BATCH_SIZE = 100
        self.MAX_RETRIES = 2
        self.VERIFY_RETRIES = 2
        self.RETRY_DELAY = 2

    # --------------------------------------------------
    # HTTP REQUEST
    # --------------------------------------------------

    def request(self, method, path, body=None):
        url = self.base + path

        data = None
        headers = {}

        if body is not None:
            if isinstance(body, str):
                data = body.encode("utf-8")
            else:
                data = json.dumps(body, ensure_ascii=False).encode("utf-8")

            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(url, data=data, headers=headers, method=method)

        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.read().decode("utf-8")

        except urllib.error.HTTPError as error:
            response_body = error.read().decode("utf-8", errors="replace")

            if error.code == 401 and self.login():
                return self.request(method, path, body)

            try:
                message = json.loads(response_body).get("error", response_body)

            except (ValueError, AttributeError):
                message = response_body

            raise RuntimeError(message or f"HTTP {error.code}") from error

        except urllib.error.URLError as error:
            reason = error.reason

            if isinstance(reason, (ConnectionRefusedError, FileNotFoundError)):
                raise ConnectionError("The server isn't running")

            raise TypeError(str(reason)) from error

    def login(self):
        if not self.password:
            return False

        url = self.base + "/login"

        body = json.dumps({"password": self.password}).encode("utf-8")

        request = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )

        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.status == 200

        except Exception:
            return False

    def call(self, method, path, body=None):
        return self.request(method, path, body)

    # --------------------------------------------------
    # HELPERS
    # --------------------------------------------------

    @staticmethod
    def number(value):
        try:
            return int(str(value).replace(",", "").replace("_", ""))

        except (ValueError, AttributeError) as error:
            raise ValueError(f"Not a number: {value}") from error

    @staticmethod
    def pretty(reply):
        try:
            data = json.loads(reply)

            text = json.dumps(data, indent=2, ensure_ascii=False)

        except (ValueError, TypeError):
            text = reply.strip()

        if len(text) > 4000:
            text = text[:4000] + "\n..."

        return text

    @staticmethod
    def done(reply, message):
        try:
            data = json.loads(reply)

            if data.get("kicked"):
                return message + " The commander was disconnected to apply it."

        except (ValueError, AttributeError):
            pass

        return message

    @staticmethod
    def title_and_message(rest):
        if "|" not in rest:
            return None

        title, message = rest.split("|", 1)

        title = title.strip()
        message = message.strip()

        if not title or not message:
            return None

        return title, message

    @staticmethod
    def dedup_catalog(items, key="icon", highest="id"):
        if key is None:
            return items

        unique = {}

        for item in items:
            value = item.get(key)
            rarity = to_int(item.get(highest)) or 0

            if value not in unique or rarity > (to_int(unique[value].get(highest)) or 0):
                unique[value] = item

        return list(unique.values())

    def target(self):
        if self.commander:
            return self.commander

        rows = json.loads(self.call("GET", "/overview/commanders"))

        if len(rows) == 1:
            self.commander = rows[0]["id"]
            return self.commander

        if not rows:
            raise LookupError("No commanders yet")

        raise LookupError("Several commanders: pick one with use <commander id>")

    def drop_type(self, value):
        lookup = str(value).strip().lower()

        for key, name in DROP_TYPES.items():
            if name.lower() == lookup:
                return key

        drop_type = self.number(value)

        if drop_type in DROP_TYPES:
            return drop_type

        raise ValueError(
            f"Unknown drop type: {value}\n"
            "Use help to see available drop types."
        )

    def run_all_type(self, handlers=None, include_drop_types=True, drop_handler=None):
        results = []

        def run(callback, *args):
            try:
                return callback(*args)
            except Exception as e:
                return str(e)

        if handlers:
            results.extend(
                run(handler)
                for key, handler in handlers.items()
                if key != "all"
            )

        if include_drop_types and drop_handler:
            callback, *args = drop_handler

            results.extend(
                run(callback, key, *args)
                for key in DROP_TYPES
            )

        return "\n".join(results)

    # --------------------------------------------------
    # GRANT HELPER
    # --------------------------------------------------

    def grant(self, drop_type, item_id, count=1, message="Given."):
        body = {"drops": [{"type": drop_type, "id": item_id, "count": count}]}
        endpoint = (
            "grant-cosmetics"
            if drop_type in COSMETIC_TYPES
            else "grant"
        )

        reply = self.call(
            "POST",
            f"/commanders/{self.target()}/{endpoint}",
            body,
        )

        return self.done(reply, message)

    # --------------------------------------------------
    # DOCUMENTATION / HELP
    # --------------------------------------------------

    @classmethod
    def help(cls, command=None, subcommand=None):

        if command:
            command = command.lower()

            for syntax, description in cls.CHEATSHEET:
                name = syntax.split()[0]

                if name == command:
                    result = (
                        f"Usage: {syntax}\n\n"
                        f"Description:\n  {description}"
                    )

                    if subcommand:
                        result += "\n\nSub-commands:\n  "
                        result += ", ".join(sorted(subcommand))

                    return result

            return f"Unknown command: {command}"

        lines = [
            "Belfast Admin Console",
            "",
            "Usage:",
            "  console",
            "  console [flags] [command] [arguments]",
            "",
            "Available Commands:",
        ]

        for syntax, description in cls.CHEATSHEET:
            name = syntax.split()[0]

            lines.append(f"  {name:<12} {description}")

        lines.extend(
            [
                "",
                "Drop Types:",
            ]
        )

        for drop_type, name in DROP_TYPES.items():
            lines.append(f"  {drop_type:<4} {name}")

        lines.extend(
            [
                "",
                "Flags:",
                "  --admin string",
                "      Back-office listen address (default 127.0.0.1:8081)",
                "",
                "  --admin-password string",
                "      Back-office password (default $BELFAST_ADMIN_PASSWORD)",
                "",
                "  --timeout int",
                "      HTTP timeout in seconds (default 60)",
                "",
                "  --use COMMANDER_ID",
                "      Select commander for commands",
                "",
                "  -h, --help",
                "      Show help",
                "",
                "Examples:",
                "  console",
                "  console players",
                "  console use 12345",
                "  console gems 10000",
                "  console give 7 1001 5",
                "  console give 41 1001 5",
                "  console give 46 1001 1",
                "  console grantall 7",
                "  console api GET /overview",
                "",
                'Use "console <command> --help" for command details.',
            ]
        )

        return "\n".join(lines)

    # --------------------------------------------------
    # PLAYERS
    # --------------------------------------------------

    def players(self):
        rows = json.loads(self.call("GET", "/overview/commanders"))

        if not rows:
            return "No commanders yet."

        result = []

        for row in rows:
            commander_id = row["id"]

            text = f"{commander_id}  {row.get('name', '')}  Lv.{row.get('level', 0)}"

            if row.get("online"):
                text += "  online"

            if commander_id == self.commander:
                text += "  (in use)"

            result.append(text)

        return "\n".join(result)

    # --------------------------------------------------
    # ONLINE
    # --------------------------------------------------

    def online(self):
        rows = json.loads(self.call("GET", "/overview/commanders"))

        names = [
            f"{row.get('name', '')} ({row['id']})" for row in rows if row.get("online")
        ]

        return "\n".join(names) if names else "Nobody is playing."

    # --------------------------------------------------
    # SELECT COMMANDER
    # --------------------------------------------------

    def use(self, args):
        if len(args) != 1:
            return "Usage: use <commander id>"

        commander_id = self.number(args[0])

        rows = json.loads(self.call("GET", "/overview/commanders"))

        for row in rows:
            if row["id"] == commander_id:
                self.commander = commander_id

                return f"Using {row.get('name', '')} ({commander_id})."

        return f"No commander {commander_id}. Type players for the list."

    # --------------------------------------------------
    # RESOURCES
    # --------------------------------------------------

    def resource(self, args, item_id, label):
        if len(args) != 1:
            return f"Usage: {label} <amount>"

        amount = self.number(args[0])

        return self.grant(
            1, item_id, amount, f"{amount:,} {label} given."
        )

    # --------------------------------------------------
    # GIVE
    # --------------------------------------------------

    def give(self, args):
        if len(args) not in (2, 3):
            return "Usage: give <type> <id> [count]"

        drop_type = self.drop_type(args[0])
        item_id = self.number(args[1])

        count = self.number(args[2]) if len(args) == 3 else 1

        return self.grant(
            drop_type, item_id, count, f"Given {count} x {DROP_TYPES[drop_type]}."
        )

    # --------------------------------------------------
    # SHIP
    # --------------------------------------------------

    def ship(self, args):
        if len(args) != 1:
            return "Usage: ship <template id>"

        return self.grant(
            4, self.number(args[0]), 1, "Ship added to the dock."
        )

    # --------------------------------------------------
    # GRANT ALL
    # --------------------------------------------------

    def grantall(self, args):
        if len(args) not in (1, 2):
            return "Usage: grantall <type> [count]"

        drop_type = self.drop_type(args[0])

        count = self.number(args[1]) if len(args) == 2 else 1

        body = {"type": drop_type, "count": count, "best": True}

        reply = self.call("POST", f"/commanders/{self.target()}/grant-all", body)

        return self.done(reply, f"Granted all {DROP_TYPES[drop_type]}.")

    @staticmethod
    def extract_failed_id(response):
        patterns = [
            r"drop\s+\d+:(\d+):\d+\s+can.t be stored",
            r"mail attachment\s+\d+:(\d+):\d+\s+can.t be stored",
        ]

        for pattern in patterns:
            match = re.search(pattern, response, re.IGNORECASE)

            if match:
                return int(match.group(1))

        return None

    def grant_all_catalog(self, drop_type, count=1):
        drop_type = self.drop_type(drop_type)
        maxes = count is True

        if drop_type in (14, 15, 29, 31):
            return self.grant_all_frames(drop_type)

        if drop_type == 25:
            return self.grant_all_meowfficers(maxes)

        endpoints = {
            4: "/catalog/ships",
            5: "/catalog/furniture",
            7: "/catalog/skins",
        }

        endpoint = endpoints.get(drop_type)

        if drop_type in (3, 9, 14, 15, 21):
            endpoint = f"/catalog/more?type={drop_type}"
        elif endpoint is None:
            endpoint = f"/catalog/all?type={drop_type}"

        MAX_HANDLERS = {
            5: lambda item: int(item.get("max")),
        }

        FILTER_HANDLERS = {
            4: lambda item: item.get("collectible") is not False,
        }

        def allow_all(item):
            return True

        commander = self.target()

        # Fetch catalog
        try:
            data = json.loads(self.call("GET", endpoint))
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid catalog response") from error

        if not isinstance(data, list):
            raise TypeError("Catalog must be a JSON array")
        
        source = {
            int(item["id"]): item
            for item in data
            if isinstance(item, dict)
            and "id" in item
            and FILTER_HANDLERS.get(drop_type, allow_all)(item)
        }

        if not source:
            return "Catalog is empty."

        # Per-type skipped storage
        skip_file = (
            Path(__file__)
            .resolve()
            .with_name(f"{Path(__file__).stem}_{drop_type}_skipped.json")
        )

        try:
            records = (
                json.loads(skip_file.read_text(encoding="utf-8"))
                if skip_file.exists()
                else []
            )

            skipped = {
                int(item["id"]): item
                for item in records
                if isinstance(item, dict) and "id" in item
            }

        except (ValueError, OSError, TypeError, KeyError):
            print("Cannot read skipped file")
            skipped = {}

        # Refresh skipped: keep only identical JSON objects
        skipped = {
            item_id: source[item_id]
            for item_id, old_item in skipped.items()
            if item_id in source and old_item == source[item_id]
        }

        def save_skipped():
            try:
                temp = skip_file.with_suffix(".tmp")

                temp.write_text(
                    json.dumps(list(skipped.values()), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

                temp.replace(skip_file)
            except OSError:
                pass

        def get_grant_id(item):
            if drop_type == 3:
                levels = item.get("levels", [])
                if levels:
                    return int(max(levels))

            return int(item["id"])

        def get_count(item):
            handler = MAX_HANDLERS.get(drop_type)

            if maxes and handler:
                value = handler(item)
                return 1 if value is None else value

            return count

        successful = set()
        failed = []

        def post_batch(items):
            endpoint = (
                f"/commanders/{commander}/grant-cosmetics"
                if drop_type in COSMETIC_TYPES
                else f"/commanders/{commander}/grant"
            )

            pending = list(items)

            while pending:
                body = {
                    "drops": [
                        {
                            "type": drop_type,
                            "id": get_grant_id(item),
                            "count": get_count(item),
                        }
                        for item in pending
                    ]
                }

                for attempt in range(self.MAX_RETRIES):
                    try:
                        self.call("POST", endpoint, body)

                        successful.update(int(item["id"]) for item in pending)

                        return

                    except RuntimeError as err:
                        error = str(err)
                        failed_id = self.extract_failed_id(error)

                        failed_item = next(
                            (item for item in pending if get_grant_id(item) == failed_id),
                            None,
                        )

                        if failed_item is not None:
                            item_id = int(failed_item["id"])
                            failed.append((item_id, failed_item.get("name"), error))
                            skipped[item_id] = failed_item
                            save_skipped()

                            pending = [
                                item for item in pending if get_grant_id(item) != failed_id
                            ]

                            break

                        if attempt + 1 < self.MAX_RETRIES:
                            time.sleep(self.RETRY_DELAY)

                        else:
                            return

        # Initial grant
        items = [item for item_id, item in source.items() if item_id not in skipped]

        for index in range(0, len(items), self.BATCH_SIZE):
            post_batch(items[index : index + self.BATCH_SIZE])

        # Verify and retry missing IDs
        for _ in range(self.VERIFY_RETRIES):
            missing = set(source) - successful - set(skipped)

            if not missing:
                break

            retry_items = [source[item_id] for item_id in sorted(missing)]

            for index in range(0, len(retry_items), self.BATCH_SIZE):
                post_batch(retry_items[index : index + self.BATCH_SIZE])

        # Final report
        missing = set(source) - successful - set(skipped)

        # skipped_ids = set(source) & set(skipped)

        result = [
            f"Grant-all {DROP_TYPES[drop_type]}",
            f"Source      : {len(source)}",
            f"Success     : {len(successful)}",
            f"Skipped     : {len(skipped)}",
            f"Unconfirmed : {len(missing)}",
        ]

        if failed:
            result.append("\nSkipped IDs:")

            result.extend(
                f"{item_id} - {item_name} - {error}"
                if item_name else f"{item_id} - {error}"
                for item_id, item_name, error in failed
            )

        if missing:
            result.append("\nUnconfirmed IDs:")

            result.extend(str(item_id) for item_id in sorted(missing))

        return "\n".join(result)

    def upgrade_all_meowfficers(self, commander=None):
        commander = commander or self.target()
        endpoint = f"/commanders/{commander}/meowfficers"

        try:
            data = json.loads(self.call("GET", endpoint))
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid meowfficers response") from error

        if not isinstance(data, dict):
            raise TypeError("Invalid meowfficers response")

        instances = data.get("meowfficers", [])

        if not isinstance(instances, list):
            raise TypeError("Invalid meowfficer instances")

        successful = 0
        skipped = 0
        failed = []

        for item in instances:
            instance_id = None

            try:
                instance_id = int(item["id"])

                level = to_int(item.get("level"))
                max_level = to_int(item.get("max_level"))

                skill = item.get("skill")
                skill_level = to_int(skill.get("count")) if isinstance(skill, dict) else None
                skill_max_level = to_int(item.get("skill_max_level"))

                body = {
                    "level": safe_max(level, max_level),
                    "skill_level": safe_max(skill_level, skill_max_level),
                }

                if level == max_level and skill_level == skill_max_level:
                    skipped += 1
                    continue

                self.call(
                    "POST",
                    f"{endpoint}/{instance_id}",
                    body,
                )

                successful += 1

            except Exception as error:
                failed.append((instance_id, item.get("name"), str(error)))

        result = [
            "Upgrade-all Meowfficers",
            f"Total   : {len(instances)}",
            f"Upgraded: {successful}",
            f"Skipped : {skipped}",
            f"Failed  : {len(failed)}",
        ]

        if failed:
            result.append("\nFailed upgrades:")
            result.extend(
                f"{item_id} - {item_name} - {error}"
                if item_name else f"{item_id} - {error}"
                for item_id, item_name, error in failed
            )

        return "\n".join(result)

    def grant_all_meowfficers(self, max_level=False):
        commander = self.target()
        endpoint = f"/commanders/{commander}/meowfficers"

        try:
            data = json.loads(self.call("GET", endpoint))
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid meowfficers response") from error

        if not isinstance(data, dict):
            raise TypeError("Invalid meowfficers data")

        templates = data.get("templates", [])

        if not isinstance(templates, list):
            raise TypeError("Invalid meowfficer templates")

        if not templates:
            return "Meowfficer catalog is empty."

        successful = []
        failed = []

        for item in templates:
            if not isinstance(item, dict) or "id" not in item:
                continue

            item_id = None

            try:
                item_id = int(item["id"])
                self.call(
                    "POST",
                    endpoint,
                    {"template_id": item_id},
                )
                successful.append(item_id)

            except Exception as error:
                failed.append((item_id, item.get("name"), str(error)))

        result = [
            "Grant-all Meowfficers",
            f"Templates : {len(templates)}",
            f"Created   : {len(successful)}",
            f"Failed    : {len(failed)}",
        ]

        if failed:
            result.append("\nFailed templates:")
            result.extend(
                f"{item_id} - {item_name} - {error}"
                if item_name else f"{item_id} - {error}"
                for item_id, item_name, error in failed
            )

        if max_level and successful:
            result.append("\n" + self.upgrade_all_meowfficers(commander))

        return "\n".join(result)

    def grant_all_frames(self, type=None):
        commander = self.target()
        endpoint = f"/commanders/{commander}/archives/details"
        grant_endpoint = f"/commanders/{commander}/archives/frames"

        # Fetch current data
        try:
            data = json.loads(self.call("GET", endpoint))
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid frames response") from error

        if not isinstance(data, dict):
            raise TypeError("Invalid frames data")

        catalog = data.get("catalog", [])
        owned = data.get("frames") or []

        if not isinstance(catalog, list):
            raise TypeError("Invalid frame catalog")

        if not isinstance(owned, list):
            raise TypeError("Invalid owned frames")

        if not catalog:
            return "Frame catalog is empty."

        if type is not None:
            type = int(type)

        # Get already owned frame IDs
        owned_frames = {
            (int(frame["type"]), int(frame["id"]))
            for frame in owned
            if isinstance(frame, dict)
            and "type" in frame
            and "id" in frame
        }

        failed = []
        skipped = 0

        # Grant missing frames
        for frame in catalog:
            if not isinstance(frame, dict):
                failed.append((
                    None,
                    None,
                    "Invalid frame data: not a dictionary"
                ))
                continue

            if "id" not in frame or "type" not in frame:
                failed.append((
                    frame.get("type"),
                    frame.get("id"),
                    "Missing required field: id or type"
                ))
                continue

            frame_id = int(frame["id"])
            frame_type = int(frame["type"])

            if type is not None and frame_type != type:
                skipped += 1
                continue

            frame_key = (frame_type, frame_id)

            if frame_key in owned_frames:
                skipped += 1
                continue

            try:
                self.call(
                    "POST",
                    grant_endpoint,
                    {
                        "type": frame_type,
                        "id": frame_id,
                    },
                )

            except Exception as error:
                failed.append((frame_type, frame_id, str(error)))

        result = [
            "Grant-all Frames",
            f"Catalog   : {len(catalog)}",
            f"Owned     : {len(owned_frames)}",
            f"Skipped   : {skipped}",
            f"Failed    : {len(failed)}",
        ]

        if failed:
            result.append("\nFailed grant:")
            result.extend(
                f"Type: {DROP_TYPES.get(frame_type, frame_type)} | "
                f"ID: {frame_id} | Error: {error}"
                for frame_type, frame_id, error in failed
            )

        return "\n".join(result)

    # --------------------------------------------------
    # MAX DOCK
    # --------------------------------------------------

    def maxdock(self):
        reply = self.call("POST", f"/commanders/{self.target()}/dock/strength")

        return self.done(reply, "Every ship enhanced.")

    # --------------------------------------------------
    # CRUISE
    # --------------------------------------------------

    def cruise(self, args):
        unlock = len(args) == 1 and args[0].lower() == "unlock"

        points = len(args) == 2 and args[0].lower() == "pt"

        if not unlock and not points:
            return "Usage: cruise unlock, or cruise pt <amount>"

        events = json.loads(self.call("GET", "/events")).get("activities", [])

        activity = next(
            (
                event["id"]
                for event in events
                if event.get("type") == 54 and event.get("status") == "live"
            ),
            0,
        )

        if not activity:
            return "No cruise pass is running."

        body = {"key": f"activity:{activity}"}

        if unlock:
            body["paid"] = True
        else:
            body["pt"] = self.number(args[1])

        reply = self.call(
            "POST", f"/commanders/{self.target()}/activities/cruise", body
        )

        message = (
            f"Cruise pass {activity} unlocked."
            if unlock
            else (f"Cruise pass {activity} set to {args[1]} pt.")
        )

        return self.done(reply, message)

    # --------------------------------------------------
    # MAIL
    # --------------------------------------------------

    def mail(self, rest):
        text = self.title_and_message(rest)

        if not text:
            return "Usage: mail <title> | <message>"

        title, message = text

        body = {
            "title": title,
            "sender": "Admin",
            "content": message,
            "attachments": [],
        }

        reply = self.call("POST", f"/commanders/{self.target()}/mail", body)

        return self.done(reply, "Mail sent.")

    # --------------------------------------------------
    # BROADCAST
    # --------------------------------------------------

    def broadcast(self, rest):
        text = self.title_and_message(rest)

        if not text:
            return "Usage: broadcast <title> | <message>"

        title, message = text

        body = {
            "audience": {"kind": "everyone"},
            "title": title,
            "sender": "Admin",
            "content": message,
            "attachments": [],
        }

        reply = self.call("POST", "/broadcast", body)

        return self.done(reply, "Mail sent to everyone.")

    # --------------------------------------------------
    # KICK
    # --------------------------------------------------

    def kick(self):
        reply = json.loads(self.call("POST", f"/commanders/{self.target()}/kick"))

        return "Kicked." if reply.get("kicked") else "The commander isn't playing."

    # --------------------------------------------------
    # DIRECT API
    # --------------------------------------------------

    def api(self, rest):
        parts = shlex.split(rest)

        if len(parts) < 2:
            return "Usage: api <METHOD> <path> [json]"

        method = parts[0].upper()

        if method not in self.HTTP_METHODS:
            return "The method is GET, POST, PUT or DELETE."

        path = parts[1]

        if path.startswith("/api/"):
            path = path[4:]

        if not path.startswith("/"):
            path = "/" + path

        body = None

        if len(parts) > 2:
            try:
                body = json.loads(" ".join(parts[2:]))
            except ValueError as error:
                raise ValueError("Invalid JSON body") from error

        return self.pretty(self.call(method, path, body))

    def bag(self, args):
        parser = argparse.ArgumentParser(
            prog="bag",
            description="View or update commander bag capacities",
            add_help=False,
        )

        parser.add_argument(
            "action",
            nargs="?",
            choices=["max"],
        )

        parser.add_argument("--ship", type=str)
        parser.add_argument("--equip", type=str)
        parser.add_argument("--commander", type=str)

        try:
            options = parser.parse_args(args)
        except SystemExit:
            return (
                "Usage:\n"
                "  bag\n"
                "  bag max\n"
                "  bag --ship 5000\n"
                "  bag --equip 3000\n"
                "  bag --commander 600\n"
                "  bag --ship 5000 --equip 3000"
            )

        commander = self.target()

        # Fetch profile
        profile = json.loads(
            self.call("GET", f"/commanders/{commander}/profile")
        )

        bags = profile.get("bags", {})

        keys = {
            "ship": "ship_bag_max",
            "equip": "equip_bag_max",
            "commander": "commander_bag_max",
        }

        limits = {
            "ship": "ship_limits",
            "equip": "equip_limits",
            "commander": "commander_limits",
        }

        body = {}
        already_max = options.action == "max"

        for name, key in keys.items():
            if options.action == "max":
                values = bags.get(limits[name], [])

                if len(values) < 2:
                    raise ValueError(f"Missing {limits[name]} in profile")

                maximum = max(map(int, values))

                if int(bags.get(key, 0)) < maximum:
                    already_max = False
                    body[key] = maximum

            else:
                value = getattr(options, name)

                if value is not None:
                    amount = self.number(value)

                    if amount < 1:
                        raise ValueError(f"{name} bag must be greater than zero.")

                    body[key] = amount

        # Display current bags
        if not body:
            result = [
                f"Commander: {profile.get('name', '')} ({commander})",
                "",
                "Bag Capacities:",
            ]

            for name, key in keys.items():
                values = bags.get(limits[name], [])

                limit = (
                    f"{values[0]} - {values[1]}"
                    if len(values) >= 2
                    else "Unknown"
                )

                result.append(
                    f"  {name.capitalize():<12} "
                    f"{bags.get(key, 0):,} / {limit}"
                )

            if already_max:
                result.append("All bags are already at maximum.")

            return "\n".join(result)

        # Update bags
        reply = self.call(
            "POST",
            f"/commanders/{commander}/bags",
            body,
        )

        return self.done(reply, "Bag capacities updated.")

    def clear_items(self, type=None):
        supported_types = {
            2: {
                "alias": "items",
                "key": None,
            },
            3: {
                "alias": "gear",
                "key": "equipments",
            },
            9: {
                "alias": "gear-skins",
                "data": "gear",
                "endpoint": "equip-skins",
                "key": "equip_skins",
            },
            4: {
                "alias": "ships",
                "endpoint": "dock",
                "method": "DELETE",
                "payload": None,
            },
            7: {
                "alias": "skins",
                "data": "wardrobe",
                "method": "DELETE",
                "payload": None,
            },
            5: {
                "alias": "furniture",
                "data": "backyard/detail",
                "endpoint": "backyard/furniture",
                "key": "furniture_list",
            },
            (14, 15, 29): {
                "alias": "frames",
                "data": "archives/details",
                "endpoint": "archives/frames/remove",
                "method": "POST",
                "append_id": False,
                "payload": lambda item: {
                    "type": item["type"],
                    "id": item["id"],
                },
            },
            21: {
                "alias": "spweapons",
                "data": "gear",
                "method": "DELETE",
                "payload": None,
            },
            "mails": {
                "key": "inbox",
                "method": "DELETE",
                "payload": None,
            },
            "compensations": {
                "data": "mails",
                "method": "DELETE",
                "payload": None,
            },
        }

        if type == "all":
            exclude = {"mails"}

            handlers = {}

            for key, config in supported_types.items():
                if key in exclude:
                    continue

                alias = config.get("alias", key)
                handlers[alias] = lambda alias=alias: self.clear_items(alias)

            return self.run_all_type(handlers, False)

        try:
            type_int = self.drop_type(type)
        except (ValueError, TypeError):
            type_int = None

        type = str(type).strip().lower() if type is not None else type

        config = supported_types.get(type_int or type) or next(
            (
                value for key, value in supported_types.items()
                if (isinstance(key, tuple) and type_int in key)
                or value.get("alias") == type
            ),
            None,
        )

        if config is None or not isinstance(type, str):
            raise ValueError(
                f"Unsupported type: {type}.\n"
                f"Supported types: {', '.join(
                    str(v.get('alias', k))
                    for k, v in supported_types.items()
                )}"
            )

        type = config.get("alias", type)

        method = config.get("method", "PUT")
        payload_config = config.get("payload", {"count": 0})
        append_id = config.get("append_id", True)

        commander = self.target()

        base = f"/commanders/{commander}"
        endpoint = config.get("endpoint", type)

        print(f"Clear All {type.capitalize()}")

        data = json.loads(
            self.call(
                "GET",
                f"{base}/{config.get('data', endpoint)}"
            )
        )

        if config.get("key"):
            data = data.get(config["key"])
        elif data:
            first = next(iter(data.values())) if isinstance(data, dict) else next(iter(data))

            if not isinstance(first, dict) or "id" not in first:
                data = data.get(type)

        if not isinstance(data, list):
            raise TypeError(f"Invalid {type} response")

        if type == "frames":
            data = [
                item for item in data
                if type_int is None or item.get("type") == type_int
            ]

        if not data:
            return f"No {type} to clear."

        failed = []
        total_items = len(data)

        for index, item in enumerate(data, 1):
            item_id = None
            print(
                f"\rRemoving: {index}/{total_items} | "
                f"Failed: {len(failed)}",
                end="",
                flush=True,
            )

            try:
                item_id = int(item["id"])

                payload = (
                    payload_config(item)
                    if callable(payload_config)
                    else payload_config
                )

                url = f"{base}/{endpoint}"

                if append_id:
                    url = f"{url}/{item_id}"

                self.call(method, url, payload)

            except Exception as error:
                failed.append((item_id, item.get("name"), str(error)))

        print()
        result = [
            f"Cleared All {type.capitalize()}",
        ]

        if failed:
            result.append("\nFailed IDs:")
            result.extend(
                f"{item_id} - {item_name} - {error}"
                if item_name else f"{item_id} - {error}"
                for item_id, item_name, error in failed
            )

        return "\n".join(result)

    def upgrade_ship(self, ship_id, commander=None, upgrade_retrofit=True):
        commander = commander or self.target()
        endpoint = f"/commanders/{commander}/dock/{ship_id}"

        try:
            detail = json.loads(self.call("GET", endpoint))
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid dock response") from error

        if not isinstance(detail, dict):
            raise TypeError("Invalid ship detail")

        # Level berdasarkan jumlah exp_maxes
        exp_maxes = detail.get("exp_maxes", [])

        if not isinstance(exp_maxes, list) or not exp_maxes:
            raise TypeError("Missing exp_maxes")

        # Highest EXP from exp_maxes
        exp = max(
            (int(value) for value in exp_maxes),
            default=int(detail.get("exp_max", 0))
        )

        payload = {
            "exp": exp,
        }

        # Template ID berdasarkan star tertinggi
        stars = detail.get("stars")

        if isinstance(stars, list) and stars:
            highest_star = max(
                stars,
                key=lambda item: int(item["star"])
            )

            template_id = int(highest_star["template_id"]) if "template_id" in highest_star else None
            current_template_id = int(detail["template_id"]) if "template_id" in detail else None

            if template_id is not None and template_id != current_template_id:
                payload["template_id"] = template_id

            if "max_level" in highest_star:
                payload["level"] = max(
                    int(highest_star["max_level"]),
                    len(exp_maxes)
                )

        # Optional fields
        if "level_cap" in detail:
            payload["level"] = max(
                payload.get("level", int(detail["level_cap"])),
                int(detail["level_cap"])
            )

        if "intimacy_max" in detail:
            payload["intimacy"] = int(detail["intimacy_max"])

        if "energy_max" in detail:
            payload["energy"] = int(detail["energy_max"])

        has_retrofit = (
            upgrade_retrofit
            and isinstance(detail.get("retrofit"), dict)
            and detail["retrofit"].get("full") is not True
        )

        if has_retrofit:
            payload["retrofit"] = True

        skills_data = detail.get("skills")

        # Only incomplete skills
        if not has_retrofit and isinstance(skills_data, list):
            skills = {
                str(skill["id"]): int(skill["max"])
                for skill in skills_data
                if isinstance(skill, dict)
                and "id" in skill
                and "max" in skill
                and "level" in skill
                and int(skill["level"]) < int(skill["max"])
            }

            if skills:
                payload["skills"] = skills

        # 5. Satu POST gabungan per kapal
        self.call(
            "POST",
            endpoint,
            payload,
        )

        if has_retrofit:
            self.upgrade_ship(
                ship_id,
                commander,
                upgrade_retrofit=False,
            )

    def upgrade_all_ships(self):
        commander = self.target()
        endpoint = f"/commanders/{commander}/dock"

        # Fetch daftar kapal
        try:
            data = json.loads(self.call("GET", endpoint))
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid dock response") from error

        if not isinstance(data, dict):
            raise TypeError("Invalid dock data")

        ships = data.get("ships", [])

        if not isinstance(ships, list):
            raise TypeError("Invalid dock ships")

        if not ships:
            return "Dock is empty."

        total_ships = len(ships)
        failed = []

        # Upgrade semua kapal
        for index, ship in enumerate(ships, 1):
            if not isinstance(ship, dict) or "id" not in ship:
                failed.append((index, "Unknown", "Invalid ship data"))
                continue

            ship_id = int(ship["id"])
            ship_name = ship.get("name", str(ship_id))

            print(
                f"\rProcessing: {index}/{total_ships} | "
                f"Failed: {len(failed)} | "
                f"{ship_name}",
                end="",
                flush=True,
            )

            try:
                self.upgrade_ship(ship_id, commander)

            except Exception as error:
                failed.append((ship_id, ship_name, str(error)))

        print()

        reply = self.call(
            "POST",
            f"{endpoint}/strength"
        )

        result = [
            "Upgrade All Ships",
        ]

        if failed:
            result.append("\nFailed Ships:")

            result.extend(
                f"{ship_id} - {name}: {error}"
                for ship_id, name, error in failed
            )

        return self.done(reply, "\n".join(result))

    def upgrade_all_spweapons(self):
        commander = self.target()
        endpoint = f"/commanders/{commander}/spweapons"

        try:
            data = json.loads(
                self.call("GET", f"/commanders/{commander}/gear")
            )
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid gear response") from error

        if not isinstance(data, dict):
            raise TypeError("Invalid gear response")

        instances = data.get("spweapons", [])

        if not isinstance(instances, list):
            raise TypeError("Invalid special weapon instances")

        successful = 0
        failed = []
        skipped = 0

        for item in instances:
            instance_id = None

            try:
                instance_id = int(item["id"])

                levels = item.get("levels")

                if not isinstance(levels, list) or not levels:
                    raise ValueError("Invalid weapon levels")

                max_data = max(
                    (entry for entry in levels if isinstance(entry, dict)),
                    key=lambda entry: to_int(entry.get("level")) or 0,
                    default=None,
                )

                if max_data is None:
                    raise ValueError("Invalid weapon level data")

                template = to_int(item.get("template_id"))
                max_template = to_int(max_data.get("template_id"))

                attr_1 = to_int(item.get("attr_1"))
                max_1 = to_int(max_data.get("max_1"))

                attr_2 = to_int(item.get("attr_2"))
                max_2 = to_int(max_data.get("max_2"))

                body = {
                    "template_id": safe_max(template, max_template),
                    "attr_1": safe_max(attr_1, max_1),
                    "attr_2": safe_max(attr_2, max_2),
                }

                if (
                    template == max_template
                    and attr_1 == max_1
                    and attr_2 == max_2
                ):
                    skipped += 1
                    continue

                self.call(
                    "PUT",
                    f"{endpoint}/{instance_id}",
                    body,
                )

                successful += 1

            except Exception as error:
                failed.append((instance_id, item.get("name"), str(error)))

        result = [
            "Upgrade-all Special Weapons",
            f"Total   : {len(instances)}",
            f"Upgraded: {successful}",
            f"Skipped : {skipped}",
            f"Failed  : {len(failed)}",
        ]

        if failed:
            result.append("\nFailed upgrades:")
            result.extend(
                f"{item_id} - {item_name} - {error}"
                if item_name else f"{item_id} - {error}"
                for item_id, item_name, error in failed
            )

        return "\n".join(result)


    # --------------------------------------------------
    # COMMAND EXECUTOR
    # --------------------------------------------------

    def execute(self, line):
        parts = line.split(None, 1)

        if not parts:
            return ""

        name = parts[0].lower()

        rest = parts[1].strip() if len(parts) > 1 else ""

        try:
            args = shlex.split(rest)
        except ValueError as error:
            raise ValueError("Invalid command syntax") from error

        # Command-specific help
        if args and args[-1] in ("--help", "-h"):
            return self.help(name)

        if name == "help":
            return self.help(args[0] if args else None)

        if name == "players":
            return self.players()

        if name == "online":
            return self.online()

        if name == "use":
            return self.use(args)

        if name == "bag":
            return self.bag(args)

        if name in self.RESOURCE_IDS:
            return self.resource(
                args, self.RESOURCE_IDS[name], "coins" if name == "gold" else name
            )

        if name == "give":
            return self.give(args)

        if name == "ship":
            return self.ship(args)

        if name == "grantall":
            return self.grantall(args)

        if name == "maxdock":
            return self.maxdock()

        if name == "cruise":
            return self.cruise(args)

        if name == "mail":
            return self.mail(rest)

        if name == "broadcast":
            return self.broadcast(rest)

        if name == "kick":
            return self.kick()

        if name == "api":
            return self.api(rest)

        if name == "grant-all":
            handlers = {
                "meowfficers": lambda: self.grant_all_meowfficers(use_max),
                "frames": self.grant_all_frames,
            }

            if not args or len(args) not in (1, 2):
                return self.help(name, handlers)

            grant_type = args[0].lower()
            use_max = len(args) == 2 and args[1].lower() == "max"

            count = (
                True if use_max
                else self.number(args[1]) if len(args) == 2
                else 1
            )

            if grant_type == "all":
                return self.run_all_type(
                    handlers,
                    True,
                    (
                        lambda key, count: self.grant_all_catalog(
                            key, count
                        ),
                        count,
                    ),
                )

            if grant_type in handlers:
                return handlers[grant_type]()

            if type(count) is int and count < 1:
                return "Count must be greater than zero."

            return self.grant_all_catalog(grant_type, count)

        if name == "upgrade-all":
            handlers = {
                "ships": self.upgrade_all_ships,
                "meowfficers": self.upgrade_all_meowfficers,
                "spweapons": self.upgrade_all_spweapons,
                "all": lambda: self.run_all_type(handlers, False),
            }

            subcommand = args[0].lower() if args else None

            if subcommand in handlers:
                return handlers[subcommand]()

            print(f"Unknown type: {subcommand}")
            print(f"Supported types: {', '.join(handlers)}")

            return self.help(name)

        if name == "clear":
            return self.clear_items(args[0] if args else None)

        return f"Unknown command {name}. Type help for the list."

    # --------------------------------------------------
    # RUN
    # --------------------------------------------------

    def run(self, line):
        line = line.strip()

        if not line:
            return

        print("> " + line)

        try:
            result = self.execute(line)
            print(result)

        except Exception as error:
            print(f"Error: {error}")


def main(argv=None):

    parser = argparse.ArgumentParser(
        prog="belfast console",
        description="Belfast admin command console",
        add_help=False,
    )

    parser.add_argument("-h", "--help", action="store_true", help="Show help")

    parser.add_argument(
        "--admin",
        default="127.0.0.1:8081",
        metavar="ADDRESS",
        help="Back-office listen address",
    )

    parser.add_argument(
        "--admin-password",
        default=None,
        metavar="PASSWORD",
        help="Back-office password (default $BELFAST_ADMIN_PASSWORD)",
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=60,
        metavar="SECONDS",
        help="HTTP timeout (default 60)",
    )

    parser.add_argument(
        "--use",
        type=int,
        default=None,
        metavar="COMMANDER_ID",
        help="Select commander ID",
    )

    parser.add_argument(
        "command", nargs=argparse.REMAINDER, help="Console command and arguments"
    )

    args = parser.parse_args(argv)

    # ----------------------------------------------
    # INITIALIZE CONSOLE
    # ----------------------------------------------

    try:
        console = CommandConsole(
            admin_address=args.admin, password=args.admin_password, timeout=args.timeout
        )

    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    # ----------------------------------------------
    # HELP
    # ----------------------------------------------

    if args.help:
        if args.command:
            command = args.command[0]

            print(console.help(command))

        else:
            print(console.help())

        return 0

    # ----------------------------------------------
    # DIRECT SUBCOMMAND
    # ----------------------------------------------

    if args.use is not None:
        try:
            result = console.use([str(args.use)])
            print(result)

            if not console.commander:
                return 1

        except Exception as error:
            print(f"Error: {error}", file=sys.stderr)
            return 1

    if args.command:
        command = args.command[0].lower()

        # Preserve mail/broadcast title and message.
        if command in ("mail", "broadcast"):
            line = " ".join(args.command)

        else:
            line = shlex.join(args.command)

        # Command-specific help
        if len(args.command) >= 2 and args.command[-1] in ("--help", "-h"):
            print(console.help(command))
            return 0

        console.run(line)

        return 0

    # ----------------------------------------------
    # INTERACTIVE MODE
    # ----------------------------------------------

    print("Belfast Admin Console")
    print("Type 'help' for commands.")
    print("Type 'exit' or 'quit' to leave.")
    print()

    while True:
        try:
            line = input("admin> ")

            if line.strip().lower() in ("exit", "quit"):
                break

            console.run(line)

        except KeyboardInterrupt:
            print("\nBye!")
            break

        except EOFError:
            break

    return 0


if __name__ == "__main__":
    sys.exit(main())
