"""Operator-only CLI. Run inside backend or locally with authorized DB access."""

import argparse
import asyncio
import json

from sqlalchemy import select

from .config import Settings
from .db import Database, Feedback


async def list_feedback(guild_id: str, limit: int):
    db = Database(Settings().database_url)
    try:
        async with db.session() as session:
            rows = (
                await session.scalars(
                    select(Feedback)
                    .where(Feedback.guild_id == guild_id)
                    .order_by(Feedback.created_at.desc())
                    .limit(limit)
                )
            ).all()
            print(
                json.dumps(
                    [
                        {
                            "id": row.id,
                            "user_id": row.user_id,
                            "category": row.category,
                            "content": row.content,
                            "created_at": row.created_at.isoformat(),
                        }
                        for row in rows
                    ],
                    indent=2,
                )
            )
    finally:
        await db.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    feedback = sub.add_parser("feedback", help="List feedback for a single guild")
    feedback.add_argument("--guild", required=True)
    feedback.add_argument("--limit", type=int, choices=range(1, 101), default=20)
    args = parser.parse_args()
    if args.command == "feedback":
        if not args.guild.isdigit():
            parser.error("Guild must be a numeric Discord guild ID (0 for DMs).")
        asyncio.run(list_feedback(args.guild, args.limit))


if __name__ == "__main__":
    main()
