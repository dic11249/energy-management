"""管理指令。

建立使用者（例如第一個 admin）：

    uv run python -m app.cli create-user --email admin@example.com --name 管理者 --role admin

密碼會以不顯示的方式輸入兩次，不會出現在指令紀錄中。
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db import SessionLocal, engine
from app.models import User
from app.models.user import ROLES

MIN_PASSWORD_LENGTH = 8


async def create_user(db: AsyncSession, *, email: str, name: str, password: str,
                      role: str = "member", phone: str | None = None) -> User:
    """建立使用者；email 重複（不分大小寫）或密碼太短時丟出 ValueError。"""
    email = email.strip()
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"密碼至少需要 {MIN_PASSWORD_LENGTH} 個字元")
    existing = await db.scalar(select(User.id).where(func.lower(User.email) == email.lower()))
    if existing is not None:
        raise ValueError(f"Email 已被使用：{email}")

    user = User(email=email, name=name, phone=phone, role=role,
                password_hash=await hash_password(password))
    db.add(user)
    await db.commit()
    return user


def _prompt_password() -> str:
    password = getpass.getpass("密碼：")
    if password != getpass.getpass("再輸入一次密碼："):
        sys.exit("兩次輸入的密碼不一致")
    return password


async def _create_user_command(args: argparse.Namespace, password: str) -> None:
    try:
        async with SessionLocal() as db:
            user = await create_user(db, email=args.email, name=args.name, password=password,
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
        except ValueError as e:
            sys.exit(str(e))


if __name__ == "__main__":
    main()
