"""管理指令。

建立使用者（例如第一個 admin）：

    uv run python -m app.cli create-user --email admin@example.com --name 管理者 --role admin

密碼會以不顯示的方式輸入兩次，不會出現在指令紀錄中。
"""

import argparse
import asyncio
import getpass
import sys

from app.core.exceptions import AppException
from app.db import SessionLocal, engine
from app.models.user import ROLES
from app.repositories import UserRepository
from app.services import UserService


def _prompt_password() -> str:
    password = getpass.getpass("密碼：")
    if password != getpass.getpass("再輸入一次密碼："):
        sys.exit("兩次輸入的密碼不一致")
    return password


async def _create_user_command(args: argparse.Namespace, password: str) -> None:
    try:
        async with SessionLocal() as db:
            # 與 API 使用相同的 service，驗證規則只寫在一個地方
            service = UserService(db, UserRepository(db))
            user = await service.create_user(email=args.email, name=args.name, password=password,
                                             role=args.role, phone=args.phone)
    finally:
        await engine.dispose()
    print(f"已建立使用者 #{user.id} {user.email}（{user.role}）")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("create-user", help="建立使用者")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--role", choices=ROLES, default="member")
    p.add_argument("--phone")

    args = parser.parse_args(argv)
    if args.command == "create-user":
        # 先在同步的終端機輸入密碼，再進入非同步流程
        password = _prompt_password()
        try:
            asyncio.run(_create_user_command(args, password))
        except AppException as e:
            sys.exit(e.message)


if __name__ == "__main__":
    main()
