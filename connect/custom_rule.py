"""Example extension: propose a timed park based on YOUR rain observation.

This example prints a plan only. It does not fetch weather or command a mower.
"""
import argparse
import json
from automower import action_plan


def propose(mower_id, raining):
    return action_plan(mower_id, "Park", 120) if raining else None


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mower_id')
    parser.add_argument('--raining', action='store_true')
    args = parser.parse_args()
    print(json.dumps({"preview_only": True, "plan": propose(args.mower_id, args.raining)}, indent=2))
