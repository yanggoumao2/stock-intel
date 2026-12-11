"""Admin commands: stock-intel create-admin USER | make-admin USER | invite [NOTE] | serve | worker"""
import argparse
import getpass

from sqlalchemy import select

from .auth import create_invite, hash_password
from .db import init_db, session_scope
from .models import User


def main() -> None:
    p = argparse.ArgumentParser(prog="stock-intel")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("create-admin")
    a.add_argument("username")
    m = sub.add_parser("make-admin", help="grant admin to an existing (self-registered) user")
    m.add_argument("username")
    i = sub.add_parser("invite")
    i.add_argument("note", nargs="?", default="")
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8600)
    sub.add_parser("worker")
    args = p.parse_args()

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("stock_intel.api.main:app", host=args.host, port=args.port, proxy_headers=True)
        return
    if args.cmd == "worker":
        from .jobs.worker import run_forever

        run_forever()
        return

    init_db()
    with session_scope() as db:
        if args.cmd == "create-admin":
            if db.scalar(select(User).where(User.username == args.username)):
                raise SystemExit("user exists")
            pw = getpass.getpass("password: ")
            if len(pw) < 8:
                raise SystemExit("password must be at least 8 characters")
            db.add(User(username=args.username, password_hash=hash_password(pw), is_admin=True))
            db.commit()
            print("admin created")
        elif args.cmd == "make-admin":
            user = db.scalar(select(User).where(User.username == args.username))
            if not user:
                raise SystemExit("no such user")
            user.is_admin = True
            db.commit()
            print(f"{args.username} is now admin")
        elif args.cmd == "invite":
            print(create_invite(db, None, args.note))


if __name__ == "__main__":
    main()
