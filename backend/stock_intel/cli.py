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
    sub.add_parser("rekey-documents", help="recompute document dedup keys after a dedup-rule change")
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
        elif args.cmd == "rekey-documents":
            from .ingest import dedup_key
            from .models import Document
            from .sources.base import DocRec

            seen, dropped, changed = set(), 0, 0
            for d in db.scalars(select(Document).order_by(Document.id)).all():
                k = dedup_key(DocRec(d.symbol, d.kind, d.source, d.title, d.url, d.published_at, d.extra))
                if k in seen:
                    db.delete(d)
                    dropped += 1
                    continue
                seen.add(k)
                if d.dedup_key != k:
                    d.dedup_key = "tmp:" + k[:60]  # avoid transient unique clashes; finalised below
                    changed += 1
            db.flush()
            for d in db.scalars(select(Document).where(Document.dedup_key.startswith("tmp:"))).all():
                d.dedup_key = dedup_key(DocRec(d.symbol, d.kind, d.source, d.title, d.url, d.published_at, d.extra))
            db.commit()
            print(f"rekeyed {changed}, removed {dropped} duplicates")
        elif args.cmd == "invite":
            print(create_invite(db, None, args.note))


if __name__ == "__main__":
    main()
