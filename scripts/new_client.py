#!/usr/bin/env python3
"""Create a client's profile from an industry pack in one command (features 17.25, 19.32).

    python scripts/new_client.py dental --id acme_dental --name "Acme Dental" --number +12125550100 --tz America/Chicago

Copies profiles/packs/<pack>.yaml to profiles/<id>.yaml, changes the id, tenant, name, dialed number and time zone,
validates the result with the same loader the worker uses, and lists the environment variables to set (real transfer
numbers never go in the file). Refuses to overwrite an existing profile.
"""
import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import business_profile as bp  # noqa: E402


def make(pack: str, new_id: str, name: str, number: str = "", tz: str = "", out_dir: Path | None = None) -> tuple[Path, list[str]]:
    src = ROOT / "profiles" / "packs" / f"{pack}.yaml"
    if not src.exists():
        raise SystemExit(f"no pack named {pack!r}: choose from {sorted(p.stem for p in src.parent.glob('*.yaml'))}")
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,40}", new_id):
        raise SystemExit("--id must be lower case letters, digits and underscores")
    dest = (out_dir or ROOT / "profiles") / f"{new_id}.yaml"
    if dest.exists():
        raise SystemExit(f"{dest} already exists; not overwriting")
    data = yaml.safe_load(src.read_text("utf-8"))
    old_name = data["name"]
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120).replace(old_name, name)
    data = yaml.safe_load(text)
    data["id"] = data["tenant_id"] = new_id
    if number:
        data["numbers"] = [number]
    if tz:
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120)
        text = re.sub(r"timezone: \S+", f"timezone: {tz}", text)
        data = yaml.safe_load(text)
    prefix = new_id.upper()
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120)
    envs = sorted(set(re.findall(r"number_env: (\w+)", text)))
    for e in envs:  # one set of variables per client: PACK_DENTAL_FRONT_DESK -> ACME_DENTAL_FRONT_DESK
        text = text.replace(e, re.sub(r"^PACK_[A-Z]+?_", prefix + "_", e))
    dest.write_text(f"# Created from the {pack} pack. Fictional starter data: replace the services, FAQs and wording with the client's own.\n" + text, "utf-8")
    try:
        bp.load_profile_file(dest)
    except Exception as exc:
        dest.unlink()
        raise SystemExit(f"the new profile does not validate: {exc}")
    return dest, sorted(set(re.findall(r"number_env: (\w+)", text)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pack")
    ap.add_argument("--id", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--number", default="")
    ap.add_argument("--tz", default="")
    a = ap.parse_args()
    dest, envs = make(a.pack, a.id, a.name, a.number, a.tz)
    print(f"created {dest.relative_to(ROOT)}")
    print("set these in .env (real transfer numbers):", ", ".join(envs))
    print("then: connectors are 'fake' in the pack; change them in the file to the client's calendar/CRM (see notes/04-design/CONNECTORS.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
